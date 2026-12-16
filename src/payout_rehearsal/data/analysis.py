"""Offline indicators from upstream outcomes, independent of engine verdicts."""

import pandas as pd
from scipy.stats import binomtest

from .cohort import Cohort, DECISION


def features(cohort: Cohort) -> pd.DataFrame:
    df = cohort.rows[DECISION].copy()
    # Ignore every observation tied at this second, including the current row.
    keys = ["merchant_id", "currency"]
    n = df.groupby(keys).cumcount()
    df["prior_timeouts"] = n.groupby([df[k] for k in keys + ["decision_at"]]).transform("min")
    df["hour_utc"] = df.decision_at.dt.hour
    return df


def labels(cohort: Cohort) -> pd.DataFrame:
    df = cohort.rows
    return df[["intent_id", "resolved_at"]].assign(overpaid=df.net_paid_minor > df.amount_minor)


def summary(cohort: Cohort) -> pd.DataFrame:
    records = []
    for (provider, currency), group in cohort.rows.groupby(["provider", "currency"]):
        known = group.dropna(subset=["resolved_at"])
        n = len(known)
        extra = (known.net_paid_minor - known.amount_minor).clip(lower=0)
        hits = int((extra > 0).sum())
        interval = binomtest(hits, n).proportion_ci(method="wilson") if n else None
        records.append(dict(provider=provider, currency=currency, decisions=len(group),
                            pending=len(group) - n, resolved=n, overpaid=hits,
                            excess_minor=sum(map(int, extra)), rate=hits / n if n else None,
                            low95=interval.low if interval else None,
                            high95=interval.high if interval else None,
                            latency_p95_ms=group.latency_ms.quantile(.95)))
    return pd.DataFrame(records)
