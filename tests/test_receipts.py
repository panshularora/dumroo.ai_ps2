"""Receipts show every change that is made to trust behind the network's back."""

import pytest

from trustmesh import __main__ as command_line
from trustmesh import config, identity, receipts
from trustmesh.agents.trial_desk import give_small_job


@pytest.fixture
def check(full_office):
    """A network that has done a job, and a function that checks its receipts."""
    full_office.run_job(7)

    def check():
        with full_office.network.db.transaction() as conn:
            return receipts.first_problem(conn, identity.public_key_of(full_office.network.key))

    return check


def edit(office, statement):
    """Change the database by hand, past all the rules of the network."""
    with office.network.db.transaction() as conn:
        conn.execute(statement)


def test_an_honest_history_has_no_problem(full_office, check):
    assert check() is None
    evidence = full_office.rows("SELECT * FROM evidence")
    reviews = full_office.rows("SELECT * FROM reviews")
    assert len(evidence) == 6 and len(reviews) == 2  # four trials and two contracts
    assert len(full_office.rows("SELECT * FROM receipts")) == 8


def test_a_failure_because_of_silence_gets_a_receipt_too(full_office, check, monkeypatch):
    """The network writes it down by itself, while it handles the message of somebody else."""
    silent = full_office.by_name["Detector-B"]
    silent.take = lambda contract_id: silent.send("contract.accept", contract_id=contract_id)
    give_small_job(full_office.trial_desk, silent.agent_id, "log.detect")
    monkeypatch.setattr(config, "ATTEMPT_SECONDS", -1)
    full_office.lead.send("discover", capability="report.write", stake="normal")
    assert full_office.rows("SELECT kind FROM evidence")[-1] == {"kind": "fail"}
    assert check() is None


@pytest.mark.parametrize(
    ("statement", "problem"),
    [
        (
            "UPDATE evidence SET good = 50 WHERE evidence_id = 2",
            "evidence row 2 was altered: good is 50.0, but 0.5 was signed (see receipt 2)",
        ),
        (
            "UPDATE reviews SET stars = 1 WHERE rowid = 1",
            "reviews row 1 was altered: stars is 1, but 5 was signed (see receipt 6)",
        ),
        (
            "DELETE FROM evidence WHERE evidence_id = 3",
            "evidence row 3 was removed (see receipt 3)",
        ),
        ("UPDATE contracts SET output = '{}'", "evidence row 1 was altered: output is"),
        ("DELETE FROM receipts WHERE number = 4", "receipt 5 does not follow the one before it"),
        ("UPDATE receipts SET body = 'oops' WHERE number = 4", "receipt 4 was altered"),
        ("UPDATE receipts SET signature = 'oops' WHERE number = 4", "receipt 4 was altered"),
        (
            "INSERT INTO evidence VALUES (99, (SELECT agent_id FROM agents LIMIT 1), 'log.detect',"
            " 'pass', 50, 0, NULL, NULL, 'trust me', '')",
            "evidence row 99 has no receipt: it was added by hand",
        ),
    ],
)
def test_every_change_by_hand_is_found(full_office, check, statement, problem):
    edit(full_office, statement)
    assert check().startswith(problem)


def test_a_row_added_by_hand_is_not_signed_later(full_office, check):
    edit(
        full_office,
        "INSERT INTO evidence SELECT 7, agent_id, 'log.detect', 'pass', 50, 0, NULL, NULL, '', ''"
        " FROM agents LIMIT 1",
    )
    full_office.run_job(8)  # the network goes on, and signs only what it added itself
    assert check() == "evidence row 7 has no receipt: it was added by hand"


def test_a_strike_gets_a_receipt_too(full_office, check):
    detector, reporter = full_office.by_name["Detector"], full_office.by_name["Reporter"]
    claim = {"agent_id": reporter.agent_id, "action": "discover", "body": {}}
    with pytest.raises(Exception, match="bad_signature"):
        full_office.post("/messages", identity.seal(detector.key, claim))
    assert full_office.score(detector) == 0.333
    assert check() is None
    edit(full_office, "DELETE FROM evidence WHERE kind = 'strike'")
    assert "was removed" in check()


def test_the_command_says_what_it_found(full_office, check, tmp_path, capsys):
    command_line.verify(tmp_path)
    assert "8 receipts checked" in capsys.readouterr().out
    edit(full_office, "UPDATE evidence SET good = 50 WHERE evidence_id = 2")
    with pytest.raises(SystemExit, match="PROBLEM: evidence row 2 was altered"):
        command_line.verify(tmp_path)
    with pytest.raises(SystemExit, match="Run the demo first"):
        command_line.verify(tmp_path / "nowhere")
    assert not (tmp_path / "nowhere").exists()
