-- 008: 关联确认闭环 + 话题 MVP + 单活跃追问会话
PRAGMA foreign_keys = ON;

-- 话题与事件的聚合关系（话题只做聚合与浏览，不自动改写事件）
CREATE TABLE topic_events (
    topic_id   TEXT NOT NULL REFERENCES topics(id),
    event_id   TEXT NOT NULL REFERENCES events(id),
    source     TEXT NOT NULL DEFAULT 'user',   -- 'user' | 'suggestion'
    created_at TEXT NOT NULL,
    PRIMARY KEY (topic_id, event_id)
);

CREATE INDEX idx_topic_events_event ON topic_events(event_id);

-- 一个 entry 同时只允许一个 open 的追问会话（D072）
CREATE UNIQUE INDEX idx_followup_open_entry
    ON followup_sessions(entry_id) WHERE status = 'open';

-- 关联确认的查询走 status + created_at
CREATE INDEX idx_links_created ON timeline_links(created_at);

-- 用户何时确认/拒绝（accept、reject 各写一次）
ALTER TABLE timeline_links ADD COLUMN decided_at TEXT;

-- 话题创建时间（原 topics 表没有）
ALTER TABLE topics ADD COLUMN created_at TEXT;
