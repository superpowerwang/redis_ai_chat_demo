# Redis 学习手册：从本机启动到看懂聊天助手项目

这份手册把本机 Redis 的启动方式、Redis 在 AI 聊天助手中的用途、核心命令、演示项目结构、文件阅读顺序和动手实验收在一起。建议按章节顺序阅读，并一边运行 `redis-ai-chat-demo` 一边对照。

配套项目目录：

`F:\all_cursor_chat\redis-ai-chat-demo`

本机 Redis 安装目录：

`F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service`

更细的命令讲解仍可继续看同目录下的 [redis教程.md](redis教程.md)。本手册负责把整条学习路径串起来。

---

## 1. 先建立一张总图

Redis 是一个以内存为主的数据服务。程序通过网络把命令发给它，它按 key 找到数据并返回。

在这个学习项目里，Redis 同时扮演两个角色：

1. **缓存**：会话历史、相同问题的回答、每分钟提问次数
2. **消息队列**：聊天窗口把“生成回复”交给后台 worker

一次提问可以记成下面这条线：

```text
用户提问
  -> 限流计数 INCR
  -> 读取会话历史 LRANGE
  -> 查询回答缓存 GET
       -> 命中：直接返回
       -> 未命中：任务进入 List 队列 LPUSH
            -> worker BRPOP 取出
            -> 模拟生成回复
            -> 写回会话和回答缓存
            -> 通知聊天窗口
```

抓住一条主线即可：

**能走缓存就走缓存；走不了缓存，就把慢任务放进队列。**

---

## 2. 本机 Redis 怎么启动、怎么连接

### 2.1 当前状态

这台机器上的 Redis 已经安装成 Windows 服务，服务名是 `Redis`，显示名是 `Redis Server`，启动类型是自动。服务实际执行的命令是：

```text
"F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\RedisService.exe" run -c "F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis.conf" --port 6379
```

它监听 `127.0.0.1:6379`，当前没有设置密码，适合本机学习。不要把它暴露到公网。

### 2.2 如果服务停了，怎么启动

优先用 Windows 服务。以管理员打开 PowerShell 或 CMD：

```powershell
net start Redis
```

查看状态：

```powershell
Get-Service Redis
```

如果不用服务，也可以前台启动。这个 Windows 包使用 Cygwin 运行时，命令行路径要用 Cygwin 格式；人已经在安装目录里时，相对路径也可以：

```powershell
cd F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service
.\RedisService.exe run --foreground -c .\redis.conf --port 6379
```

或者：

```powershell
.\redis-server.exe redis.conf
```

也可以双击安装目录里的 `start.bat`。前台窗口不要关，关掉就等于停掉这次启动的 Redis。

服务方式和前台方式不要同时占用 6379 端口。

### 2.3 为什么直接输入 `redis-cli` 会失败

`redis-cli.exe` 在安装目录里，但没有加入系统 PATH。所以在 `F:\>` 直接输入 `redis-cli` 会提示“不是内部或外部命令”。

正确用法是写完整路径：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe ping
```

返回 `PONG` 就说明 Redis 可用。

也可以先进入安装目录：

```bat
cd /d F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service
redis-cli.exe
```

进入交互模式后，提示符会变成 `127.0.0.1:6379>`。

### 2.4 怎么停止

服务方式：

```powershell
net stop Redis
```

前台方式：在运行窗口按 `Ctrl+C`，或另开终端执行：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe SHUTDOWN
```

---

## 3. Redis 在 AI 聊天助手中的主要应用场景

真实的 AI 聊天助手里，Redis 通常不当作长期数据库。完整聊天记录、用户资料这类要长期保存的数据，一般还会落到 MySQL 或 PostgreSQL。Redis 负责处理“此刻正在被频繁使用”的数据。

用户发一句话后，助手大致会做这些事：

