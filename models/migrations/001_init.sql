-- 001_init：核心表结构（对应 PROJECT.md 4.2）
-- 迁移只追加，不回头修改已应用的脚本。

CREATE TABLE entries (
    id             TEXT PRIMARY KEY,
    content        TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    source_channel TEXT NOT NULL,
    session_id     TEXT,
    device_id      TEXT,
    metadata       JSON
);
CREATE INDEX idx_entries_created ON entries(created_at);
CREATE INDEX idx_entries_session ON entries(session_id);

CREATE TABLE events (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    description    TEXT,
    start_time     TEXT,
    end_time       TEXT,
    time_precision TEXT NOT NULL DEFAULT 'unknown',
    time_raw       TEXT,
    location       TEXT,
    status         TEXT NOT NULL DEFAULT 'active',
    confidence     REAL,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    revision       INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX idx_events_start ON events(start_time);
CREATE INDEX idx_events_status ON events(status);

CREATE TABLE event_revisions (
    id         TEXT PRIMARY KEY,
    event_id   TEXT NOT NULL REFERENCES events(id),
    snapshot   JSON NOT NULL,
    changed_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_revisions_event ON event_revisions(event_id);

CREATE TABLE entities (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    aliases     JSON,
    description TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX idx_entities_type ON entities(entity_type);
CREATE INDEX idx_entities_name ON entities(name);

CREATE TABLE event_entities (
    event_id  TEXT NOT NULL REFERENCES events(id),
    entity_id TEXT NOT NULL REFERENCES entities(id),
    role      TEXT,
    PRIMARY KEY (event_id, entity_id)
);

CREATE TABLE event_entries (
    event_id TEXT NOT NULL REFERENCES events(id),
    entry_id TEXT NOT NULL REFERENCES entries(id),
    PRIMARY KEY (event_id, entry_id)
);

CREATE TABLE timeline_links (
    id            TEXT PRIMARY KEY,
    from_event_id TEXT NOT NULL REFERENCES events(id),
    to_event_id   TEXT NOT NULL REFERENCES events(id),
    relation_type TEXT NOT NULL,
    description   TEXT,
    confidence    REAL,
    created_at    TEXT NOT NULL
);
CREATE INDEX idx_links_from ON timeline_links(from_event_id);
CREATE INDEX idx_links_to ON timeline_links(to_event_id);

CREATE TABLE topics (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    parent_id      TEXT REFERENCES topics(id),
    status         TEXT NOT NULL DEFAULT 'unexplored',
    coverage_score REAL DEFAULT 0,
    last_probed_at TEXT,
    metadata       JSON
);

CREATE TABLE topic_probes (
    id        TEXT PRIMARY KEY,
    topic_id  TEXT NOT NULL REFERENCES topics(id),
    question  TEXT NOT NULL,
    asked_at  TEXT NOT NULL,
    answered  INTEGER DEFAULT 0,
    entry_id  TEXT REFERENCES entries(id)
);
CREATE INDEX idx_probes_topic ON topic_probes(topic_id);
