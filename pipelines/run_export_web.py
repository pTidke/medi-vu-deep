"""
Export every number the website quotes, as JSON.

    python pipelines/run_export_web.py

Writes web/public/data/{summary,weights,validation,uncertainty,rankings}.json.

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


# ---------------------------------------------------------------- summary ---

def build_summary(comp, unc, supply, places, barriers, mort):
    rel = comp[~comp["low_reliability"]] if comp is not None else None
    s = {
        "generated": date.today().isoformat(),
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
        s["n_reliably_worst_decile"] = int((u["prob_worst_decile"] >= 0.8).sum())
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

def build_validation(comp, mort, places, data_root):
    """
    The two external validators, plus the mortality/prevalence cross-check.

    SVI shares two of its sixteen variables with our barrier layer (uninsured,
    no-vehicle), so only themes 2 and 3 are clean tests. That caveat travels with
    the numbers rather than living only in prose.
    """
    from scipy.stats import spearmanr
    v = {}

    # mortality vs PLACES prevalence
    if mort is not None and places is not None:
        m = mort.merge(places, on="geo_id", how="inner")
        m = m[~m["low_reliability"]] if "low_reliability" in m else m
        rows = []
        for col, label in [("diabetes_pct", "diabetes"),
                           ("chd_pct", "coronary heart disease"),
                           ("copd_pct", "COPD")]:
            sub = m[["asmr_per_100k", col]].dropna()
            if len(sub) > 30:
                rho, p = spearmanr(sub["asmr_per_100k"], sub[col])
                rows.append({"measure": label, "spearman": _r(rho, 3),
                             "p": f"{p:.2e}", "n": int(len(sub))})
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

    v["composite_vs_hpsa"] = {
        "result": "inconclusive",
        "note": ("Every one of California's 58 counties carries a designated "
                 "primary care HPSA, so at county grain the variable cannot "
                 "discriminate. HPSA also measures provider supply, which this "
                 "index only gained late. A sharper test needs the tract-level "
                 "HRSA shapefile. Reported because a null result you explain is "
                 "worth more than a validation you quietly omit."),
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
            "Catchment size for the accessibility layer (lognormal around 15km)",
            "Weight-scheme choice (Dirichlet around the base scheme)",
        ],
        "not_propagated": [
            "ACS margins of error",
            "PLACES model confidence intervals",
            "ZIP-to-tract allocation uncertainty",
            "Systematic error from using straight-line distance for travel time",
        ],
        "note": ("Intervals are a lower bound on total uncertainty. The last "
                 "item is systematic rather than random and cannot be fixed by "
                 "resampling; only drive-time routing addresses it."),
    }

    sweep = SILVER / "supply_sensitivity.json"
    if sweep.exists():
        out["catchment_sensitivity"] = json.loads(sweep.read_text())
    return out


# -------------------------------------------------------------- rankings ---

def build_rankings(unc, comp, supply, places, barriers, mort, n=25):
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

    rel = df[~df["low_reliability"] & df["rank_median"].notna()]

    def rows(frame):
        out = []
        for _, r in frame[keep].iterrows():
            d = {}
            for c in keep:
                val = r[c]
                if c == "geo_id":
                    d[c] = str(val)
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


# ------------------------------------------------------------------ main ---

def main() -> int:
    os.environ.setdefault("MEDIVU_VALIDATE", "lazy")
    data_root = Path(os.environ.get("MEDIVU_DATA",
                                    Path.home() / "Downloads" / "datasets"))

    comp = read_gold("zcta_composite.parquet")
    unc = read_gold("zcta_composite_uncertainty_full.parquet")
    supply = read_gold("zcta_supply.parquet")
    places = read_gold("zcta_places.parquet")
    barriers = read_gold("zcta_barriers.parquet")
    mort = read_gold("zcta_mortality.parquet")

    missing = [n for n, d in [("composite", comp), ("uncertainty", unc)]
               if d is None]
    if missing:
        print(f"missing required gold tables: {missing}")
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "summary.json": build_summary(comp, unc, supply, places, barriers, mort),
        "weights.json": build_weights(comp),
        "validation.json": build_validation(comp, mort, places, data_root),
        "uncertainty.json": build_uncertainty(unc),
        "rankings.json": build_rankings(unc, comp, supply, places, barriers, mort),
    }
    for name, payload in files.items():
        p = OUT / name
        p.write_text(json.dumps(payload, indent=2))
        print(f"wrote {p.relative_to(ROOT)}  ({p.stat().st_size / 1024:.1f} KB)")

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
