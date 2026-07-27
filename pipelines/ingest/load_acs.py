"""
ACS 2020-2024 5-year loader (Census API).

Pulls three tables at a chosen grain and returns tidy frames keyed to the
project's canonical geography:
  B01001 -> population by the 11 CDPH age bands (age-standardization denominator)
  B27001 -> uninsured count and rate (barrier)
  B08201 -> no-vehicle households and share (barrier)

Requires a free Census API key: https://api.census.gov/data/key_signup.html
Set it in the environment as CENSUS_API_KEY, or pass api_key=.

Grain "zcta" hits the national summary level and filters to CA (900-961).
Grain "tract" pulls California (state=06) directly.
"""
from __future__ import annotations

import os
import requests
import numpy as np
import pandas as pd
from pathlib import Path
from lib.acs_moe import moe_of_sum
from lib.contracts import acs_population, acs_uninsured, acs_no_vehicle
from lib.validate import validate

BASE = "https://api.census.gov/data/2024/acs/acs5"


def _load_dotenv():
    # Attempt to locate .env in project root or current working dir
    for search_dir in [Path(__file__).resolve().parents[2], Path.cwd()]:
        env_file = search_dir / ".env"
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip("'\""))
            break


_load_dotenv()

# B01001 sex-by-age line numbers -> CDPH band.
# Male lines 003-025 and Female lines 027-049 mirror each other. We sum both
# sexes into each CDPH band. Census uses finer brackets than CDPH, so several
# Census lines collapse into one CDPH band. Verified against the B01001 shell.
#
# Census age brackets (per sex):
#   003/027 <5    004/028 5-9   005/029 10-14  006/030 15-17 007/031 18-19
#   008/032 20    009/033 21    010/034 22-24  011/035 25-29 012/036 30-34
#   013/037 35-39 014/038 40-44 015/039 45-49  016/040 50-54 017/041 55-59
#   018/042 60-61 019/043 62-64 020/044 65-66  021/045 67-69 022/046 70-74
#   023/047 75-79 024/048 80-84 025/049 85+
_B01001_MALE = {
    "Under 1 year": ["003"],            # <5 maps to Under 1 + 1-4; see note below
    "1-4 years": [],
    "5-14 years": ["004", "005"],
    "15-24 years": ["006", "007", "008", "009", "010"],
    "25-34 years": ["011", "012"],
    "35-44 years": ["013", "014"],
    "45-54 years": ["015", "016"],
    "55-64 years": ["017", "018", "019"],
    "65-74 years": ["020", "021", "022"],
    "75-84 years": ["023", "024"],
    "85 years and over": ["025"],
}
# NOTE: B01001's youngest bracket is <5, which straddles CDPH's "Under 1" and
# "1-4". ACS does not split under-1 from 1-4 in B01001. For the mortality
# denominator we therefore combine CDPH's two youngest bands into one "0-4"
# band on BOTH sides (deaths and population) before standardizing. The
# standard-population weight for 0-4 is the sum of the two SEER weights. This
# keeps deaths and denominator on the same age partition. See
# mortality.combine_infant_bands.

_FEMALE_OFFSET = 24  # female line = male line + 24 (003->027, etc.)


def _female_lines(male_lines: list[str]) -> list[str]:
    return [f"{int(m) + _FEMALE_OFFSET:03d}" for m in male_lines]


def _var(table: str, line: str) -> str:
    return f"{table}_{line}E"


def _moe_var(estimate_var: str) -> str:
    """B27001_001E -> B27001_001M. Same line, the margin instead of the value."""
    return estimate_var[:-1] + "M"


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    """
    Numeric coercion with the ACS special values turned into NaN.

    The API returns jail codes as negative sentinels: -555555555 means "the
    estimate is controlled and has no sampling error", -222222222 means the
    margin could not be computed. Read as numbers they are enormous negative
    margins, and a negative margin squared is a large positive variance, so
    they would quietly dominate every root-sum-square they entered.
    """
    v = pd.to_numeric(df[col], errors="coerce")
    return v.where(v > -1e8)


