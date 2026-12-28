"""Trust: evidence in, score out.

A score is never stored. It is calculated from the evidence every time, so a person can always
ask why. Only record_pass, record_failure and record_strike add evidence. A review can shade a
pass, and a quarantine makes everything void that the agent has vouched for.
"""

import sqlite3

from trustmesh import clock, config
from trustmesh.db import insert

# --- The formulas ---------------------------------------------------------------------------


def score(good: float, bad: float) -> float:
    """Return 0 for a stranger, and move towards 1 with every piece of checked work."""
    return good / (good + bad + config.PRIOR)


def mark(score: float) -> int:
    """Turn a score into what people see: a mark from 0 to 100, like in school."""
    return int(score * 100 + 0.5)


def review_factor(stars: int | None) -> float:
    """Let a review shade a passed contract a little. It can never create trust by itself."""
    stars = config.DEFAULT_STARS if stars is None else stars
    return config.REVIEW_BASE + config.REVIEW_SHARE * stars / 5


# --- Reading --------------------------------------------------------------------------------


def evidence_for(conn: sqlite3.Connection, agent_id: str, capability: str) -> list[dict]:
    """Return every row behind a score, with reviews applied and void rows set to zero.

    A row is void when the agent that gave it was quarantined. Because scores are calculated
    and not stored, everything that agent vouched for falls at once.
    """
    rows = conn.execute(
        """SELECT evidence.*, reviews.stars,
                  requester.display_name AS requester_name,
                  COALESCE(requester.is_seed, 0) AS from_seed,
                  COALESCE(requester.status = 'quarantined', 0) AS void
           FROM evidence
           LEFT JOIN reviews USING (contract_id)
           LEFT JOIN agents AS requester ON requester.agent_id = evidence.requester_id
           WHERE evidence.agent_id = ? AND evidence.capability IN (?, '*')
           ORDER BY evidence_id""",
        (agent_id, capability),
    )
    evidence = [dict(row) for row in rows]
    for row in evidence:
        row["good"] = 0.0 if row["void"] else row["good"] * review_factor(row["stars"])
        row["bad"] = 0.0 if row["void"] else row["bad"]
    return evidence


def score_of(conn: sqlite3.Connection, agent_id: str, capability: str) -> float:
    """Return the trust of one agent for one kind of work."""
    rows = evidence_for(conn, agent_id, capability)
    return score(sum(row["good"] for row in rows), sum(row["bad"] for row in rows))


def standing_of(conn: sqlite3.Connection, agent: sqlite3.Row, capability: str) -> float:
    """Say how much a contract counts when this agent is the one who asked for the work.

    Only work that a seed has checked gives an ordinary agent any standing. If praise from other
    ordinary agents counted here too, a ring of empty accounts could vouch in circles and
    create trust from nothing.
    """
    if agent["is_seed"]:
        return config.SEED_STANDING
    rows = evidence_for(conn, agent["agent_id"], capability)
    good_from_seeds = sum(row["good"] for row in rows if row["from_seed"])
    return config.OTHER_STANDING * score(good_from_seeds, sum(row["bad"] for row in rows))


# --- Writing: the only three ways to add evidence -------------------------------------------


def record_pass(conn: sqlite3.Connection, contract: sqlite3.Row, why: str) -> None:
    """Good work was checked. Repeats between the same two agents count less and less."""
    earlier_passes = conn.execute(
        """SELECT COUNT(*) FROM evidence
           WHERE kind = 'pass' AND agent_id = ? AND requester_id = ? AND capability = ?""",
        (contract["worker_id"], contract["requester_id"], contract["capability"]),
    ).fetchone()[0]
    good = _weight(conn, contract) * config.REPEAT_DECAY**earlier_passes
    _add(conn, contract, kind="pass", good=good, bad=0.0, why=why)


def record_failure(conn: sqlite3.Connection, contract: sqlite3.Row, why: str) -> None:
    """Work failed its checks. This does not shrink with repeats."""
    bad = config.FAILURE_WEIGHT * _weight(conn, contract)
    _add(conn, contract, kind="fail", good=0.0, bad=bad, why=why)


def record_strike(conn: sqlite3.Connection, agent_id: str, why: str) -> None:
    """Record that an agent was proven to sign as somebody else. It hurts every capability."""
    insert(
        conn,
        "evidence",
        agent_id=agent_id,
        capability="*",
        kind="strike",
        good=0.0,
        bad=config.STRIKE_WEIGHT,
        why=why,
        created_at=clock.now(),
    )


def _weight(conn: sqlite3.Connection, contract: sqlite3.Row) -> float:
    """Weigh a contract at the moment it settles. An owner cannot vouch for its own agents."""
    find = "SELECT * FROM agents WHERE agent_id = ?"
    requester = conn.execute(find, (contract["requester_id"],)).fetchone()
    worker = conn.execute(find, (contract["worker_id"],)).fetchone()
    if requester["owner"] == worker["owner"]:
        return 0.0
    return standing_of(conn, requester, contract["capability"])


def _add(
    conn: sqlite3.Connection, contract: sqlite3.Row, kind: str, good: float, bad: float, why: str
) -> None:
    insert(
        conn,
        "evidence",
        agent_id=contract["worker_id"],
        capability=contract["capability"],
        kind=kind,
        good=good,
        bad=bad,
        contract_id=contract["contract_id"],
        requester_id=contract["requester_id"],
        why=why,
        created_at=clock.now(),
    )
