"""Redis 连接与通用小工具。"""

import hashlib
import json
from typing import Any

import redis

from config import REDIS_DB, REDIS_HOST, REDIS_PASSWORD, REDIS_PORT


def get_redis() -> redis.Redis:
    client = redis.Redis(
        host=REDIS_HOST,
        port=REDIS_PORT,
        db=REDIS_DB,
        password=REDIS_PASSWORD,
        decode_responses=True,
    )
    client.ping()
    return client


def dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


def loads(raw: str) -> Any:
    return json.loads(raw)


def normalize_question(question: str) -> str:
    return " ".join(question.strip().lower().split())


def question_hash(question: str) -> str:
    normalized = normalize_question(question)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def session_key(session_id: str) -> str:
    return f"chat:session:{session_id}"


def answer_key(question: str) -> str:
    return f"chat:answer:{question_hash(question)}"


def rate_key(session_id: str, minute_bucket: int) -> str:
    return f"chat:rate:{session_id}:{minute_bucket}"


def result_key(task_id: str) -> str:
    return f"chat:result:{task_id}"