#: The Census API rejects a request for more than 50 variables, counting NAME.
#: Asking for margins alongside estimates doubles the list and walks straight
#: into it: B01001's 46 age lines fit, 46 lines plus 46 margins do not. The
#: failure is a bare HTTP 400 with no body explaining which limit was hit.
_MAX_VARS_PER_REQUEST = 49


def _geo_keys(grain: str) -> list[str]:
    """The columns identifying a row, used to join chunked responses."""
    return (["zip code tabulation area"] if grain == "zcta"
            else ["state", "county", "tract"])


def _fetch(varlist: list[str], grain: str, api_key: str) -> pd.DataFrame:
    """
    Fetch variables at a grain, in as many requests as the 50-variable cap needs.

    Chunks are joined on the geography keys rather than concatenated, so a
    variable landing in the second request still lines up with its own tract.
    """
    if grain not in ("zcta", "tract"):
        raise ValueError(grain)

    keys = _geo_keys(grain)
    out = None

    for i in range(0, len(varlist), _MAX_VARS_PER_REQUEST):
        chunk = varlist[i:i + _MAX_VARS_PER_REQUEST]
        params = {"get": ",".join(["NAME"] + chunk), "key": api_key}
        if grain == "zcta":
            params["for"] = "zip code tabulation area:*"
        else:
            params["for"] = "tract:*"
            params["in"] = "state:06"

        r = requests.get(BASE, params=params, timeout=120)
        if r.status_code == 400:
            raise RuntimeError(
                f"Census API rejected a request for {len(chunk)} variables "
                f"at grain '{grain}'. Body: {r.text[:300]}"
            )
        r.raise_for_status()
        rows = r.json()
        df = pd.DataFrame(rows[1:], columns=rows[0])

        if out is None:
            out = df
        else:
            out = out.merge(df.drop(columns=["NAME"], errors="ignore"),
                            on=keys, how="outer")

    return out if out is not None else pd.DataFrame()


def load_population_by_age(grain: str, api_key: str | None = None,
                           *, with_moe: bool = False) -> pd.DataFrame:
    """
    Return population by CDPH age band at the given grain.
    Columns: geo_id, band, population, and population_moe when asked.

    A CDPH band is the sum of several B01001 sex-by-age lines, so its margin is
    those lines' margins in quadrature — not their sum, and not the margin of
    any one of them. This is the denominator of every age-standardised rate in
    the project, which is why it is worth carrying: a rate is only as certain
    as what it is divided by, and in a small ZCTA that denominator is a survey
    estimate rather than a count.
    """
    api_key = api_key or os.environ["CENSUS_API_KEY"]

    varmap = {}  # variable -> band
    for band, male_lines in _B01001_MALE.items():
        for line in male_lines + _female_lines(male_lines):
            varmap[_var("B01001", line)] = band

    fetch_vars = list(varmap) + ([_moe_var(v) for v in varmap] if with_moe else [])
    df = _fetch(fetch_vars, grain, api_key)
    geo_col = "zip code tabulation area" if grain == "zcta" else None
    if grain == "zcta":
        df = df.rename(columns={"zip code tabulation area": "geo_id"})
        df = df[df["geo_id"].between("90001", "96162")]
    else:
        df["geo_id"] = df["state"] + df["county"] + df["tract"]

    long = df.melt(id_vars=["geo_id"], value_vars=list(varmap),
                   var_name="variable", value_name="pop")
    long["band"] = long["variable"].map(varmap)
    long["pop"] = pd.to_numeric(long["pop"], errors="coerce").fillna(0)
    out = long.groupby(["geo_id", "band"], as_index=False)["pop"].sum()
    out = out.rename(columns={"pop": "population"})

    if with_moe:
        # Variances add over the lines that make up a band; margins do not. Sum
        # the squares per (geo_id, band), then take the root once.
        m = df.melt(id_vars=["geo_id"],
                    value_vars=[_moe_var(v) for v in varmap],
                    var_name="variable", value_name="moe")
        m["band"] = m["variable"].str[:-1].add("E").map(varmap)
        m["var"] = _num(m, "moe").fillna(0.0) ** 2
        agg = m.groupby(["geo_id", "band"], as_index=False)["var"].sum()
        agg["population_moe"] = np.sqrt(agg["var"])
        out = out.merge(agg[["geo_id", "band", "population_moe"]],
                        on=["geo_id", "band"], how="left")

    return validate(out, acs_population, layer="bronze", source="acs_population")


