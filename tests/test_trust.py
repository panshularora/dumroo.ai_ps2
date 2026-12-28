"""The score table from the plan. If a constant in config.py changes, these numbers move."""

from itertools import count

import pytest

from trustmesh import clock, trust
from trustmesh.db import insert

WORK = "log.detect"
next_number = count(1).__next__


def add_agent(conn, name, *, owner=None, seed=False):
    insert(
        conn,
        "agents",
        agent_id=name,
        public_key=name,
        display_name=name,
        owner=owner or f"{name}-owner",
        description="",
        capabilities="[]",
        permissions="[]",
        status="active",
        is_seed=seed,
    )


def settle(conn, requester, worker, *, passed=True, times=1, stars=None, work=WORK):
    """Settle contracts between two agents, the way contracts.py does it."""
    for _ in range(times):
        contract_id = f"c{next_number()}"
        insert(
            conn,
            "contracts",
            contract_id=contract_id,
            requester_id=requester,
            worker_id=worker,
            capability=work,
            stake="trial",
            input="{}",
            answer_key="[]",
            state="passed" if passed else "failed",
            offered_at=clock.now(),
        )
        contract = conn.execute(
            "SELECT * FROM contracts WHERE contract_id = ?", (contract_id,)
        ).fetchone()
        record = trust.record_pass if passed else trust.record_failure
        record(conn, contract, "test")
        if stars is not None:
            insert(
                conn,
                "reviews",
                contract_id=contract_id,
                reviewer_id=requester,
                stars=stars,
                created_at=clock.now(),
            )


@pytest.fixture
def conn(db):
    with db.transaction() as connection:
        add_agent(connection, "desk", seed=True)
        add_agent(connection, "lead", seed=True)
        add_agent(connection, "worker")
        yield connection


def score(conn, agent="worker"):
    return pytest.approx(trust.score_of(conn, agent, WORK), abs=0.001)


def test_a_new_agent_starts_at_zero(conn):
    assert score(conn) == 0.0


@pytest.mark.parametrize(
    ("score", "mark"), [(0, 0), (1 / 3, 33), (1.5 / 3.5, 43), (0.35, 35), (0.455, 46), (1, 100)]
)
def test_people_see_a_mark_from_0_to_100(score, mark):
    assert trust.mark(score) == mark


def test_one_and_two_passed_trials(conn):
    settle(conn, "desk", "worker")
    assert score(conn) == 0.333
    settle(conn, "desk", "worker")
    assert score(conn) == 0.429


def test_two_trials_and_one_job(conn):
    settle(conn, "desk", "worker", times=2)
    settle(conn, "lead", "worker")
    assert score(conn) == 0.556


def test_one_relationship_tops_out_at_one_half(conn):
    settle(conn, "desk", "worker", times=50)
    assert score(conn) == 0.500


def test_one_failed_job_drops_a_newcomer_below_the_bar(conn):
    settle(conn, "desk", "worker", times=2)
    settle(conn, "lead", "worker", passed=False)
    assert score(conn) == 0.231


def test_an_identity_strike_costs_as_much_as_a_failure(conn):
    settle(conn, "desk", "worker", times=2)
    trust.record_strike(conn, "worker", "test")
    assert score(conn) == 0.231


def test_ten_new_accounts_are_worth_nothing(conn):
    for number in range(10):
        add_agent(conn, f"fake{number}")
        settle(conn, f"fake{number}", "worker", times=5, stars=5)
    assert score(conn) == 0.0


def test_empty_accounts_cannot_create_trust_in_a_circle(conn):
    """One account with one trial, and twenty empty friends that all vouch for each other.

    With the first plan's rule this group lifted its members to more than 0.8.
    """
    ring = ["insider", *(f"empty{number}" for number in range(20))]
    for name in ring:
        add_agent(conn, name)
    settle(conn, "desk", "insider")
    for _ in range(3):
        for giver in ring:
            for taker in [*ring, "worker"]:
                if giver != taker:
                    settle(conn, giver, taker)
    assert trust.score_of(conn, "worker", WORK) < 0.15


