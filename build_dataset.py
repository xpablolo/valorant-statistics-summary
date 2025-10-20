import sys
import os
import json
import time
import random
import datetime as dt
from typing import List, Dict, Tuple

from help_functions import (
    get_teams,
    get_puuid_by_riotid,
    get_matchlist_by_puuid,
)
from functions import (
    aggregate_players_raw,
    compute_derived_metrics,
    get_match_brief,
    dedupe_preserve_order,
)


# Representative players per team to enumerate team match history
PLAYER_SEEDS_EMEA = {
    "TH": "TH Boo", "TL": "TL nAts", "GX": "GX Cloud", "FNC": "FNC Boaster", "BBL": "BBL Jamppi",
    "VIT": "VIT Derke", "NAVI": "NAVI ANGE1", "KC": "KC marteen", "FUT": "FUT qRaxs", "M8": "M8 Minny",
    "APK": "APK AvovA", "MKOI": "MKOI flyuh"}
PLAYERS_SEEDS_AMERICAS = {"100T": "100T Asuna", "C9": "C9 OXY", "EG": "EG icy", "G2": "G2 valyn",
                        "NRG": "NRG s0m", "SEN": "SEN bang", "MIBR": "MIBR xenom", "KRU": "KRU Mazino", "LEV": "LEV tex",
                        "LOUD": "LOUD cauanzin", "FUR": "FUR tuyz", "2G": "2G pryze"}
PLAYERS_SEEDS_APAC = {"DFM": "DFM Meiy", "T1": "T1 Meteor", "DRX": "DRX MaKo", "GEN": "GEN t3xture", "GE": "GE yoman",
                      "PRX": "PRX f0rsakeN", "RRQ": "RRQ Jemkin", "TLN": "TLN thyy", "TS": "TS invy", 
                      "ZETA": "ZETA Dep", "NS": "NS Persia", "BME": "BME Shiro", "WOL": "WOL Lysoar"}

PLAYER_SEEDS = {
    **PLAYER_SEEDS_EMEA,
    **PLAYERS_SEEDS_AMERICAS,
    **PLAYERS_SEEDS_APAC
}

PLAYER_CHINA_EWC = ["EDG", "TEC", "BLG", "XLG"]

EVENTS = {
    "emea_kickoff": ["EMEA Kickoff", ("2025-01-15", "2025-02-09"), list(PLAYER_SEEDS_EMEA.keys())],
    "americas_kickoff": ["Americas Kickoff", ("2025-01-16", "2025-02-09"), list(PLAYERS_SEEDS_AMERICAS.keys())],
    "apac_kickoff": ["Pacific Kickoff", ("2025-01-18", "2025-02-09"), list(PLAYERS_SEEDS_APAC.keys())],
    "emea_stage1": ["EMEA Stage 1", ("2025-03-26", "2025-05-18"), list(PLAYER_SEEDS_EMEA.keys())],
    "ewc_emea_qualifier_playins": ["EWC EMEA Qualifier Playins", ("2025-05-16", "2025-05-20"), ["FUT", "APK", "VIT", "GX", "NAVI", "M8", "KC", "KOI"]],
    "ewc_emea_qualifiers": ["EWC EMEA Qualifiers", ("2025-05-23", "2025-05-25"), ["TL", "FUT", "BBL", "KC"]],
    "ewc": ["EWC", ("2025-07-08", "2025-07-14"), list(PLAYER_SEEDS.keys()) + PLAYER_CHINA_EWC],
    "masters_toronto": ["Masters Toronto", ("2025-06-07", "2025-06-22"), ["SEN", "MIBR", "BLG", "WOL", "GEN", "PRX", "TH", "TL", "G2", "XLG", "FNC", "RRQ"]],
    "emea_stage2": ["EMEA Stage 2", ("2025-07-16", "2025-08-31"), list(PLAYER_SEEDS_EMEA.keys())],
    "masters_bangkok": ["Masters Bangkok", ("2025-02-20", "2025-03-02"), ["G2", "SEN", "EDG", "TRACE", "VIT", "TL", "DRX", "T1"]],
    "apac_stage1": ["Pacific Stage 1", ("2025-03-22", "2025-05-11"), list(PLAYERS_SEEDS_APAC.keys())],
    "ewc_apac_qualifier": ["EWC APAC Qualifier", ("2025-05-22", "2025-05-25"), list(PLAYERS_SEEDS_APAC.keys())],
    "apac_stage2": ["Pacific Stage 2", ("2025-07-15", "2025-08-31"), list(PLAYERS_SEEDS_APAC.keys())],
    "americas_stage1": ["Americas Stage 1", ("2025-03-21", "2025-05-04"), list(PLAYERS_SEEDS_AMERICAS.keys())],
    "ewc_americas_qualifier": ["EWC Americas Qualifier", ("2025-05-17", "2025-05-25"), list(PLAYERS_SEEDS_AMERICAS.keys())],
    "americas_stage2": ["Americas Stage 2", ("2025-07-19", "2025-09-01"), list(PLAYERS_SEEDS_AMERICAS.keys())],
    "champions_paris": ["Champions Paris", ("2025-09-12", "2025-10-06"), ["G2", "NRG", "SEN", "MIBR", "BLG", "DRG", "EDG", "XLG", "TL", "FNC", "TH", "GX", "PRX", "RRQ", "DRX", "T1"]],
}

