from __future__ import annotations
import datetime as dt
import numpy as np
from collections import defaultdict
from openpyxl import load_workbook
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter
from openpyxl import Workbook, load_workbook
from collections import defaultdict
from googleapiclient.discovery import build
import matplotlib.image as mpimg
import urllib3, warnings
from urllib3.exceptions import NotOpenSSLWarning
warnings.filterwarnings("ignore", category=NotOpenSSLWarning)

from help_functions import *

# Lightweight in-process caches to avoid repeated HTTP lookups
_AGENT_NAME_CACHE: dict[str, str] = {}
_WEAPON_NAME_CACHE: dict[str, str] = {}
_MAP_NAME_CACHE: dict[str, str] = {}

def _get_agent_name(char_id: str) -> str:
    if not char_id:
        return "Unknown"
    if char_id in _AGENT_NAME_CACHE:
        return _AGENT_NAME_CACHE[char_id]
    try:
        agent_info = get_agent_by_puuid(char_id)
        name = agent_info.get("data", {}).get("displayName") if agent_info.get("status") == 200 else "Unknown"
    except Exception:
        name = "Unknown"
    _AGENT_NAME_CACHE[char_id] = name
    return name

def _get_weapon_name(uuid: str) -> str:
    if not uuid:
        return "x"
    if uuid in _WEAPON_NAME_CACHE:
        return _WEAPON_NAME_CACHE[uuid]
    try:
        w_out = get_weapon_by_puuid(uuid)
        name = w_out.get("data", {}).get("displayName") if w_out.get("status") == 200 else "x"
    except Exception:
        name = "x"
    _WEAPON_NAME_CACHE[uuid] = name
    return name

def _get_map_name(map_id: str) -> str:
    if not map_id:
        return "Unknown Map"
    if map_id in _MAP_NAME_CACHE:
        return _MAP_NAME_CACHE[map_id]
    try:
        name = get_map_by_id(map_id)
    except Exception:
        name = "Unknown Map"
    _MAP_NAME_CACHE[map_id] = name
    return name


def _summarize_match(match_data: dict, own_tag: str) -> str:
    """Build a short 'TAG vs OPP - Map: MAP - Result: a:b' line."""
    try:
        map_name = _get_map_name(match_data["matchInfo"]["mapId"])
    except Exception:
        map_name = "Unknown map"

    # Result (order as provided by API)
    try:
        res1, res2 = match_data["teams"][0]["roundsWon"], match_data["teams"][1]["roundsWon"]
        result = f"{res1}:{res2}"
    except Exception:
        result = "?:?"

    # Try to infer opponent tag from player gameName (e.g., "TH Boo")
    opp_tag = "UNKNOWN"
    try:
        for p in match_data.get("players", []):
            if p.get("teamId") in {"Blue", "Red"}:
                name = p.get("gameName", "")
                tag = name.split(" ")[0] if " " in name else ""
                if tag and tag != own_tag:
                    opp_tag = tag
                    break
    except Exception:
        pass

    return f"{own_tag} vs {opp_tag} - Map: {map_name} - Result: {result}"

def excelColumn(col_idx: int) -> str:
    return get_column_letter(col_idx)

def safe_div(num, den, default=0.0):
    try:
        return num / den if den else default
    except Exception:
        return default

def _format_match_banner(data, idx, total):
    """Build a friendly banner: [i/total] TeamA vs TeamB — Map (YYYY-MM-DD)"""
    match_info = data.get("matchInfo", {}) or {}
    map_id = match_info.get("mapId")
    try:
        map_name = _get_map_name(map_id) if map_id else "Unknown Map"
    except Exception:
        map_name = "Unknown Map"

    # extract two team tags from player gameName first token
    teams = set()
    for p in data.get("players", []) or []:
        if p.get("teamId") != "Neutral":
            g = (p.get("gameName") or "").strip()
            if g:
                teams.add(g.split()[0])
    teams_txt = " vs ".join(sorted(teams)) if teams else "Unknown vs Unknown"

    # date (if available)
    ms = match_info.get("gameStartMillis") or match_info.get("gameStartMillisUTC")
    try:
        date_txt = dt.datetime.utcfromtimestamp(ms/1000).strftime("%Y-%m-%d") if ms else "Unknown date"
    except Exception:
        date_txt = "Unknown date"

    return f"[{idx}/{total}] {teams_txt} — {map_name} ({date_txt})"

