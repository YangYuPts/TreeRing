-- P0：任务持久化、幂等写入、章节时间戳与向量元信息。

ALTER TABLE entries ADD COLUMN idempotency_key TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_entries_idempotency
    ON entries(idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS pipeline_jobs (
    id               TEXT PRIMARY KEY,
    entry_id         TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'queued',
    attempts         INTEGER NOT NULL DEFAULT 0,
    next_retry_at    TEXT,
    last_error       TEXT,
    events_created   INTEGER NOT NULL DEFAULT 0,
    entities_created INTEGER NOT NULL DEFAULT 0,
    merged_count     INTEGER NOT NULL DEFAULT 0,
    followup_id      TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON pipeline_jobs(status, next_retry_at);
CREATE INDEX IF NOT EXISTS idx_jobs_entry ON pipeline_jobs(entry_id);

ALTER TABLE chapters ADD COLUMN updated_at TEXT;

-- 向量缓存元信息：同维度换模型也要重建（P0）。
CREATE TABLE IF NOT EXISTS vec_meta (
    kind       TEXT PRIMARY KEY,
    model      TEXT,
    dim        INTEGER,
    indexed_at TEXT
);