EVENT_PRIORITY_OVERRIDE = [
    "ewc_emea_qualifier_playins",  # highest priority among overlaps
]


"""
Rate limiting + simple persistent caching
"""
MAX_RETRIES = 6
BASE_DELAY = 1.0  # seconds
THROTTLE = 0.25   # friendly delay between successful calls
CACHE_PATH = os.path.join("files", ".cache_dataset.json")
MATCH_CACHE_PATH = os.path.join("files", ".cache_matches.json")


def _load_cache():
    try:
        with open(CACHE_PATH, "r") as f:
            c = json.load(f)
            # Ensure structure
            if not isinstance(c, dict):
                return {"puuid": {}, "matchlist": {}, "brief": {}}
            # Normalize brief tags from list -> set on load
            briefs = {}
            for mid, br in (c.get("brief") or {}).items():
                if isinstance(br, dict):
                    tg = br.get("tags", [])
                    if isinstance(tg, list):
                        br["tags"] = set(tg)
                briefs[mid] = br
            c["brief"] = briefs
            return {"puuid": c.get("puuid", {}), "matchlist": c.get("matchlist", {}), "brief": c.get("brief", {})}
    except Exception:
        return {"puuid": {}, "matchlist": {}, "brief": {}}


def _save_cache(cache):
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        # Convert brief tags sets to lists for JSON serialization
        ser = {"puuid": cache.get("puuid", {}), "matchlist": cache.get("matchlist", {}), "brief": {}}
        br_out = {}
        for mid, br in (cache.get("brief") or {}).items():
            if isinstance(br, dict):
                b2 = dict(br)
                tg = b2.get("tags")
                if isinstance(tg, set):
                    b2["tags"] = sorted(list(tg))
                br_out[mid] = b2
        ser["brief"] = br_out
        with open(CACHE_PATH, "w") as f:
            json.dump(ser, f)
    except Exception:
        pass