1. 判断这个人是不是刚发过、有没有超限
2. 取出最近几轮对话，拼成上下文
3. 如果同样的问题刚问过，直接返回上次结果
4. 真正去调用模型，这一步通常最慢
5. 把新对话写回去，并可能把“生成回复”交给后台处理

第 1、2、3 步适合用缓存；第 4、5 步如果要排队、削峰、异步，就适合用消息队列。

### 3.1 缓存场景

缓存的核心想法是：同样的数据，第二次不要再走慢路径。

| 场景 | 作用 | 本项目是否实现 |
|---|---|---|
| 会话上下文缓存 | 快速取出最近 N 轮对话 | 是，存在 Redis List |
| 相同问题的回答缓存 | 重复提问时直接返回上次结果 | 是，存在 Redis String |
| 用户资料 / 系统提示词缓存 | 读多写少的配置快速读取 | 否，教程中只作概念说明 |
| 限流计数 | 防止接口被刷 | 是，使用 INCR + EXPIRE |
| 临时状态 | 正在生成中、token、验证码 | 部分体现为结果等待键 |

没有会话缓存时，每次提问都要去更慢的存储翻历史。没有回答缓存时，相同问题也会反复走生成路径。

### 3.2 消息队列场景

消息队列的核心想法是：先把任务接下来，再慢慢做。

| 场景 | 作用 | 本项目是否实现 |
|---|---|---|
| 异步生成回复 | 接口先接单，worker 再生成 | 是，使用 Redis List |
| 削峰 | 高峰请求先入队，worker 按速度消费 | 原理相同，本项目是单 worker 演示 |
| 后台任务 | 摘要、统计、清理、通知 | 否，教程中只作概念说明 |
| 发布订阅 | 回复完成后通知等待中的前端 | 否，教程中介绍 Pub/Sub 概念 |

本项目故意让假 AI 等待约 1.5 秒，这样你能看出“走队列”和“走缓存”的耗时差别。

### 3.3 缓存和队列怎么配合

| 步骤 | Redis 角色 | 作用 |
|---|---|---|
| 用户提问 | 限流计数 | 防止刷接口 |
| 取最近对话 | 会话缓存 | 快速拼上下文 |
| 查是否问过同样问题 | 回答缓存 | 命中则直接返回 |
| 未命中 | 消息队列 | 把生成任务交给 worker |
| worker 生成假回复 | 写回缓存 | 下次同样问题可复用 |
| 保存本轮对话 | 更新会话缓存 | 下一轮还能接上 |

---

## 4. Redis 核心知识

### 4.1 为什么 Redis 快

1. 数据在内存里
2. 按 key 直接定位
3. 命令按顺序执行，减少大量锁竞争
4. 常用数据结构本身就是为高速读写准备的

因为命令按顺序执行，`INCR` 这种“读取、加一、写回”可以当作原子操作，很适合做限流计数。入门阶段不要在 Redis 里执行会卡住很久的重命令。

### 4.2 一切都通过 key 访问

Redis 里没有表名，也没有 SQL。先设计 key，再决定这个 key 对应什么结构。建议带业务前缀，本项目统一使用 `chat:`。

常用通用命令：

```text
SET name redis
GET name
DEL name
EXISTS name
TYPE name
TTL name
EXPIRE name 60
```

- `TYPE` 查看结构类型
- `TTL` 返回剩余秒数
- `TTL` 为 `-1` 表示永不过期
- `TTL` 为 `-2` 表示 key 不存在

### 4.3 过期时间 TTL

缓存必须能过期，否则内存会一直涨。

```text
SET chat:demo:hello world EX 30
TTL chat:demo:hello
```

本项目里：

- 会话历史默认 1800 秒，每次继续聊天都会刷新
- 回答缓存默认 600 秒
- 队列结果键默认 120 秒
- 限流计数默认 60 秒

过期删除不一定发生在刚好那一秒，但业务上可以把它当作“到期后不可再用”。

### 4.4 五种常用结构

