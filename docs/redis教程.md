# Redis 教程：从入门到能看懂聊天助手里的缓存和队列

这份教程配合 `redis-ai-chat-demo` 使用。目标是让你建立一套能落地的 Redis 理解：

- Redis 为什么快
- key、过期时间、常用数据结构分别解决什么问题
- 缓存在聊天助手里怎么用
- 消息队列在聊天助手里怎么用
- 怎样用 `redis-cli` 亲眼看到这些数据

本机 Redis 已安装在：

`F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service`

因为 `redis-cli` 不在 PATH 中，下面命令都写成完整路径。你也可以先执行：

```bat
cd /d F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service
redis-cli.exe
```

进入交互模式后，提示符会变成 `127.0.0.1:6379>`。

---

## 1. Redis 到底是什么

Redis 是一个**以内存为主**的数据存储。程序通过网络把命令发给 Redis，Redis 按 key 找到数据并返回。

可以把它想成一个放在内存里的超级字典：

- 普通 Python 字典只能给当前进程用
- Redis 是独立服务，多个程序可以同时读写同一份数据
- Redis 提供字符串、列表、哈希、集合、有序集合等结构
- Redis 可以给 key 设置过期时间

在 AI 聊天助手里，Redis 通常负责三类事：

1. **快**：最近对话、热点回答、登录状态
2. **计数**：限流、调用次数
3. **传递任务**：把“生成回复”交给后台 worker

长期保存的完整聊天记录、用户资料，一般还会放到 MySQL 或 PostgreSQL。Redis 更擅长处理“此刻正在被频繁使用”的数据。

---

## 2. 为什么 Redis 快

主要有四个原因：

1. 数据在内存里，省去大量磁盘寻道
2. 核心命令路径短，按 key 直接定位
3. 单线程执行命令，避免了大量锁竞争
4. 常用数据结构在实现上就是为高速读写准备的

“单线程执行命令”的意思是：同一时刻 Redis 主要按顺序处理命令。所以 `INCR` 这种“读取-加一-写回”可以当作原子操作，很适合做限流计数。

Redis 6 之后网络读写可以用多线程，但命令执行的核心模型仍然是按顺序处理命令。入门阶段记住这一点就够用：不要在 Redis 里执行会卡住很久的重命令。

---

## 3. 先连上本机 Redis

确认服务可用：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe ping
```

看到 `PONG` 就说明 Redis 在工作。

查看当前有多少 key：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe dbsize
```

