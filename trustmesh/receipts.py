"""Receipts, our own extra feature: a signed copy of every checked contract and every review.

A score is calculated from rows in a database, so whoever can edit that file could edit a
reputation. Receipts make that visible. Each one is signed by the network and holds the
fingerprint of the one before it, so a row cannot be changed, added or removed unnoticed.

The limits: the network signs its own receipts, so this shows later changes and not a dishonest
network. The list of agents is not covered, so nobody notices if a quarantine is lifted by hand.
And if the newest rows are cut off together with their receipts, only somebody who wrote down the
last fingerprint will notice.
"""

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from nacl.signing import SigningKey

from trustmesh import identity
from trustmesh.db import insert

# What a receipt vouches for: the rows that scores are made of, and the contract behind them.
FACTS = {
    "evidence": """SELECT evidence.*, state, input, output, check_results
                   FROM evidence LEFT JOIN contracts USING (contract_id)
                   WHERE evidence.rowid = ?""",
    "reviews": "SELECT * FROM reviews WHERE rowid = ?",
}


@contextmanager
def for_new_rows(conn: sqlite3.Connection, key: SigningKey) -> Iterator[None]:
    """Write a receipt for every row that is added to these tables inside the block.

    A row that somebody added by hand before is left alone, so it never gets a receipt.
    """
    before = {table: _last_row(conn, table) for table in FACTS}
    yield
    for table, last in before.items():
        for row in range(last + 1, _last_row(conn, table) + 1):
            facts = {"table": table, "row": row, "facts": _facts(conn, table, row)}
            body = json.dumps({"previous": last_fingerprint(conn), **facts})
            insert(conn, "receipts", body=body, signature=identity.sign(key, {"receipt": body}))


def last_fingerprint(conn: sqlite3.Connection) -> str:
    """Return the fingerprint of the newest receipt, or nothing if there is none yet."""
    newest = conn.execute("SELECT body FROM receipts ORDER BY number DESC LIMIT 1").fetchone()
    return _fingerprint(newest["body"]) if newest else ""


def check_all(conn: sqlite3.Connection, public_key: str) -> dict:
    """Compare the database with its receipts, and say what came out."""
    return {
        "count": conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0],
        "problem": first_problem(conn, public_key),
        "fingerprint": last_fingerprint(conn),
    }


def first_problem(conn: sqlite3.Connection, public_key: str) -> str | None:
    """Go through all receipts in order. Describe the first thing that is wrong, or return None."""
    previous, signed = "", set()
    for receipt in conn.execute("SELECT * FROM receipts ORDER BY number").fetchall():
        name, body = f"receipt {receipt['number']}", receipt["body"]
        if not identity.is_signed_by(public_key, {"receipt": body}, receipt["signature"]):
            return f"{name} was altered: it does not fit its signature"
        content = json.loads(body)  # safe to read: we wrote it ourselves
        if content["previous"] != previous:
            return f"{name} does not follow the one before it: a receipt is missing"
        table, row = content["table"], content["row"]
        difference = _difference(content["facts"], _facts(conn, table, row))
        if difference:
            return f"{table} row {row} {difference} (see {name})"
        previous = _fingerprint(body)
        signed.add((table, row))
    for table in FACTS:
        for (row,) in conn.execute(f"SELECT rowid FROM {table}").fetchall():
            if (table, row) not in signed:
                return f"{table} row {row} has no receipt: it was added by hand"
    return None


def _facts(conn: sqlite3.Connection, table: str, row: int) -> dict | None:
    """Read what a receipt says about a row. The long texts are kept as fingerprints."""
    found = conn.execute(FACTS[table], (row,)).fetchone()
    if found is None:
        return None
    facts = dict(found)
    for name in ("input", "output", "check_results"):
        if facts.get(name):
            facts[name] = _fingerprint(facts[name])
    return facts


def _difference(signed: dict, today: dict | None) -> str | None:
    """Say how a row differs from its receipt, or None if it does not."""
    if today is None:
        return "was removed"
    for name, value in signed.items():
        if today[name] != value:
            return f"was altered: {name} is {today[name]!r}, but {value!r} was signed"
    return None


def _fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _last_row(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f"SELECT COALESCE(MAX(rowid), 0) FROM {table}").fetchone()[0]
