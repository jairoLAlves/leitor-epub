import time
import redis.asyncio as redis


async def check_rate_limit(r: redis.Redis, key: str,
                           max_requests: int, window: int) -> bool:
    bucket = int(time.time()) // window
    k = f"ratelimit:{key}:{bucket}"
    pipe = r.pipeline()
    pipe.incr(k)
    pipe.expire(k, window + 1)
    count, _ = await pipe.execute()
    return int(count) <= max_requests