# B27001 insurance coverage by sex by age. For each age bracket there is a
# "With health insurance coverage" and "No health insurance coverage" line.
# The "No coverage" lines are the odd-numbered detail lines within each sex/age
# block. Rather than hardcode 36 line numbers, we pull the total (B27001_001E)
# and the sum of all "No coverage" lines via the table's known structure.
#
# Simplest robust approach: pull the whole B27001 group and sum the "No
# coverage" columns by their position. The no-coverage lines are:
#   male:   005,008,011,014,017,020,023,026,029  (9 brackets)
#   female: 033,036,039,042,045,048,051,054,057
_B27001_NOCOV = [
    "005","008","011","014","017","020","023","026","029",
    "033","036","039","042","045","048","051","054","057",
]


def load_uninsured(grain: str, api_key: str | None = None) -> pd.DataFrame:
    """
    Uninsured count and rate from B27001 (detail table; works at ZCTA and tract,
    unlike subject table S2701 which 400s at ZCTA).
    Returns geo_id, uninsured, insured_denom, uninsured_pct.
    """
    api_key = api_key or os.environ["CENSUS_API_KEY"]
    varlist = ["B27001_001E"] + [f"B27001_{n}E" for n in _B27001_NOCOV]
    varlist += [_moe_var(v) for v in varlist]
    df = _fetch(varlist, grain, api_key)
    if grain == "zcta":
        df = df.rename(columns={"zip code tabulation area": "geo_id"})
        df = df[df["geo_id"].between("90001", "96162")]
    else:
        df["geo_id"] = df["state"] + df["county"] + df["tract"]

    denom = _num(df, "B27001_001E")
    parts = [_num(df, f"B27001_{n}E") for n in _B27001_NOCOV]
    nocov = sum(parts)

    # Uninsured is a sum of eighteen published cells, so its margin is the
    # root-sum-square of eighteen margins, with the zero-estimate rule applied:
    # many of these cells are zero in small tracts and each carries a margin
    # describing the smallest detectable value rather than real variation.
    part_moes = [_num(df, _moe_var(f"B27001_{n}E")) for n in _B27001_NOCOV]
    df["uninsured"] = nocov
    df["insured_denom"] = denom
    df["uninsured_moe"] = moe_of_sum(*part_moes, zeros_estimate=parts)
    df["insured_denom_moe"] = _num(df, _moe_var("B27001_001E"))
    df["uninsured_pct"] = (nocov / denom * 100).where(denom > 0)
    return df[["geo_id", "uninsured", "insured_denom", "uninsured_pct",
               "uninsured_moe", "insured_denom_moe"]]


def load_no_vehicle(grain: str, api_key: str | None = None) -> pd.DataFrame:
    """
    No-vehicle household share from B08201.
    B08201_002E = households with no vehicle; B08201_001E = all households.
    Returns geo_id, no_vehicle_pct.
    """
    api_key = api_key or os.environ["CENSUS_API_KEY"]
    df = _fetch(["B08201_001E", "B08201_002E",
                 "B08201_001M", "B08201_002M"], grain, api_key)
    if grain == "zcta":
        df = df.rename(columns={"zip code tabulation area": "geo_id"})
        df = df[df["geo_id"].between("90001", "96162")]
    else:
        df["geo_id"] = df["state"] + df["county"] + df["tract"]
    total = _num(df, "B08201_001E")
    noveh = _num(df, "B08201_002E")
    df["no_vehicle"] = noveh
    df["hh_denom"] = total
    df["no_vehicle_moe"] = _num(df, _moe_var("B08201_002E"))
    df["hh_denom_moe"] = _num(df, _moe_var("B08201_001E"))
    df["no_vehicle_pct"] = (noveh / total * 100).where(total > 0)
    return validate(
        df[["geo_id", "no_vehicle", "hh_denom", "no_vehicle_pct",
            "no_vehicle_moe", "hh_denom_moe"]],
        acs_no_vehicle, layer="bronze", source="acs_no_vehicle")
