def test_migrations_applied(client):
    db = client.app.state.db
    versions = [row[0] for row in db.conn.execute("SELECT version FROM schema_version")]
    assert 1 in versions

    tables = {
        row[0]
        for row in db.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    expected = {
        "entries",
        "events",
        "event_revisions",
        "entities",
        "event_entities",
        "event_entries",
        "timeline_links",
        "topics",
        "topic_probes",
        "schema_version",
    }
    assert expected <= tables


def test_vector_tables_created(client):
    db = client.app.state.db
    assert db.vector_enabled is True
    names = {
        row[0]
        for row in db.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"vec_entries", "vec_events"} <= names


def test_foreign_keys_enforced(client):
    db = client.app.state.db
    assert db.conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
