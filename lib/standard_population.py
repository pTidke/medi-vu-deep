"""
2000 US Standard Population (Census P25-1130), collapsed to the 11 age bands
used by the CDPH Death Profiles by ZIP file.

These are the SEER 2000 US Standard weights summed from their 19 published
groups into CDPH's bands. Source total is 274,633,642 (asserted in tests).

The CDPH file's Strata_Name values for Strata='Age' are exactly these 11 labels.
Do not remap without re-checking the death file, and never invert the collapse
(you sum SEER's finer bands up to CDPH's, never split CDPH's down).
"""

# CDPH band label -> 2000 US standard population weight
STANDARD_POPULATION_2000 = {
    "Under 1 year": 3_794_901,
    "1-4 years": 15_191_619,
    "5-14 years": 39_976_619,     # SEER 5-9 (19,919,840) + 10-14 (20,056,779)
    "15-24 years": 38_076_743,    # 15-19 (19,819,518) + 20-24 (18,257,225)
    "25-34 years": 37_233_437,    # 25-29 (17,722,067) + 30-34 (19,511,370)
    "35-44 years": 44_659_185,    # 35-39 (22,179,956) + 40-44 (22,479,229)
    "45-54 years": 37_030_152,    # 45-49 (19,805,793) + 50-54 (17,224,359)
    "55-64 years": 23_961_506,    # 55-59 (13,307,234) + 60-64 (10,654,272)
    "65-74 years": 18_135_514,    # 65-69 (9,409,940) + 70-74 (8,725,574)
    "75-84 years": 12_314_793,    # 75-79 (7,414,559) + 80-84 (4,900,234)
    "85 years and over": 4_259_173,   # exact CDPH label; do not shorten to "85+"
}

STANDARD_POPULATION_TOTAL = 274_633_642

# The canonical ordered list of CDPH age bands. Used to validate the death file
# and to align denominators. Order matters for reproducible output.
CDPH_AGE_BANDS = list(STANDARD_POPULATION_2000.keys())

# Standard weights as proportions (the actual weights used in direct
# standardization). Sum to 1.0.
STANDARD_WEIGHTS = {
    band: pop / STANDARD_POPULATION_TOTAL
    for band, pop in STANDARD_POPULATION_2000.items()
}
