"""Build a reproducible offline dataset without starting the payment engine."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from payout_rehearsal.data.analysis import features, labels, summary
from payout_rehearsal.data.cohort import read, synthetic
from payout_rehearsal.data.postgres import save


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path)
    source.add_argument("--rows", type=int)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--postgres", action="store_true")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new output directory")
    dsn = os.getenv("RESEARCH_DSN")
    if args.postgres and not dsn:
        parser.error("set RESEARCH_DSN for --postgres")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent) as tmp:
        folder = Path(tmp) / "snapshot"
        folder.mkdir()
        path = args.input
        if path is None:
            path = folder / "synthetic.parquet"
            synthetic(50000 if args.rows is None else args.rows, args.seed).to_parquet(path, index=False)
        start = perf_counter()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        cohort = read(path)
        loaded = perf_counter()
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("input changed during import")
        features(cohort).to_parquet(folder / "features.parquet", index=False)
        labels(cohort).to_parquet(folder / "labels.parquet", index=False)
        stats = summary(cohort)
        stats.to_csv(folder / "summary.csv", index=False)
        info = dict(schema=1, sha256=digest, rows=len(cohort.rows),
                    synthetic_seed=args.seed if args.input is None else None,
                    redeliveries=cohort.redeliveries,
                    pending=int(cohort.rows.resolved_at.isna().sum()))
        (folder / "manifest.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        done = perf_counter()
        if args.postgres and dsn:
            save(dsn, digest, cohort)
        folder.rename(args.out)
    print(stats.to_string(index=False))
    print(f"Import {loaded-start:.3f}s | analysis and export {done-loaded:.3f}s")


if __name__ == "__main__":
    main()
