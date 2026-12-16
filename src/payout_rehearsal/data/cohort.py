"""One row per payout intent at its first ambiguous timeout."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

DECISION = ["intent_id", "merchant_id", "provider", "currency", "amount_minor",
            "decision_at", "attempts", "latency_ms"]
OUTCOME = ["resolved_at", "net_paid_minor"]
COLUMNS = DECISION + OUTCOME


@dataclass(frozen=True)
class Cohort:
    rows: pd.DataFrame
    redeliveries: int


def synthetic(size: int, seed: int = 42) -> pd.DataFrame:
    if size < 1:
        raise ValueError("size must be positive")
    rng = np.random.default_rng(seed)
    times = pd.Timestamp("2026-01-01", tz="UTC") + pd.to_timedelta(
        np.sort(rng.integers(0, 30 * 86400, size)), unit="s")
    provider = rng.choice(["north", "south"], size, p=[.7, .3])
    incident = (provider == "south") & (times.day == 17)
    latency = rng.integers(1000, 6000, size) + 6000 * incident
    attempts = 1 + rng.binomial(2, .08 + .32 * incident, size)
    amount = np.clip(rng.lognormal(11, 1.2, size), 100, 10000000).astype("int64")
    draw = rng.random(size)
    excess = draw < (.002 + .025 * (attempts - 1) + .09 * incident)
    paid = np.where(draw > .985, 0, amount * (1 + excess))
    resolved = times + pd.to_timedelta(rng.integers(1, 86401, size), unit="s")
    pending = resolved >= pd.Timestamp("2026-01-31", tz="UTC")
    return pd.DataFrame({
        "intent_id": [f"p{i:08}" for i in range(size)],
        "merchant_id": np.char.add("m", np.minimum(rng.zipf(1.5, size), 500).astype(str)),
        "provider": provider, "currency": rng.choice(["RUB", "EUR"], size, p=[.9, .1]),
        "amount_minor": amount, "decision_at": times.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "attempts": attempts, "latency_ms": latency,
        "resolved_at": resolved.strftime("%Y-%m-%dT%H:%M:%SZ").where(~pending, None),
        "net_paid_minor": pd.array(paid, dtype="Int64"),
    }).assign(net_paid_minor=lambda d: d.net_paid_minor.mask(pending))


def read(path: Path) -> Cohort:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        raw = pd.read_csv(path, dtype="string", keep_default_na=False)
    elif suffix == ".xlsx":
        raw = pd.read_excel(path, dtype="string", keep_default_na=False)
    elif suffix == ".json":
        records = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(records, list) or not all(
            isinstance(row, dict) and set(row) == set(COLUMNS) for row in records
        ):
            raise ValueError("expected an array of complete payout records")
        raw = pd.DataFrame(records, dtype=object)
    elif suffix == ".parquet":
        raw = pd.read_parquet(path, dtype_backend="pyarrow")
    else:
        raise ValueError("expected CSV, XLSX, JSON or Parquet")
    return validate(raw)


def validate(raw: pd.DataFrame) -> Cohort:
    if raw.empty or sorted(raw.columns) != sorted(COLUMNS):
        raise ValueError(f"expected nonempty table with columns {COLUMNS}")
    df = raw[COLUMNS].astype("string").replace("", pd.NA)
    for name in DECISION:
        if df[name].isna().any():
            raise ValueError(f"missing {name}")
    if (df.resolved_at.isna() != df.net_paid_minor.isna()).any():
        raise ValueError("incomplete outcome")
    for name in ["intent_id", "merchant_id", "provider"]:
        if not df[name].str.fullmatch(r"[a-zA-Z0-9._:-]{1,128}").all():
            raise ValueError(f"invalid {name}")
    if not df.currency.str.fullmatch("[A-Z]{3}").all():
        raise ValueError("invalid currency")
    for name in ["amount_minor", "attempts", "latency_ms", "net_paid_minor"]:
        if not df[name].dropna().str.fullmatch("[0-9]{1,19}").all():
            raise ValueError(f"invalid {name}")
        try:
            df[name] = df[name].astype("Int64")
        except (OverflowError, TypeError, ValueError) as exc:
            raise ValueError(f"out of range {name}") from exc
        if (df[name] < (0 if name == "net_paid_minor" else 1)).any():
            raise ValueError(f"invalid {name}")
    for name in ["decision_at", "resolved_at"]:
        if not df[name].dropna().str.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z").all():
            raise ValueError(f"invalid UTC {name}")
        df[name] = pd.to_datetime(df[name], utc=True, format="%Y-%m-%dT%H:%M:%SZ")
    if (df.resolved_at < df.decision_at).any():
        raise ValueError("outcome before decision")
    rows = df.drop_duplicates()
    if rows.intent_id.duplicated().any():
        raise ValueError("conflicting records for one intent_id")
    return Cohort(rows.sort_values(["decision_at", "intent_id"]).reset_index(drop=True),
                  len(raw) - len(rows))
