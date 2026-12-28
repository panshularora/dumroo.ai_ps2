"""Discovery: who can do this work, and why was everybody else left out?

No model is used here. Hiring decisions have to be explainable and repeatable.
"""

import json
import sqlite3

from trustmesh import checks, config, jobs, trust
from trustmesh.db import log_event
from trustmesh.models import Discover, Refused, read


def discover(conn: sqlite3.Connection, requester: sqlite3.Row, body: dict) -> dict:
    """Find the best worker, and say for every agent that offers this work why it was left out."""
    wanted = read(Discover, body)
    if wanted.capability not in checks.WORK:
        raise Refused("bad_request", f"the network cannot check {wanted.capability!r} work")
    if wanted.job_id is not None:
        jobs.require_running(conn, wanted.job_id, requester, wanted.stake)
    considered = [
        {
            "agent_id": agent["agent_id"],
            "display_name": agent["display_name"],
            "score": trust.score_of(conn, agent["agent_id"], wanted.capability),
            "left_out": _why_not_for(conn, requester, agent, wanted)
            or why_unfit(conn, agent, wanted.capability, wanted.stake),
        }
        for agent in conn.execute("SELECT * FROM agents ORDER BY rowid").fetchall()
        if wanted.capability in json.loads(agent["capabilities"])
    ]
    # Sorting keeps the order of equal scores, so a tie goes to the agent that joined first.
    # An agent ID would be a bad tie-break: anybody can make keys until they get a low one.
    considered.sort(key=lambda agent: agent["score"], reverse=True)
    choice = next((agent for agent in considered if agent["left_out"] is None), None)
    result = {"choice": choice, "considered": considered}
    log_event(
        conn,
        "discovery",
        _sentence(requester, wanted, result),
        job_id=wanted.job_id,
        agent_id=requester["agent_id"],
        details={"capability": wanted.capability, "bar": config.MIN_TRUST[wanted.stake], **result},
    )
    return result


def why_unfit(
    conn: sqlite3.Connection, agent: sqlite3.Row, capability: str, stake: str
) -> str | None:
    """Give the reason why an agent may not do this work for anybody, or None if it may."""
    if capability not in json.loads(agent["capabilities"]):
        return f"does not offer {capability}"
    if agent["status"] != "active":
        return f"is {agent['status']}"
    permission = checks.WORK[capability].permission
    if permission not in json.loads(agent["permissions"]):
        return f"does not hold the permission {permission}"
    score = trust.score_of(conn, agent["agent_id"], capability)
    if score < config.MIN_TRUST[stake]:
        pass_mark = trust.mark(config.MIN_TRUST[stake])
        return f"has too little trust ({trust.mark(score)}, and the pass mark is {pass_mark})"
    return None


def _why_not_for(
    conn: sqlite3.Connection, requester: sqlite3.Row, agent: sqlite3.Row, wanted: Discover
) -> str | None:
    """Give the reason why an agent does not suit this requester, or None if it does."""
    if agent["agent_id"] == requester["agent_id"]:
        return "is the one who is asking"
    if agent["owner"] == requester["owner"]:
        return "has the same owner as the one who is asking"
    if agent["agent_id"] in wanted.exclude:
        return "already tried this job"
    if wanted.stake == "trial" and _was_judged(conn, agent, wanted.capability):
        return "is not a newcomer"
    return None


def _was_judged(conn: sqlite3.Connection, agent: sqlite3.Row, capability: str) -> bool:
    """Say whether an agent had its chance: all of its trials, or a failure.

    Only work for a seed counts. Otherwise a stranger could give a newcomer one tiny contract,
    and the newcomer would never get its trials. One passed trial is not enough: if a person
    stopped everything after it, the agent would be stuck below the bar for ever.
    """
    evidence = trust.evidence_for(conn, agent["agent_id"], capability)
    from_seeds = [row for row in evidence if row["from_seed"] and not row["void"]]
    return len(from_seeds) >= config.TRIALS_PER_NEWCOMER or any(row["bad"] for row in from_seeds)


def _sentence(requester: sqlite3.Row, wanted: Discover, result: dict) -> str:
    choice = result["choice"]
    asked = f"{requester['display_name']} asked who can do {wanted.capability}."
    offered = f"{len(result['considered'])} offer it"
    if choice is None:
        return f"{asked} {offered}, but nobody qualifies."
    best = f"{choice['display_name']} (trust {trust.mark(choice['score'])})"
    return f"{asked} {offered}. Best choice: {best}."
