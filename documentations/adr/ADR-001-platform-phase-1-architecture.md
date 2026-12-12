# ADR-001: Phase 1 platform architecture

Status: Accepted

Decision:

- MongoDB Community Server is the local source of truth; MongoDB Atlas is the target production database.
- Every tenant collection carries canonical int64 `hotel_id`.
- PMS string/int hotel values are normalized only at the PMS adapter boundary.
- O-58 is closed for implementation with int64 canonical storage and a normalization/overflow guard.
- Beanie/PyMongo async is used in a modular FastAPI monolith.
- Session workers use bounded thread pools and atomic lease epochs.
- Raw MongoDB collection handles are prohibited outside `backend/src/backend/data/`.

Consequences:

- PMS claims that cannot be normalized to int64 are rejected.
- SuperAdmin and purge operations require an explicit platform scope.
- O-57 remains blocked for production PMS login JWT trust.
