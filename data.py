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

EVENTS_T1 = {
    "emea_kickoff": ["EMEA Kickoff", ("2025-01-15", "2025-02-09"), list(PLAYER_SEEDS_EMEA.keys())],
    "emea_stage1": ["EMEA Stage 1", ("2025-03-26", "2025-05-18"), list(PLAYER_SEEDS_EMEA.keys())],
    "masters_toronto": ["Masters Toronto", ("2025-06-07", "2025-06-22"), ["SEN", "MIBR", "BLG", "WOL", "GEN", "PRX", "TH", "TL", "G2", "XLG", "FNC", "RRQ"]],
    "emea_stage2": ["EMEA Stage 2", ("2025-07-16", "2025-08-31"), list(PLAYER_SEEDS_EMEA.keys())],
    "masters_bangkok": ["Masters Bangkok", ("2025-02-20", "2025-03-02"), ["G2", "SEN", "EDG", "TRACE", "VIT", "TL", "DRX", "T1"]],
    "apac_stage1": ["APAC Stage 1", ("2025-03-22", "2025-05-11"), list(PLAYERS_SEEDS_APAC.keys())],
    "apac_stage2": ["APAC Stage 2", ("2025-07-15", "2025-08-31"), list(PLAYERS_SEEDS_APAC.keys())],
    "americas_stage1": ["Americas Stage 1", ("2025-03-21", "2025-05-04"), list(PLAYERS_SEEDS_AMERICAS.keys())],
    "americas_stage2": ["Americas Stage 2", ("2025-07-19", "2025-09-01"), list(PLAYERS_SEEDS_AMERICAS.keys())],
}

"""
EVENTS_T2 = {"""