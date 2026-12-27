"""Who gets hired, and the exact reason for everybody who does not."""

import pytest

from trustmesh import config, control
from trustmesh.agents.base import Profile
from trustmesh.agents.detector import Detector
from trustmesh.agents.trial_desk import give_small_job
from trustmesh.models import Refused


def considered(office, exclude=(), stake="normal"):
    answer = office.lead.send(
        "discover", capability="log.detect", stake=stake, exclude=list(exclude)
    )
    return answer["choice"], {a["display_name"]: a["left_out"] for a in answer["considered"]}


def join(office, name, *, owner=None, permissions=("read:logs",), with_trials=True):
    profile = Profile(name, owner or f"{name}-owner", "", ["log.detect"], list(permissions))
    return office.join(Detector, profile, with_trials=with_trials)


def test_the_most_trusted_agent_is_chosen_and_the_others_get_a_reason(full_office):
    choice, reasons = considered(full_office)
    assert choice["display_name"] == "Detector"
    assert reasons == {
        "Detector": None,
        "Detector-B": "has too little trust (0.000, and the bar is 0.35)",
        "Archivist": "does not hold the permission read:logs",
    }


def test_the_same_question_gets_the_same_answer(full_office):
    assert considered(full_office) == considered(full_office)


def test_a_tie_goes_to_the_agent_that_joined_first(office):
    """Not to the lowest ID: anybody can make keys until they get a low one."""
    for number in range(6):
        join(office, f"Twin{number}")
    assert considered(office)[0]["display_name"] == "Twin0"


def test_every_other_reason(office):
    join(office, "Own", owner="northwind")  # the Lead's owner
    paused, struck, tried = join(office, "Paused"), join(office, "Struck"), join(office, "Tried")
    with office.network.db.transaction() as conn:
        control.change_agent(conn, paused.agent_id, "pause")
        control.change_agent(conn, struck.agent_id, "quarantine")
    choice, reasons = considered(office, exclude=[tried.agent_id])
    assert choice is None  # nobody is left, and the bar is not lowered
    assert reasons == {
        "Own": "has the same owner as the one who is asking",
        "Paused": "is paused",
        "Struck": "is quarantined",
        "Tried": "already tried this job",
    }


def test_only_newcomers_are_offered_a_trial(full_office):
    choice, reasons = considered(full_office, stake="trial")
    assert choice["display_name"] == "Detector-B"
    assert reasons["Detector"] == "is not a newcomer"


def test_an_agent_that_failed_its_first_trial_gets_no_second_chance(full_office):
    newcomer = full_office.by_name["Detector-B"]
    newcomer.work = lambda given, is_trial: {"detections": []}
    assert not full_office.trial_desk.test(newcomer.agent_id, "log.detect")
    assert considered(full_office, stake="trial")[1]["Detector-B"] == "is not a newcomer"


def test_agents_of_a_quarantined_judge_are_newcomers_again(full_office):
    """Their trust is gone with the judge, and this way they can earn it a second time."""
    with full_office.network.db.transaction() as conn:
        control.change_agent(conn, full_office.trial_desk.agent_id, "quarantine")
    assert considered(full_office, stake="trial")[1]["Detector"] is None


@pytest.mark.parametrize("trials", [False, True])
def test_work_for_a_stranger_does_not_cost_a_newcomer_its_trials(office, trials):
    """Neither a free account nor one that has earned some trust can lock a newcomer out."""
    may_hire = ("read:logs", "hire:agents")
    stranger = join(office, "Stranger", permissions=may_hire, with_trials=trials)
    newcomer = join(office, "Newcomer", with_trials=False)
    for _ in range(config.TRIALS_PER_NEWCOMER):
        give_small_job(stranger, newcomer.agent_id, "log.detect")
    assert considered(office, stake="trial")[1]["Newcomer"] is None


def test_the_bar_also_holds_when_somebody_is_hired_directly(office):
    """Discovery is only advice. The same rules hold for an offer that skips it."""
    stranger = join(office, "Stranger", with_trials=False)
    with pytest.raises(Refused, match="not_qualified"):
        office.lead.send(
            "contract.offer",
            worker_id=stranger.agent_id,
            capability="log.detect",
            stake="normal",
            input={"lines": []},
            answer_key=[],
        )


def test_the_whole_comparison_is_saved_for_people_to_see(full_office):
    considered(full_office)
    saved = full_office.rows("SELECT details FROM events WHERE kind = 'discovery'")[-1]["details"]
    assert "Archivist" in saved and "does not hold the permission" in saved
