"""查看本演示项目写入 Redis 的 key，便于对照教程学习。"""

from redis_store import get_redis


def preview(client, key: str, key_type: str) -> str:
    if key_type == "string":
        value = client.get(key) or ""
        return value[:80]
    if key_type == "list":
        length = client.llen(key)
        last = client.lindex(key, -1)
        return f"len={length}  last={last}"
    return ""


def main() -> None:
    client = get_redis()
    keys = sorted(client.scan_iter(match="chat:*"))
    if not keys:
        print("当前没有 chat:* 开头的 key。先运行聊天助手并提问一次。")
        return

    print(f"{'TTL':>6}  {'TYPE':<8}  KEY / 预览")
    for key in keys:
        key_type = client.type(key)
        ttl = client.ttl(key)
        print(f"{ttl:>6}  {key_type:<8}  {key}")
        text = preview(client, key, key_type)
        if text:
            print(f"{'':>6}  {'':<8}  {text}")


if __name__ == "__main__":
    main()
