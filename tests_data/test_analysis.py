import pandas as pd
from payout_rehearsal.data.analysis import features, labels, summary
from payout_rehearsal.data.cohort import synthetic, validate


def test_history_and_future():
    df = synthetic(4).assign(merchant_id="m", currency="RUB")
    df.loc[1, "decision_at"] = df.loc[0, "decision_at"]
    df.loc[3, "currency"] = "EUR"
    x = features(validate(df))
    assert x.prior_timeouts.tolist() == [0, 0, 2, 0]
    pd.testing.assert_frame_equal(x, features(validate(df.assign(net_paid_minor=None, resolved_at=None))))
    assert {"resolved_at", "net_paid_minor", "overpaid"}.isdisjoint(x.columns)


def test_separate_currencies_and_unknowns():
    df = synthetic(3).assign(provider="a", currency=["RUB", "RUB", "EUR"], amount_minor=1,
                             net_paid_minor=[2**63 - 1, 2**63 - 1, None],
                             resolved_at=["2026-02-01T00:00:00Z"] * 2 + [None])
    df["net_paid_minor"] = pd.Series([2**63 - 1, 2**63 - 1, None], dtype=object)
    cohort = validate(df)
    stats = summary(cohort).set_index("currency")
    assert stats.loc["RUB", "excess_minor"] == 2 * (2**63 - 2)
    assert stats.loc["RUB", "rate"] == 1
    assert pd.isna(stats.loc["EUR", "rate"])
    assert pd.isna(labels(cohort).overpaid.iloc[-1])
