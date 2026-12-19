"""命令行聊天入口。"""

import uuid

from cache_service import load_history
from chat_service import ask
from redis_store import get_redis, session_key


HELP_TEXT = """
可用命令：
  /help      查看帮助
  /history   查看当前会话在 Redis 中的历史
  /new       开启一个新会话
  /quit      退出
直接输入文字即可提问。建议先问一次“什么是缓存”，再问一次同样的话，观察第二次是否命中缓存。
""".strip()


def print_history(client, session_id: str) -> None:
    history = load_history(client, session_id)
    if not history:
        print("当前会话还没有历史。")
        return
    print(f"会话 key = {session_key(session_id)}")
    for index, item in enumerate(history, start=1):
        role = "你" if item["role"] == "user" else "助手"
        cache_flag = "  (来自缓存)" if item.get("from_cache") else ""
        print(f"{index}. {role}: {item['content']}{cache_flag}")


def main() -> None:
    client = get_redis()
    session_id = uuid.uuid4().hex[:8]
    print("Redis 演示聊天助手已启动。没有接入真实 AI。")
    print(f"当前会话 ID: {session_id}")
    print("请先在另一个终端运行: python worker.py")
    print(HELP_TEXT)

    while True:
        try:
            question = input("\n你: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已退出。")
            break

        if not question:
            continue
        if question == "/quit":
            print("已退出。")
            break
        if question == "/help":
            print(HELP_TEXT)
            continue
        if question == "/history":
            print_history(client, session_id)
            continue
        if question == "/new":
            session_id = uuid.uuid4().hex[:8]
            print(f"已开启新会话: {session_id}")
            continue

        result = ask(client, session_id, question)
        for line in result["logs"]:
            print(line)
        source = "缓存" if result["from_cache"] else "队列/worker"
        print(f"助手: {result['answer']}")
        print(f"[耗时] {result['elapsed']:.2f}s  来源={source}")


if __name__ == "__main__":
    main()