**String**：缓存、计数、开关。

```text
SET chat:answer:demo "这是缓存中的回答" EX 600
GET chat:answer:demo
INCR chat:counter
SET chat:lock:job1 1 NX EX 10
```

`NX` 表示 key 不存在才写入成功，这是分布式锁的基础写法。

**List**：会话历史和简单队列。

```text
RPUSH chat:session:demo "{\"role\":\"user\",\"content\":\"你好\"}"
LRANGE chat:session:demo 0 -1
LTRIM chat:session:demo -20 -1
LPUSH chat:queue:demo task-1
BRPOP chat:queue:tasks 5
```

- `RPUSH` 从右边追加，适合按时间记下新消息
- `LRANGE 0 -1` 取出全部元素
- `LTRIM` 只保留最近 N 条
- `BRPOP` 在没有任务时阻塞等待，worker 靠它挂起，不会空转打满 CPU

本项目的队列方向是：聊天窗口 `LPUSH` 入队，worker `BRPOP` 出队。先进入队列的任务会先被取走。

**Hash**：适合存一个对象的多个字段。

```text
HSET chat:user:1001 name 小明 level vip
HGET chat:user:1001 name
HGETALL chat:user:1001
```

本项目为了突出 List 和 String，会话消息用 JSON 放进 List。以后如果要存任务状态、开始时间、错误信息，Hash 会很合适。

**Set**：不重复集合，适合标签、去重。

```text
SADD chat:tags redis cache queue
SMEMBERS chat:tags
SISMEMBER chat:tags cache
```

**Sorted Set**：每个成员带一个分数，适合排行榜和延迟队列。

```text
ZADD chat:rank 10 alice
ZADD chat:rank 30 bob
ZREVRANGE chat:rank 0 -1 WITHSCORES
```

### 4.5 缓存设计

最常见的读流程叫 Cache Aside：

1. 先查 Redis
2. 命中就返回
3. 未命中再去慢的地方计算或查询
4. 把结果写回 Redis，并设置 TTL

适合放 Redis 的数据：读多写少、允许短暂不是最新、丢了可以重建、需要快速计数。必须永久保存、丢了无法恢复的数据，不应只放在 Redis 里。

三个常见问题：

- **穿透**：查询一个根本不存在的数据，请求每次都打到后端。常见做法是把空结果也缓存一小段时间。
- **击穿**：某个热点 key 突然过期，大量请求同时去重建。常见做法是加锁，只让一个请求去重建。
- **雪崩**：大量 key 在同一时刻过期。常见做法是给 TTL 加一点随机值。

本项目的回答缓存使用固定 600 秒，便于观察。

### 4.6 限流

接口限流要同时满足：很快、多进程看到同一份计数、计数能自动清零。`INCR` + `EXPIRE` 正好符合这三点。

```text
INCR chat:rate:会话ID:分钟桶
EXPIRE chat:rate:会话ID:分钟桶 60
```

本项目默认每个会话每分钟最多 10 次。更严谨的写法是用 Lua 把 `INCR` 和 `EXPIRE` 合成一次原子操作，避免进程在两步之间崩溃后留下没有过期时间的计数 key。

### 4.7 消息队列的三种常见做法

**List 队列**：简单，适合入门。缺点是消费者取出消息后如果崩溃，这条消息可能丢失，也没有消费组。

**Pub/Sub**：广播通知。订阅者不在线时，这条消息默认收不到。它适合“通知一声”，和任务队列不是同一类工具。

```text
SUBSCRIBE chat:notify
PUBLISH chat:notify "reply-ready"
```

**Stream**：更完整的消息日志，支持消息 ID、消费组、确认机制。理解 List 队列之后，下一步就可以学 Stream。

### 4.8 管道、事务、Lua

