# Delivery gates

| Milestone | What must be demonstrable |
| --- | --- |
| Design baseline (implemented) | Reviewed boundaries, formal Protobuf schema, dual-language code generation and an independent expected scenario |
| Local gRPC vertical slice (implemented) | Python launches Go, checks health, submits a typed request and publishes a complete result. Windows paths, deadlines and incompatible revisions are covered. |
| Replay and reconciliation (synthetic case implemented) | Faulty and corrected runs use the same starting state and upstream observations. Their divergence is reproduced, traced and reconciled to explicit expectations. |
| Browser report (implemented) | Run comparison, event timeline, drill-down to evidence and export reflect the same stored result. |
| Offline timeout analysis (implemented) | Validated exports feed a reproducible notebook with separate features, labels and optional PostgreSQL snapshots. |
| Pilot readiness | One customer flow has a documented adapter, approved data path, known limitations and repeatable acceptance criteria. |

ML matching is a later experiment. It requires independently labelled links and a temporal holdout. The metric is manual review saved at an agreed incorrect-link rate. Any accepted financial link remains explicit input to the Go engine.