@pytest.mark.parametrize(
    ("sleepers", "expected"),
    [(1, 0.176), (2, 0.299), (3, 0.390), (4, 0.461), (5, 0.516), (6, 0.562)],
)
def test_accounts_that_did_checked_work_can_lift_a_friend(conn, sleepers, expected):
    """The known weak spot. We report it, so it must stay measured."""
    for number in range(sleepers):
        add_agent(conn, f"sleeper{number}")
        settle(conn, "desk", f"sleeper{number}", times=2)
        settle(conn, f"sleeper{number}", "worker", times=8)
    assert score(conn) == expected


def test_quarantine_voids_everything_an_agent_vouched_for(conn):
    for number in range(4):
        add_agent(conn, f"sleeper{number}")
        settle(conn, "desk", f"sleeper{number}", times=2)
        settle(conn, f"sleeper{number}", "worker", times=8)
    assert score(conn) == 0.461
    conn.execute("UPDATE agents SET status = 'quarantined' WHERE agent_id LIKE 'sleeper%'")
    assert score(conn) == 0.0


def test_quarantine_also_voids_the_failures_that_an_agent_reported(conn):
    add_agent(conn, "friend")
    settle(conn, "desk", "friend", times=2)
    settle(conn, "desk", "worker", times=2)
    settle(conn, "friend", "worker", passed=False)
    assert score(conn) == 1.5 / (1.5 + 3 * 0.5 * 0.4286 + 2)
    conn.execute("UPDATE agents SET status = 'quarantined' WHERE agent_id = 'friend'")
    assert score(conn) == 0.429


def test_an_agent_that_fails_its_own_work_counts_less_when_it_praises(conn):
    settle(conn, "desk", "worker", times=2)
    friend = conn.execute("SELECT * FROM agents WHERE agent_id = 'worker'").fetchone()
    assert trust.standing_of(conn, friend, WORK) == pytest.approx(0.5 * 0.429, abs=0.001)
    settle(conn, "lead", "worker", passed=False)
    assert trust.standing_of(conn, friend, WORK) == pytest.approx(0.5 * 0.231, abs=0.001)


def test_repeats_only_fade_within_one_kind_of_work(conn):
    settle(conn, "desk", "worker", times=3, work="report.write")
    settle(conn, "desk", "worker")
    assert score(conn) == 0.333


def test_failures_do_not_shrink_with_repeats(conn):
    settle(conn, "lead", "worker", passed=False, times=2)
    rows = trust.evidence_for(conn, "worker", WORK)
    assert [row["bad"] for row in rows] == [3.0, 3.0]


def test_a_shared_owner_gives_zero_weight(conn):
    add_agent(conn, "friend", owner="worker-owner", seed=True)
    settle(conn, "friend", "worker", times=5)
    settle(conn, "friend", "worker", passed=False)
    assert score(conn) == 0.0
    assert all(row["good"] == row["bad"] == 0 for row in trust.evidence_for(conn, "worker", WORK))


def test_a_review_only_shades_a_pass(conn):
    settle(conn, "desk", "worker", stars=1)
    assert score(conn) == 0.84 / 2.84  # 0.8 + 0.2 * 1/5
    settle(conn, "lead", "worker", passed=False, stars=5)
    assert score(conn) == 0.84 / 5.84  # five stars on failed work change nothing


def test_trust_is_kept_per_capability_but_a_strike_hurts_everywhere(conn):
    settle(conn, "desk", "worker", times=2)
    assert trust.score_of(conn, "worker", "report.write") == 0.0
    trust.record_strike(conn, "worker", "test")
    assert len(trust.evidence_for(conn, "worker", "report.write")) == 1


def test_the_weight_is_fixed_when_the_contract_settles(conn):
    add_agent(conn, "friend")
    settle(conn, "friend", "worker")  # worth nothing: friend is still a stranger
    settle(conn, "desk", "friend", times=2)  # friend earns trust afterwards
    assert score(conn) == 0.0
