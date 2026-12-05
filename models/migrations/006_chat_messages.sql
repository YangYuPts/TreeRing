-- 006: 聊天式记录。对话历史单独存放，entries 仍是唯一的事实来源。
CREATE TABLE IF NOT EXISTS chat_messages (
    id         TEXT PRIMARY KEY,
    role       TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content    TEXT NOT NULL,
    question   TEXT,                         -- 助手追问的 JSON：{"text","target"}
    entry_id   TEXT,                         -- 用户消息对应的 entry
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_created ON chat_messages(created_at);
