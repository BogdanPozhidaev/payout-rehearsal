"""Atomic versioned snapshots in a dedicated research database."""

import pandas as pd
import psycopg

from .cohort import Cohort


def save(dsn: str, digest: str, cohort: Cohort) -> None:
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS research_timeouts_v1 (
                snapshot text NOT NULL, intent_id text NOT NULL,
                merchant_id text NOT NULL, provider text NOT NULL, currency text NOT NULL,
                amount_minor bigint NOT NULL CHECK (amount_minor > 0),
                decision_at timestamptz NOT NULL, attempts bigint NOT NULL,
                latency_ms bigint NOT NULL, resolved_at timestamptz, net_paid_minor bigint,
                CHECK ((resolved_at IS NULL) = (net_paid_minor IS NULL)),
                PRIMARY KEY (snapshot, intent_id)
            )
        """)
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (digest,))
        cur.execute("SELECT count(*) FROM research_timeouts_v1 WHERE snapshot=%s", (digest,))
        count = cur.fetchone()
        if count and count[0]:
            if count[0] != len(cohort.rows):
                raise ValueError("incomplete existing snapshot")
            return
        with cur.copy("""COPY research_timeouts_v1
            (snapshot,intent_id,merchant_id,provider,currency,amount_minor,decision_at,
             attempts,latency_ms,resolved_at,net_paid_minor) FROM STDIN""") as copy:
            for row in cohort.rows.itertuples(index=False, name=None):
                copy.write_row((digest, *(None if pd.isna(x) else str(x) for x in row)))
