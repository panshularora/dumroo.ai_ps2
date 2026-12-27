"""What people can see. These functions only read."""

import json
import sqlite3
from collections import Counter

from trustmesh import checks, trust
from trustmesh.models import Refused


def agents(conn: sqlite3.Connection) -> list[dict]:
    """List every agent with its owner, its rights and its trust."""
    rows = conn.execute("SELECT * FROM agents ORDER BY rowid").fetchall()
    names = Counter(row["display_name"].lower() for row in rows)
    result = []
    for row in rows:
        capabilities = json.loads(row["capabilities"])
        result.append(
            {
                "agent_id": row["agent_id"],
                "display_name": row["display_name"],
                "name_clash": names[row["display_name"].lower()] > 1,
                "owner": row["owner"],
                "description": row["description"],
                "capabilities": capabilities,
                "permissions": json.loads(row["permissions"]),
                "status": row["status"],
                "is_seed": bool(row["is_seed"]),
                "trust": {
                    name: trust.score_of(conn, row["agent_id"], name)
                    for name in capabilities
                    if name in checks.WORK
                },
            }
        )
    return result


def why_this_score(conn: sqlite3.Connection, agent_id: str) -> dict[str, dict]:
    """Show the evidence behind each score of one agent."""
    row = conn.execute("SELECT * FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
    if row is None:
        raise Refused("not_found", "there is no such agent")
    result = {}
    for capability in json.loads(row["capabilities"]):
        if capability in checks.WORK:
            evidence = trust.evidence_for(conn, agent_id, capability)
            good, bad = sum(e["good"] for e in evidence), sum(e["bad"] for e in evidence)
            result[capability] = {
                "good": good,
                "bad": bad,
                "score": trust.score(good, bad),
                "evidence": evidence,
            }
    return result


def events(conn: sqlite3.Connection, after: int, for_owner: bool) -> list[dict]:
    """List what happened, oldest first. Only the owner sees the private half."""
    rows = conn.execute("SELECT * FROM events WHERE event_id > ? ORDER BY event_id", (after,))
    result = []
    for row in rows:
        event = {**dict(row), "details": json.loads(row["details"])}
        private = json.loads(event.pop("private"))
        if for_owner:
            event["private"] = private
        result.append(event)
    return result


def job(conn: sqlite3.Connection, job_id: str) -> dict:
    """Show one job in full: for its owner only, because it holds the log and the canaries."""
    row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if row is None:
        raise Refused("not_found", "there is no such job")
    result = json.loads(row["result"]) if row["result"] else None
    # Trials that were held for the job are left out here. They are in the timeline.
    contracts = conn.execute(
        """SELECT contracts.*, agents.display_name AS worker_name FROM contracts
           JOIN agents ON agents.agent_id = contracts.worker_id
           WHERE job_id = ? AND stake = 'normal' ORDER BY contracts.rowid""",
        (job_id,),
    )
    return {
        "job_id": job_id,
        "goal": row["goal"],
        "status": row["status"],
        "reason": row["reason"],
        "findings": result["findings"] if result else [],
        "report": result["report"] if result else None,
        "lines": json.loads(row["source"]),
        "contracts": [
            {
                "worker_name": contract["worker_name"],
                "capability": contract["capability"],
                "state": contract["state"],
                "checks": json.loads(contract["check_results"]),
            }
            for contract in contracts
        ],
    }


def latest_job(conn: sqlite3.Connection) -> dict | None:
    """Say which job came last and how it is going, without anything secret."""
    row = conn.execute(
        "SELECT job_id, status, reason FROM jobs ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    return dict(row) if row else None
