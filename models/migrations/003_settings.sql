-- 003: 用户可编辑的模型/管道设置（非敏感项）。
-- 密钥不落库：AI_API_KEY 仍只存在于环境变量 / .env 文件。

CREATE TABLE IF NOT EXISTS app_settings (
    key        TEXT PRIMARY KEY,  -- primary | fallback | embedding | proactive
    value      TEXT NOT NULL,     -- JSON
    updated_at TEXT NOT NULL
);
