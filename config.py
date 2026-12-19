"""演示项目配置。连接本机已启动的 Redis，不修改 Redis 安装目录中的任何文件。"""

REDIS_HOST = "127.0.0.1"
REDIS_PORT = 6379
REDIS_DB = 0
REDIS_PASSWORD = None

# 会话历史保留时间：每次读写都会刷新
SESSION_TTL_SECONDS = 1800
# 相同问题的回答缓存
ANSWER_TTL_SECONDS = 600
# 队列结果等待键
RESULT_TTL_SECONDS = 120

# 每个会话每分钟最多提问次数
RATE_LIMIT_PER_MINUTE = 10
RATE_WINDOW_SECONDS = 60

# 会话 List 最多保留的消息条数（用户+助手各算一条）
HISTORY_MAX_MESSAGES = 20

# 模拟大模型耗时，方便观察“走队列”和“走缓存”的差别
FAKE_AI_DELAY_SECONDS = 1.5

# 客户端等待 worker 的最长时间
WAIT_RESULT_TIMEOUT_SECONDS = 20

QUEUE_KEY = "chat:queue:tasks"
KEY_PREFIX = "chat:"