本演示项目写入的 key 都以 `chat:` 开头。查看它们：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe --scan --pattern chat:*
```

---

## 4. 核心概念：一切都通过 key 访问

Redis 里没有表名，也没有 SQL。你要先设计 key，再决定这个 key 对应什么结构。

本项目的 key 设计如下：

| key | 类型 | 用途 |
|---|---|---|
| `chat:session:会话ID` | List | 保存最近若干条对话 |
| `chat:answer:问题哈希` | String | 缓存相同问题的回答 |
| `chat:rate:会话ID:分钟桶` | String | 每分钟提问次数 |
| `chat:queue:tasks` | List | 等待 worker 处理的任务 |
| `chat:result:任务ID` | List | worker 把结果交回聊天窗口 |

设计 key 时建议带上业务前缀，例如 `chat:`。这样以后清理、排查、统计都会更容易。

几个最常用的通用命令：

```text
SET name redis
GET name
DEL name
EXISTS name
TYPE name
TTL name
EXPIRE name 60
```

- `TYPE` 告诉你这个 key 当前是什么结构
- `TTL` 返回剩余秒数
- `TTL` 为 `-1` 表示永不过期
- `TTL` 为 `-2` 表示 key 不存在

---

## 5. 过期时间：缓存的生命线

缓存如果永不过期，内存会持续上涨。Redis 允许在写入时直接带上过期时间：

```text
SET chat:demo:hello world EX 30
TTL chat:demo:hello
```

30 秒后这个 key 会自动消失。

本项目里：

- 会话历史默认 1800 秒，每次继续聊天都会刷新
- 回答缓存默认 600 秒
- 队列结果键默认 120 秒

过期有两种常见策略一起工作：

1. 访问一个已经到期的 key 时，Redis 发现它过期并删除
2. Redis 定期抽样检查一部分带过期时间的 key

所以过期删除不一定发生在刚好那一秒，但业务上可以把它当作“到期后不可再用”。

---

## 6. String：缓存、计数、开关

String 是最常用的类型。值可以是普通文本，也可以是序列化后的 JSON。

### 6.1 回答缓存

```text
SET chat:answer:demo "这是缓存中的回答" EX 600
GET chat:answer:demo
```

聊天助手第二次遇到相同问题时，会先 `GET` 这个 key。命中就直接返回，不再把任务放进队列。

### 6.2 计数器

```text
SET chat:counter 0
INCR chat:counter
INCR chat:counter
GET chat:counter
```

`INCR` 会把数字加一，并返回加一后的结果。限流就是基于这个能力：

1. 第一次 `INCR` 后，给这个 key 设置 60 秒过期
2. 后续请求继续 `INCR`
3. 超过阈值就拒绝

对应 Python 代码在 `cache_service.py` 的 `check_rate_limit`。

### 6.3 只在不存在时写入

```text
SET chat:lock:job1 1 NX EX 10
```

`NX` 表示 key 不存在才写入成功。这是分布式锁的基础写法。本演示项目没有做分布式锁，但你以后做“防止缓存击穿”时会用到。

---

## 7. List：会话历史和简单队列

List 是按插入顺序排列的字符串列表，两头都可以进出。

### 7.1 用 List 保存会话

```text
RPUSH chat:session:demo "{\"role\":\"user\",\"content\":\"你好\"}"
RPUSH chat:session:demo "{\"role\":\"assistant\",\"content\":\"你好，我是演示助手\"}"
LRANGE chat:session:demo 0 -1
LLEN chat:session:demo
```

- `RPUSH`：从右边追加，适合“按时间顺序记下新消息”
- `LRANGE 0 -1`：取出全部元素
- `LTRIM`：只保留最近 N 条，防止会话无限变长

本项目每次写入会话后都会：

1. `RPUSH` 新消息
2. `LTRIM` 只留最近 20 条
3. `EXPIRE` 刷新 30 分钟存活时间

### 7.2 用 List 做消息队列

队列要解决的是：生产者把任务放进去，消费者取出来。

```text
LPUSH chat:queue:demo task-1
LPUSH chat:queue:demo task-2
RPOP chat:queue:demo
```

如果希望“没有任务时就等着”，用阻塞命令：

```text
BRPOP chat:queue:tasks 5
```

`BRPOP` 会最多等待 5 秒。有任务立刻返回，没任务就阻塞。worker 就是靠这个命令挂起等待，而不会空转把 CPU 打满。

本项目的方向是：

- 聊天窗口 `LPUSH` 入队
- worker `BRPOP` 出队

这是一种先进后出还是先进先出，取决于两端用哪一侧。当前写法里，先进入队列的任务会先被 `BRPOP` 取走，效果就是先来先处理。

---

## 8. Hash：适合存一个对象的多个字段

Hash 适合保存“一个用户”或“一个任务”这种带多个字段的对象：

```text
HSET chat:user:1001 name 小明 level vip
HGET chat:user:1001 name
HGETALL chat:user:1001
HINCRBY chat:user:1001 score 1
```

和 String 存一整段 JSON 相比，Hash 可以只改其中一个字段。本演示项目为了突出 List 队列和 String 缓存，会话消息用 JSON 放进 List。你以后如果要存“任务状态、开始时间、错误信息”，Hash 会很合适。

---

## 9. Set 和 Sorted Set：先建立印象

### Set

Set 是不重复集合，适合做标签、去重、共同好友：

```text
SADD chat:tags redis cache queue
SMEMBERS chat:tags
SISMEMBER chat:tags cache
```

### Sorted Set

Sorted Set 每个成员带一个分数，适合排行榜和延迟队列：

```text
ZADD chat:rank 10 alice
ZADD chat:rank 30 bob
ZREVRANGE chat:rank 0 -1 WITHSCORES
```

聊天助手里，热门问题排行、按时间排序的延迟任务，都可以用 Sorted Set。本项目第一版先把 List 队列学扎实。

---

## 10. 缓存应该怎么设计

### 10.1 Cache Aside

最常见的读流程：

1. 先查 Redis
2. 命中就返回
3. 未命中再去慢的地方计算或查询
4. 把结果写回 Redis，并设置 TTL

本项目的“相同问题回答缓存”就是这个模式。慢的地方被替换成了“worker 调用假 AI”。

### 10.2 哪些数据适合放 Redis

适合：

- 读多写少
- 允许短暂不是最新
- 丢了可以重建
- 需要快速计数或快速判断存在性

不太适合只放 Redis、不再另存的：

- 必须永久保存的账务数据
- 丢了就无法恢复的唯一记录

### 10.3 缓存穿透、击穿、雪崩

这三个词入门时经常遇到：

- **穿透**：查询一个根本不存在的数据，请求每次都打到后端。常见做法是把“空结果”也缓存一小段时间。
- **击穿**：某个热点 key 突然过期，大量请求同时去重建。常见做法是加锁，只让一个请求去重建。
- **雪崩**：大量 key 在同一时刻过期，后端压力突然升高。常见做法是给 TTL 加一点随机值。

本演示项目的回答缓存使用固定 600 秒，便于观察。真实系统里通常会加随机过期时间。

### 10.4 缓存和数据库如何分工

更完整的聊天助手通常是：

- Redis：最近上下文、热点回答、限流、在线状态
- 数据库：完整历史、用户资料、审计记录

本项目为了把 Redis 本身学清楚，暂时只使用 Redis，没有再引入数据库。

---

## 11. 限流为什么适合用 Redis

接口限流要同时满足：

- 很快
- 多进程看到同一份计数
- 计数能自动清零

Redis 的 `INCR` + `EXPIRE` 正好符合这三点。

本项目按“会话 + 当前分钟”计数：

```text
INCR chat:rate:会话ID:分钟桶
EXPIRE chat:rate:会话ID:分钟桶 60
```

默认每分钟最多 10 次。你可以在 `config.py` 里改 `RATE_LIMIT_PER_MINUTE`，然后连续快速提问，观察被拒绝的效果。

更精细的限流还可以用滑动窗口或令牌桶，底层仍然经常依赖 Redis 的原子计数或 Sorted Set。

---

## 12. 消息队列：三种常见 Redis 做法

### 12.1 List 队列

优点是简单，命令少，适合入门和内部任务。

缺点是：

- 消费者取出消息后如果崩溃，这条消息可能丢失
- 没有消费组
- 不方便按多个消费者分组确认

本项目用的就是 List，因为它最能帮助你看清“入队、阻塞出队、写回结果”。

### 12.2 Pub/Sub

Pub/Sub 是广播：

```text
SUBSCRIBE chat:notify
PUBLISH chat:notify "reply-ready"
```

它适合“通知一声”，默认不保存历史消息。订阅者不在线时，这条消息就收不到。它和任务队列不是同一类工具。

### 12.3 Stream

Stream 是 Redis 更完整的消息日志结构，支持：

- 消息 ID
- 消费组
- 确认机制
- 查看未处理消息

当你已经理解 List 队列后，下一步就可以学 Stream。生产环境里如果继续用 Redis 做队列，通常会优先评估 Stream。

### 12.4 本项目的异步流程

1. 聊天窗口发现回答缓存未命中
2. 生成 `task_id`，把任务 `LPUSH` 进 `chat:queue:tasks`
3. 聊天窗口对 `chat:result:任务ID` 执行 `BRPOP`，等待结果
4. worker 从任务队列取出任务
5. worker 故意等待约 1.5 秒，模拟模型生成
6. worker 更新会话、写入回答缓存
7. worker 把结果推进 `chat:result:任务ID`
8. 聊天窗口被唤醒，显示回复

如果只启动了 `main.py`、没有启动 `worker.py`，你会看到等待超时。这正好说明：队列里的任务必须有消费者。

---

## 13. 管道、事务和 Lua，先知道它们解决什么问题

### 管道 Pipeline

一次网络往返可以发送多条命令，减少等待。适合批量写入。

### 事务 MULTI / EXEC

把多条命令打包执行。Redis 事务能保证这些命令连续执行，但它和关系数据库里“失败就全部回滚”的事务不是一回事。

### Lua 脚本

把一段逻辑放到 Redis 服务器执行，保证中间不被其他命令插入。复杂限流、库存扣减经常用 Lua。

本项目的限流用了 `INCR` 后再 `EXPIRE`。在极少数情况下，如果进程在这两步之间崩溃，这个计数 key 可能没有过期时间。更严谨的写法是用 Lua 把两步合成一次原子操作。入门阶段先理解 `INCR + EXPIRE` 的意图即可。

---

## 14. 持久化：重启后数据还在不在

Redis 虽然以内存为主，但可以把数据保存到磁盘。

### RDB

按时间间隔做快照。你的 Redis 目录里已经有 `dump.rdb`，这就是快照文件。

优点是文件紧凑，恢复较快。缺点是两次快照之间如果宕机，中间的新数据可能丢失。

### AOF

把写命令追加到日志文件。恢复时重放这些命令。数据更完整，文件通常更大。

聊天缓存这类数据，即使重启后丢一部分，通常也可以重建。完整业务数据仍应放到数据库。学习阶段你只要记住：Redis 可以持久化，但它的第一定位仍然是高速内存存储。

---

## 15. 内存满了怎么办

Redis 可以配置最大内存。达到上限后，需要淘汰策略决定删哪些 key。常见策略包括：

- 优先删除设置了过期时间的 key
- 优先删除最近最少使用的 key
- 内存满了直接拒绝写入

做缓存时，几乎总是应该：

1. 给缓存 key 设置 TTL
2. 给 Redis 设置最大内存
3. 选择合适的淘汰策略

本演示项目的 key 都带了过期时间，方便你观察内存不会无限堆积。

---

## 16. 对照项目代码阅读

建议按这个顺序读：

1. `config.py`：所有 TTL、限流阈值、队列名
2. `redis_store.py`：key 怎么命名，问题如何变成哈希
3. `cache_service.py`：会话、回答缓存、限流
4. `queue_service.py`：`LPUSH` / `BRPOP`
5. `chat_service.py`：一次提问的完整顺序
6. `worker.py`：消费者如何把慢任务做完
7. `main.py`：命令行交互
8. `inspect_redis.py`：把抽象的 key 打印出来

阅读时抓住一条主线：

**能走缓存就走缓存；走不了缓存，就把慢任务放进队列。**

---

## 17. 动手实验

先启动 Redis，再启动 `worker.py` 和 `main.py`。然后做下面这些实验。

### 实验 1：确认 Redis 活着

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe ping
```

