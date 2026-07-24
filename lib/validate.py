"""
Contract enforcement wrapper. One entry point, two modes.

Mode is read from MEDIVU_VALIDATE:
  "strict" (default in CI)  -> raise SchemaError on first violation, halt
  "lazy"   (exploration)    -> collect all failures, log them, return the frame,
                               and write a failure report to data/_validation/

Set MEDIVU_VALIDATE=lazy in your notebook/shell; CI leaves it unset (strict).

Every layer boundary calls validate(df, schema, layer, source). The layer/source
labels go into the report so a failure tells you exactly which model produced it.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pandera.errors import SchemaError, SchemaErrors

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "data" / "_validation"


def _mode() -> str:
    return os.environ.get("MEDIVU_VALIDATE", "strict").lower()


def validate(df: pd.DataFrame, schema, *, layer: str, source: str) -> pd.DataFrame:
    """
    Validate df against a Pandera schema at a named layer boundary.

    strict: schema.validate(df, lazy=False) -> raises on first error.
    lazy:   schema.validate(df, lazy=True)  -> gathers all errors, writes a
            report, and returns df so exploration continues.
    """
    mode = _mode()
    if mode == "strict":
        return schema.validate(df, lazy=False)

    # lazy
    try:
        return schema.validate(df, lazy=True)
    except (SchemaErrors, SchemaError) as e:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        report = REPORT_DIR / f"{layer}_{source}_{stamp}.json"

        # SchemaErrors (lazy) exposes .failure_cases as a DataFrame;
        # SchemaError (single) exposes .failure_cases too in recent pandera.
        cases = getattr(e, "failure_cases", None)
        payload = {
            "layer": layer,
            "source": source,
            "mode": mode,
            "n_failures": int(len(cases)) if cases is not None else None,
            "failure_cases": (cases.to_dict("records")
                              if isinstance(cases, pd.DataFrame) else str(e)),
        }
        report.write_text(json.dumps(payload, indent=2, default=str))
        print(f"[validate:lazy] {layer}/{source}: "
              f"{payload['n_failures']} failing cases -> {report}")
        return df