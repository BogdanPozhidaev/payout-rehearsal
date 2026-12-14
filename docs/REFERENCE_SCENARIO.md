# Reference case — late settlement after cutover

A synthetic merchant has an opening payable of RUB 1,200.00. The payout intent is `intent-001`. All times are UTC on 2026-01-15. Monetary amounts in the contract are integer minor units.

| Observed at | Evidence or decision |
| --- | --- |
| 09:59:54 | A payout for 120,000 minor units is dispatched to provider A as attempt A. |
| 09:59:56 | The client has a timeout. No negative settlement evidence is available. |
| 10:00:00 | Provider B becomes the default for new intents. Attempt A remains open. |
| 10:00:03 | The faulty candidate dispatches attempt B for the same intent. The corrected candidate waits. |
| 10:00:18 | Independent evidence confirms the original provider A settlement of 120,000. |
| 10:00:20 | The same notification is delivered again. Its identity and contents remain the same. |
| 10:00:25 | Only in the faulty simulation, independent evidence confirms a different transfer for attempt B. |
| 10:01:00 | Report cutoff. Both evidence streams cover the required observation window. |

## Independent expected result

| Outcome | Expected and corrected | Faulty |
| --- | ---: | ---: |
| Settled transfers for the intent | 1 | 2 |
| Confirmed gross seller payout | 120,000 | 240,000 |
| Excess payout | 0 | 120,000 |
| Seller payable after settlements under the demo chart | 0 | -120,000 |

The demo chart posts a debit to merchant payable and a credit to clearing cash for each independently confirmed settlement. Opening payable is the initial credit balance. The negative payable in the faulty run is the signed residual under this simplified chart. A production chart may classify overpayment as a receivable.

The duplicate notification has no independent financial effect. If confirmation for B is unavailable at the cutoff, the result must surface insufficient evidence and must not claim a confirmed excess payout. Injection of B's settlement belongs to the faulty simulation. It is not a shared external observation in the corrected run.
