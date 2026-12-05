-- 005：回收站。删除变成软删除，保留 deleted_at 供恢复与过期清理。
ALTER TABLE events ADD COLUMN deleted_at TEXT;
CREATE INDEX idx_events_deleted ON events(deleted_at);
UPDATE events SET deleted_at = updated_at
 WHERE status = 'deleted' AND deleted_at IS NULL;
