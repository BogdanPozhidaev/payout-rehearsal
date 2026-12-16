import pandas as pd
import pytest

from payout_rehearsal.data.cohort import read, synthetic, validate


@pytest.mark.parametrize("fmt", ["csv", "json", "xlsx", "parquet"])
def test_round_trip(tmp_path, fmt):
    frame = synthetic(32)
    frame.loc[0, "intent_id"] = "000123"
    frame.loc[0, ["resolved_at", "net_paid_minor"]] = [None, None]
    path = tmp_path / ("sample." + fmt)
    if fmt == "json":
        frame.to_json(path, orient="records")
    else:
        getattr(frame, "to_excel" if fmt == "xlsx" else "to_" + fmt)(path, index=False)
    pd.testing.assert_frame_equal(read(path).rows, validate(frame).rows)


@pytest.mark.parametrize("column,value", [
    ("amount_minor", "1.5"), ("net_paid_minor", "-1"), ("currency", "rub"),
    ("amount_minor", "9223372036854775808"), ("intent_id", ""), ("decision_at", "2026-01-01"),
    ("resolved_at", "2025-01-01T00:00:00Z"), ("resolved_at", None),
])
def test_bad_row(column, value):
    frame = synthetic(12).astype(object)
    frame.loc[0, column] = value
    with pytest.raises(ValueError):
        validate(frame)


def test_redelivery():
    df = synthetic(100)
    pd.testing.assert_frame_equal(df, synthetic(100))
    assert validate(pd.concat([df, df])).redeliveries == 100
    with pytest.raises(ValueError, match="conflicting"):
        validate(pd.concat([df, df.assign(provider="other")]))
