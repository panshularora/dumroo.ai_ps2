"""Contracts: offered -> accepted -> submitted -> passed or failed.

The network runs the checks and settles the contract, so neither side can decide the result.
"""

import json
import sqlite3
from dataclasses import asdict
from uuid import uuid4

from trustmesh import checks, clock, config, discovery, jobs, trust
from trustmesh.db import insert, log_event
from trustmesh.models import Offer, OnContract, Refused, Review, Submission, read

# Every move that is allowed. Anything else is refused.
MOVES = {
    "offered": {"accepted", "cancelled"},
    "accepted": {"submitted", "failed", "cancelled"},  # failed from here means: too late
    "submitted": {"passed", "failed"},
    "passed": set(),
    "failed": set(),
    "cancelled": set(),  # nobody gains or loses trust
}


# --- What agents can do ---------------------------------------------------------------------


def offer(conn: sqlite3.Connection, requester: sqlite3.Row, body: dict) -> dict:
    """Offer work to one worker, if that worker may do it and the contract is fair."""
    wanted = read(Offer, body)
    if wanted.capability not in checks.WORK:
        raise Refused("bad_request", f"the network cannot check {wanted.capability!r} work")
    if wanted.job_id is not None:
        jobs.require_running(conn, wanted.job_id, requester, wanted.stake)
    worker = _agent(conn, wanted.worker_id)
    if worker["agent_id"] == requester["agent_id"]:
        raise Refused("not_qualified", "an agent cannot hire itself")
    unfit = discovery.why_unfit(conn, worker, wanted.capability, wanted.stake)
    if unfit:
        raise Refused("not_qualified", f"{worker['display_name']} {unfit}")
    canaries = {canary.ip: canary.label for canary in wanted.answer_key}
    unfair = checks.why_unfair(wanted.capability, wanted.input, canaries)
    if unfair:
        raise Refused("unfair_contract", unfair)
    contract_id = str(uuid4())
    insert(
        conn,
        "contracts",
        contract_id=contract_id,
        job_id=wanted.job_id,
        requester_id=requester["agent_id"],
        worker_id=worker["agent_id"],
        capability=wanted.capability,
        stake=wanted.stake,
        input=json.dumps(wanted.input),
        answer_key=json.dumps(canaries),
        state="offered",
        offered_at=clock.now(),
    )
    _log(
        conn,
        _load(conn, contract_id),
        "offered",
        f"{requester['display_name']} offered {worker['display_name']} a {wanted.stake} contract "
        f"for {wanted.capability}.",
    )
    return {"contract_id": contract_id}


def accept(conn: sqlite3.Connection, worker: sqlite3.Row, body: dict) -> dict:
    """Take a contract. Only now does the worker see the input, how it is judged and its time."""
    contract = _load(conn, read(OnContract, body).contract_id)
    _require_worker(contract, worker)
    contract = _move(conn, contract, "accepted", accepted_at=clock.now())
    _log(conn, contract, "accepted", f"{worker['display_name']} accepted the contract.")
    checks_to_pass = [check.__name__ for check in checks.WORK[contract["capability"]].checks]
    return {
        "contract_id": contract["contract_id"],
        "stake": contract["stake"],
        "input": json.loads(contract["input"]),
        "checks": ["schema", *checks_to_pass],
        "seconds": config.ATTEMPT_SECONDS,
    }


def submit(conn: sqlite3.Connection, worker: sqlite3.Row, body: dict) -> dict:
    """Hand in work. The network checks it at once and settles the contract."""
    submission = read(Submission, body)
    contract = _load(conn, submission.contract_id)
    _require_worker(contract, worker)
    output = json.dumps(submission.output)
    contract = _move(conn, contract, "submitted", output=output)
    results = checks.run_checks(
        contract["capability"],
        json.loads(contract["input"]),
        submission.output,
        json.loads(contract["answer_key"]),
    )
    return _view(_settle(conn, contract, results), worker)


def look_at(conn: sqlite3.Connection, agent: sqlite3.Row, body: dict) -> dict:
    """Show a contract to one of its two parties."""
    contract = _load(conn, read(OnContract, body).contract_id)
    if agent["agent_id"] not in (contract["requester_id"], contract["worker_id"]):
        raise Refused("wrong_party", "this contract belongs to two other agents")
    return _view(contract, agent)


def review(conn: sqlite3.Connection, reviewer: sqlite3.Row, body: dict) -> dict:
    """Leave one review on a settled contract. Without a contract there is nothing to review."""
    opinion = read(Review, body)
    contract = conn.execute(
        "SELECT * FROM contracts WHERE contract_id = ? AND state IN ('passed', 'failed')",
        (opinion.contract_id,),
    ).fetchone()
    if contract is None:
        raise Refused("no_settled_contract", "a review needs a contract that has been settled")
    if contract["requester_id"] != reviewer["agent_id"]:
        raise Refused("wrong_party", "only the agent that asked for the work may review it")
    try:
        insert(
            conn,
            "reviews",
            contract_id=opinion.contract_id,
            reviewer_id=reviewer["agent_id"],
            stars=opinion.stars,
            created_at=clock.now(),
        )
    except sqlite3.IntegrityError as error:
        raise Refused("already_reviewed", "one contract gets one review") from error
    worker = _worker_name(conn, contract)
    message = f"{reviewer['display_name']} gave {worker} {opinion.stars} of 5 stars."
    _log(conn, contract, "review", message, stars=opinion.stars)
    return {"counts": contract["state"] == "passed"}


# --- What the network does ------------------------------------------------------------------


