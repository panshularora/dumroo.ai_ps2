"""The life of a contract: allowed moves, deadlines, reviews, and never counting twice."""

import sqlite3

import pytest

from trustmesh import config, contracts, logs, trust
from trustmesh.agents.base import Worker
from trustmesh.agents.detector import Detector
from trustmesh.models import Refused
from trustmesh.office import DETECTOR


@pytest.fixture
def detector(office):
    return office.join(Detector, DETECTOR, with_trials=True)


@pytest.fixture
def offer(office, detector):
    """Offer Detector a real contract, and leave it to the test to go on from there."""
    lines, _ = logs.generate(7)
    mixed = logs.plant_canaries(lines, 7)

    def make_offer(**changes):
        body = {
            "worker_id": detector.agent_id,
            "capability": "log.detect",
            "stake": "normal",
            "input": {"lines": mixed.lines},
            "answer_key": mixed.answer_key(),
        }
        return office.lead.send("contract.offer", **{**body, **changes})["contract_id"]

    return make_offer


def refused_with(code):
    return pytest.raises(Refused, match=code)


def finish(detector, contract_id, output=None):
    given = detector.send("contract.accept", contract_id=contract_id)["input"]
    output = output or detector.work(given, is_trial=False)
    return detector.send("contract.submit", contract_id=contract_id, output=output)


def test_good_work_is_settled_at_once(office, detector, offer):
    answer = finish(detector, offer())
    assert answer["state"] == "passed"
    assert office.score(detector) == 0.556


def test_bad_work_costs_trust(office, detector, offer):
    assert finish(detector, offer(), {"detections": []})["state"] == "failed"
    assert office.score(detector) == 0.231


def test_a_contract_cannot_be_settled_twice(office, detector, offer):
    contract_id = offer()
    finish(detector, contract_id)
    with refused_with("wrong_state"):
        detector.send("contract.submit", contract_id=contract_id, output={"detections": []})
    assert office.score(detector) == 0.556


def test_the_database_itself_refuses_a_second_settlement(office, detector, offer):
    """Even a bug in our own code could not count one contract twice."""
    contract_id = offer()
    finish(detector, contract_id)
    with office.network.db.transaction() as conn, pytest.raises(sqlite3.IntegrityError):
        contract = conn.execute(
            "SELECT * FROM contracts WHERE contract_id = ?", (contract_id,)
        ).fetchone()
        trust.record_pass(conn, contract, "again")


def test_an_answer_that_comes_too_late_counts_as_failed(office, detector, offer, monkeypatch):
    contract_id = offer()
    detector.send("contract.accept", contract_id=contract_id)
    monkeypatch.setattr(config, "ATTEMPT_SECONDS", -1)  # time is up
    with refused_with("wrong_state"):
        detector.send("contract.submit", contract_id=contract_id, output={"detections": []})
    seen_by_lead = office.lead.send("contract.read", contract_id=contract_id)
    assert seen_by_lead["state"] == "failed"
    assert seen_by_lead["checks"][0]["name"] == "on_time"
    assert office.score(detector) == 0.231


def test_an_offer_that_was_never_accepted_costs_nothing(office, detector, offer, monkeypatch):
    contract_id = offer()
    monkeypatch.setattr(config, "ATTEMPT_SECONDS", -1)
    assert office.lead.send("contract.read", contract_id=contract_id)["state"] == "cancelled"
    assert office.score(detector) == 0.429


def test_the_worker_sees_the_input_only_after_accepting(detector, offer):
    contract_id = offer()
    assert "input" not in detector.send("contract.read", contract_id=contract_id)
    assert "input" in detector.send("contract.accept", contract_id=contract_id)


def test_nothing_the_worker_gets_mentions_a_canary(office, detector, offer):
    contract_id = offer()
    accepted = detector.send("contract.accept", contract_id=contract_id)
    answer = detector.send("contract.submit", contract_id=contract_id, output={"detections": []})
    del accepted["input"]
    for seen in (accepted, answer, detector.send("contract.read", contract_id=contract_id)):
        assert "canar" not in str(seen).lower() and "planted" not in str(seen).lower()
        assert "private" not in str(seen)
    assert "canaries" in str(office.lead.send("contract.read", contract_id=contract_id))


def test_a_false_answer_key_is_refused_before_anybody_can_be_hurt(offer):
    key = [{"ip": f"192.0.2.{n}", "label": "brute_force"} for n in range(250, 253)]
    with refused_with("unfair_contract"):
        offer(answer_key=key)


def test_an_agent_cannot_hire_itself(office, detector):
    with refused_with("not_qualified"):
        office.lead.send(
            "contract.offer",
            worker_id=office.lead.agent_id,
            capability="log.detect",
            stake="trial",
            input={"lines": []},
        )


def test_every_state_can_only_move_forward():
    assert set(contracts.MOVES) == {
        state for moves in contracts.MOVES.values() for state in moves
    } | {"offered"}
    assert all(contracts.MOVES[state] == set() for state in ("passed", "failed", "cancelled"))


# --- Reviews --------------------------------------------------------------------------------


def review(agent, contract_id, stars=5):
    return agent.send("contract.review", contract_id=contract_id, stars=stars, comment="")


def test_a_review_needs_a_settled_contract(office, offer):
    with refused_with("no_settled_contract"):
        review(office.lead, "made-up")
    with refused_with("no_settled_contract"):
        review(office.lead, offer())  # offered, but not settled


def test_only_the_requester_can_review_and_only_once(office, detector, offer):
    contract_id = offer()
    finish(detector, contract_id)
    with refused_with("wrong_party"):
        review(detector, contract_id)
    review(office.lead, contract_id, stars=1)
    with refused_with("already_reviewed"):
        review(office.lead, contract_id, stars=5)
    assert office.score(detector) == round(2.34 / 4.34, 3)  # 1.5 from trials, 0.84 from Lead


def test_a_review_of_failed_work_is_stored_but_does_not_count(office, detector, offer):
    contract_id = offer()
    finish(detector, contract_id, {"detections": []})
    assert review(office.lead, contract_id)["counts"] is False
    assert office.score(detector) == 0.231


def test_a_worker_has_to_say_how_it_works(office, detector):
    with pytest.raises(NotImplementedError):
        Worker(DETECTOR, detector.key, office).work({}, is_trial=False)
