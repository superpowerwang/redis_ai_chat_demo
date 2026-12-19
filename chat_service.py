"""把限流、会话缓存、回答缓存、消息队列串成一次提问流程。"""

import time
from typing import Any

import redis

from cache_service import (
    append_message,
    check_rate_limit,
    get_cached_answer,
    load_history,
)
from config import RATE_LIMIT_PER_MINUTE
from queue_service import enqueue_task, queue_length, wait_result
from redis_store import answer_key, session_key


def ask(client: redis.Redis, session_id: str, question: str) -> dict[str, Any]:
    started = time.perf_counter()
    logs: list[str] = []

    allowed, count = check_rate_limit(client, session_id)
    logs.append(f"[限流] key=chat:rate:{session_id}:当前分钟  本分钟第 {count}/{RATE_LIMIT_PER_MINUTE} 次")
    if not allowed:
        return {
            "ok": False,
            "answer": "提问太频繁，请稍后再试。",
            "from_cache": False,
            "logs": logs,
            "elapsed": time.perf_counter() - started,
        }

    history = load_history(client, session_id)
    logs.append(f"[会话] 从 Redis List 读取 {len(history)} 条历史  key={session_key(session_id)}")

    append_message(
        client,
        session_id,
        {"role": "user", "content": question, "ts": int(time.time())},
    )

    cached = get_cached_answer(client, question)
    if cached is not None:
        ttl = int(client.ttl(answer_key(question)))
        logs.append(f"[缓存] 命中回答缓存  key={answer_key(question)}  TTL={ttl}s")
        append_message(
            client,
            session_id,
            {
                "role": "assistant",
                "content": cached,
                "ts": int(time.time()),
                "from_cache": True,
            },
        )
        return {
            "ok": True,
            "answer": cached,
            "from_cache": True,
            "logs": logs,
            "elapsed": time.perf_counter() - started,
        }

    logs.append(f"[缓存] 未命中  key={answer_key(question)}")
    task_id = enqueue_task(client, session_id, question)
    logs.append(f"[队列] 任务已入队  task_id={task_id}  当前队列长度={queue_length(client)}")
    logs.append("[等待] 正在等待 worker 从队列取出任务并生成回复...")

    result = wait_result(client, task_id)
    if result is None:
        logs.append("[超时] 没有等到结果。请确认另一个终端已经运行 python worker.py")
        return {
            "ok": False,
            "answer": "等待回复超时。请先启动 worker.py。",
            "from_cache": False,
            "logs": logs,
            "elapsed": time.perf_counter() - started,
        }

    logs.append(f"[完成] worker 已写回结果，并更新会话缓存与回答缓存")
    return {
        "ok": True,
        "answer": result["answer"],
        "from_cache": False,
        "logs": logs,
        "elapsed": time.perf_counter() - started,
    }
