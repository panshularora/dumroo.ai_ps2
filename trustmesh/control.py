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
    if agent["status"] == "quarantined" and action == "pause":
        # Quarantine makes an agent's praise worthless. A mere pause would bring it back.
        raise Refused("wrong_state", "a quarantined agent is already stopped")
    status = STATUS_AFTER[action]
    conn.execute("UPDATE agents SET status = ? WHERE agent_id = ?", (status, agent_id))
    log_event(conn, "control", f"{who} set {agent['display_name']} to {status}.", agent_id=agent_id)
    if status != "active":
        contracts.cancel_open(conn, "worker_id = ? OR requester_id = ?", agent_id, agent_id)
        _end_jobs(conn, "stopped", "its Lead was stopped", "lead_id = ?", agent_id)


def stop_job(conn: sqlite3.Connection, job_id: str) -> None:
    """Stop one job. The agents stay active."""
    _end_jobs(conn, "stopped", "a person stopped it", "job_id = ?", job_id)


def fail_job(conn: sqlite3.Connection, job_id: str, reason: str) -> None:
    """Close one job that its Lead did not finish. Everybody else goes on."""
    _end_jobs(conn, "failed", reason, "job_id = ?", job_id)


def stop_all(conn: sqlite3.Connection) -> None:
    """Stop every agent and every job at once."""
    _set_stop_all(conn, "on")
    log_event(conn, "control", "A person stopped everything. No agent can act now.")
    contracts.cancel_open(conn, "TRUE")
    _end_jobs(conn, "stopped", "a person stopped everything", "TRUE")


def resume_all(conn: sqlite3.Connection) -> None:
    """Let everybody work again. Agents that were stopped one by one stay that way."""
    _set_stop_all(conn, "off")
    log_event(conn, "control", "A person let everybody work again. Stopped jobs do not go on.")


def everything_is_stopped(conn: sqlite3.Connection) -> bool:
    """Say whether a person has stopped all agents at once."""
    row = conn.execute("SELECT value FROM settings WHERE name = 'stop_all'").fetchone()
    return row is not None and row["value"] == "on"


def close_everything(conn: sqlite3.Connection, reason: str) -> None:
    """Close whatever is still open when the server stops, or starts again after a crash."""
    contracts.cancel_open(conn, "TRUE")
    _end_jobs(conn, "failed", reason, "TRUE")


def _set_stop_all(conn: sqlite3.Connection, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO settings VALUES ('stop_all', ?)", (value,))


def _end_jobs(conn: sqlite3.Connection, status: str, reason: str, where: str, *values: str) -> None:
    """Close the running jobs that fit, together with their open contracts."""
    query = f"SELECT * FROM jobs WHERE status = 'running' AND ({where})"
    for job in conn.execute(query, values).fetchall():
        contracts.cancel_open(conn, "job_id = ?", job["job_id"])
        jobs.close(conn, job["job_id"], status, reason)
