"""
Supply-side loaders for the accessibility layer.

NPPES and HRSA carry a practice ZIP but no coordinates, so those facilities are
placed at the population-weighted centroid of their ZCTA
(lib.spatial.build_zcta_centroids). Geocoding tens of thousands of addresses is
its own project. HCAI clinics ship their own coordinates and skip that step.

CAPACITY: A COUNT FOR NPPES, STAFFED TIME FOR CLINICS
NPPES has no FTE, panel size or hours, so a provider there counts as 1 and the
primary-care layer measures PROVIDER DENSITY: a provider working one day a week
weighs the same as a full-timer.

The safety-net layer no longer has that problem. It reads HCAI's Primary Care
Clinic Annual Utilization report, where capacity is primary-care provider FTE,
so a forty-FTE community health centre counts as forty times a one-FTE storefront
instead of equally. HCAI also publishes each clinic's coordinates, so those rows
are routed from where the clinic is rather than from its ZCTA's centroid.

Fixing the same flaw for NPPES would need a provider-level hours source that
does not exist publicly, so the limitation is stated on the methodology page
rather than papered over.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from lib.contracts import hcai_clinic, supply_by_zip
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


# ---- HCAI community clinics -------------------------------------------------

#: Salaried + contract + volunteer FTE across every primary-care provider
#: discipline the report separates. HCAI totals these itself.
_FTE_COL = "TOT_OF_TOT_FTE_BY_PRIM_CARE_PROVIDER_FOR_ENC"
_ENC_COL = "TOT_ENC_BY_PRIM_CARE_PROVIDER_FOR_ENC"


def load_clinic_capacity(path: str) -> pd.DataFrame:
    """
    HCAI Primary Care Clinic Annual Utilization -> [fac_no, zip5, longitude,
    latitude, capacity, encounters, fqhc].

    THIS IS THE MEASURE THE MODULE DOCSTRING PROMISED. Everywhere else in this
    pipeline a facility counts as one unit of supply, so a two-physician rural
    clinic and a forty-physician urban one are equal and a provider working one
    day a week is worth a full-timer. Here capacity is primary-care provider
    FTE, which is what that flaw was waiting for.

    FTE RATHER THAN ENCOUNTERS, and the choice matters. Encounters are the
    obvious "delivered care" number and they are the wrong input: a clinic
    records more encounters partly because more people live near it, and E2SFCA
    already divides supply by the demand competing for it. Feeding a
    demand-driven quantity in as supply puts demand on both sides of that
    division. FTE is what the clinic can staff regardless of who turns up.
    Encounters come along anyway, as a cross-check rather than as an input.

    Rows are kept only where the clinic was open, operating in the reporting
    year, and staffed. The workbook also carries a few header and footer rows
    that survive as text in numeric columns; requiring positive FTE and
    in-state coordinates drops them without special-casing anything.
    """
    df = pd.read_excel(path, sheet_name="Page 1-8")
    df.columns = [str(c).strip() for c in df.columns]

    missing = {_FTE_COL, "FAC_NO", "LONGITUDE", "LATITUDE"} - set(df.columns)
    if missing:
        raise ValueError(
            f"HCAI clinic file is missing {sorted(missing)}. The column names "
            f"change between report years; check the vintage in sources.yaml."
        )

    num = lambda c: pd.to_numeric(df[c], errors="coerce")
    text = lambda c: df[c].astype(str).str.strip() if c in df else pd.Series("", index=df.index)

    begin = pd.to_datetime(df.get("FAC_OP_PER_BEGIN_DT"), format="mixed", errors="coerce")
    end = pd.to_datetime(df.get("FAC_OP_PER_END_DT"), format="mixed", errors="coerce")
    # Days covered by this report, defaulting to a full year when the dates are
    # unusable. Used only to weight the FTE average below.
    days = (end - begin).dt.days.add(1).where(lambda d: d > 0).fillna(365.0)

    out = pd.DataFrame({
        "fac_no": text("FAC_NO"),
        "zip5": text("FAC_ZIP").str.extract(r"(\d{5})", expand=False),
        "longitude": num("LONGITUDE"),
        "latitude": num("LATITUDE"),
        "capacity": num(_FTE_COL),
        "encounters": num(_ENC_COL) if _ENC_COL in df else pd.NA,
        "fqhc": text("FED_QUALIFIED").str.startswith("FQHC"),
        "_days": days,
        "_open": text("LICENSE_STATUS").str.lower().eq("open"),
        "_ran": text("FAC_OPERATED_THIS_YR").str.lower().eq("yes"),
    })

    keep = (
        out["_open"] & out["_ran"]
        & out["capacity"].gt(0)
        & out["zip5"].notna()
        & out["longitude"].between(-125.0, -114.0)
        & out["latitude"].between(32.0, 42.5)
    )
    dropped = int((~keep).sum())
    out = out[keep].drop(columns=["_open", "_ran"]).reset_index(drop=True)
    out["encounters"] = pd.to_numeric(out["encounters"], errors="coerce")

    # A clinic that changed operator mid-year files one report per period, so
    # the same FAC_NO appears twice. The two quantities collapse differently
    # and getting that backwards invents staff: encounters accumulate over the
    # year and add, but FTE is an average staffing LEVEL over the period it
    # covers. Summing a 4-month report at 5.98 FTE and an 8-month one at 9.40
    # would claim 15.38 providers at a clinic that never had more than 9.4 at
    # once. Weighting by days covered gives 8.26, which is the annual average.
    if out["fac_no"].duplicated().any():
        n_split = int(out["fac_no"].duplicated().sum())
        out["_w"] = out["capacity"] * out["_days"]
        g = out.groupby("fac_no", as_index=False).agg(
            zip5=("zip5", "first"),
            longitude=("longitude", "first"),
            latitude=("latitude", "first"),
            fqhc=("fqhc", "max"),
            encounters=("encounters", "sum"),
            _w=("_w", "sum"),
            _days=("_days", "sum"),
        )
        g["capacity"] = g.pop("_w") / g["_days"]
        out = g
        print(f"    {n_split} facility report(s) split across periods, "
              f"combined by days covered")

    out = out.drop(columns=["_days"], errors="ignore")

    print(f"  HCAI clinics: {len(out):,} usable, {dropped:,} dropped "
          f"(closed, not operating, unstaffed or ungeocoded)")
    print(f"    primary-care FTE {out['capacity'].sum():,.0f}, "
          f"{int(out['fqhc'].sum()):,} federally qualified")

    return validate(out, hcai_clinic, layer="silver", source="hcai_clinic")


# ---- the one place a supply layer becomes points -----------------------------

#: Which silver table backs each accessibility layer, and whether its rows
#: already know where they are.
#:
#: safety_net moved from HRSA site counts to HCAI clinic FTE. Both describe
#: California's safety net, but HCAI reports staffing and ships coordinates,
#: so the layer stopped being "how many doors are near you" and became "how
#: much clinical time is near you". HRSA stays in the repo as an independent
#: check on which clinics are federally qualified.
SUPPLY_LAYERS = {
    "primary_care": ("supply_primary_care.parquet", False),
    "safety_net": ("supply_clinics.parquet", True),
}


def supply_points(layer: str, silver: Path, zcta_centroids: pd.DataFrame) -> pd.DataFrame:
    """
    The supply frame for a layer, as points, filtered exactly once.

    BOTH THE ROUTER AND THE MODEL CALL THIS. run_drivetime builds a matrix whose
    columns are these rows in this order, and run_supply multiplies that matrix
    by these capacities. If the two ever filtered differently — a dropped
    zero-capacity row here, a kept one there — column j would mean a different
    clinic on each side and no output would look wrong. The manifest check
    catches a mismatch, but only because there is a single definition to check
    against.

    Returns [longitude, latitude, capacity, ...], NaN- and zero-capacity rows
    already removed.
    """
    if layer not in SUPPLY_LAYERS:
        raise ValueError(f"unknown supply layer {layer!r}; "
                         f"expected one of {sorted(SUPPLY_LAYERS)}")
    fname, has_coords = SUPPLY_LAYERS[layer]
    path = Path(silver) / fname
    if not path.exists():
        raise FileNotFoundError(
            f"{path} is missing. Run `python pipelines/run_supply_extract.py` "
            f"to build the silver supply tables."
        )

    df = pd.read_parquet(path)
    placed = df if has_coords else place_at_zcta_centroids(df, zcta_centroids)

    placed = placed.dropna(subset=["longitude", "latitude", "capacity"])
    return placed[placed["capacity"] > 0].reset_index(drop=True)