def aggregate_players_raw(list_matches: list[str], match_data_cache: dict | None = None) -> tuple[dict, dict]:
    """Aggregate per-player and per-agent raw counters across match IDs.

    Returns (players, agentDict) where `players` is the structure later used for
    derived metric computation and `agentDict` maps (puuid, match_id) -> agent name.
    This function does not compute derived metrics and does not write Excel.
    """
    if not list_matches:
        raise ValueError("No matches provided for analysis.")

    players: dict[str, dict] = {}
    agentDict: dict[tuple[str, str], str] = {}

    # No styling concerns here; just aggregate raw stats.

    total_matches = len(list_matches)
    print(f"\n=== Starting aggregation of {total_matches} match(es) ===")

    # --- Fetch & aggregate per match ---
    for i, match_id in enumerate(list_matches, start=1):
        try:
            if match_data_cache is not None and match_id in match_data_cache:
                data = match_data_cache[match_id]
            else:
                data = get_match_by_match_id(match_id, "esports")
        except Exception as e:
            print(f"[WARN] Failed to fetch match {match_id}: {e}")
            continue

        banner = _format_match_banner(data, i, total_matches)
        print(f"Analyzing {banner}")

        match_info = data.get("matchInfo", {}) or {}
        rounds = data.get("roundResults", []) or []
        roster = data.get("players", []) or []

        # Skip obviously incomplete matches
        if len(rounds) < 13:
            print(f"[SKIP] {banner} — only {len(rounds)} rounds (<13).")
            continue

        match_id_str = str(match_info.get("matchId", match_id))

        # ---- Players pass ----
        for pl in roster:
            try:
                if pl.get("teamId") == "Neutral":
                    continue

                game_name = (pl.get("gameName") or "").strip()
                team, name = "", ""
                try:
                    parts = game_name.split()
                    if len(parts) >= 2 and parts[1] == "chiwa":
                        name, team = "chiwa", "ACE"
                    elif len(parts) >= 2:
                        team, name = parts[0], parts[1]
                    else:
                        team, name = game_name[:2], game_name[2:]
                except Exception:
                    team, name = game_name[:2], game_name[2:]

                puuid = pl.get("puuid")
                if not puuid:
                    continue

                if puuid not in players:
                    players[puuid] = {
                        "name": name, "teamName": team,
                        "agent": defaultdict(lambda: {
                            'rounds': 0, 'atkRounds': 0, 'defRounds': 0,
                            'ratings': [], 'kills': 0, 'deaths': 0, 'assists': 0,
                            "d_assists": 0, "nd_assists": 0,
                            'atkRating': 0, 'defRating': 0,
                            'firstKills': 0, 'firstDeaths': 0, 'tfirstKills': 0, 'tfirstDeaths': 0,
                            'gunKills': defaultdict(int), 'gunKillsUsed': defaultdict(int), 'gunUsed': defaultdict(int),
                            "aces": 0, 'mk': 0, 'acs': 0, 'kast': 0,
                            'clutches': 0, 'clutchAttempts': 0, "plants": 0, "defuses": 0,
                            'damage': 0, 'rkills': 0, 'rdeaths': 0, 'maps': 0
                        }),
                        "agents": [],
                        'rounds': 0, 'atkRounds': 0, 'defRounds': 0,
                        'ratings': [], 'kills': 0, 'deaths': 0, 'assists': 0,
                        "d_assists": 0, "nd_assists": 0,
                        'atkRating': 0, 'defRating': 0,
                        'firstKills': 0, 'firstDeaths': 0, 'tfirstKills': 0, 'tfirstDeaths': 0,
                        'gunKills': defaultdict(int), 'gunKillsUsed': defaultdict(int), 'gunUsed': defaultdict(int),
                        "aces": 0, 'mk': 0, 'acs': 0, 'kast': 0,
                        'clutches': 0, 'clutchAttempts': 0, "plants": 0, "defuses": 0,
                        'damage': 0, 'rkills': 0, 'rdeaths': 0, 'maps': 0
                    }

                # Agent for this match
                char_id = pl.get("characterId") or ""
                try:
                    agent = _get_agent_name(char_id)
                except Exception:
                    agent = "Unknown"

                agentDict[(puuid, match_id_str)] = agent

                st = pl.get("stats", {}) or {}
                players[puuid]["agents"].append(agent)
                players[puuid]["agent"][agent]["maps"] += 1
                players[puuid]["maps"] += 1

                r_played = st.get("roundsPlayed", 0) or 0
                k = st.get("kills", 0) or 0
                d = st.get("deaths", 0) or 0
                a = st.get("assists", 0) or 0
                score = st.get("score", 0) or 0

                players[puuid]["rounds"] += r_played
                players[puuid]["kills"] += k
                players[puuid]["deaths"] += d
                players[puuid]["assists"] += a
                players[puuid]["acs"] += score

                players[puuid]["agent"][agent]["rounds"] += r_played
                players[puuid]["agent"][agent]["kills"] += k
                players[puuid]["agent"][agent]["deaths"] += d
                players[puuid]["agent"][agent]["assists"] += a
                players[puuid]["agent"][agent]["acs"] += score

            except Exception as e:
                print(f"    [WARN] roster aggregation error: {e}")

        # ---- Rounds pass ----
        for rnd in rounds:
            try:
                planter = rnd.get("bombPlanter")
                if planter in players:
                    players[planter]["plants"] += 1
                    ag = agentDict.get((planter, match_id_str), "Unknown")
                    players[planter]["agent"][ag]["plants"] += 1

                defuser = rnd.get("bombDefuser")
                if defuser in players:
                    players[defuser]["defuses"] += 1
                    ag = agentDict.get((defuser, match_id_str), "Unknown")
                    players[defuser]["agent"][ag]["defuses"] += 1

                weapon_dicc = {}
                damage_dicc = {}
                for pst in (rnd.get("playerStats") or []):
                    pid = pst.get("puuid")
                    econ = pst.get("economy", {}) or {}
                    weapon_dicc[pid] = econ.get("weapon", "") or ""
                    damage_dicc[pid] = {}
                    for dam in (pst.get("damage") or []):
                        rcv = dam.get("receiver")
                        dmg = dam.get("damage", 0) or 0
                        if rcv:
                            damage_dicc[pid][rcv] = damage_dicc[pid].get(rcv, 0) + dmg

                kills_list = []
                for pst in (rnd.get("playerStats") or []):
                    pid = pst.get("puuid")
                    ag = agentDict.get((pid, match_id_str), "Unknown")

                    ks = pst.get("kills") or []
                    if len(ks) >= 5:
                        players[pid]["aces"] += 1
                        players[pid]["agent"][ag]["aces"] += 1
                    if len(ks) >= 2:
                        players[pid]["mk"] += 1
                        players[pid]["agent"][ag]["mk"] += 1

                    for dam in (pst.get("damage") or []):
                        dmg = dam.get("damage", 0) or 0
                        players[pid]["damage"] += dmg
                        players[pid]["agent"][ag]["damage"] += dmg

                    weap_uuid = (pst.get("economy", {}) or {}).get("weapon", "") or ""
                    try:
                        weapon_name = _get_weapon_name(weap_uuid)
                    except Exception:
                        weapon_name = "x"

                    players[pid]["gunUsed"][weapon_name] += 1
                    players[pid]["agent"][ag]["gunUsed"][weapon_name] += 1

                    for kk in ks:
                        fdam = kk.get("finishingDamage", {}) or {}
                        dtype = (fdam.get("damageType") or "").lower()
                        ditem = (fdam.get("damageItem") or "")
                        killer = kk.get("killer")
                        victim = kk.get("victim")

                        t_ms = kk.get("timeSinceRoundStartMillis", 10**9) or 10**9
                        if killer and victim:
                            kills_list.append((t_ms, killer, victim))

                        if dtype == "weapon" and ditem:
                            try:
                                wk_name = _get_weapon_name(ditem)
                            except Exception:
                                wk_name = "x"

                            if killer in players:
                                ag_k = agentDict.get((killer, match_id_str), "Unknown")
                                players[killer]["gunKills"][wk_name] += 1
                                players[killer]["agent"][ag_k]["gunKills"][wk_name] += 1
                                if weapon_name == wk_name:
                                    players[killer]["gunKillsUsed"][wk_name] += 1
                                    players[killer]["agent"][ag_k]["gunKillsUsed"][wk_name] += 1

                        rifle_ids = {
                            "9c82e19d-4575-0200-1a81-3eacf00cf872",
                            "ee8e8d15-496b-07ac-e5f6-8fae5d4c7b1a",
                            "4ade7faa-4cf1-8376-95ef-39884480959b",
                        }
                        ditem_l = (ditem or "").lower()
                        vict_weap_l = (weapon_dicc.get(victim, "") or "").lower()
                        if ditem_l in rifle_ids and vict_weap_l in rifle_ids and killer and victim:
                            if killer in players:
                                players[killer]["rkills"] += 1
                                ag_k = agentDict.get((killer, match_id_str), "Unknown")
                                players[killer]["agent"][ag_k]["rkills"] += 1
                            if victim in players:
                                players[victim]["rdeaths"] += 1
                                ag_v = agentDict.get((victim, match_id_str), "Unknown")
                                players[victim]["agent"][ag_v]["rdeaths"] += 1

                        # Assists
                        for assist in (kk.get("assistants") or []):
                            if assist not in players:
                                continue
                            victim_dmg = (damage_dicc.get(assist) or {}).get(victim, 0)
                            ag_as = agentDict.get((assist, match_id_str), "Unknown")
                            if victim_dmg >= 50:
                                players[assist]["d_assists"] += 1
                                players[assist]["agent"][ag_as]["d_assists"] += 1
                            else:
                                players[assist]["nd_assists"] += 1
                                players[assist]["agent"][ag_as]["nd_assists"] += 1

                # FK/FD and True FK
                if kills_list:
                    kills_list.sort(key=lambda x: x[0])
                    t0, fk, fd = kills_list[0]
                    if fk in players:
                        players[fk]["firstKills"] += 1
                        ag_fk = agentDict.get((fk, match_id_str), "Unknown")
                        players[fk]["agent"][ag_fk]["firstKills"] += 1
                    if fd in players:
                        players[fd]["firstDeaths"] += 1
                        ag_fd = agentDict.get((fd, match_id_str), "Unknown")
                        players[fd]["agent"][ag_fd]["firstDeaths"] += 1

                    true_kill = True
                    for t_ms, _k2, victim2 in kills_list[1:]:
                        if victim2 == fk and t_ms <= t0 + 5000:
                            true_kill = False
                            break
                    if true_kill:
                        if fk in players:
                            players[fk]["tfirstKills"] += 1
                            ag_fk = agentDict.get((fk, match_id_str), "Unknown")
                            players[fk]["agent"][ag_fk]["tfirstKills"] += 1
                        if fd in players:
                            players[fd]["tfirstDeaths"] += 1
                            ag_fd = agentDict.get((fd, match_id_str), "Unknown")
                            players[fd]["agent"][ag_fd]["tfirstDeaths"] += 1

            except Exception as e:
                print(f"    [WARN] round processing error: {e}")

    return players, agentDict


