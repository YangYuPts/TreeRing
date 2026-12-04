-- 002：阶段零补充（软删除、管道失败表）

ALTER TABLE entries ADD COLUMN deleted_at TEXT;

CREATE TABLE pipeline_failures (
    id          TEXT PRIMARY KEY,
    entry_id    TEXT NOT NULL,
    stage       TEXT,
    error       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    retried_at  TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_failures_entry ON pipeline_failures(entry_id);