- **Pipeline**：一次网络往返发送多条命令，适合批量写入
- **MULTI / EXEC**：把多条命令打包连续执行，但它和关系数据库里“失败就全部回滚”的事务不是一回事
- **Lua**：把一段逻辑放到 Redis 服务器执行，保证中间不被其他命令插入

### 4.9 持久化和内存

Redis 可以把数据保存到磁盘：

- **RDB**：按时间间隔做快照。你的 Redis 目录里已经有 `dump.rdb`
- **AOF**：把写命令追加到日志文件，恢复时重放这些命令

聊天缓存这类数据，即使重启后丢一部分，通常也可以重建。完整业务数据仍应放到数据库。

做缓存时，几乎总是应该给 key 设置 TTL，给 Redis 设置最大内存，并选择合适的淘汰策略。

---

## 5. 演示项目是做什么的

`redis-ai-chat-demo` 是一个不接入真实 AI 的命令行聊天助手。回复由本地规则模板生成，并故意等待约 1.5 秒，用来观察 Redis 缓存和队列。

它实现了这些能力：

- 命令行聊天
- 会话历史缓存在 Redis List
- 相同问题命中回答缓存
- 每个会话每分钟限流
- 用 Redis List 做消息队列
- 后台 `worker.py` 异步生成回复
- `inspect_redis.py` 查看项目写下的 key

假 AI 会识别这些词：你好、redis、缓存、队列、限流、会话、ttl。问其他内容时，会返回一段说明性的模拟回复。

---

## 6. 项目文件说明

当前项目里和 Redis 学习直接相关的文件如下。`.venv`、`venv`、`.idea`、`__pycache__` 是环境和编辑器产物，阅读业务时可以先跳过。

| 文件 | 职责 |
|---|---|
| `README.md` | 项目简介和启动说明 |
| `requirements.txt` | pip 依赖清单，目前只有 `redis` |
| `pyproject.toml` | 项目元数据和依赖声明 |
| `config.py` | Redis 地址、TTL、限流阈值、队列名、假 AI 延迟 |
| `redis_store.py` | 连接 Redis，生成各类 key，做 JSON 序列化和问题哈希 |
| `cache_service.py` | 会话缓存、回答缓存、限流 |
| `queue_service.py` | List 入队、阻塞出队、写回结果、等待结果 |
| `fake_ai.py` | 规则模板模拟回复 |
| `chat_service.py` | 把限流、缓存、队列串成一次提问 |
| `worker.py` | 后台消费者 |
| `main.py` | 命令行聊天入口 |
| `inspect_redis.py` | 打印 `chat:*` 的类型、TTL 和内容预览 |
| `docs/redis教程.md` | 命令级教程和实验 |
| `docs/Redis学习手册.md` | 本手册，负责串起整条学习路径 |

本项目写入 Redis 的 key：

| key | 类型 | 用途 |
|---|---|---|
| `chat:session:会话ID` | List | 保存最近若干条对话 |
| `chat:answer:问题哈希` | String | 缓存相同问题的回答 |
| `chat:rate:会话ID:分钟桶` | String | 每分钟提问次数 |
| `chat:queue:tasks` | List | 等待 worker 处理的任务 |
| `chat:result:任务ID` | List | worker 把结果交回聊天窗口 |

`config.py` 里几个关键默认值：

- 会话 TTL：1800 秒
- 回答缓存 TTL：600 秒
- 结果键 TTL：120 秒
- 每分钟最多提问：10 次
- 会话最多保留：20 条消息
- 假 AI 延迟：1.5 秒
- 等待 worker 超时：20 秒

---

## 7. 项目文件阅读顺序

建议按这个顺序读代码，不要一上来就扎进 `main.py` 的交互循环。

1. **`config.py`**  
   先看所有可调参数。后面每个 TTL、限流阈值、队列名都能在这里找到出处。

2. **`redis_store.py`**  
   看项目如何连接 `127.0.0.1:6379`，以及 5 类 key 是怎么命名的。问题会先被规范化，再做成短哈希，作为回答缓存 key 的一部分。

