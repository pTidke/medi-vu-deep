"""
Bronze landing: copy each manifest source into data/bronze/<key>/ and record a
sha256 + row/byte count in a sidecar. Immutable, reproducible, diffable.

Run:  python pipelines/ingest/land_bronze.py --uploads /path/to/downloaded/files

This does not download the url-fetch sources for you (that keeps the run
offline and deterministic once files are in hand); point --uploads at the folder
where you saved everything. url/api sources are noted in the manifest for the
fetch step you run separately.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BRONZE = ROOT / "data" / "bronze"
MANIFEST = ROOT / "config" / "sources.yaml"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_sources(manifest: dict):
    for section, entries in manifest.items():
        for key, spec in entries.items():
            yield section, key, spec


def land_one(key: str, spec: dict, uploads: Path) -> dict | None:
    fname = spec.get("file")
    if not fname:
        return None  # api sources have no file
    src = uploads / fname
    if not src.exists():
        return {"key": key, "status": "MISSING", "expected": str(src)}

    dest_dir = BRONZE / key
    dest_dir.mkdir(parents=True, exist_ok=True)

    if src.is_dir():
        dest = dest_dir / src.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
        digest = "dir"
        size = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    else:
        dest = dest_dir / src.name
        shutil.copy2(src, dest)
        digest = sha256(dest)
        size = dest.stat().st_size

    meta = {
        "key": key,
        "status": "OK",
        "file": src.name,
        "sha256": digest,
        "bytes": size,
        "landed_at": datetime.now(timezone.utc).isoformat(),
        "grain": spec.get("grain"),
        "license": spec.get("license"),
    }
    (dest_dir / "_meta.json").write_text(json.dumps(meta, indent=2))
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uploads", required=True, type=Path)
    args = ap.parse_args()

    manifest = yaml.safe_load(MANIFEST.read_text())
    results = []
    for _section, key, spec in iter_sources(manifest):
        if spec.get("fetch") == "api":
            continue
        r = land_one(key, spec, args.uploads)
        if r:
            results.append(r)

    ok = [r for r in results if r["status"] == "OK"]
    missing = [r for r in results if r["status"] == "MISSING"]
    print(f"landed {len(ok)} sources, {len(missing)} missing")
    for m in missing:
        print(f"  MISSING {m['key']}: expected {m['expected']}")


if __name__ == "__main__":
    main()
