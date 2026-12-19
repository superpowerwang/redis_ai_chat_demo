"""后台消费者：从 Redis 队列取任务，生成模拟回复，再写回缓存。"""

import time

from cache_service import append_message, load_history, set_cached_answer
from fake_ai import generate_reply
from queue_service import pop_task, push_result
from redis_store import answer_key, get_redis, session_key


def handle_task(client, task: dict) -> None:
    task_id = task["task_id"]
    session_id = task["session_id"]
    question = task["question"]
    print(f"[worker] 取到任务 task_id={task_id}  question={question}")

    history = load_history(client, session_id)
    answer = generate_reply(question, len(history))

    append_message(
        client,
        session_id,
        {
            "role": "assistant",
            "content": answer,
            "ts": int(time.time()),
            "from_cache": False,
        },
    )
    set_cached_answer(client, question, answer)
    push_result(client, task_id, {"task_id": task_id, "answer": answer})

    print(f"[worker] 已写入会话 key={session_key(session_id)}")
    print(f"[worker] 已写入回答缓存 key={answer_key(question)}")
    print(f"[worker] 已通知客户端 result key=chat:result:{task_id}")


def main() -> None:
    client = get_redis()
    print("worker 已启动，正在监听队列 chat:queue:tasks")
    print("保持这个窗口运行。回到聊天窗口即可提问。按 Ctrl+C 结束。")
    try:
        while True:
            task = pop_task(client, timeout_seconds=5)
            if task is None:
                continue
            handle_task(client, task)
    except KeyboardInterrupt:
        print("\nworker 已停止。")


if __name__ == "__main__":
    main()