3. **`cache_service.py`**  
   看三件事：`INCR` 限流、`LRANGE/RPUSH/LTRIM/EXPIRE` 维护会话、`GET/SET` 回答缓存。

4. **`queue_service.py`**  
   看 `LPUSH` 入队、`BRPOP` 出队、结果如何写回 `chat:result:任务ID`。

5. **`fake_ai.py`**  
   确认这里没有真实模型调用，只有关键词匹配和 `sleep`。

6. **`chat_service.py`**  
   这是一次提问的总流程。对照第 1 章那张图往下看：限流、读历史、写用户消息、查缓存、未命中则入队并等待。

7. **`worker.py`**  
   看消费者如何取出任务、生成回复、更新会话、写入回答缓存、通知聊天窗口。

8. **`main.py`**  
   看命令行如何创建会话、处理 `/history` `/new` `/quit`，以及如何打印缓存命中和耗时。

9. **`inspect_redis.py`**  
   看如何用 `SCAN` 找出 `chat:*`，再分别查看 String 和 List。

10. **`docs/redis教程.md`**  
    回到命令本身，把代码里出现过的 Redis 命令亲手敲一遍。

阅读时始终对照这张分工表：

| 你在代码里看到的函数 | 背后的 Redis 动作 |
|---|---|
| `check_rate_limit` | `INCR` + `EXPIRE` |
| `load_history` | `LRANGE` |
| `append_message` | `RPUSH` + `LTRIM` + `EXPIRE` |
| `get_cached_answer` | `GET` |
| `set_cached_answer` | `SET` + 过期时间 |
| `enqueue_task` | `LPUSH chat:queue:tasks` |
| `pop_task` | `BRPOP chat:queue:tasks` |
| `push_result` / `wait_result` | 对 `chat:result:任务ID` 做 `LPUSH` / `BRPOP` |

---

## 8. 如何运行这个项目

先确认 Redis 可用：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe ping
```

项目目录里已经有虚拟环境 `.venv`。启动时使用这个环境里的 Python，避免依赖全局安装。

需要两个终端。

终端 1，启动队列消费者：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
.\.venv\Scripts\python.exe worker.py
```

终端 2，启动聊天：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
.\.venv\Scripts\python.exe main.py
```

建议按这个顺序提问：

1. `什么是缓存`
2. 再输入一次 `什么是缓存`，第二次应显示来自缓存，耗时明显更短
3. `什么是队列`
4. `/history` 查看 Redis 里的会话记录

第三个终端可以观察 Redis 里实际写下的 key：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
.\.venv\Scripts\python.exe inspect_redis.py
```

如果虚拟环境不存在，再创建并安装依赖：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

只启动 `main.py`、不启动 `worker.py` 时，新问题会等待，最后提示超时。这说明队列本身不会生成回复，必须有消费者。

---

## 9. 一次提问时，代码和 Redis 分别做了什么

以缓存未命中为例：

1. `main.py` 收到用户输入，调用 `chat_service.ask`
2. `check_rate_limit` 对当前分钟计数，超过 10 次就拒绝
3. `load_history` 用 `LRANGE` 读出会话 List
4. `append_message` 把用户这句话写入会话
5. `get_cached_answer` 用 `GET` 查回答缓存
6. 未命中时，`enqueue_task` 生成 `task_id`，把任务放进 `chat:queue:tasks`
7. 聊天窗口对 `chat:result:任务ID` 执行 `BRPOP`，等待结果
8. `worker.py` 从任务队列取出任务
9. `fake_ai.generate_reply` 等待约 1.5 秒并生成模拟回复
10. worker 更新会话 List，写入回答缓存，再把结果推进 `chat:result:任务ID`
11. 聊天窗口被唤醒，打印回复、来源和耗时

如果第 5 步已经命中缓存，就不会进入队列，`main.py` 会直接把缓存答案写入会话并返回。

---

