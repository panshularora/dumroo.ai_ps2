"""Jobs: the work a person asks for. A Lead owns each job, and only that Lead may finish it."""

import json
import sqlite3
from uuid import uuid4

from trustmesh import clock
from trustmesh.db import insert, log_event
from trustmesh.models import Finish, PlanJob, Refused, read


def create(conn: sqlite3.Connection, lead_id: str, goal: str, lines: list[str]) -> str:
    """Start a job for a Lead. One job runs at a time, which keeps the timeline readable."""
    if conn.execute("SELECT 1 FROM jobs WHERE status = 'running'").fetchone():
        raise Refused("wrong_state", "another job is still running")
    job_id = str(uuid4())
    insert(
        conn,
        "jobs",
        job_id=job_id,
        lead_id=lead_id,
        goal=goal,
        status="running",
        source=json.dumps(lines),
        created_at=clock.now(),
    )
    log_event(conn, "job", f"A person started a job: {goal}", job_id=job_id, agent_id=lead_id)
    return job_id


def require_running(conn: sqlite3.Connection, job_id: str, lead: sqlite3.Row) -> None:
    """Refuse anybody who is not the Lead of this job, and any job that has ended."""
    job = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if job is None:
        raise Refused("not_found", "there is no such job")
    if job["lead_id"] != lead["agent_id"]:
        raise Refused("wrong_party", "this job belongs to another agent")
    if job["status"] != "running":
        raise Refused("wrong_state", f"the job is {job['status']}")


def plan(conn: sqlite3.Connection, lead: sqlite3.Row, body: dict) -> dict:
    """Let the Lead say what it is going to do, and why, before it hires anybody."""
    planned = read(PlanJob, body)
    require_running(conn, planned.job_id, lead)
    log_event(
        conn,
        "plan",
        f"{lead['display_name']} made a plan with {len(planned.steps)} steps.",
        job_id=planned.job_id,
        agent_id=lead["agent_id"],
        details=planned.model_dump(include={"steps"}),
    )
    return {"steps": len(planned.steps)}


def finish(conn: sqlite3.Connection, lead: sqlite3.Row, body: dict) -> dict:
    """Let the Lead say how its job ended."""
    ending = read(Finish, body)
    require_running(conn, ending.job_id, lead)
    result = ending.model_dump(include={"findings", "report"})
    close(conn, ending.job_id, ending.status, ending.reason, result)
    return {"status": ending.status}


def close(
    conn: sqlite3.Connection, job_id: str, status: str, reason: str, result: dict | None = None
) -> None:
    """End a job. Every way a job can end comes through here."""
    conn.execute(
        "UPDATE jobs SET status = ?, reason = ?, result = ?, finished_at = ? WHERE job_id = ?",
        (status, reason, json.dumps(result), clock.now(), job_id),
    )
    message = "The job is done." if status == "done" else f"The job {status}."
    message += f" Reason: {reason}." if reason else ""
    log_event(conn, "job", message, job_id=job_id)