def compute_derived_metrics(players: dict) -> dict:
    """Compute rate/percentage metrics for overall and per-agent, in-place.

    Returns the same players dict for convenience.
    """
    print("\n=== Computing derived metrics ===")


    for pid, P in players.items():
        r = P.get("rounds", 0)
        P["acs"] = safe_div(P.get("acs", 0), r, 0)
        P["kd"] = safe_div(P.get("kills", 0), P.get("deaths", 0), P.get("kills", 0))
        P["adr"] = safe_div(P.get("damage", 0), r, 0)
        P["kpr"] = safe_div(P.get("kills", 0), r, 0)
        P["dpr"] = safe_div(P.get("deaths", 0), r, 0)
        P["apr"] = safe_div(P.get("assists", 0), r, 0)
        P["ndapr"] = safe_div(P.get("nd_assists", 0), r, 0)
        P["dapr"] = safe_div(P.get("d_assists", 0), r, 0)
        P["fkpr"] = safe_div(P.get("firstKills", 0), r, 0)
        P["fdpr"] = safe_div(P.get("firstDeaths", 0), r, 0)
        P["fksr"] = safe_div(P["fkpr"], (P["fkpr"] + P["fdpr"]), "") * 100 if (P["fkpr"] + P["fdpr"]) else ""
        P["faggrate"] = P["fkpr"] + P["fdpr"]
        P["tfkpr"] = safe_div(P.get("tfirstKills", 0), r, 0)
        P["tfdpr"] = safe_div(P.get("tfirstDeaths", 0), r, 0)
        P["rifleWR"] = safe_div(P.get("rkills", 0), (P.get("rkills", 0) + P.get("rdeaths", 0)), "") * 100 if (P.get("rkills", 0) + P.get("rdeaths", 0)) else ""
        P["mk%"] = safe_div(P.get("mk", 0), r, 0)
        P["ace%"] = safe_div(P.get("aces", 0), r, 0)
        op_kills = P["gunKills"].get("Operator", 0)
        op_used = P["gunUsed"].get("Operator", 0)
        P["opKills"] = op_kills
        P["opkpr"] = safe_div(op_kills, r, 0)
        P["opUsage%"] = safe_div(op_used, r, 0)

        for ag, A in P["agent"].items():
            rr = A.get("rounds", 0)
            A["acs"] = safe_div(A.get("acs", 0), rr, 0)
            A["kd"] = safe_div(A.get("kills", 0), A.get("deaths", 0), A.get("kills", 0))
            A["adr"] = safe_div(A.get("damage", 0), rr, 0)
            A["kpr"] = safe_div(A.get("kills", 0), rr, 0)
            A["dpr"] = safe_div(A.get("deaths", 0), rr, 0)
            A["apr"] = safe_div(A.get("assists", 0), rr, 0)
            A["kda"] = safe_div(A.get("kills", 0), (A.get("deaths", 0) + A.get("assists", 0)), 0)
            A["ndapr"] = safe_div(A.get("nd_assists", 0), rr, 0)
            A["dapr"] = safe_div(A.get("d_assists", 0), rr, 0)
            A["fkpr"] = safe_div(A.get("firstKills", 0), rr, 0)
            A["fdpr"] = safe_div(A.get("firstDeaths", 0), rr, 0)
            A["fksr"] = safe_div(A["fkpr"], (A["fkpr"] + A["fdpr"]), "") * 100 if (A["fkpr"] + A["fdpr"]) else ""
            A["faggrate"] = A["fkpr"] + A["fdpr"]
            A["tfkpr"] = safe_div(A.get("tfirstKills", 0), rr, 0)
            A["tfdpr"] = safe_div(A.get("tfirstDeaths", 0), rr, 0)
            A["rifleWR"] = safe_div(A.get("rkills", 0), (A.get("rkills", 0) + A.get("rdeaths", 0)), "") * 100 if (A.get("rkills", 0) + A.get("rdeaths", 0)) else ""
            op_k_a = A["gunKills"].get("Operator", 0)
            op_u_a = A["gunUsed"].get("Operator", 0)
            A["opKills"] = op_k_a
            A["opkpr"] = safe_div(op_k_a, rr, 0)
            A["opUsage%"] = safe_div(op_u_a, rr, 0)
            A["mk%"] = safe_div(A.get("mk", 0), rr, 0)
            A["ace%"] = safe_div(A.get("aces", 0), rr, 0)
    return players


