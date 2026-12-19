"""会话缓存、回答缓存、限流。"""

import time
from typing import Any

import redis

from config import (
    ANSWER_TTL_SECONDS,
    HISTORY_MAX_MESSAGES,
    RATE_LIMIT_PER_MINUTE,
    RATE_WINDOW_SECONDS,
    SESSION_TTL_SECONDS,
)
from redis_store import answer_key, dumps, loads, rate_key, session_key


def check_rate_limit(client: redis.Redis, session_id: str) -> tuple[bool, int]:
    minute_bucket = int(time.time() // RATE_WINDOW_SECONDS)
    key = rate_key(session_id, minute_bucket)
    count = client.incr(key)
    if count == 1:
        client.expire(key, RATE_WINDOW_SECONDS)
    allowed = count <= RATE_LIMIT_PER_MINUTE
    return allowed, count


def load_history(client: redis.Redis, session_id: str) -> list[dict[str, Any]]:
    raw_items = client.lrange(session_key(session_id), 0, -1)
    return [loads(item) for item in raw_items]


def append_message(client: redis.Redis, session_id: str, message: dict[str, Any]) -> None:
    key = session_key(session_id)
    client.rpush(key, dumps(message))
    client.ltrim(key, -HISTORY_MAX_MESSAGES, -1)
    client.expire(key, SESSION_TTL_SECONDS)


def get_cached_answer(client: redis.Redis, question: str) -> str | None:
    return client.get(answer_key(question))


def set_cached_answer(client: redis.Redis, question: str, answer: str) -> None:
    client.set(answer_key(question), answer, ex=ANSWER_TTL_SECONDS)


def answer_ttl(client: redis.Redis, question: str) -> int:
    return int(client.ttl(answer_key(question)))
