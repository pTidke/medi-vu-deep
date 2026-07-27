"""
CDPH Death Profiles by ZIP: parsing, suppression handling, age standardization.

The single most dangerous bug in this whole project lives here. A suppressed
cell (Annotation_Code == 1, "Cell suppressed for small numbers") means the true
count is between 1 and 10 inclusive. It is NOT zero and NOT missing-at-random.
Reading Count as a plain number and filling blanks with 0 systematically
undercounts deaths in low-population ZIPs, which are exactly the underserved
areas the index exists to find.

We therefore never coerce a suppressed cell to 0. We carry it as an explicit
imputation with a documented value and an uncertainty flag, so downstream code
and the methodology page can both see the choice.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lib.contracts import deaths_raw
from lib.validate import validate

from lib.standard_population import CDPH_AGE_BANDS, STANDARD_WEIGHTS

SUPPRESSED_MIDPOINT = 5  # midpoint of the 1-10 small-number interval
SUPPRESSION_LOW = 1
SUPPRESSION_HIGH = 10

# Annotation codes in the CDPH file (verified against the 2019-2024 file):
#   "1" : small-number suppression (pre-2024).  True count is 1-10.
#   "S" : small-number suppression (2024+).      Same meaning as "1".
#   "2" : complementary-cell suppression. A cell blanked so a suppressed
#         neighbor can't be recovered by subtraction. Its true value is NOT
#         bounded to 1-10; it can be 0 or larger. Different imputation.
SMALL_NUMBER_CODES = {"1", "S"}
COMPLEMENTARY_CODES = {"2"}


def read_deaths(path: str) -> pd.DataFrame:
    """
    Read a CDPH decade file with an enforced schema (never inferred).

    Engineered columns:
      count_raw       : reported integer where present, else NaN
      ann             : normalized annotation code ("" when none)
      suppressed      : True for ANY suppression (small-number or complementary)
      suppress_kind   : "small" | "complementary" | "" for the three states
      count_imp       : imputed count used downstream. Rules:
                          reported value            -> that value (incl. genuine 0)
                          small-number (1 / S)      -> SUPPRESSED_MIDPOINT (5)
                          complementary (2)         -> NaN (do NOT invent a value;
                                                       handled by reconstruction,
                                                       see reconstruct_complementary)

    The Count column encodes three states we must keep distinct:
      "275" -> real count
      "0"   -> genuine reported zero (keep as 0)
      ""    -> suppressed (paired with a code) or a truly absent row

    Why complementary cells are not midpoint-imputed: a "2" cell was blanked
    because revealing it would let you back out a small-number cell by
    subtraction from a published total. Its own value is often recoverable
    exactly (total minus the other visible cells), so guessing 5 would both be
    wrong and throw away information. We leave it NaN here and reconstruct it
    from the stratum total downstream where the arithmetic is available.
    """
    df = pd.read_csv(
        path,
        dtype={
            "Year": "Int64",
            "ZIP_Code": str,
            "Geography_Type": str,
            "Strata": str,
            "Strata_Name": str,
            "Cause": str,
            "Cause_Desc": str,
            "ICD_Revision": str,
            "Count": str,            # read as string: distinguish "0" from ""
            "Annotation_Code": str,
            "Annotation_Desc": str,
            "Data_Revision_Date": str,
        },
    )
    df["ZIP_Code"] = df["ZIP_Code"].str.zfill(5)
    df["count_raw"] = pd.to_numeric(df["Count"], errors="coerce")

    ann = df["Annotation_Code"].fillna("").str.strip()
    df["ann"] = ann

    is_small = ann.isin(SMALL_NUMBER_CODES) & df["count_raw"].isna()
    is_comp = ann.isin(COMPLEMENTARY_CODES) & df["count_raw"].isna()

    df["suppressed"] = is_small | is_comp
    df["suppress_kind"] = ""
    df.loc[is_small, "suppress_kind"] = "small"
    df.loc[is_comp, "suppress_kind"] = "complementary"

    df["count_imp"] = df["count_raw"]
    df.loc[is_small, "count_imp"] = SUPPRESSED_MIDPOINT
    # complementary stays NaN on purpose

    return validate(df, deaths_raw, layer="bronze", source="deaths")


def reconstruct_complementary(df: pd.DataFrame) -> pd.DataFrame:
    """
    Recover complementary-suppressed (code 2) cells by arithmetic where possible.

    Within one (Year, ZIP_Code, Cause, Strata) group, the age/gender cells should
    sum to the group's Total Population count for that cause. If exactly one cell
    in a stratum is complementary-suppressed and every other cell is visible
    (reported or small-number imputed), the missing cell = stratum_total - sum(rest).

    Where reconstruction isn't possible (multiple unknowns), the cell stays NaN
    and the caller decides (drop the stratum or fall back to midpoint). We never
    silently zero it.

    Returns df with count_imp updated in place for recoverable cells and a new
    boolean column `reconstructed`.
    """
    df = df.copy()
    df["reconstructed"] = False

    # Totals: Strata == "Total Population" gives the denominator-of-sum per
    # (Year, ZIP, Cause). Age and Gender strata should each sum to it.
    totals = (
        df[df["Strata"] == "Total Population"]
        .set_index(["Year", "ZIP_Code", "Cause"])["count_imp"]
        .to_dict()
    )

    for strata in ("Age", "Gender"):
        sub = df[df["Strata"] == strata]
        for (yr, zip_, cause), grp in sub.groupby(["Year", "ZIP_Code", "Cause"]):
            total = totals.get((yr, zip_, cause))
            if total is None or pd.isna(total):
                continue
            unknown = grp[grp["count_imp"].isna()]
            if len(unknown) != 1:
                continue  # 0 unknowns: nothing to do; >1: not recoverable
            known_sum = grp["count_imp"].dropna().sum()
            recovered = total - known_sum
            if recovered >= 0:
                idx = unknown.index[0]
                df.loc[idx, "count_imp"] = recovered
                df.loc[idx, "reconstructed"] = True

    return df


def validate_age_bands(df: pd.DataFrame) -> set[str]:
    """
    Return any Age Strata_Name values that are not in the canonical 11 bands.
    An empty set means the standard-population weights align cleanly.
    """
    present = set(
        df.loc[df["Strata"] == "Age", "Strata_Name"].dropna().unique()
    )
    return present - set(CDPH_AGE_BANDS)


def age_standardized_rate(
    age_counts: dict[str, float],
    age_population: dict[str, float],
    per: int = 100_000,
) -> float:
    """
    Direct age standardization to the 2000 US Standard Population.

    age_counts     : deaths by CDPH band (all-cause; cause-specific not valid at ZIP)
    age_population  : population by the same bands (ACS B01001, collapsed)
    Returns the age-standardized rate per `per` people.

    Missing bands contribute 0. Zero-population bands contribute 0 (no divide).

    If NO band carries any population the rate is undefined, and this returns
    NaN rather than 0.0. That distinction is load-bearing: 0.0 is not "no
    information", it is the best mortality rate achievable, and a ZCTA that is
    an airport or a studio backlot was being ranked among the worst-served
    places in the state off the back of it. A rate needs a denominator.
    """
    rate = 0.0
    covered = 0.0
    for band in CDPH_AGE_BANDS:
        pop = age_population.get(band, 0)
        if pop and pop > 0:
            band_rate = age_counts.get(band, 0) / pop
            rate += band_rate * STANDARD_WEIGHTS[band]
            covered += STANDARD_WEIGHTS[band]
    if covered == 0.0:
        return float(np.nan)
    return rate * per