## 10. 动手实验

先启动 Redis、`worker.py` 和 `main.py`，再按下面做。

### 实验 1：确认 Redis 活着

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe ping
```

### 实验 2：第一次提问，观察队列

在聊天窗口输入：

```text
什么是缓存
```

你应看到“缓存未命中”“任务已入队”，并且耗时大约 1.5 秒以上。worker 窗口应打印取到任务、写入会话、写入回答缓存。

然后执行：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
.\.venv\Scripts\python.exe inspect_redis.py
```

你应能看到会话 List、回答缓存 String、限流 String。

### 实验 3：第二次问同一句话，观察缓存命中

再次输入：

```text
什么是缓存
```

这次应显示来自缓存，耗时明显下降。worker 窗口不会再处理这条重复问题。

### 实验 4：亲手查看某个 key

先用 `inspect_redis.py` 复制一个真实 key，再执行：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe TYPE 这里换成真实key
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe TTL 这里换成真实key
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe LRANGE 这里换成会话key 0 -1
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe GET 这里换成回答缓存key
```

也可以先扫描本项目的全部 key：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe --scan --pattern chat:*
```

### 实验 5：只开聊天窗口，不开 worker

停掉 worker 后再提问一个新问题。聊天窗口会等待，最后提示超时。

### 实验 6：观察限流

把 `config.py` 里的 `RATE_LIMIT_PER_MINUTE` 临时改成 `3`，连续提问 4 次。第 4 次应被拒绝。这个实验会改项目文件，做完后请改回 `10`。

### 实验 7：观察过期

对一个回答缓存 key 执行 `TTL`。等待一段时间后再查，剩余秒数会减少。也可以手动缩短过期时间：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe EXPIRE 这里换成回答缓存key 10
```

10 秒后再 `GET`，这个缓存就会消失。再问同样的问题，又会重新走队列。

### 实验 8：对照阅读顺序走一遍代码

按第 7 章的顺序打开文件。每看到一个 Redis 命令，就回到实验 4，用 `redis-cli` 对真实 key 执行同类命令。这样可以把“代码里的函数”和“Redis 里的数据”对上。

---

## 11. 学习时容易卡住的地方

1. **直接输入 `redis-cli` 失败**  
   这是 PATH 问题。改用完整路径，或先 `cd` 到 Redis 安装目录。

2. **聊天窗口一直等待**  
   通常是 `worker.py` 没有启动，或者启动后已经退出。

3. **第二次提问没有走缓存**  
   回答缓存按“规范化后的问题文本”计算。多空格、大小写会被当成同一个问题；换了一种问法，就会被当成新问题。

4. **`/history` 能看到记录，但换了一次启动就没了**  
   每次启动 `main.py` 都会生成新的会话 ID。旧会话还在 Redis 里，只是当前窗口换了新的 `chat:session:会话ID`。可以用 `inspect_redis.py` 看到旧 key，直到 TTL 到期。

5. **队列长度有时显示 0**  
   聊天窗口入队后会立刻查看队列长度。如果 worker 已经把任务取走，长度就会显示 0。这不代表入队失败。

6. **不要用强制杀进程的方式停 Redis**  
   学习阶段优先用 `net stop Redis`、`Ctrl+C` 或 `SHUTDOWN`，让 Redis 有机会正常收尾。

---

## 12. 学完这一版之后看什么

1. Redis Stream：更完整的消息队列
2. 缓存击穿时的互斥重建
3. 用 Hash 保存任务状态
4. 用 Lua 把限流的 `INCR` 和 `EXPIRE` 合成原子操作
5. 把完整聊天记录落到数据库，Redis 只保留最近上下文
6. 给 Redis 设置密码，并继续只监听本机

命令细节可以继续精读 [redis教程.md](redis教程.md)。本手册解决的是：Redis 在这个项目里为什么出现、代码按什么顺序读、以及怎样亲手验证缓存和队列。
