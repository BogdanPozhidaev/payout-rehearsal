import os
from uuid import uuid4

import psycopg
import pytest

from payout_rehearsal.data.cohort import synthetic, validate
from payout_rehearsal.data.postgres import save


@pytest.mark.skipif(not os.getenv("RESEARCH_TEST_DSN"), reason="requires disposable PostgreSQL")
def test_snapshot():
    dsn = os.environ["RESEARCH_TEST_DSN"]
    key = uuid4().hex
    df = synthetic(24)
    df.loc[0, ["resolved_at", "net_paid_minor"]] = [None, None]
    cohort = validate(df)
    save(dsn, key, cohort)
    save(dsn, key, cohort)
    with psycopg.connect(dsn) as conn:
        actual = conn.execute("""SELECT count(*), count(net_paid_minor), sum(amount_minor)
            FROM research_timeouts_v1 WHERE snapshot=%s""", (key,)).fetchone()
        assert actual == (len(df), df.net_paid_minor.count(), sum(map(int, df.amount_minor)))
        conn.execute("DELETE FROM research_timeouts_v1 WHERE snapshot=%s", (key,))
