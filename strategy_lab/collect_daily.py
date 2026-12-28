"""Explicit command-line collection; never invoked by importing the module."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .ingest import collect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path, help="new local JSON file (will not overwrite)")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    snapshot = collect(manifest, started)
    snapshot["retrieval_finished_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(snapshot, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
        handle.write("\n")
    for instrument, info in snapshot["coverage"].items():
        print(instrument, info["status"], info["observed"], "/", info["expected"],
              "missing", len(info["missing"]), "duplicates", info["duplicates"], "errors", info["errors"])
    return 0 if snapshot["data_status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