### 实验 2：第一次提问，观察队列

在聊天窗口输入：

```text
什么是缓存
```

你应看到“缓存未命中”“任务已入队”，并且耗时大约 1.5 秒以上。

然后执行：

```bat
cd /d F:\all_cursor_chat\redis-ai-chat-demo
python inspect_redis.py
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

### 实验 5：只开聊天窗口，不开 worker

停掉 worker 后再提问一个新问题。聊天窗口会等待，最后提示超时。这说明队列本身不会生成回复，必须有消费者。

### 实验 6：观察限流

把 `config.py` 里的 `RATE_LIMIT_PER_MINUTE` 临时改成 `3`，连续提问 4 次。第 4 次应被拒绝。实验结束后改回 `10`。

### 实验 7：观察过期

对一个回答缓存 key 执行 `TTL`。等待一段时间后再查，剩余秒数会减少。也可以手动：

```bat
F:\redis\Redis-8.12.0-Windows-x64-cygwin-with-Service\redis-cli.exe EXPIRE 这里换成回答缓存key 10
```

10 秒后再 `GET`，这个缓存就会消失。再问同样的问题，又会重新走队列。

---

## 18. 学完这一版之后，建议继续看什么

1. Redis Stream：更完整的消息队列
2. 缓存击穿时的互斥重建
3. 用 Hash 保存任务状态
4. 把完整聊天记录落到数据库，Redis 只保留最近上下文
5. 给 Redis 设置密码和只监听本机，这是上线前的基本安全要求

你现在这台 Redis 监听 `127.0.0.1:6379`，并且没有设置密码，适合本机学习。不要把它直接暴露到公网。

---

## 19. 一张图记住本项目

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

把这张图和 `chat_service.py` 对着看，Redis 在聊天助手里的位置就会清楚很多。