def cancel_open(conn: sqlite3.Connection, where: str, *values: str) -> None:
    """Cancel the open contracts of a stopped agent or job. Being stopped never costs trust."""
    for contract in _open_contracts(conn, where, *values):
        worker = _worker_name(conn, contract)
        _move(conn, contract, "cancelled")
        _log(conn, contract, "cancelled", f"The open contract of {worker} was cancelled.")


def close_late(conn: sqlite3.Connection) -> None:
    """Close every contract that ran out of time, by the network's clock and nobody else's word.

    The network does this with every message it gets, so an agent that says nothing any more
    cannot dodge the failure.
    """
    for contract in _open_contracts(conn, "TRUE"):
        started = contract["accepted_at"] or contract["offered_at"]
        if clock.seconds_since(started) <= config.ATTEMPT_SECONDS:
            continue
        if contract["state"] == "accepted":
            reason = f"no answer in {config.ATTEMPT_SECONDS:g} s"
            _settle(conn, contract, [asdict(checks.CheckResult("on_time", False, reason))])
        else:  # it never agreed to anything, so it loses nothing
            worker = _worker_name(conn, contract)
            _move(conn, contract, "cancelled")
            _log(conn, contract, "cancelled", f"{worker} did not answer the offer in time.")


def _settle(conn: sqlite3.Connection, contract: sqlite3.Row, results: list[dict]) -> sqlite3.Row:
    """Write the result and move trust in one transaction, so a contract cannot count twice."""
    worker_id, capability = contract["worker_id"], contract["capability"]
    failed = [result["name"] for result in results if not result["passed"]]
    before = trust.score_of(conn, worker_id, capability)
    contract = _move(
        conn,
        contract,
        "failed" if failed else "passed",
        check_results=json.dumps(results),
    )
    if failed:
        outcome = f"failed the check {' and '.join(failed)}"
        trust.record_failure(conn, contract, outcome)
    else:
        outcome = f"passed all {len(results)} checks"
        trust.record_pass(conn, contract, outcome)
    after = trust.score_of(conn, worker_id, capability)
    moved = f"Trust {trust.mark(before)} -> {trust.mark(after)}."
    message = f"{_worker_name(conn, contract)} {outcome}. {moved}"
    _log(
        conn,
        contract,
        "settled",
        message,
        private={"checks": results},
        passed=not failed,
        before=before,
        after=after,
    )
    return contract


# --- Helpers --------------------------------------------------------------------------------


def _load(conn: sqlite3.Connection, contract_id: str) -> sqlite3.Row:
    contract = conn.execute(
        "SELECT * FROM contracts WHERE contract_id = ?", (contract_id,)
    ).fetchone()
    if contract is None:
        raise Refused("not_found", "there is no such contract")
    return contract


def _open_contracts(conn: sqlite3.Connection, where: str, *values: str) -> list[sqlite3.Row]:
    query = f"SELECT * FROM contracts WHERE state IN ('offered', 'accepted') AND ({where})"
    return conn.execute(query, values).fetchall()


def _move(
    conn: sqlite3.Connection, contract: sqlite3.Row, state: str, **changes: object
) -> sqlite3.Row:
    """Change the state of a contract. This is the only place that does, and MOVES decides."""
    if state not in MOVES[contract["state"]]:
        raise Refused("wrong_state", f"the contract is already {contract['state']}")
    changes["state"] = state
    columns = ", ".join(f"{column} = ?" for column in changes)
    conn.execute(
        f"UPDATE contracts SET {columns} WHERE contract_id = ?",
        (*changes.values(), contract["contract_id"]),
    )
    return conn.execute(
        "SELECT * FROM contracts WHERE contract_id = ?", (contract["contract_id"],)
    ).fetchone()


def _agent(conn: sqlite3.Connection, agent_id: str) -> sqlite3.Row:
    agent = conn.execute("SELECT * FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
    if agent is None:
        raise Refused("not_found", "there is no such agent")
    return agent


def _worker_name(conn: sqlite3.Connection, contract: sqlite3.Row) -> str:
    return _agent(conn, contract["worker_id"])["display_name"]


def _require_worker(contract: sqlite3.Row, agent: sqlite3.Row) -> None:
    permission = checks.WORK[contract["capability"]].permission
    if permission not in json.loads(agent["permissions"]):
        raise Refused("not_permitted", f"this needs the permission {permission}")
    if contract["worker_id"] != agent["agent_id"]:
        raise Refused("wrong_party", "this contract was offered to another agent")


def _view(contract: sqlite3.Row, reader: sqlite3.Row) -> dict:
    """Show what this reader may see. The private half of a check is for the requester only."""
    results = json.loads(contract["check_results"])
    if reader["agent_id"] != contract["requester_id"]:
        results = [{key: r[key] for key in ("name", "passed", "reason")} for r in results]
    return {
        "contract_id": contract["contract_id"],
        "state": contract["state"],
        "output": json.loads(contract["output"]) if contract["output"] else None,
        "checks": results,
    }


def _log(
    conn: sqlite3.Connection,
    contract: sqlite3.Row,
    kind: str,
    message: str,
    private: dict | None = None,
    **facts: object,
) -> None:
    """Log an event, and say which contract, job and agents it is about."""
    log_event(
        conn,
        kind,
        message,
        job_id=contract["job_id"],
        agent_id=contract["worker_id"],
        details={
            "contract_id": contract["contract_id"],
            "requester_id": contract["requester_id"],
            "capability": contract["capability"],
            "stake": contract["stake"],
            **facts,
        },
        private=private,
    )