def create_excel(list_matches, OUT_FILE="test.xlsx"):
    """Create an Excel file summarizing player stats from a list of match IDs."""
    if not list_matches:
        raise ValueError("No matches provided for analysis.")

    players, _agentDict = aggregate_players_raw(list_matches)
    players = compute_derived_metrics(players)

    fills = [
        PatternFill(start_color='FF6D6D', end_color='FF6D6D', fill_type='solid'),
        PatternFill(start_color='FFB7B7', end_color='FFB7B7', fill_type='solid'),
        PatternFill(start_color='FBFB5B', end_color='FBFB5B', fill_type='solid'),
        PatternFill(start_color='CCFF99', end_color='CCFF99', fill_type='solid'),
        PatternFill(start_color='4F9E00', end_color='4F9E00', fill_type='solid'),
    ]

    try:
        wb = load_workbook("Book1.xlsx")
    except Exception as e:
        raise RuntimeError("Could not open 'Book1.xlsx'. Ensure it exists and is not locked.") from e

    ws = wb.active
    ws.append([
        "Team", "Name", "Agent", "Maps", "Rounds", "ACS", "Kills", "Deaths", "Assists",
        "Non-damaging A", "Damaging A", "KD", "ADR", "KPR", "DPR", "APR", "NDAPR", "DAPR",
        "First Kills", "First Deaths", "FKPR", "FDPR", "FKWR%", "First Agg. Rate",
        "True FK", "True FD", "TFKPR", "TFDPR",
        "RvsR Kills", "RvsR Deaths", "RvsR WR%",
        "OP Kills", "OPKPR", "OP Usage%", "MK", "MKPR", "Aces", "AcePR"
    ])

    # sort by team
    sorted_pids = sorted(players.keys(), key=lambda k: players[k]["teamName"])

    header_to_key = {
        "ACS": "acs", "KD": "kd", "ADR": "adr",
        "KPR": "kpr", "DPR": "dpr", "APR": "apr",
        "NDAPR": "ndapr", "DAPR": "dapr",
        "FKPR": "fkpr", "FDPR": "fdpr", "FKWR%": "fksr",
        "First Agg. Rate": "faggrate",
        "TFKPR": "tfkpr", "TFDPR": "tfdpr",
        "RvsR WR%": "rifleWR",
        "OPKPR": "opkpr", "OP Usage%": "opUsage%",
        "MKPR": "mk%", "AcePR": "ace%",
    }
    reverse_metrics = {"DPR", "FDPR", "TFDPR"}

    def build_thresholds(keys_map, source_dicts):
        thresholds = {}
        percentiles = [15, 35, 65, 85]
        for header, key in keys_map.items():
            vals = [d.get(key) for d in source_dicts if key in d and d.get(key) not in ("", None)]
            if len(vals) == 0:
                thresholds[header] = None
            else:
                try:
                    thresholds[header] = [np.percentile(vals, p) for p in percentiles]
                except Exception:
                    thresholds[header] = None
        return thresholds

    player_dicts = [players[pid] for pid in sorted_pids]
    player_thresholds = build_thresholds(header_to_key, player_dicts)

    row = ws.max_row

    print("  • Writing overall rows...")
    for pid in sorted_pids:
        P = players[pid]
        row += 1
        ws.append([
            P["teamName"], P["name"], "Overall",
            P["maps"], P["rounds"], P["acs"], P["kills"], P["deaths"], P["assists"],
            P["nd_assists"], P["d_assists"], P["kd"], P["adr"], P["kpr"], P["dpr"],
            P["apr"], P["ndapr"], P["dapr"],
            P["firstKills"], P["firstDeaths"], P["fkpr"], P["fdpr"], P["fksr"], P["faggrate"],
            P["tfirstKills"], P["tfirstDeaths"], P["tfkpr"], P["tfdpr"],
            P["rkills"], P["rdeaths"], P["rifleWR"],
            P["opKills"], P["opkpr"], P["opUsage%"], P["mk"], P["mk%"], P["aces"], P["ace%"]
        ])

        headers_in_row = [
            "Team","Name","Agent","Maps","Rounds","ACS","Kills","Deaths","Assists",
            "Non-damaging A","Damaging A","KD","ADR","KPR","DPR","APR","NDAPR","DAPR",
            "First Kills","First Deaths","FKPR","FDPR","FKWR%","First Agg. Rate",
            "True FK","True FD","TFKPR","TFDPR",
            "RvsR Kills","RvsR Deaths","RvsR WR%",
            "OP Kills","OPKPR","OP Usage%","MK","MKPR","Aces","AcePR"
        ]
        for col_idx, header in enumerate(headers_in_row, start=1):
            key = header_to_key.get(header)
            if not key:
                continue
            thr = player_thresholds.get(header)
            val = P.get(key, "")
            if thr is None or val in ("", None):
                continue
            # choose fill bucket
            if header in reverse_metrics:
                if val < thr[0]:
                    fill = fills[4]
                elif val < thr[1]:
                    fill = fills[3]
                elif val < thr[2]:
                    fill = fills[2]
                elif val < thr[3]:
                    fill = fills[1]
                else:
                    fill = fills[0]
            else:
                if val < thr[0]:
                    fill = fills[0]
                elif val < thr[1]:
                    fill = fills[1]
                elif val < thr[2]:
                    fill = fills[2]
                elif val < thr[3]:
                    fill = fills[3]
                else:
                    fill = fills[4]
            ws[f"{excelColumn(col_idx)}{row}"].fill = fill

        # agent rows for this player
        agent_rows = []
        for ag, A in P["agent"].items():
            agent_rows.append({**A, "teamName": P["teamName"], "name": P["name"], "AgentName": ag})
        agent_thresholds = build_thresholds(header_to_key, agent_rows)

        for ag, A in P["agent"].items():
            row += 1
            ws.append([
                P["teamName"], P["name"], ag,
                A["maps"], A["rounds"], A["acs"], A["kills"], A["deaths"], A["assists"],
                A["nd_assists"], A["d_assists"], A["kd"], A["adr"], A["kpr"], A["dpr"],
                A["apr"], A["ndapr"], A["dapr"],
                A["firstKills"], A["firstDeaths"], A["fkpr"], A["fdpr"], A["fksr"], A["faggrate"],
                A["tfirstKills"], A["tfirstDeaths"], A["tfkpr"], A["tfdpr"],
                A["rkills"], A["rdeaths"], A["rifleWR"],
                A["opKills"], A["opkpr"], A["opUsage%"], A["mk"], A["mk%"], A["aces"], A["ace%"]
            ])
            for col_idx, header in enumerate(headers_in_row, start=1):
                key = header_to_key.get(header)
                if not key:
                    continue
                thr = agent_thresholds.get(header)
                val = A.get(key, "")
                if thr is None or val in ("", None):
                    continue
                if header in reverse_metrics:
                    if val < thr[0]:
                        fill = fills[4]
                    elif val < thr[1]:
                        fill = fills[3]
                    elif val < thr[2]:
                        fill = fills[2]
                    elif val < thr[3]:
                        fill = fills[1]
                    else:
                        fill = fills[0]
                else:
                    if val < thr[0]:
                        fill = fills[0]
                    elif val < thr[1]:
                        fill = fills[1]
                    elif val < thr[2]:
                        fill = fills[2]
                    elif val < thr[3]:
                        fill = fills[3]
                    else:
                        fill = fills[4]
                ws[f"{excelColumn(col_idx)}{row}"].fill = fill

    wb.save(OUT_FILE)
    print("=== Done. Saved to test.xlsx ===\n")

