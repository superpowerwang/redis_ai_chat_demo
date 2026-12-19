# Redis 演示：AI 聊天助手（不接入真实 AI）

这个项目用来学习 Redis 的两件事：

1. **缓存**：会话历史、相同问题的回答、每分钟限流计数
2. **消息队列**：聊天窗口把“生成回复”任务放进 Redis List，后台 worker 取出后再写回结果

回复由本地规则模板生成，不会调用任何大模型接口。

## 环境

- Windows
- Python 3.12
- 本机 Redis 已启动，地址 `127.0.0.1:6379`

你的 Redis 安装目录是：

`F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service`

`redis-cli` 没有加入 PATH，检查服务时请用完整路径：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe ping
```

返回 `PONG` 即可。

## 安装依赖

在项目目录执行：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
python -m pip install -r requirements.txt
```

## 启动

需要两个终端。

终端 1，启动队列消费者：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
python worker.py
```

终端 2，启动聊天：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
python main.py
```

建议按这个顺序提问：

1. `什么是缓存`
2. 再输入一次 `什么是缓存`，第二次应显示来自缓存，耗时明显更短
3. `什么是队列`
4. `/history` 查看 Redis 里的会话记录

第三个终端可以观察 Redis 里实际写下的 key：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
python inspect_redis.py
```

## 一次提问时 Redis 做了什么

1. `INCR` 限流计数
2. `LRANGE` 读取会话 List
3. `RPUSH` 写入用户这句话
4. `GET` 查询回答缓存
5. 未命中则 `LPUSH` 把任务放进 `chat:queue:tasks`
6. worker `BRPOP` 取出任务，生成模拟回复
7. worker 更新会话 List，`SET` 回答缓存，并把结果通知聊天窗口

## 教程

深入说明见 [docs/redis教程.md](docs/redis教程.md)。建议边运行本项目，边用 `redis-cli` 执行教程里的命令。
