"""Human control: stop one agent, one job, or everything.

A stop is a row in the database, and the network reads it on every message. So it works on an
agent that is busy right now, and it survives a restart of the server.
"""

import sqlite3

from trustmesh import contracts, jobs
from trustmesh.db import log_event
from trustmesh.models import Refused

STATUS_AFTER = {"pause": "paused", "resume": "active", "quarantine": "quarantined"}


def change_agent(
    conn: sqlite3.Connection, agent_id: str, action: str, who: str = "A person"
) -> None:
    """Pause, resume or quarantine one agent. A stopped agent loses its open contracts."""
    agent = conn.execute("SELECT * FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
    if agent is None:
        raise Refused("not_found", "there is no such agent")
    status = STATUS_AFTER[action]
    conn.execute("UPDATE agents SET status = ? WHERE agent_id = ?", (status, agent_id))
    log_event(conn, "control", f"{who} set {agent['display_name']} to {status}.", agent_id=agent_id)
    if status != "active":
        contracts.cancel_open(conn, "worker_id = ? OR requester_id = ?", agent_id, agent_id)
        _stop_jobs(conn, "lead_id = ?", agent_id, reason="its Lead was stopped")


def stop_job(conn: sqlite3.Connection, job_id: str) -> None:
    """Stop one job. The agents stay active."""
    _stop_jobs(conn, "job_id = ?", job_id, reason="a person stopped it")


def stop_all(conn: sqlite3.Connection) -> None:
    """Stop every agent and every job at once."""
    _set_stop_all(conn, "on")
    log_event(conn, "control", "A person pressed STOP ALL. No agent can act until it is lifted.")
    contracts.cancel_open(conn, "TRUE")
    _stop_jobs(conn, "TRUE", reason="a person pressed STOP ALL")


def resume_all(conn: sqlite3.Connection) -> None:
    """Lift STOP ALL. Agents that were paused or quarantined one by one stay that way."""
    _set_stop_all(conn, "off")
    log_event(conn, "control", "A person lifted STOP ALL. Stopped jobs do not start again.")


def everything_is_stopped(conn: sqlite3.Connection) -> bool:
    """Say whether STOP ALL is on."""
    row = conn.execute("SELECT value FROM settings WHERE name = 'stop_all'").fetchone()
    return row is not None and row["value"] == "on"


def close_unfinished(conn: sqlite3.Connection, reason: str) -> None:
    """Close whatever is still open, after a crash, a restart or an error in an agent."""
    contracts.cancel_open(conn, "TRUE")
    for job in conn.execute("SELECT * FROM jobs WHERE status = 'running'").fetchall():
        jobs.close(conn, job["job_id"], "failed", reason)


def _set_stop_all(conn: sqlite3.Connection, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO settings VALUES ('stop_all', ?)", (value,))


def _stop_jobs(conn: sqlite3.Connection, where: str, *values: str, reason: str) -> None:
    query = f"SELECT * FROM jobs WHERE status = 'running' AND ({where})"
    for job in conn.execute(query, values).fetchall():
        contracts.cancel_open(conn, "job_id = ?", job["job_id"])
        jobs.close(conn, job["job_id"], "stopped", reason)
