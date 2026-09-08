"""
Export every number the website quotes, as JSON.

    python pipelines/run_export_web.py

Writes web/public/data/{summary,weights,validation,uncertainty,rankings,
hotspots}.json.

WHY THIS EXISTS
The methodology and analysis pages quote dozens of figures: rank agreement
across weight schemes, the rural enrichment ratio, the PLACES correlations, the
SVI theme table, the HPSA null result. Typed into JSX, every one of those goes
stale the first time the pipeline is rerun, and a site whose prose contradicts
its own data is worse than one that quotes no numbers at all.

So nothing is hardcoded in the frontend. Rerun the pipeline, rerun this, and the
site is true again.

Anything this script cannot compute is omitted rather than guessed, and the page
renders a gap. A missing number is honest; a stale one is not.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

GOLD = ROOT / "data" / "gold"
SILVER = ROOT / "data" / "silver"
OUT = ROOT / "web" / "public" / "data"


def _r(x, nd=3):
    """Round for JSON, turning NaN into None so the frontend sees a real gap."""
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if not np.isfinite(f) else round(f, nd)


def read_gold(name):
    p = GOLD / name
    return pd.read_parquet(p) if p.exists() else None


def build_date() -> str:
    """
    The date the DATA was built, not the date this script ran.

    The site prints this as "Data build …" in its footer and sitemap, so it
    has to mean what it says. Re-exporting the same gold tables a month later
    changes no figure and must not move the date; only a pipeline run that
    rewrites a gold table does. Falls back to today only when there is nothing
    in the gold layer to date.
    """
    stamps = [p.stat().st_mtime for p in GOLD.glob("*.parquet")]
    if not stamps:
        return date.today().isoformat()
    return date.fromtimestamp(max(stamps)).isoformat()


#: A ZCTA counts as reliably worst-decile when the simulation puts it there in
#: at least this share of draws.
RELIABLE_PROB = 0.80


def reliably_worst(unc) -> set[str]:
    """
    The ZCTAs the index will claim are in the worst decile, as ONE definition.

    There were two. build_summary counted on the low-reliability-filtered frame
    and reported 95; build_hotspots counted on the unfiltered frame and reported
    99. Both numbers shipped in the same site, describing the same quantity, and
    a reader comparing the analysis page against the cluster section would have
    found them contradicting each other.

    The filtered definition wins because it is the one every other export
    already uses: the rankings tables, the rural finding and the width
    quartiles all drop low-reliability ZCTAs first. A small-population area
    whose rate is flagged unstable should not be quietly readmitted for the
    headline count.
    """
    if unc is None:
        return set()
    ok = unc[~unc["low_reliability"]] if "low_reliability" in unc else unc
    hit = ok["prob_worst_decile"] >= RELIABLE_PROB
    return set(ok.loc[hit, "geo_id"].astype(str))


# ---------------------------------------------------------------- summary ---

def build_summary(comp, unc, supply, places, barriers, mort):
    s = {
        "generated": build_date(),
        "n_zcta": int(len(comp)) if comp is not None else None,
        "n_scored": int(comp["score_equal"].notna().sum()) if comp is not None else None,
        "n_low_reliability": int(comp["low_reliability"].sum()) if comp is not None else None,
        "population_covered": int(comp["population"].sum()) if comp is not None else None,
    }
    if mort is not None:
        s["asmr_median"] = _r(mort["asmr_per_100k"].median(), 1)
        s["asmr_p25"] = _r(mort["asmr_per_100k"].quantile(.25), 1)
        s["asmr_p75"] = _r(mort["asmr_per_100k"].quantile(.75), 1)
    if supply is not None:
        s["access_primary_care_median_per_100k"] = _r(
            supply["access_primary_care"].median() * 1e5, 1)
        s["access_safety_net_median_per_100k"] = _r(
            supply["access_safety_net"].median() * 1e5, 2)
    if barriers is not None:
        s["uninsured_median_pct"] = _r(barriers["uninsured_pct"].median(), 1)
        s["no_vehicle_median_pct"] = _r(barriers["no_vehicle_pct"].median(), 1)
    if places is not None:
        for c in ["diabetes_pct", "chd_pct", "copd_pct"]:
            if c in places:
                s[f"{c}_median"] = _r(places[c].median(), 1)
    if unc is not None:
        u = unc[~unc["low_reliability"]] if "low_reliability" in unc else unc
        s["n_reliably_worst_decile"] = len(reliably_worst(unc))
        s["rank_width_median"] = _r(u["rank_width"].median(), 0)
    return s


# ---------------------------------------------------------------- weights ---

def build_weights(comp):
    """
    Weight schemes and how much the ranking depends on them.

    The agreement matrix is the answer to "why these weights?": if three very
    different schemes rank ZCTAs the same way, the ordering is driven by the
    data rather than by the choice.
    """
    from scipy.stats import spearmanr
    try:
        from pipelines.run_composite import (
            HIGHER_IS_WORSE, EXPERT_SCHEME, PRIORITY,
        )
    except Exception:
        HIGHER_IS_WORSE = EXPERT_SCHEME = {}
        PRIORITY = []

    out = {
        "expert_scheme": {k: _r(v, 4) for k, v in EXPERT_SCHEME.items()},
        "direction": {k: ("higher is worse" if v else "higher is better")
                      for k, v in HIGHER_IS_WORSE.items()},
        "priority_order": list(PRIORITY),
        "correlation_threshold": 0.85,
    }
    if comp is None:
        return out

    rank_cols = [c for c in comp.columns if c.startswith("rank_")
                 and c != "rank_width"]
    agree = []
    for i, a in enumerate(rank_cols):
        for b in rank_cols[i + 1:]:
            ok = comp[[a, b]].dropna()
            if len(ok) > 30:
                rho, _ = spearmanr(ok[a], ok[b])
                agree.append({"a": a.replace("rank_", ""),
                              "b": b.replace("rank_", ""),
                              "spearman": _r(rho, 4), "n": int(len(ok))})
    out["scheme_agreement"] = agree
    return out


# ------------------------------------------------------------- validation ---

def build_validation(comp, mort, places, data_root, names=None):
    """
    The two external validators, plus the mortality/prevalence cross-check.

    SVI shares two of its sixteen variables with our barrier layer (uninsured,
    no-vehicle), so only themes 2 and 3 are clean tests. That caveat travels with
    the numbers rather than living only in prose.
    """
    from scipy.stats import spearmanr
    v = {}

    # mortality vs PLACES prevalence, computed by the same function that the
    # standalone validator prints, so the site and the console cannot diverge.
    if mort is not None and places is not None:
        from pipelines.validate_mortality_places import correlate_mortality_prevalence
        rows = [
            {"measure": r["measure"], "spearman": _r(r["spearman"], 3),
             "p": f"{r['p']:.2e}", "n": r["n"]}
            for r in correlate_mortality_prevalence(mort, places)
            if r["n"] > 30
        ]
        v["mortality_vs_prevalence"] = {
            "rows": rows,
            "note": ("Different agencies, different source data. Agreement is "
                     "evidence the mortality surface is signal. The ordering is "
                     "epidemiologically right: COPD and heart disease track "
                     "mortality harder than diabetes, which is more survivable "
                     "with management."),
        }

    # composite vs SVI
    svi_path = data_root / "CALIFORNIA_ZCTA.csv"
    if comp is not None and svi_path.exists():
        try:
            from pipelines.validate_composite_svi import load_svi_zcta, THEMES
            svi = load_svi_zcta(str(svi_path))
            m = comp.merge(svi, on="geo_id", how="left")
            m = m[~m["low_reliability"] & m["score_equal"].notna()]
            rows = []
            for col, (label, independence) in THEMES.items():
                sub = m[[col, "score_equal"]].dropna()
                if len(sub) > 30:
                    rho, p = spearmanr(sub["score_equal"], sub[col])
                    rows.append({"theme": label, "spearman": _r(rho, 3),
                                 "p": f"{p:.2e}", "independence": independence})
            v["composite_vs_svi"] = {
                "rows": rows, "n": int(len(m)),
                "note": ("SVI includes uninsured and no-vehicle among its "
                         "sixteen variables, which are also two of our barrier "
                         "indicators. Only the themes marked INDEPENDENT are "
                         "clean tests."),
            }
        except Exception as e:
            v["composite_vs_svi"] = {"error": str(e)}

    hpsa_path = data_root / "HPSA_DASHBOARD.csv"
    if names is not None and comp is not None and hpsa_path.exists():
        from pipelines.validate_composite_hpsa import compare_composite_to_hpsa
        r = compare_composite_to_hpsa(comp, names, str(hpsa_path))
        r["note"] = (
            "This test used to report inconclusive, and the reason was the "
            "question rather than the answer. Every one of California's 58 "
            "counties carries a designated primary care HPSA, so asking "
            "whether a county has one could not discriminate. But HRSA "
            "designates three different things and only Geographic Area is a "
            "claim about a place: the other two mark a subgroup or a single "
            "site, so a wealthy county with a correctional-facility HPSA "
            "scored high while saying nothing about whether the county is "
            "underserved. Restricted to area designations the variable splits "
            "26 counties from 32 and discriminates cleanly."
        )
        r["severity_note"] = (
            "The severity test is a genuine null: among designated counties "
            "our composite does not track HRSA's score. We agree with the "
            "federal government about WHICH counties are short of care and "
            "not about HOW short. That is unsurprising at 26 points with a "
            "score capped at 25, and it is reported rather than dropped."
        )
        v["composite_vs_hpsa"] = r
    else:
        v["composite_vs_hpsa"] = {
            "error": "HPSA_DASHBOARD.csv or the names table is missing",
        }
    return v


# ------------------------------------------------------------ uncertainty ---

def build_uncertainty(unc):
    if unc is None:
        return {}
    rel = unc[~unc["low_reliability"] & unc["rank_median"].notna()].copy()
    rel["popq"] = pd.qcut(rel["population"], 4,
                          labels=["smallest", "small", "large", "largest"])
    by_pop = [
        {"quartile": str(q),
         "mean_width": _r(g["rank_width"].mean(), 0),
         "median_width": _r(g["rank_width"].median(), 0),
         "n": int(len(g))}
        for q, g in rel.groupby("popq", observed=True)
    ]

    small = rel[rel["population"] < 6000]
    large = rel[rel["population"] >= 6000]

    def share(g):
        return {"n": int(len(g)),
                "n_reliably_worst": int((g["prob_worst_decile"] >= 0.8).sum()),
                "share": _r((g["prob_worst_decile"] >= 0.8).mean(), 4)}

    out = {
        "width_by_population_quartile": by_pop,
        "rural_finding": {"small_under_6k": share(small),
                          "large_6k_plus": share(large)},
        "propagated": [
            "Poisson sampling variation in death counts",
            "Suppression interval on imputed death cells (1-10 per cell)",
            "Catchment size for the accessibility layer "
            "(lognormal around a 25.5-minute drive)",
            "Weight-scheme choice (Dirichlet around the base scheme)",
            "PLACES model credible intervals on chronic-disease prevalence",
            "ACS margins of error on the uninsured and no-vehicle shares",
            "ACS margins of error on the age-standardisation denominators",
        ],
        "not_propagated": [
            "ZIP-to-tract allocation uncertainty",
        ],
        "note": ("Intervals are a lower bound on total uncertainty. Straight-line "
                 "distance used to head the second list and no longer appears on "
                 "it: accessibility is now measured over road drive times, which "
                 "removes that error rather than widening around it. A bias is "
                 "not a variance, and resampling could never have fixed it."),
    }

    sweep = SILVER / "supply_sensitivity.json"
    if sweep.exists():
        out["catchment_sensitivity"] = json.loads(sweep.read_text())
    return out


# -------------------------------------------------------------- rankings ---

def attach_names(df, names):
    """
    Left-join the human label onto a frame keyed on geo_id.

    Left, never inner: a ZCTA with no name is still a ZCTA, and dropping it
    here would silently shrink a ranking table because of a geography lookup.
    """
    if names is None or df is None or not len(df):
        return df
    return df.merge(names[["geo_id", "label", "county"]], on="geo_id", how="left")


def build_hotspots(hot, comp, unc=None, names=None):
    """
    Spatial clustering, reported with the caveat that makes it honest.

    Gi* tests against complete spatial randomness. Almost every geographic
    variable is spatially autocorrelated, so "is there clustering" was nearly
    certain to come back yes. What the test establishes is where the clusters
    are and how intense, not that they exist at all.
    """
    if hot is None:
        return {}
    HOT, COLD, NONE = "hot", "cold", "none"

    # A hotspot table written by an older version of the pipeline will not have
    # the consensus column. Say so and skip, rather than aborting the whole
    # export over one optional input: the other four files are still correct.
    required = {"consensus", "cluster", "geo_id"}
    missing = required - set(hot.columns)
    if missing:
        return {"error": f"zcta_hotspots.parquet is missing {sorted(missing)}; "
                         "rerun `make hotspots` to rebuild it"}
    ks = sorted(int(c.split("_")[-1]) for c in hot.columns
                if c.startswith("gi_star_"))

    def region_counts(frame):
        """
        Where the clusters are, by county.

        This used to report three-digit ZIP prefixes — "922xx, 935xx" — which
        is not a place anybody can locate, act on, or check. The clusters are
        the most geographic finding in the project and they were the least
        legible thing on the page.
        """
        if not len(frame):
            return []
        if names is not None:
            j = frame.merge(names[["geo_id", "county"]], on="geo_id", how="left")
            c = j["county"].dropna().value_counts().head(10)
            return [{"region": str(k), "n": int(v)} for k, v in c.items()]
        # No names table: say so rather than quietly emitting ZIP prefixes that
        # look like an intended answer.
        p = frame["geo_id"].astype(str).str[:3].value_counts().head(10)
        return [{"region": f"{k}xx (no names table)", "n": int(v)} for k, v in p.items()]

    con_hot = hot[hot["consensus"] == HOT]
    con_cold = hot[hot["consensus"] == COLD]

    out = {
        "neighbourhood_sizes": ks,
        "single_k": {
            "k": ks[len(ks) // 2] if ks else None,
            "hot": int((hot["cluster"] == HOT).sum()),
            "cold": int((hot["cluster"] == COLD).sum()),
        },
        "consensus": {
            "hot": int(len(con_hot)),
            "cold": int(len(con_cold)),
            "none": int((hot["consensus"] == NONE).sum()),
        },
        "hot_by_region": region_counts(con_hot),
        "note": ("A cluster is only reported when every neighbourhood size "
                 "tested agrees. Which places are hot proved stable; how many "
                 "did not, so the count at any single setting would overstate "
                 "the precision available."),
        "caveat": ("Gi* tests against complete spatial randomness, and nearly "
                   "every geographic variable is spatially autocorrelated. The "
                   "result establishes where clustering is and how intense, "
                   "not that clustering exists."),
    }

    # Two routes to "this place has a problem": the area's own rank interval,
    # and whether its neighbourhood is collectively extreme. Where they diverge
    # is the point of running both. The rank map's worst areas are almost all
    # tiny; the cluster test surfaces mid-ranked towns of tens of thousands
    # sitting inside badly served regions, which a rank map structurally cannot
    # see.
    if unc is not None and len(con_hot):
        u = unc[["geo_id", "prob_worst_decile", "rank_median", "population"]]
        j = con_hot.merge(u, on="geo_id", how="left", suffixes=("", "_u"))
        # One definition, shared with the summary. See reliably_worst().
        reliable = reliably_worst(unc)
        in_both = j["geo_id"].astype(str).isin(reliable)
        both = int(in_both.sum())
        out["cross_method"] = {
            "reliably_worst_decile": len(reliable),
            "consensus_hot": int(len(con_hot)),
            "both": both,
            "clustered_only": int(len(con_hot)) - both,
        }
        only = attach_names(j[~in_both].nlargest(6, "gi_star"), names)
        pop_col = "population_u" if "population_u" in only else "population"
        out["clustered_not_extreme"] = [
            {"geo_id": str(r["geo_id"]),
             "label": None if pd.isna(r.get("label")) else str(r["label"]),
             "gi_star": _r(r["gi_star"], 2),
             "rank_median": None if pd.isna(r["rank_median"]) else int(r["rank_median"]),
             "population": None if pd.isna(r[pop_col]) else int(r[pop_col])}
            for _, r in only.iterrows()
        ]

    if comp is not None and len(con_hot):
        m = con_hot.merge(comp[["geo_id", "low_reliability"]], on="geo_id",
                          how="left", suffixes=("", "_c"))
        col = "low_reliability_c" if "low_reliability_c" in m else "low_reliability"
        if col in m:
            out["low_reliability_share"] = {
                "all_areas": _r(comp["low_reliability"].mean(), 4),
                "hot_spots": _r(m[col].mean(), 4),
            }
    return out


def build_search_index(names, unc):
    """
    Every named area, for the map's search box.

    Compact on purpose: pairs rather than objects, because this file is loaded
    by the map page itself and 1,389 objects with four keys each is several
    times the size of 1,389 two-element arrays for exactly the same content.

    Only the label ships. Everything the selected-area panel shows already
    lives in the vector tiles, so duplicating it here would mean two copies of
    the same numbers that could disagree after a partial rebuild. Search finds
    the geo_id; the tile supplies the facts.
    """
    if names is None:
        return {}
    df = names[["geo_id", "label"]].copy()
    if unc is not None and "rank_median" in unc:
        # Rank orders the results, so a search for "Los Angeles" leads with the
        # worst-served match rather than the lowest ZIP code.
        df = df.merge(unc[["geo_id", "rank_median"]], on="geo_id", how="left")
        df = df.sort_values("rank_median", na_position="last")
    return {
        "generated": build_date(),
        "areas": [[str(r.geo_id), str(r.label)] for r in df.itertuples()],
    }


def build_rankings(unc, comp, supply, places, barriers, mort, names=None, n=25):
    if unc is None:
        return {}
    df = unc.copy()
    for src, cols in [(supply, ["access_primary_care", "access_safety_net"]),
                      (places, ["copd_pct", "diabetes_pct"]),
                      (barriers, ["uninsured_pct", "no_vehicle_pct"]),
                      (mort, ["asmr_per_100k"])]:
        if src is not None:
            have = [c for c in cols if c in src.columns]
            df = df.merge(src[["geo_id"] + have], on="geo_id", how="left")

    keep = ["geo_id", "rank_median", "rank_p05", "rank_p95", "rank_width",
            "prob_worst_decile", "population", "asmr_per_100k",
            "access_primary_care", "uninsured_pct", "no_vehicle_pct"]
    keep = [c for c in keep if c in df.columns]

    # Before `rel` is sliced, not after: every subset below is taken from `df`,
    # so a column added afterwards never reaches them.
    has_label = names is not None
    if has_label:
        df = df.merge(names[["geo_id", "label", "county"]], on="geo_id", how="left")

    rel = df[~df["low_reliability"] & df["rank_median"].notna()]

    def rows(frame):
        cols = keep + (["label", "county"] if has_label else [])
        out = []
        for _, r in frame[cols].iterrows():
            d = {}
            for c in cols:
                val = r[c]
                if c in ("geo_id", "label", "county"):
                    d[c] = None if pd.isna(val) else str(val)
                elif c in ("access_primary_care", "access_safety_net"):
                    d[c] = _r(val * 1e5, 1) if pd.notna(val) else None
                elif c.startswith("rank") or c == "population":
                    d[c] = None if pd.isna(val) else int(val)
                else:
                    d[c] = _r(val, 2)
            out.append(d)
        return out

    return {
        "most_underserved": rows(rel.nsmallest(n, "rank_median")),
        "least_underserved": rows(rel.nlargest(10, "rank_median")),
        "widest_intervals": rows(rel.nlargest(10, "rank_width")),
    }


# ----------------------------------------------------------------- table ---

#: Columns of the public CSV, in this order. Anything not in this list is not
#: published, however useful it looks: the file is a contract, and adding a
#: column is a decision rather than a side effect of a merge.
TABLE_COLUMNS = [
    "geo_id", "label", "county", "population", "low_reliability",
    "rank_median", "rank_p05", "rank_p95", "rank_width", "prob_worst_decile",
    "rank_equal",
    "asmr_per_100k", "access_primary_care", "access_safety_net",
    "uninsured_pct", "no_vehicle_pct", "copd_pct", "diabetes_pct", "chd_pct",
    "cluster",
]

#: Columns the file is unusable without. The guard refuses to write if any is
#: absent, rather than shipping a table that silently lost its rank interval.
TABLE_REQUIRED = ["geo_id", "population", "rank_median", "rank_p05", "rank_p95",
                  "prob_worst_decile", "low_reliability"]


def _key(df):
    """geo_id as a five-digit string, whatever the parquet stored it as."""
    out = df.copy()
    out["geo_id"] = out["geo_id"].astype(str).str.zfill(5)
    return out


def build_table(comp, unc, supply, places, barriers, mort, hot, names) -> pd.DataFrame:
    """
    The full table, one row per ZCTA, for people who want the numbers rather
    than the map.

    The universe is the uncertainty table: every area the index scored, plus
    the ones it deliberately did not (too few residents or deaths), which are
    carried with their rank fields empty so a reader can tell "not scored" from
    "not in California". The source→column map mirrors run_tiles.py, and the
    rounding is the tiles' rounding, so the CSV and the map cannot disagree
    about any figure a reader compares between them.
    """
    if unc is None:
        raise ValueError("build_table needs the uncertainty table")
    df = _key(unc)[["geo_id"]].drop_duplicates()

    for src, cols in [
        (names, ["label", "county"]),
        (comp, ["population", "low_reliability", "rank_equal"]),
        (unc, ["rank_median", "rank_p05", "rank_p95", "rank_width",
               "prob_worst_decile"]),
        (mort, ["asmr_per_100k"]),
        (supply, ["access_primary_care", "access_safety_net"]),
        (barriers, ["uninsured_pct", "no_vehicle_pct"]),
        (places, ["copd_pct", "diabetes_pct", "chd_pct"]),
        # The consensus label is the one the map draws and the one the
        # analysis page counts. Published as `cluster` because that is what a
        # reader would call it.
        (hot, ["consensus"]),
    ]:
        if src is None:
            continue
        have = [c for c in cols if c in src.columns]
        if not have:
            continue
        s = _key(src)[["geo_id"] + have].drop_duplicates("geo_id")
        df = df.merge(s, on="geo_id", how="left")

    if "consensus" in df.columns:
        df = df.rename(columns={"consensus": "cluster"})

    # Access is a per-person ratio in gold; per 100,000 is the readable unit
    # and the one the site prints.
    for c in ["access_primary_care", "access_safety_net"]:
        if c in df.columns:
            df[c] = df[c] * 1e5

    rounding = {
        "prob_worst_decile": 3,
        "asmr_per_100k": 1, "access_primary_care": 1, "access_safety_net": 2,
        "uninsured_pct": 1, "no_vehicle_pct": 1,
        "copd_pct": 1, "diabetes_pct": 1, "chd_pct": 1,
    }
    for c, nd in rounding.items():
        if c in df.columns:
            df[c] = df[c].astype(float).round(nd)
    for c in ["rank_equal", "rank_median", "rank_p05", "rank_p95",
              "rank_width", "population"]:
        if c in df.columns:
            df[c] = df[c].round(0).astype("Int64")
    if "low_reliability" in df.columns:
        df["low_reliability"] = df["low_reliability"].fillna(True).astype(bool)

    df = df[[c for c in TABLE_COLUMNS if c in df.columns]]
    # Worst-served first, unscored areas last, ties by ZIP so the order is
    # stable across runs.
    return (df.sort_values(["rank_median", "geo_id"], na_position="last")
              .reset_index(drop=True))


def check_table(df: pd.DataFrame, n_expected: int) -> None:
    """
    Refuse to write a table that is not the table.

    Same rule as every gold writer: the failure this prevents is a file that
    looks right and is wrong — a merge that duplicated rows, a rename that
    dropped the interval, a probability that is not one.
    """
    missing = [c for c in TABLE_REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"table is missing required columns: {missing}")
    if len(df) != n_expected:
        raise ValueError(f"table has {len(df)} rows, expected {n_expected}")
    if df["geo_id"].duplicated().any():
        dup = df.loc[df["geo_id"].duplicated(), "geo_id"].tolist()[:5]
        raise ValueError(f"duplicate geo_id in table: {dup}")
    if not df["geo_id"].str.fullmatch(r"\d{5}").all():
        raise ValueError("geo_id must be five digits")
    p = df["prob_worst_decile"].dropna()
    if ((p < 0) | (p > 1)).any():
        raise ValueError("prob_worst_decile outside [0, 1]")
    scored = df["rank_median"].notna()
    if scored.any():
        r = df.loc[scored, ["rank_p05", "rank_median", "rank_p95"]].astype(float)
        if (r["rank_p05"] > r["rank_median"]).any() or (r["rank_median"] > r["rank_p95"]).any():
            raise ValueError("rank interval is not ordered p05 <= median <= p95")
        if (r["rank_p05"] < 1).any() or (r["rank_p95"] > n_expected).any():
            raise ValueError("rank outside [1, n]")


# ------------------------------------------------------------------ main ---

def main() -> int:
    # Lazy on purpose, and it is not the exception it looks like. This step
    # creates no gold table: it reads tables that were already validated under
    # strict on the way in, and writes JSON. The only schemas it could trip are
    # the bronze ones re-read by the SVI validator, where a halt would cost the
    # other five exports over one optional input.
    os.environ.setdefault("MEDIVU_VALIDATE", "lazy")
    data_root = Path(os.environ.get("MEDIVU_DATA",
                                    Path.home() / "Downloads" / "datasets"))

    comp = read_gold("zcta_composite.parquet")
    unc = read_gold("zcta_composite_uncertainty_full.parquet")
    supply = read_gold("zcta_supply.parquet")
    places = read_gold("zcta_places.parquet")
    barriers = read_gold("zcta_barriers.parquet")
    mort = read_gold("zcta_mortality.parquet")
    hot = read_gold("zcta_hotspots.parquet")
    names = read_gold("zcta_names.parquet")
    if names is None:
        print("note: no zcta_names.parquet; run `make placenames` for town and "
              "county labels")

    missing = [n for n, d in [("composite", comp), ("uncertainty", unc)]
               if d is None]
    if missing:
        print(f"missing required gold tables: {missing}")
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "summary.json": build_summary(comp, unc, supply, places, barriers, mort),
        "weights.json": build_weights(comp),
        "validation.json": build_validation(comp, mort, places, data_root,
                                            names=names),
        "uncertainty.json": build_uncertainty(unc),
        "rankings.json": build_rankings(unc, comp, supply, places, barriers,
                                        mort, names=names),
        "hotspots.json": build_hotspots(hot, comp, unc, names=names),
        "places.json": build_search_index(names, unc),
    }
    # Indented for the files a person reads while checking a figure against the
    # site. places.json is a 1,395-row index nobody reads by eye, and the
    # indentation was 40% of its bytes on a file the map page downloads.
    for name, payload in files.items():
        p = OUT / name
        compact = name == "places.json"
        p.write_text(json.dumps(payload, indent=None if compact else 2,
                                separators=(",", ":") if compact else None))
        print(f"wrote {p.relative_to(ROOT)}  ({p.stat().st_size / 1024:.1f} KB)")

    # The public CSV. Guarded before it is written, like every gold table.
    table = build_table(comp, unc, supply, places, barriers, mort, hot, names)
    check_table(table, n_expected=unc["geo_id"].nunique())
    csv_path = OUT / "medivu_zcta.csv"
    table.to_csv(csv_path, index=False, lineterminator="\n")
    print(f"wrote {csv_path.relative_to(ROOT)}  ({csv_path.stat().st_size / 1024:.1f} KB, "
          f"{len(table)} rows, {len(table.columns)} columns)")

    print("\nspot checks:")
    s = files["summary.json"]
    print(f"  ZCTAs {s.get('n_zcta')}, reliably worst decile "
          f"{s.get('n_reliably_worst_decile')}, median ASMR {s.get('asmr_median')}")
    ru = files["uncertainty.json"].get("rural_finding", {})
    if ru:
        a, b = ru["small_under_6k"], ru["large_6k_plus"]
        ratio = (a["share"] / b["share"]) if b["share"] else None
        print(f"  rural enrichment {a['share']:.1%} vs {b['share']:.1%}"
              + (f" = {ratio:.1f}x" if ratio else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
