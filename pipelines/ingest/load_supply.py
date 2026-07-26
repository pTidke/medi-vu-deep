"""
Supply-side loaders for the accessibility layer.

Both sources carry a practice ZIP but no coordinates, so facilities are placed at
the population-weighted centroid of their ZCTA (lib.spatial.build_zcta_centroids).
Geocoding tens of thousands of addresses is its own project, and centroid
placement is consistent with the precision straight-line distance already implies.

CAPACITY IS A COUNT, NOT A VOLUME
Neither source ships a capacity measure we can use directly. An HRSA site file
has no encounter counts (those live in the separate UDS release) and an NPPES
record has no FTE, panel size, or hours. So capacity is 1 per site and 1 per
provider. That means this measures FACILITY AND PROVIDER DENSITY, not delivered
care volume: a two-physician rural clinic and a forty-physician urban practice
count per provider, but a provider working one day a week counts the same as a
full-time one. State this on the methodology page. HCAI clinic utilization
(encounters, staffing FTEs) is the upgrade path.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from lib.contracts import supply_by_zip
from lib.validate import validate

# ---------------------------------------------------------------------------
# NPPES primary-care taxonomies (NUCC)
#
# Prefix vs exact matters here and the distinction is not cosmetic:
#   207Q*      Family Medicine. Every subtype is primary care, so prefix.
#   207R00000X Internal Medicine, GENERAL ONLY. Exact, because 207RC0000X is
#              cardiology, 207RG0100X gastroenterology and so on. A 207R prefix
#              would sweep every internal-medicine subspecialty into "primary
#              care" and inflate supply substantially in hospital-dense areas.
#   208000000X Pediatrics, general only. Exact, for the same reason: 2080P*
#              are paediatric subspecialties.
#   208D00000X General Practice. Exact.
#   363L*      Nurse Practitioner. Prefix. Mostly primary care, though it does
#              pull in a few non-primary subtypes such as neonatal (363LN0000X).
#              Accepted as a slight overcount rather than curating 20 subtypes.
#   363A*      Physician Assistant. Prefix, same reasoning.
#   207V00000X Obstetrics & Gynecology, general. Exact. Counted because OB/GYN
#              functions as primary care for many women; drop it if you want a
#              stricter definition.
# ---------------------------------------------------------------------------
PRIMARY_CARE_PREFIXES = ("207Q",)          # Family Medicine: all subtypes qualify
PRIMARY_CARE_EXACT = {
    "207R00000X",   # Internal Medicine, general
    "208000000X",   # Pediatrics, general
    "208D00000X",   # General Practice
    "207V00000X",   # Obstetrics & Gynecology, general
}

# Nurse practitioners: whitelist, do NOT prefix-match on 363L. The prefix pulls
# in acute care, critical care, neonatal, perinatal, psychiatric, school and
# occupational health NPs. Those are not primary care, and crucially they
# CLUSTER IN HOSPITALS, so including them inflates apparent primary-care supply
# specifically in urban hospital districts. That is a spatial distortion of the
# accessibility surface, not a harmless scale factor -- a uniform overcount would
# cancel under percentile ranking, but a geographically concentrated one will not.
NP_PRIMARY_CARE = {
    "363L00000X",   # Nurse Practitioner, general
    "363LA2200X",   # Adult Health
    "363LC1500X",   # Community Health
    "363LF0000X",   # Family
    "363LG0600X",   # Gerontology
    "363LP0200X",   # Pediatrics
    "363LP2300X",   # Primary Care
    "363LW0102X",   # Women's Health
    "363LX0001X",   # Obstetrics & Gynecology
}

# Physician assistants: same reasoning. 363AS0400X (Surgical) is excluded.
PA_PRIMARY_CARE = {
    "363A00000X",   # Physician Assistant, general
    "363AM0700X",   # Medical
}


def is_primary_care(code: str) -> bool:
    if not isinstance(code, str):
        return False
    c = code.strip().upper()
    return (c in PRIMARY_CARE_EXACT
            or c in NP_PRIMARY_CARE
            or c in PA_PRIMARY_CARE
            or c.startswith(PRIMARY_CARE_PREFIXES))


def zip5(s: pd.Series) -> pd.Series:
    """Truncate ZIP+4 to five digits. HRSA and NPPES both ship the long form."""
    return s.astype(str).str.strip().str[:5].str.zfill(5)


# ---- HRSA health centers ---------------------------------------------------

def load_health_centers(path: str, *, include_lookalikes: bool = True) -> pd.DataFrame:
    """
    California FQHC and look-alike service delivery sites, aggregated to ZIP.

    Look-alikes receive no Section 330 grant but deliver the same safety-net
    services, so they are included by default. Set include_lookalikes=False for
    a grant-funded-only variant.

    Returns [zip5, capacity] where capacity is the site count.
    """
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df.columns = [c.strip() for c in df.columns]

    df = df[df["Site State Abbreviation"].str.strip().eq("CA")]
    df = df[df["Site Status Description"].str.strip().str.lower().eq("active")]

    if not include_lookalikes:
        df = df[~df["Health Center Type"].str.contains("Look-Alike", na=False)]

    df["zip5"] = zip5(df["Site Postal Code"])
    out = df.groupby("zip5", as_index=False).size()
    out = out.rename(columns={"size": "capacity"})
    return validate(out, supply_by_zip, layer="silver",
                    source="hrsa_health_centers")


# ---- NPPES providers -------------------------------------------------------

def _taxonomy_columns(columns: list[str]) -> tuple[list[str], list[str]]:
    """
    Find the taxonomy code and primary-switch column pairs.

    NPPES ships 15 of each, named "Healthcare Provider Taxonomy Code_1..15" and
    "Healthcare Provider Primary Taxonomy Switch_1..15". Detected by pattern
    rather than hardcoded, so a column rename upstream fails loudly here instead
    of silently returning zero providers.
    """
    code_re = re.compile(r"^Healthcare Provider Taxonomy Code_(\d+)$", re.I)
    sw_re = re.compile(r"^Healthcare Provider Primary Taxonomy Switch_(\d+)$", re.I)
    codes = sorted([c for c in columns if code_re.match(c)],
                   key=lambda c: int(code_re.match(c).group(1)))
    switches = sorted([c for c in columns if sw_re.match(c)],
                      key=lambda c: int(sw_re.match(c).group(1)))
    if not codes:
        raise ValueError("no NPPES taxonomy code columns found; check the header")
    return codes, switches


def load_nppes_primary_care(
    path: str,
    *,
    chunksize: int = 500_000,
    state: str = "CA",
    with_breakdown: bool = False,
)-> pd.DataFrame:
    """
    Count active California primary-care providers by practice ZIP.

    The main NPPES file is ~11.5GB, so this reads in chunks and pulls only the
    ~36 columns it needs out of 330. Filters applied, in order:

      Entity Type Code == 1   individuals only. Organization NPIs are excluded
                              because a clinic's own NPI plus each of its
                              physicians' NPIs would double-count the same
                              capacity.
      practice state == CA
      not deactivated         a deactivated NPI with no reactivation is not
                              practising; leaving them in inflates supply.
      primary taxonomy is primary care

    Primary taxonomy is the one whose switch is 'Y'. Where no switch is set, the
    first taxonomy is used as a fallback.

    Returns [zip5, capacity] where capacity is the provider count.
    """
    header = pd.read_csv(path, nrows=0)
    cols = [c.strip() for c in header.columns]
    code_cols, switch_cols = _taxonomy_columns(cols)

    state_col = "Provider Business Practice Location Address State Name"
    zip_col = "Provider Business Practice Location Address Postal Code"
    keep = (["NPI", "Entity Type Code", state_col, zip_col,
             "NPI Deactivation Date", "NPI Reactivation Date"]
            + code_cols + switch_cols)
    missing = [c for c in keep if c not in cols]
    if missing:
        raise ValueError(f"NPPES file missing expected columns: {missing[:5]}")

    counts: dict[str, int] = {}
    taxo: dict[str, int] = {}
    for chunk in pd.read_csv(path, usecols=keep, dtype=str,
                             chunksize=chunksize, low_memory=False):
        chunk.columns = [c.strip() for c in chunk.columns]

        m = chunk["Entity Type Code"].str.strip().eq("1")
        m &= chunk[state_col].str.strip().str.upper().eq(state)
        # deactivated and never reactivated
        deact = chunk["NPI Deactivation Date"].notna()
        react = chunk["NPI Reactivation Date"].notna()
        m &= ~(deact & ~react)
        sub = chunk[m]
        if sub.empty:
            continue

        primary = pd.Series(pd.NA, index=sub.index, dtype="object")
        for code_c, sw_c in zip(code_cols, switch_cols):
            hit = sub[sw_c].str.strip().str.upper().eq("Y") & primary.isna()
            primary = primary.where(~hit, sub[code_c])
        primary = primary.fillna(sub[code_cols[0]])

        mask = primary.map(is_primary_care).fillna(False)
        sub = sub[mask]
        primary = primary[mask]
        if sub.empty:
            continue

        for z, n in zip5(sub[zip_col]).value_counts().items():
            counts[z] = counts.get(z, 0) + int(n)
        for t, n in primary.value_counts().items():
            taxo[t] = taxo.get(t, 0) + int(n)

    out = pd.DataFrame({"zip5": list(counts), "capacity": list(counts.values())})
    out = validate(out, supply_by_zip, layer="silver",
                   source="nppes_primary_care")
    if with_breakdown:
        bd = (pd.DataFrame({"taxonomy": list(taxo), "n": list(taxo.values())})
                .sort_values("n", ascending=False).reset_index(drop=True))
        return out, bd
    return out


# ---- attach coordinates ----------------------------------------------------

def place_at_zcta_centroids(
    supply_by_zip: pd.DataFrame,
    zcta_centroids: pd.DataFrame,
) -> pd.DataFrame:
    """
    Join ZIP-aggregated supply to ZCTA centroid coordinates.

    ZIP and ZCTA are not the same thing, but for placing a facility the direct
    5-digit match is adequate and far simpler than a res_ratio allocation: we
    only need a location, not a population split. ZIPs with no matching ZCTA
    (PO-box and point ZIPs, which have no area) are dropped and reported.

    Returns [zip5, capacity, longitude, latitude].
    """
    c = zcta_centroids.rename(columns={"zcta": "zip5"})[
        ["zip5", "longitude", "latitude"]
    ].copy()
    c["zip5"] = c["zip5"].astype(str).str.zfill(5)
    s = supply_by_zip.copy()
    s["zip5"] = s["zip5"].astype(str).str.zfill(5)

    merged = s.merge(c, on="zip5", how="left")
    dropped = merged["longitude"].isna()
    if dropped.any():
        lost = int(merged.loc[dropped, "capacity"].sum())
        print(f"  note: {dropped.sum()} ZIPs ({lost} capacity) had no ZCTA centroid")
    return merged[~dropped].reset_index(drop=True)
