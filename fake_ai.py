"""用规则模板模拟 AI 回复，不调用任何真实模型。"""

import time

from config import FAKE_AI_DELAY_SECONDS

RULES = [
    (("你好", "hello", "hi", "您好"), "你好，我是本地演示助手。当前没有接入真实大模型，回复由规则模板生成，方便你观察 Redis 缓存和队列。"),
    (("redis",), "Redis 是基于内存的键值数据库。它读写很快，常用来做缓存、计数器、会话存储和简单消息队列。"),
    (("缓存", "cache"), "缓存的意思是：同样的数据第二次不要再走慢路径。本项目里，相同问题会先查 Redis 回答缓存，命中就立刻返回。"),
    (("队列", "queue", "消息"), "消息队列的意思是：先把任务接下来，再交给后台慢慢做。本项目用 Redis List 做队列，worker 负责取出任务并生成回复。"),
    (("限流", "rate"), "限流用来防止接口被刷。本项目用 Redis 的 INCR 给每个会话每分钟计数，超过上限就拒绝。"),
    (("会话", "历史", "history"), "会话历史存在 Redis List 里。每次提问都会读出最近若干条消息，用来演示“上下文缓存”。"),
    (("ttl", "过期"), "TTL 是剩余存活时间。缓存必须能过期，否则 Redis 内存会一直增长。你可以用 inspect_redis.py 查看每个 key 的 TTL。"),
]


def generate_reply(question: str, history_count: int) -> str:
    time.sleep(FAKE_AI_DELAY_SECONDS)
    text = question.strip().lower()
    for keywords, answer in RULES:
        if any(keyword in text for keyword in keywords):
            return answer
    return (
        f"这是模拟回复，没有接入真实 AI。"
        f"你刚才问的是：{question}。"
        f"当前会话在 Redis 中已有 {history_count} 条历史消息。"
        f"你可以继续问 Redis、缓存、队列、限流、会话 这些词，查看对应讲解。"
    )
