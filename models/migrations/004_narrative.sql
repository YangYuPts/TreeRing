-- 004: 章节（时期/主题）、事件归属、阅读视图缓存、记录后追问会话
-- 事件仍是唯一存储单位；story_views 只是可重建的叙事缓存。

ALTER TABLE timeline_links ADD COLUMN evidence TEXT;
ALTER TABLE timeline_links ADD COLUMN status TEXT NOT NULL DEFAULT 'proposed';
ALTER TABLE timeline_links ADD COLUMN created_by TEXT NOT NULL DEFAULT 'ai';

CREATE TABLE IF NOT EXISTS chapters (
    id             TEXT PRIMARY KEY,
    kind           TEXT NOT NULL,                  -- 'period' | 'theme'
    name           TEXT NOT NULL,
    parent_id      TEXT REFERENCES chapters(id),
    time_start     TEXT,
    time_end       TEXT,
    summary        TEXT,
    coverage_score REAL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'active',
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chapters_kind ON chapters(kind);

CREATE TABLE IF NOT EXISTS event_chapters (
    event_id   TEXT NOT NULL REFERENCES events(id),
    chapter_id TEXT NOT NULL REFERENCES chapters(id),
    role       TEXT NOT NULL DEFAULT 'member',     -- 'period' | 'theme'
    PRIMARY KEY (event_id, chapter_id)
);
CREATE INDEX IF NOT EXISTS idx_event_chapters_chapter ON event_chapters(chapter_id);

CREATE TABLE IF NOT EXISTS story_views (
    id          TEXT PRIMARY KEY,
    chapter_id  TEXT REFERENCES chapters(id),
    event_ids   TEXT NOT NULL,                     -- JSON 数组
    title       TEXT,
    narrative   TEXT,
    fingerprint TEXT NOT NULL UNIQUE,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS followup_sessions (
    id          TEXT PRIMARY KEY,
    entry_id    TEXT NOT NULL REFERENCES entries(id),
    event_ids   TEXT,
    questions   TEXT NOT NULL,
    asked_count INTEGER NOT NULL DEFAULT 0,
    short_answers INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'open',      -- 'open' | 'closed' | 'dismissed'
    stop_reason TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_followups_entry ON followup_sessions(entry_id);
