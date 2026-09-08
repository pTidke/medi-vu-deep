/**
 * Typed access to the pipeline's JSON exports.
 *
 * Nothing the site quotes is written by hand. These files come from
 * `pipelines/run_export_web.py`, so rerunning the pipeline updates every figure
 * on every page. A number typed into a component is a number that will be wrong
 * after the next run.
 *
 * Fields are optional throughout because the exporter omits anything it cannot
 * compute rather than guessing. A missing figure should render as a visible gap.
 */
import summary from '@/public/data/summary.json';
import weights from '@/public/data/weights.json';
import validation from '@/public/data/validation.json';
import uncertainty from '@/public/data/uncertainty.json';
import rankings from '@/public/data/rankings.json';
import hotspots from '@/public/data/hotspots.json';

/* ---- Site constants ------------------------------------------------------
   Not pipeline output, but shared by the footer, the map rail, the sitemap and
   the social-card metadata, so they live in one place rather than four. */

/** Canonical origin. One env var so a custom domain is a one-line change. */
export const SITE_URL =
  process.env.NEXT_PUBLIC_SITE_URL?.replace(/\/+$/, '') ?? 'https://medi-vu-deep.vercel.app';
export const REPO_URL = 'https://github.com/pTidke/medi-vu-deep';
export const ISSUES_URL = `${REPO_URL}/issues`;
export const CSV_PATH = '/data/medivu_zcta.csv';

/** The one sentence that names every source and its vintage. Printed in the
 *  map rail and the site footer, so a vintage can only ever be updated once. */
export const SOURCE_VINTAGES =
  'Deaths CDPH 2019–24 · Prevalence CDC PLACES 2025 · Population and coverage '
  + 'ACS 2020–24 · Providers NPPES · Clinic staffing HCAI 2024 · Boundaries and '
  + 'place names TIGER 2025. Access is driving time over the OpenStreetMap road '
  + 'network, routed with OSRM at free-flow speeds, so it knows no rush hour and '
  + 'no bus timetable.';

export interface Summary {
  generated?: string;
  n_zcta?: number;
  n_scored?: number;
  n_low_reliability?: number;
  population_covered?: number;
  asmr_median?: number;
  asmr_p25?: number;
  asmr_p75?: number;
  access_primary_care_median_per_100k?: number;
  access_safety_net_median_per_100k?: number;
  uninsured_median_pct?: number;
  no_vehicle_median_pct?: number;
  diabetes_pct_median?: number;
  chd_pct_median?: number;
  copd_pct_median?: number;
  n_reliably_worst_decile?: number;
  rank_width_median?: number;
}

export interface SchemeAgreement { a: string; b: string; spearman?: number; n?: number }
export interface Weights {
  expert_scheme?: Record<string, number>;
  direction?: Record<string, string>;
  priority_order?: string[];
  correlation_threshold?: number;
  scheme_agreement?: SchemeAgreement[];
}

export interface CorrRow { measure?: string; theme?: string; spearman?: number; p?: string; n?: number; independence?: string }
export interface Validation {
  mortality_vs_prevalence?: { rows: CorrRow[]; note: string };
  composite_vs_svi?: { rows?: CorrRow[]; n?: number; note?: string; error?: string };
  composite_vs_hpsa?: {
    grain?: string;
    designation_type?: string;
    n_counties?: number;
    n_designated?: number;
    discrimination?: {
      designated_median?: number;
      undesignated_median?: number;
      p?: string;
      agrees?: boolean;
    };
    severity?: { spearman?: number; p?: string; n?: number };
    note?: string;
    severity_note?: string;
    error?: string;
  };
}

export interface SweepRow { sigma: number; spearman?: number | null; n?: number; reference?: boolean }
export interface CatchmentSensitivity {
  travel_model?: 'drivetime' | 'haversine';
  unit?: string;
  reference_sigma?: number;
  base_sigma?: number;
  decay?: string;
  rows?: SweepRow[];
}

export interface WidthRow { quartile: string; mean_width?: number; median_width?: number; n?: number }
export interface RuralShare { n: number; n_reliably_worst: number; share: number }
export interface Uncertainty {
  width_by_population_quartile?: WidthRow[];
  rural_finding?: { small_under_6k: RuralShare; large_6k_plus: RuralShare };
  propagated?: string[];
  not_propagated?: string[];
  note?: string;
  catchment_sensitivity?: CatchmentSensitivity;
}

export interface RankRow {
  geo_id: string;
  /** Display label, e.g. "near Dorris, Siskiyou County". A LABEL, never a key:
   *  two ZCTAs in one town share it. geo_id remains the identity. */
  label?: string | null;
  county?: string | null;
  rank_median?: number | null;
  rank_p05?: number | null;
  rank_p95?: number | null;
  rank_width?: number | null;
  prob_worst_decile?: number | null;
  population?: number | null;
  asmr_per_100k?: number | null;
  access_primary_care?: number | null;
  uninsured_pct?: number | null;
  no_vehicle_pct?: number | null;
}
export interface Rankings {
  most_underserved?: RankRow[];
  least_underserved?: RankRow[];
  widest_intervals?: RankRow[];
}

/** Clusters counted by county. Was a three-digit ZIP prefix, which named
 *  nothing a reader could locate. */
export interface RegionCount { region: string; n: number }
export interface ClusteredArea {
  geo_id: string;
  label?: string | null;
  gi_star?: number | null;
  rank_median?: number | null;
  population?: number | null;
}
export interface Hotspots {
  neighbourhood_sizes?: number[];
  single_k?: { k?: number; hot?: number; cold?: number };
  consensus?: { hot?: number; cold?: number; none?: number };
  hot_by_region?: RegionCount[];
  cross_method?: {
    reliably_worst_decile?: number;
    consensus_hot?: number;
    both?: number;
    clustered_only?: number;
  };
  clustered_not_extreme?: ClusteredArea[];
  low_reliability_share?: { all_areas?: number; hot_spots?: number };
  note?: string;
  caveat?: string;
  error?: string;
}

export const SUMMARY = summary as Summary;
export const WEIGHTS = weights as Weights;
export const VALIDATION = validation as Validation;
export const UNCERTAINTY = uncertainty as Uncertainty;
export const RANKINGS = rankings as Rankings;
export const HOTSPOTS = hotspots as Hotspots;

/** Ratio behind the rural finding, computed rather than quoted. */
export function ruralEnrichment(): number | null {
  const r = UNCERTAINTY.rural_finding;
  if (!r || !r.large_6k_plus.share) return null;
  return r.small_under_6k.share / r.large_6k_plus.share;
}