def _load_match_cache():
    try:
        with open(MATCH_CACHE_PATH, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_match_cache(cache: dict):
    try:
        os.makedirs(os.path.dirname(MATCH_CACHE_PATH), exist_ok=True)
        with open(MATCH_CACHE_PATH, "w") as f:
            json.dump(cache, f)
    except Exception:
        pass


def _is_rate_limited(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    sc = obj.get("statusCode")
    if sc == 429:
        return True
    err = str(obj.get("error") or "").lower()
    msg = str(obj.get("message") or "").lower()
    return "rate limit" in err or "rate limit" in msg


def call_with_retry(fn, *args, **kwargs):
    delay = BASE_DELAY
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            res = fn(*args, **kwargs)
            if _is_rate_limited(res):
                wait = max(delay, 5.0)
                print(f"  [rate-limit] Attempt {attempt}/{MAX_RETRIES} — sleeping {int(wait)}s...")
                time.sleep(wait)
                delay = min(delay * 2, 60)
                continue
            time.sleep(THROTTLE)
            return res
        except Exception as e:
            txt = str(e).lower()
            if "429" in txt or "rate limit" in txt:
                wait = max(delay, 5.0)
                print(f"  [rate-limit-exc] Attempt {attempt}/{MAX_RETRIES} — sleeping {int(wait)}s...")
                time.sleep(wait + random.uniform(0, 0.5))
                delay = min(delay * 2, 60)
                continue
            raise
    raise RuntimeError("Exceeded retries due to rate limiting.")


def parse_events(selected: List[str]) -> List[dict]:
    selected = selected or list(EVENTS.keys())
    out = []
    for k in selected:
        name, (d0, d1), tlist = EVENTS[k]
        sd = dt.datetime.strptime(d0, "%Y-%m-%d").date()
        ed = dt.datetime.strptime(d1, "%Y-%m-%d").date()
        out.append({"key": k, "name": name, "start": sd, "end": ed, "teams": set(tlist or [])})
    return out


def collect_match_ids(team_codes: List[str], selected_events: List[dict]) -> Tuple[List[str], Dict[str, dict], Dict[str, str]]:
    """Return (sorted_unique_ids, brief_by_id, assignment_by_match).

    - If events provided, matches are sorted by (event_start, ms).
    - assignment_by_match maps match_id -> selected_event_key to enforce exclusivity
      across overlapping events based on priority rules.
    """
    # resolve team tags from API (for validation and name mapping if needed)
    teams_raw = call_with_retry(get_teams)
    all_teams = {t["tag"]: (t.get("name"), t.get("image")) for t in (teams_raw.values() if isinstance(teams_raw, dict) else teams_raw)}

    cache = _load_cache()
    match_cache = _load_match_cache()
    brief_by_id: Dict[str, dict] = {}
    per_team_ids: Dict[str, List[str]] = {}

    # Precompute event date windows for quick checks
    ev_windows = [(ev["start"], ev["end"]) for ev in (selected_events or [])]

    for code in team_codes:
        mapped = PLAYER_SEEDS.get(code)
        if not mapped:
            print(f"[WARN] No seed player for team {code}. Skipping.")
            continue
        try:
            # puuid cache
            if mapped in cache["puuid"]:
                puuid = cache["puuid"][mapped]
            else:
                puuid = call_with_retry(get_puuid_by_riotid, mapped, "epval", "esports")["puuid"]
                cache["puuid"][mapped] = puuid
                _save_cache(cache)

            # matchlist cache
            if puuid in cache["matchlist"]:
                history = cache["matchlist"][puuid]
            else:
                history = call_with_retry(get_matchlist_by_puuid, puuid, "esports")["history"]
                cache["matchlist"][puuid] = history
                _save_cache(cache)
            # Use history to quickly drop matches outside all event windows (avoids brief fetch)
            ids = []
            for m in (history or []):
                mid = m.get("matchId")
                if not mid:
                    continue
                if selected_events:
                    # Try to parse date from history item
                    gts = m.get("gameStartTime") or ""
                    try:
                        md = dt.datetime.strptime(gts.split("T")[0], "%Y-%m-%d").date()
                    except Exception:
                        md = None
                    if md is not None and not any(s <= md <= e for s, e in ev_windows):
                        continue  # outside all selected event windows
                ids.append(mid)
        except Exception as e:
            print(f"[WARN] Could not fetch matchlist for {code}: {e}")
            continue

        if selected_events:
            filtered = []
            for mid in ids:
                # Ensure we have a brief from full match data (cached), to avoid double fetching later
                if mid not in brief_by_id:
                    if mid in match_cache:
                        md = match_cache[mid]
                    else:
                        try:
                            from help_functions import get_match_by_match_id  # lazy import
                            md = call_with_retry(get_match_by_match_id, mid, "esports")
                            match_cache[mid] = md
                            _save_match_cache(match_cache)
                        except Exception as e:
                            print(f"  [WARN] could not fetch match {mid} for brief: {e}")
                            continue
                    mi = (md or {}).get("matchInfo", {}) or {}
                    ms_val = mi.get("gameStartMillis") or mi.get("gameStartMillisUTC") or 0
                    try:
                        start_ms = int(ms_val) if isinstance(ms_val, (int, float)) else 0
                    except Exception:
                        start_ms = 0
                    tags = set()
                    try:
                        for p in (md or {}).get("players", []) or []:
                            if p.get("teamId") != "Neutral":
                                g = (p.get("gameName") or "").strip()
                                if g:
                                    tags.add(g.split()[0])
                    except Exception:
                        pass
                    brief_by_id[mid] = {"start_ms": start_ms, "tags": tags}
                    cache["brief"][mid] = {"start_ms": start_ms, "tags": list(tags)}
                    _save_cache(cache)

                br = brief_by_id[mid]
                ms = br.get("start_ms", 0)
                if not ms:
                    continue
                match_date = dt.datetime.utcfromtimestamp(ms/1000).date()
                tags = br.get("tags", set())
                if not isinstance(tags, set):
                    try:
                        tags = set(tags)
                    except Exception:
                        tags = set()
                ok = False
                for ev in selected_events:
                    if ev["start"] <= match_date <= ev["end"]:
                        # if event has team pool, require both teams be within pool
                        if len(tags) >= 2 and (tags.issubset(ev["teams"]) if ev["teams"] else True):
                            ok = True
                            break
                if ok:
                    filtered.append(mid)
        else:
            filtered = ids

        per_team_ids[code] = filtered
        print(f"Found {len(filtered)} ids for {code} ({all_teams.get(code, ('?',))[0]}).")

    # merge, dedupe, sort
    merged = []
    for c in team_codes:
        merged.extend(per_team_ids.get(c, []))
    unique = dedupe_preserve_order(merged)

    assignment_by_mid: Dict[str, str] = {}

    if selected_events:
        # ensure brief present
        for mid in unique:
            if mid not in brief_by_id:
                # prefer deriving brief from match cache/full data
                if mid in match_cache:
                    md = match_cache[mid]
                    mi = (md or {}).get("matchInfo", {}) or {}
                    ms_val = mi.get("gameStartMillis") or mi.get("gameStartMillisUTC") or 0
                    try:
                        start_ms = int(ms_val) if isinstance(ms_val, (int, float)) else 0
                    except Exception:
                        start_ms = 0
                    tags = set()
                    try:
                        for p in (md or {}).get("players", []) or []:
                            if p.get("teamId") != "Neutral":
                                g = (p.get("gameName") or "").strip()
                                if g:
                                    tags.add(g.split()[0])
                    except Exception:
                        pass
                    brief_by_id[mid] = {"start_ms": start_ms, "tags": tags}
                elif mid in cache["brief"]:
                    brief_by_id[mid] = cache["brief"][mid]
                else:
                    # as a last resort
                    brief_by_id[mid] = call_with_retry(get_match_brief, mid)
                    cache["brief"][mid] = brief_by_id[mid]
                    _save_cache(cache)

        # Build event priority map: start from given order, then apply overrides
        base_priority = {ev["key"]: i for i, ev in enumerate(selected_events)}
        for i, key in enumerate(EVENT_PRIORITY_OVERRIDE):
            if key in base_priority:
                base_priority[key] = -1000 + i  # ensure top priority while preserving override order

        # Determine candidate events for each match and assign by priority
        for mid in unique:
            br = brief_by_id[mid]
            ms = br.get("start_ms", 0)
            if not ms:
                continue
            match_date = dt.datetime.utcfromtimestamp(ms/1000).date()
            tgs = br.get("tags", set())
            if not isinstance(tgs, set):
                try:
                    tgs = set(tgs)
                except Exception:
                    tgs = set()
            candidates = []
            for ev in selected_events:
                if ev["start"] <= match_date <= ev["end"]:
                    if len(tgs) >= 2 and (tgs.issubset(ev["teams"]) if ev["teams"] else True):
                        candidates.append(ev["key"])
            if candidates:
                best = sorted(candidates, key=lambda k: base_priority.get(k, 10**6))[0]
                assignment_by_mid[mid] = best

        # event start key per match (for sorting)
        ev_start = {}
        for mid in unique:
            br = brief_by_id[mid]
            ms = br.get("start_ms", 0)
            match_date = dt.datetime.utcfromtimestamp(ms/1000).date() if ms else dt.date.min
            s = dt.date.max
            for ev in selected_events:
                if ev["start"] <= match_date <= ev["end"]:
                    s = min(s, ev["start"])
            ev_start[mid] = s
        ids_with_keys = []
        for mid in unique:
            br = brief_by_id[mid]
            ms = br.get("start_ms", 0)
            tgs = br.get("tags", set())
            if not isinstance(tgs, set):
                try:
                    tgs = set(tgs)
                except Exception:
                    tgs = set()
            tags = tuple(sorted(list(tgs)))
            ids_with_keys.append((mid, ev_start.get(mid, dt.date.max), ms, tags))
        ids_with_keys.sort(key=lambda x: (x[1], x[2], x[3]))
        sorted_ids = [mid for mid, *_ in ids_with_keys]
    else:
        # default: by recency desc
        pairs = []
        for mid in unique:
            if mid in brief_by_id:
                br = brief_by_id[mid]
            elif mid in match_cache:
                md = match_cache[mid]
                mi = (md or {}).get("matchInfo", {}) or {}
                ms_val = mi.get("gameStartMillis") or mi.get("gameStartMillisUTC") or 0
                try:
                    start_ms = int(ms_val) if isinstance(ms_val, (int, float)) else 0
                except Exception:
                    start_ms = 0
                tags = set()
                try:
                    for p in (md or {}).get("players", []) or []:
                        if p.get("teamId") != "Neutral":
                            g = (p.get("gameName") or "").strip()
                            if g:
                                tags.add(g.split()[0])
                except Exception:
                    pass
                br = {"start_ms": start_ms, "tags": tags}
                brief_by_id[mid] = br
            elif mid in cache["brief"]:
                br = cache["brief"][mid]
            else:
                br = call_with_retry(get_match_brief, mid)
                cache["brief"][mid] = br
                _save_cache(cache)
            ms = br.get("start_ms", 0)
            pairs.append((mid, ms))
            brief_by_id[mid] = br
        pairs.sort(key=lambda x: x[1], reverse=True)
        sorted_ids = [mid for mid, _ in pairs]

    return sorted_ids, brief_by_id, assignment_by_mid


HEADERS = [
    "Team", "Name", "Agent", "Maps", "Rounds", "ACS", "Kills", "Deaths", "Assists",
    "Non-damaging A", "Damaging A", "KD", "ADR", "KPR", "DPR", "APR", "NDAPR", "DAPR",
    "First Kills", "First Deaths", "FKPR", "FDPR", "FKWR%", "First Agg. Rate",
    "True FK", "True FD", "TFKPR", "TFDPR",
    "RvsR Kills", "RvsR Deaths", "RvsR WR%",
    "OP Kills", "OPKPR", "OP Usage%", "MK", "MKPR", "Aces", "AcePR",
]


def make_rows_from_players(players: dict, event_name: str, event_date: dt.date) -> list[dict]:
    rows = []
    date_str = event_date.isoformat() if event_date else ""
    for pid in sorted(players.keys(), key=lambda k: players[k]["teamName"]):
        P = players[pid]
        # Overall row
        rows.append({
            **{"Event": event_name},
            "Team": P["teamName"], "Name": P["name"], "Agent": "Overall",
            "Maps": P.get("maps", 0), "Rounds": P.get("rounds", 0), "ACS": P.get("acs", 0),
            "Kills": P.get("kills", 0), "Deaths": P.get("deaths", 0), "Assists": P.get("assists", 0),
            "Non-damaging A": P.get("nd_assists", 0), "Damaging A": P.get("d_assists", 0),
            "KD": P.get("kd", 0), "ADR": P.get("adr", 0), "KPR": P.get("kpr", 0), "DPR": P.get("dpr", 0),
            "APR": P.get("apr", 0), "NDAPR": P.get("ndapr", 0), "DAPR": P.get("dapr", 0),
            "First Kills": P.get("firstKills", 0), "First Deaths": P.get("firstDeaths", 0),
            "FKPR": P.get("fkpr", 0), "FDPR": P.get("fdpr", 0), "FKWR%": P.get("fksr", ""),
            "First Agg. Rate": P.get("faggrate", 0),
            "True FK": P.get("tfirstKills", 0), "True FD": P.get("tfirstDeaths", 0),
            "TFKPR": P.get("tfkpr", 0), "TFDPR": P.get("tfdpr", 0),
            "RvsR Kills": P.get("rkills", 0), "RvsR Deaths": P.get("rdeaths", 0), "RvsR WR%": P.get("rifleWR", ""),
            "OP Kills": P.get("opKills", 0), "OPKPR": P.get("opkpr", 0), "OP Usage%": P.get("opUsage%", 0),
            "MK": P.get("mk", 0), "MKPR": P.get("mk%", 0), "Aces": P.get("aces", 0), "AcePR": P.get("ace%", 0),
        })
        # Agent rows
        for ag, A in P.get("agent", {}).items():
            rows.append({
                **{"Event": event_name},
                "Team": P["teamName"], "Name": P["name"], "Agent": ag,
                "Maps": A.get("maps", 0), "Rounds": A.get("rounds", 0), "ACS": A.get("acs", 0),
                "Kills": A.get("kills", 0), "Deaths": A.get("deaths", 0), "Assists": A.get("assists", 0),
                "Non-damaging A": A.get("nd_assists", 0), "Damaging A": A.get("d_assists", 0),
                "KD": A.get("kd", 0), "ADR": A.get("adr", 0), "KPR": A.get("kpr", 0), "DPR": A.get("dpr", 0),
                "APR": A.get("apr", 0), "NDAPR": A.get("ndapr", 0), "DAPR": A.get("dapr", 0),
                "First Kills": A.get("firstKills", 0), "First Deaths": A.get("firstDeaths", 0),
                "FKPR": A.get("fkpr", 0), "FDPR": A.get("fdpr", 0), "FKWR%": A.get("fksr", ""),
                "First Agg. Rate": A.get("faggrate", 0),
                "True FK": A.get("tfirstKills", 0), "True FD": A.get("tfirstDeaths", 0),
                "TFKPR": A.get("tfkpr", 0), "TFDPR": A.get("tfdpr", 0),
                "RvsR Kills": A.get("rkills", 0), "RvsR Deaths": A.get("rdeaths", 0), "RvsR WR%": A.get("rifleWR", ""),
                "OP Kills": A.get("opKills", 0), "OPKPR": A.get("opkpr", 0), "OP Usage%": A.get("opUsage%", 0),
                "MK": A.get("mk", 0), "MKPR": A.get("mk%", 0), "Aces": A.get("aces", 0), "AcePR": A.get("ace%", 0),
            })
    return rows


def main():
    # Usage: python scripts/build_dataset.py [out_path] [team_codes or 'emea' or 'all'] [event_keys comma-separated or 'all']
    out_path = sys.argv[1] if len(sys.argv) >= 2 else "dataset_players.json"
    teams_arg = sys.argv[2] if len(sys.argv) >= 3 else "all"
    events_arg = sys.argv[3] if len(sys.argv) >= 4 else "all"

    print("[1/6] Parsed CLI:")
    print(f"  • out_path = {out_path}")
    print(f"  • teams_arg = {teams_arg}")
    print(f"  • events_arg = {events_arg}")

    if teams_arg.lower() == "emea":
        team_codes = sorted(PLAYER_SEEDS_EMEA.keys())
    elif teams_arg.lower() == "americas":
        team_codes = sorted(PLAYERS_SEEDS_AMERICAS.keys())
    elif teams_arg.lower() == "apac":
        team_codes = sorted(PLAYERS_SEEDS_APAC.keys())
    elif teams_arg.lower() == "all":
        team_codes = sorted(PLAYER_SEEDS.keys())
    else:
        team_codes = [t.strip().upper() for t in teams_arg.split(',') if t.strip()]
    print(f"[2/6] Team codes resolved: {team_codes}")

    if events_arg.lower() == "all":
        selected_events = parse_events(list(EVENTS.keys()))
    else:
        keys = [e.strip() for e in events_arg.split(',') if e.strip()]
        selected_events = parse_events(keys)
    print("[3/6] Events resolved:")
    for ev in selected_events:
        print(f"  • {ev['key']}: {ev['name']} [{ev['start']}..{ev['end']}] (teams={len(ev['teams'])})")

    # Filter team_codes to participating teams of selected events when using broad presets
    if teams_arg.lower() in {"emea", "americas", "apac", "all"} and selected_events:
        participating = set()
        for ev in selected_events:
            participating.update(ev["teams"])
        before = set(team_codes)
        team_codes = sorted(before.intersection(participating))
        print(f"[3/6] Filtered to participating teams: {team_codes}")

    # 1) Collect matches and briefs
    print("[4/6] Collecting match IDs across teams/events...")
    match_ids, briefs, assignment = collect_match_ids(team_codes, selected_events)
    if not match_ids:
        print("No matches found. Exiting.")
        return
    print(f"[4/6] Collected {len(match_ids)} unique match IDs.")

    # Prefetch full match data with persistent cache for speed
    print("[4/6] Prefetching full match data (with cache)...")
    match_cache = _load_match_cache()
    match_data_cache: Dict[str, dict] = {}
    fetched = 0
    for mid in match_ids:
        if mid in match_cache:
            match_data_cache[mid] = match_cache[mid]
            continue
        try:
            from help_functions import get_match_by_match_id  # lazy import to avoid circular
            data = call_with_retry(get_match_by_match_id, mid, "esports")
            match_cache[mid] = data
            match_data_cache[mid] = data
            fetched += 1
            if fetched % 10 == 0:
                _save_match_cache(match_cache)
        except Exception as e:
            print(f"  [WARN] could not prefetch {mid}: {e}")
    _save_match_cache(match_cache)
    print(f"[4/6] Prefetched {fetched} new matches; cache size={len(match_cache)}")

    # 2) Global aggregation (All)
    print("[5/6] Aggregating global (All) metrics...")
    players_all, _ = aggregate_players_raw(match_ids, match_data_cache=match_data_cache)
    players_all = compute_derived_metrics(players_all)
    rows: list[dict] = []
    rows.extend(make_rows_from_players(players_all, event_name="All", event_date=None))
    print(f"[5/6] Global rows so far: {len(rows)}")

    # 3) Per-event aggregation
    for ev in selected_events:
        print(f"[5/6] Aggregating event: {ev['name']} ({ev['key']}) ...")
        mids = []
        for mid in match_ids:
            if assignment.get(mid) == ev["key"]:
                mids.append(mid)
        if not mids:
            print(f"      - No matches in window {ev['start']}..{ev['end']}; skipping")
            continue
        print(f"      - {len(mids)} matches in  event window; aggregating...")
        p_ev, _ = aggregate_players_raw(mids, match_data_cache=match_data_cache)
        p_ev = compute_derived_metrics(p_ev)
        rows.extend(make_rows_from_players(p_ev, event_name=ev["name"], event_date=ev["start"]))
        print(f"      - Rows after event '{ev['key']}': {len(rows)}")

    # 3b) Combined EWC EMEA Qualifiers (Play-ins + Qualifiers)
    ev_keys = {ev["key"] for ev in selected_events}
    if {"ewc_emea_qualifier_playins", "ewc_emea_qualifiers"}.issubset(ev_keys):
        print("[5/6] Aggregating combined: EWC EMEA Qualifiers (Play-ins + Qualifiers)...")
        mids_combined = [mid for mid in match_ids if assignment.get(mid) in {"ewc_emea_qualifier_playins", "ewc_emea_qualifiers"}]
        mids_combined = dedupe_preserve_order(mids_combined)
        if mids_combined:
            p_comb, _ = aggregate_players_raw(mids_combined, match_data_cache=match_data_cache)
            p_comb = compute_derived_metrics(p_comb)
            # Use a clear event name to distinguish from the qualifiers-only block
            combined_name = "EWC EMEA Qualifiers (All)"
            # Use the start date of the earliest among the two events for date context
            ev_map = {ev["key"]: ev for ev in selected_events}
            start_dates = [ev_map[k]["start"] for k in ["ewc_emea_qualifier_playins", "ewc_emea_qualifiers"] if k in ev_map]
            date_ref = min(start_dates) if start_dates else None
            rows.extend(make_rows_from_players(p_comb, event_name=combined_name, event_date=date_ref))
            print(f"      - Rows after combined EWC EMEA Qualifiers: {len(rows)}")

    # 4) Write JSON
    payload = {"rows": rows}
    with open(out_path, "w") as f:
        json.dump(payload, f)
    print(f"[6/6] Wrote dataset: {out_path} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
