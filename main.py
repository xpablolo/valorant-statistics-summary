import numpy as np
import pandas as pd
from help_functions import *
from functions import _summarize_match, create_excel, dedupe_preserve_order, get_match_start_ms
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

# ========= interactive input =========
try: 
    teams_raw = get_teams()
    all_teams = {t["tag"]: (t.get("name"), t.get("image")) for t in (teams_raw.values() if isinstance(teams_raw, dict) else teams_raw)}

    teams_input = input("Enter team(s) to analyze (comma-separated, e.g. TH,G2,DRX): ").strip()
    if not teams_input:
        raise ValueError("Team code(s) cannot be empty.")
    team_codes = [t.strip().upper() for t in teams_input.split(",") if t.strip()]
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
            team_to_history[code] = ids
            team_to_available[code] = len(ids)
            print(f"Found {len(ids)} matches for {long_team} ({code}).")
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

    # Sort globally by start time (desc)
    print(f"\nTotal unique selected matches: {len(unique_ids)}. Sorting by recency...")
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
OUT_FILE = ("csv/" + OUT_FILE + ".xlsx") if OUT_FILE else "test.xlsx"

# create xlsx
try:
    # Use the final, per-team selected, deduped & globally sorted IDs
    create_excel(sorted_ids, OUT_FILE)
    print(f"XLSX file created successfully: {OUT_FILE}")
except Exception as e:
    print(f"Error while creating XLSX file: {e}")
    sys.exit(1)