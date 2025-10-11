import numpy as np
import pandas as pd
import datetime as dt
from help_functions import *
from functions import _summarize_match, create_excel, dedupe_preserve_order, get_match_start_ms, get_match_brief
import time, sys
from collections import OrderedDict

import urllib3, warnings
from urllib3.exceptions import NotOpenSSLWarning
warnings.filterwarnings("ignore", category=NotOpenSSLWarning)

# data 
player_list = {
    "TH": "TH Boo", "TL": "TL nAts", "GX": "GX Cloud", "FNC": "FNC Boaster", "BBL": "BBL Jamppi", "VIT": "VIT Derke", "NAVI": "NAVI ANGE1", "KC": "KC marteen", "FUT": "FUT qRaxs", "M8": "M8 Minny", "APK": "APK AvovA", "MKOI": "MKOI flyuh",
    "DRG": "DRG Nicc", "T1": "T1 Meteor", "G2": "G2 valyn", "NRG": "NRG s0m",
    "SEN": "SEN bang", "MIBR": "MIBR xenom", "BLG": "BLG whzy", "EDG": "EDG Smoggy",
    "XLG": "XLG Rarga", "PRX": "PRX f0rsakeN", "RRQ": "RRQ Jemkin", "DRX": "DRX MaKo"
}

teams_emea = ["TH", "TL", "GX", "FNC", "BBL", "VIT", "NAVI", "KC", "FUT", "M8", "APK", "MKOI"]

events = {
    "emea_kickoff": ["EMEA Kickoff", ("2025-01-15", "2025-02-09"), teams_emea],
    "emea_stage1": ["EMEA Stage 1", ("2025-04-26", "2025-05-18"), teams_emea],
    "emea_stage2": ["EMEA Stage 2", ("2025-07-16", "2025-08-31"), teams_emea],
    "masters_toronto": ["Masters Toronto", ("2025-06-07", "2025-06-22"), teams_emea],
}

