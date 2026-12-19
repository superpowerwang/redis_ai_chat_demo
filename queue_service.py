"""用 Redis List 实现简单消息队列。"""

import uuid
from typing import Any

import redis

from config import QUEUE_KEY, RESULT_TTL_SECONDS, WAIT_RESULT_TIMEOUT_SECONDS
from redis_store import dumps, loads, result_key


def enqueue_task(client: redis.Redis, session_id: str, question: str) -> str:
    task_id = uuid.uuid4().hex[:12]
    task = {
        "task_id": task_id,
        "session_id": session_id,
        "question": question,
    }
    client.lpush(QUEUE_KEY, dumps(task))
    return task_id


def queue_length(client: redis.Redis) -> int:
    return int(client.llen(QUEUE_KEY))


def pop_task(client: redis.Redis, timeout_seconds: int = 5) -> dict[str, Any] | None:
    item = client.brpop(QUEUE_KEY, timeout=timeout_seconds)
    if item is None:
        return None
    _key, raw = item
    return loads(raw)


def push_result(client: redis.Redis, task_id: str, payload: dict[str, Any]) -> None:
    key = result_key(task_id)
    client.lpush(key, dumps(payload))
    client.expire(key, RESULT_TTL_SECONDS)


def wait_result(client: redis.Redis, task_id: str) -> dict[str, Any] | None:
    item = client.brpop(result_key(task_id), timeout=WAIT_RESULT_TIMEOUT_SECONDS)
    if item is None:
        return None
    _key, raw = item
    return loads(raw)
