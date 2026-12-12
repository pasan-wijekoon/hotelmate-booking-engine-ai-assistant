# ADR-003: Action gate

Status: Proposed

Decision:

- Callers name the object to act on. Approvals, amounts and recipients are read from records through `GateStore`.
- Refusal reasons `NOT_ALLOWED`, `STATE`, `DUPLICATE` and `DISABLED` are added to the DFD's `NO_APPROVAL`, `BUDGET` and `MODE`.
- Writes that must not repeat are claimed atomically. A claim is freed automatically only when nothing was sent (D-52).
- The Paid write is off by default until O-54 and O-56 are closed.

Consequences:

- A persistent `GateStore` is required before any write can run in production.