def dedupe_preserve_order(seq):
    """Remove duplicates from seq preserving first appearance order."""
    seen = set()
    out = []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out

def get_match_start_ms(match_id):
    """Fetch start time (ms) for sorting. Fall back to 0 if unavailable."""
    try:
        data = get_match_by_match_id(match_id, "esports")
        mi = (data or {}).get("matchInfo", {}) or {}
        ms = mi.get("gameStartMillis") or mi.get("gameStartMillisUTC") or 0
        return int(ms) if isinstance(ms, (int, float)) else 0
    except Exception:
        return 0

def get_match_brief(match_id: str) -> dict:
    """Return minimal metadata for a match id: start_ms and team tags.

    team tags are inferred from player gameName first token for non-neutral players.
    """
    try:
        data = get_match_by_match_id(match_id, "esports")
    except Exception:
        return {"start_ms": 0, "tags": set()}

    # start time
    mi = (data or {}).get("matchInfo", {}) or {}
    ms = mi.get("gameStartMillis") or mi.get("gameStartMillisUTC") or 0
    try:
        start_ms = int(ms) if isinstance(ms, (int, float)) else 0
    except Exception:
        start_ms = 0

    # tags
    tags = set()
    try:
        for p in (data or {}).get("players", []) or []:
            if p.get("teamId") != "Neutral":
                g = (p.get("gameName") or "").strip()
                if g:
                    tags.add(g.split()[0])
    except Exception:
        pass

    return {"start_ms": start_ms, "tags": tags}