# ========= interactive input =========
try: 
    teams_raw = get_teams()
    all_teams = {t["tag"]: (t.get("name"), t.get("image")) for t in (teams_raw.values() if isinstance(teams_raw, dict) else teams_raw)}

    teams_input = input("Enter team(s) to analyze (comma-separated, e.g. TH,G2,DRX or 'emea'): ").strip()
    if not teams_input:
        raise ValueError("Team code(s) cannot be empty.")
    raw_tokens = [t.strip() for t in teams_input.split(",") if t.strip()]
    team_codes = []
    for tok in raw_tokens:
        if tok.lower() == "emea":
            team_codes.extend(teams_emea)
        else:
            team_codes.append(tok.upper())
    team_codes = dedupe_preserve_order(team_codes)
    if not team_codes:
        raise ValueError("No valid team codes provided.")
    
    # Validate & resolve names
    resolved = []
    for code in team_codes:
        long_team, image = all_teams.get(code, (None, None))
        if not long_team:
            raise ValueError(f"Team code '{code}' not found.")
        resolved.append((code, long_team, image))
    print("Teams to analyze:", ", ".join([f"{c} ({lt})" for c, lt, _ in resolved]))

    # Optional: pick events filter
    print("\nAvailable events to filter:")
    for key, (name, (d0, d1), tlist) in events.items():
        print(f"  - {key}: {name} [{d0} .. {d1}] ({len(tlist)} teams)")
    ev_raw = input("Select event key(s) to include (comma-separated, empty for all): ").strip()
    selected_event_keys = []
    if ev_raw:
        selected_event_keys = [e.strip() for e in ev_raw.split(",") if e.strip()]
        invalid = [e for e in selected_event_keys if e not in events]
        if invalid:
            raise ValueError(f"Unknown event key(s): {', '.join(invalid)}")

    # Normalize events to typed info
    selected_events = []
    if selected_event_keys:
        for k in selected_event_keys:
            name, (d0, d1), tlist = events[k]
            sd = dt.datetime.strptime(d0, "%Y-%m-%d").date()
            ed = dt.datetime.strptime(d1, "%Y-%m-%d").date()
            selected_events.append({
                "key": k,
                "name": name,
                "start": sd,
                "end": ed,
                "teams": set(tlist or []),
            })
        print("\nEvent filter active:")
        for ev in selected_events:
            print(f"  • {ev['name']} ({ev['key']}) — {ev['start']}..{ev['end']}")
    else:
        print("\nNo event filter — using all matches by date.")

    # Cache for match metadata to avoid duplicate fetches
    match_meta = {}

    # Fetch full match lists per team
    team_to_history = {}         # code -> list[matchId] (most recent first)
    team_to_available = {}       # code -> int
    for code, long_team, _img in resolved:
        mapped_player = player_list.get(code)
        if not mapped_player:
            print(f"[WARN] No player mapping in player_list for team '{code}'. Skipping this team.")
            continue
        try:
            puuid = get_puuid_by_riotid(mapped_player, "epval", "esports")["puuid"]
            history = get_matchlist_by_puuid(puuid, "esports")["history"]
            ids = [m["matchId"] for m in (history or []) if "matchId" in m]
            # Apply event filter if provided
            filtered_ids = []
            if selected_events:
                for mid in ids:
                    if mid not in match_meta:
                        brief = get_match_brief(mid)
                        match_meta[mid] = brief
                    else:
                        brief = match_meta[mid]
                    ms = brief.get("start_ms", 0)
                    if not ms:
                        continue
                    match_date = dt.datetime.utcfromtimestamp(ms/1000).date()
                    tags = brief.get("tags", set())
                    # Does this match fall into any selected event window AND both teams in that event's pool?
                    in_ev = False
                    for ev in selected_events:
                        if ev["start"] <= match_date <= ev["end"]:
                            if len(tags) >= 2 and tags.issubset(ev["teams"]) if ev["teams"] else True:
                                in_ev = True
                                break
                    if in_ev:
                        filtered_ids.append(mid)
            else:
                filtered_ids = ids

            team_to_history[code] = filtered_ids
            team_to_available[code] = len(filtered_ids)
            print(f"Found {len(filtered_ids)} matches for {long_team} ({code}).")
        except KeyboardInterrupt:
            raise
        except Exception as e:
            print(f"[WARN] Could not fetch matches for {long_team} ({code}): {e}")

    if not team_to_history:
        raise ValueError("No matches found for the provided team(s).")

    # Ask how many per team — with preview & confirmation per team
    selected_by_team = {}  # code -> list[matchId] (confirmed)
    for code, long_team, _ in resolved:
        if code not in team_to_history:
            continue
        avail = team_to_available.get(code, 0)
        if avail == 0:
            print(f"[INFO] No available matches for {long_team} ({code}). Skipping.")
            selected_by_team[code] = []
            continue

        while True:
            try:
                n_str = input(f"How many most-recent matches to include for {long_team} ({code})? (0-{avail}): ").strip()
                n = int(n_str)
                if n < 0 or n > avail:
                    raise ValueError(f"Number must be in 0..{avail}.")
            except ValueError:
                print("Please enter a valid integer in range.")
                continue

            if n == 0:
                # nothing to preview
                print(f"Selected 0 matches for {long_team} ({code}).")
                ans = input("Confirm 0? [y/N] ").strip().lower()
                if ans in {"y", "yes"}:
                    selected_by_team[code] = []
                    break
                else:
                    continue

            # Build selection and preview (most recent + oldest within selection)
            ids = team_to_history.get(code, [])
            proposed = ids[:n]
            try:
                time.sleep(0.2)
                first_match = get_match_by_match_id(proposed[0], "esports")
                time.sleep(0.2)
                last_match = get_match_by_match_id(proposed[-1], "esports")
                print(f"\n{long_team} ({code}) — you are about to include {n} match(es):")
                print("  • Most recent match:    " + _summarize_match(first_match, code))
                print("  • Oldest in selection:  " + _summarize_match(last_match, code))
            except Exception as e:
                print(f"[WARN] Could not preview matches for {long_team} ({code}): {e}")

            ans = input("Proceed with these matches? [y/N] ").strip().lower()
            if ans in {"y", "yes"}:
                selected_by_team[code] = proposed
                break
            # else loop again for a new number

    # Merge and dedupe across teams
    merged_ids = []
    for code in team_codes:
        merged_ids.extend(selected_by_team.get(code, []))
    unique_ids = dedupe_preserve_order(merged_ids)

    if not unique_ids:
        raise ValueError("You selected 0 matches across all teams. Nothing to do.")

    # Sort globally
    print(f"\nTotal unique selected matches: {len(unique_ids)}.")
    if selected_events:
        print("Sorting by event start date, then match time...")
        # Ensure metadata present and determine event bucket per match
        ev_start_by_match = {}
        for mid in unique_ids:
            if mid not in match_meta:
                match_meta[mid] = get_match_brief(mid)
            brief = match_meta[mid]
            ms = brief.get("start_ms", 0)
            match_date = dt.datetime.utcfromtimestamp(ms/1000).date() if ms else dt.date.min
            # Find the earliest selected event that contains this match
            ev_start = dt.date.max
            for ev in selected_events:
                if ev["start"] <= match_date <= ev["end"]:
                    ev_start = min(ev_start, ev["start"])
            ev_start_by_match[mid] = ev_start
        # Sort by (event_start asc, start_ms asc, team tags)
        ids_with_keys = []
        for mid in unique_ids:
            brief = match_meta[mid]
            ms = brief.get("start_ms", 0)
            tags = tuple(sorted(list(brief.get("tags", set()))))
            ids_with_keys.append((mid, ev_start_by_match.get(mid, dt.date.max), ms, tags))
        ids_with_keys.sort(key=lambda x: (x[1], x[2], x[3]))
        sorted_ids = [mid for mid, *_ in ids_with_keys]
    else:
        print("Sorting by recency (match start time desc)...")
        ids_with_time = [(mid, get_match_start_ms(mid)) for mid in unique_ids]
        ids_with_time.sort(key=lambda x: x[1], reverse=True)
        sorted_ids = [mid for mid, _ in ids_with_time]

    
    print(f"\nConfirmed. Using {len(sorted_ids)} matches across {sum(1 for c in team_codes if selected_by_team.get(c))} team(s).")

except KeyboardInterrupt:
    print("\nAborted by user.")
    sys.exit(1)
except Exception as e:
    print(f"Error while fetching match data: {e}")
    sys.exit(1)

# output file
OUT_FILE = input("Enter output XLSX file name (without .xlsx, default name: test): ").strip()
OUT_FILE = ("files/" + OUT_FILE + ".xlsx") if OUT_FILE else "files/test.xlsx"

# create xlsx
try:
    # Use the final, per-team selected, deduped & globally sorted IDs
    create_excel(sorted_ids, OUT_FILE)
    print(f"XLSX file created successfully: {OUT_FILE}")
except Exception as e:
    print(f"Error while creating XLSX file: {e}")
    sys.exit(1)
