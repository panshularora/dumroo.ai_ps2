"""The database: tables, transactions and the event log."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from trustmesh import clock

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    agent_id      TEXT PRIMARY KEY,
    public_key    TEXT NOT NULL UNIQUE,
    display_name  TEXT NOT NULL,
    owner         TEXT NOT NULL,            -- self-declared
    description   TEXT NOT NULL,
    capabilities  TEXT NOT NULL,            -- JSON list
    permissions   TEXT NOT NULL,            -- JSON list, granted by the network
    status        TEXT NOT NULL,            -- active, paused or quarantined
    is_seed       INTEGER NOT NULL,         -- set from the server's config only
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nonces (
    agent_id TEXT NOT NULL,
    nonce    TEXT NOT NULL,
    seen_at  TEXT NOT NULL,
    PRIMARY KEY (agent_id, nonce)           -- the same message can never count twice
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id      TEXT PRIMARY KEY,
    lead_id     TEXT NOT NULL REFERENCES agents,
    goal        TEXT NOT NULL,
    status      TEXT NOT NULL,              -- running, done, failed or stopped
    reason      TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL,              -- JSON list of log lines, hidden while running
    result      TEXT,                       -- JSON: the findings and the report
    created_at  TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS contracts (
    contract_id   TEXT PRIMARY KEY,
    job_id        TEXT REFERENCES jobs,
    requester_id  TEXT NOT NULL REFERENCES agents,
    worker_id     TEXT NOT NULL REFERENCES agents,
    capability    TEXT NOT NULL,
    stake         TEXT NOT NULL,            -- trial or normal
    input         TEXT NOT NULL,            -- JSON, what the worker sees
    input_hash    TEXT NOT NULL,
    answer_key    TEXT NOT NULL,            -- JSON, the canaries: never shown to the worker
    state         TEXT NOT NULL,
    output        TEXT,                     -- JSON
    check_results TEXT NOT NULL DEFAULT '[]',
    offered_at    TEXT NOT NULL,
    accepted_at   TEXT,
    submitted_at  TEXT,
    settled_at    TEXT
);
CREATE TABLE IF NOT EXISTS evidence (
    evidence_id  INTEGER PRIMARY KEY,
    agent_id     TEXT NOT NULL REFERENCES agents,
    capability   TEXT NOT NULL,             -- '*' counts for every capability
    kind         TEXT NOT NULL,             -- pass, fail or strike
    good         REAL NOT NULL,
    bad          REAL NOT NULL,
    contract_id  TEXT UNIQUE REFERENCES contracts,  -- one contract counts once
    requester_id TEXT REFERENCES agents,
    why          TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    contract_id TEXT PRIMARY KEY REFERENCES contracts,  -- one review for each contract
    reviewer_id TEXT NOT NULL REFERENCES agents,
    stars       INTEGER NOT NULL,
    comment     TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    number    INTEGER PRIMARY KEY,
    body      TEXT NOT NULL,                -- JSON, exactly as it was signed
    signature TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    event_id   INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    kind       TEXT NOT NULL,
    message    TEXT NOT NULL,               -- one plain sentence for people
    job_id     TEXT,
    agent_id   TEXT,
    details    TEXT NOT NULL,               -- JSON, public
    private    TEXT NOT NULL                -- JSON, only for the owner of the network
);
CREATE TABLE IF NOT EXISTS settings (
    name  TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Database:
    """One SQLite file. Every change goes through a transaction."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as conn:
            for statement in SCHEMA.split(";\n"):
                conn.execute(statement)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Do everything inside the block, or nothing at all, and one block at a time.

        BEGIN IMMEDIATE takes the write lock at the start, so two requests can never both
        read "not settled yet" and then both settle the same contract.
        """
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        # Do not wait for the disk. A crash of this program loses nothing, only a power cut could,
        # and the attacks make thousands of small changes.
        conn.execute("PRAGMA synchronous = OFF")
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def insert(conn: sqlite3.Connection, table: str, **values: object) -> int:
    """Add one row and return its number. Table and column names come from our code only."""
    columns = ", ".join(values)
    marks = ", ".join("?" * len(values))
    cursor = conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())
    )
    return cursor.lastrowid


def log_event(
    conn: sqlite3.Connection,
    kind: str,
    message: str,
    *,
    job_id: str | None = None,
    agent_id: str | None = None,
    details: dict | None = None,
    private: dict | None = None,
) -> None:
    """Write down what happened, as a sentence a person can read."""
    insert(
        conn,
        "events",
        created_at=clock.now(),
        kind=kind,
        message=message,
        job_id=job_id,
        agent_id=agent_id,
        details=json.dumps(details or {}),
        private=json.dumps(private or {}),
    )
