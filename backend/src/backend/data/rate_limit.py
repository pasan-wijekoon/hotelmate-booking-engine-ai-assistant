from datetime import UTC, datetime, timedelta

from pymongo.asynchronous.database import AsyncDatabase


class RateLimitService:
    def __init__(
        self,
        database: AsyncDatabase,
        capacity: int,
        refill_per_second: float,
    ):
        self.database = database
        self.capacity = float(capacity)
        self.refill_per_second = refill_per_second

    async def allow(self, key: str) -> tuple[bool, int]:
        now = datetime.now(tz=UTC)
        collection = self.database["rate_buckets"]
        bucket = await collection.find_one({"_id": key})
        if bucket is None:
            await collection.update_one(
                {"_id": key},
                {
                    "$set": {
                        "tokens": self.capacity - 1,
                        "refilled_at": now,
                        "expires_at": now + timedelta(days=1),
                    }
                },
                upsert=True,
            )
            return True, int(self.capacity - 1)

        elapsed = max(
            0.0,
            (now - bucket["refilled_at"].replace(tzinfo=UTC)).total_seconds(),
        )
        tokens = min(
            self.capacity, float(bucket["tokens"]) + elapsed * self.refill_per_second
        )
        if tokens < 1:
            return False, 0
        tokens -= 1
        await collection.update_one(
            {"_id": key},
            {
                "$set": {
                    "tokens": tokens,
                    "refilled_at": now,
                    "expires_at": now + timedelta(days=1),
                }
            },
        )
        return True, int(tokens)
