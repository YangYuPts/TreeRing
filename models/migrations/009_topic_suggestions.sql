-- 009: 话题建议持久化与去重（阶段二：AI 归纳主题、忽略记录）
-- 规则候选（实体/章节/关键词/未完成线索/时间空白）实时计算；
-- 只有 AI 归纳主题与「用户忽略过的建议」落库，避免重复提示。
CREATE TABLE IF NOT EXISTS topic_suggestions (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'ai_theme',   -- 'ai_theme' | 'open_thread' | 'time_gap' | 'dismissed'
    reason     TEXT,
    source     TEXT NOT NULL DEFAULT 'ai',
    event_ids  TEXT,                                -- JSON 数组
    status     TEXT NOT NULL DEFAULT 'pending',     -- 'pending' | 'accepted' | 'dismissed'
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_topic_suggestions_status ON topic_suggestions(status);
CREATE INDEX IF NOT EXISTS idx_topic_suggestions_name ON topic_suggestions(name);
