"""A person can stop one agent, one job or everything, also in the middle of the work."""

import pytest

from tests.conftest import DirectOffice
from trustmesh import control, jobs, trust, views
from trustmesh.agents.trial_desk import give_small_job
from trustmesh.models import Refused


def do(office, action, *args):
    with office.network.db.transaction() as conn:
        return action(conn, *args)


def press_during_work(office, agent, action, *args):
    """Press a button at the worst moment: while the agent is working on a real job."""
    honest = agent.work

    def work(given, is_trial):
        if not is_trial:
            do(office, action, *args)
        return honest(given, is_trial)

    agent.work = work


def job_after(office):
    job_id = office.run_job(7)
    with office.network.db.transaction() as conn:
        return views.job(conn, job_id)


def test_an_agent_paused_during_its_work_cannot_hand_it_in(full_office):
    detector = full_office.by_name["Detector"]
    press_during_work(full_office, detector, control.change_agent, detector.agent_id, "pause")
    job = job_after(full_office)
    assert "Refused contract.submit in the name of Detector: agent_stopped" in str(
        full_office.messages("refused")
    )
    states = [(c["worker_name"], c["state"]) for c in job["contracts"]]
    assert states[:2] == [("Detector", "cancelled"), ("Detector-B", "passed")]
    assert job["status"] == "done"
    assert full_office.score(detector) == 0.429  # being stopped never costs trust


def test_stop_all_during_the_work_ends_the_job(full_office):
    press_during_work(full_office, full_office.by_name["Detector"], control.stop_all)
    job = job_after(full_office)
    assert (job["status"], job["reason"]) == ("stopped", "a person stopped everything")
    assert [c["state"] for c in job["contracts"]] == ["cancelled"]
    assert "a person has stopped all agents" in full_office.messages("refused")[0]


def test_stop_all_survives_a_restart(full_office, tmp_path):
    do(full_office, control.stop_all)
    with DirectOffice(tmp_path) as restarted:  # the same folder, so the same database and keys
        restarted.bring_in_everybody()
        assert restarted.lead.agent_id == full_office.lead.agent_id
        with pytest.raises(Refused, match="agent_stopped"):
            restarted.lead.send("discover", capability="log.detect", stake="normal")
        do(restarted, control.resume_all)
        assert job_after(restarted)["status"] == "done"


@pytest.fixture
def open_trial(full_office):
    """A trial that Detector-B was offered. It does not belong to any job."""
    offered = []
    full_office.deliver = lambda _worker_id, contract_id: offered.append(contract_id)
    full_office.trial_desk.test(full_office.by_name["Detector-B"].agent_id, "log.detect")
    return offered[0]


def state_of(office, contract_id):
    query = "SELECT state FROM contracts WHERE contract_id = ?"
    return office.rows(query, contract_id)[0]["state"]


def test_stop_all_also_closes_contracts_outside_a_job(full_office, open_trial):
    do(full_office, control.stop_all)
    assert state_of(full_office, open_trial) == "cancelled"


@pytest.mark.parametrize("name", ["Detector-B", "Trial Desk"])
def test_pausing_either_side_closes_the_contract(full_office, open_trial, name):
    do(full_office, control.change_agent, full_office.by_name[name].agent_id, "pause")
    assert state_of(full_office, open_trial) == "cancelled"


def test_a_worker_that_is_paused_before_it_starts_does_no_work(full_office, open_trial):
    """In live mode this saves a model call."""
    worker, started = full_office.by_name["Detector-B"], []
    worker.work = lambda given, is_trial: started.append("work")
    send = worker.send

    def pause_after_accepting(action, **body):
        answer = send(action, **body)
        if action == "contract.accept":
            do(full_office, control.change_agent, worker.agent_id, "pause")
        return answer

    worker.send = pause_after_accepting
    with pytest.raises(Refused, match="agent_stopped"):
        worker.take(open_trial)
    assert started == []


def test_lifting_stop_all_does_not_free_a_quarantined_agent(full_office):
    detector = full_office.by_name["Detector"]
    do(full_office, control.change_agent, detector.agent_id, "quarantine")
    do(full_office, control.stop_all)
    do(full_office, control.resume_all)
    with pytest.raises(Refused, match="Detector is quarantined"):
        detector.send("contract.read", contract_id="x")


def test_stopping_one_job_leaves_the_agents_active(full_office):
    detector = full_office.by_name["Detector"]

    def stop_the_running_job(conn):
        control.stop_job(conn, views.latest_job(conn)["job_id"])

    press_during_work(full_office, detector, stop_the_running_job)
    job = job_after(full_office)
    assert (job["status"], job["reason"]) == ("stopped", "a person stopped it")
    assert "the contract is already cancelled" in str(full_office.messages("refused"))
    assert full_office.rows("SELECT 1 FROM agents WHERE status != 'active'") == []


def test_the_end_of_a_stopped_job_does_not_close_the_next_one(full_office):
    """A person stops a job and starts a new one, while an agent still works for the old one."""
    next_job = []

    def stop_and_start(conn):
        control.stop_job(conn, views.latest_job(conn)["job_id"])
        next_job.append(jobs.create(conn, full_office.lead.agent_id, "the next one", []))

    press_during_work(full_office, full_office.by_name["Detector"], stop_and_start)
    full_office.run_job(7)
    assert do(full_office, views.job, next_job[0])["status"] == "running"


@pytest.fixture
def newcomer(full_office):
    """Detector-B, in an office where it has to be tested first, because Detector is paused."""
    do(full_office, control.change_agent, full_office.by_name["Detector"].agent_id, "pause")
    return full_office.by_name["Detector-B"]


def test_a_stop_between_two_trials_does_not_end_a_career(full_office, newcomer):
    """After one passed trial an agent is below the bar, so it must be able to get another one."""
    test, once = full_office.trial_desk.test, []

    def stop_after_the_first(worker_id, capability, job_id):
        if not once:
            once.append(give_small_job(full_office.trial_desk, worker_id, capability, job_id))
            do(full_office, control.stop_all)
        return test(worker_id, capability, job_id)

    full_office.trial_desk.test = stop_after_the_first
    assert job_after(full_office)["status"] == "stopped"
    assert full_office.score(newcomer) == 0.333
    do(full_office, control.resume_all)
    assert job_after(full_office)["status"] == "done"


def test_the_trials_for_a_job_stop_with_the_job(full_office, newcomer):
    honest = newcomer.work

    def work(given, is_trial):
        do(full_office, control.stop_job, do(full_office, views.latest_job)["job_id"])
        return honest(given, is_trial)

    newcomer.work = work
    assert job_after(full_office)["status"] == "stopped"
    assert full_office.score(newcomer) == 0
    assert "the contract is already cancelled" in str(full_office.messages("refused"))
    assert "wrong_state (the job is stopped)" in full_office.messages("refused")[-1]
    newcomer.work = honest
    assert job_after(full_office)["status"] == "done"


def test_pausing_a_quarantined_agent_does_not_bring_back_its_praise(full_office):
    detector, trial_desk = full_office.by_name["Detector"], full_office.trial_desk
    do(full_office, control.change_agent, trial_desk.agent_id, "quarantine")
    assert do(full_office, trust.score_of, detector.agent_id, "log.detect") == 0
    with pytest.raises(Refused, match="already stopped"):
        do(full_office, control.change_agent, trial_desk.agent_id, "pause")
    assert do(full_office, trust.score_of, detector.agent_id, "log.detect") == 0


def test_pausing_the_lead_stops_its_job(full_office):
    lead = full_office.lead
    detector = full_office.by_name["Detector"]
    press_during_work(full_office, detector, control.change_agent, lead.agent_id, "pause")
    job = job_after(full_office)
    assert (job["status"], job["reason"]) == ("stopped", "its Lead was stopped")


def test_the_reason_of_a_failed_job_says_who_was_stopped(full_office):
    """Without the Trial Desk nobody can test the newcomers, and a person has to see why."""
    for name in ("Detector", "Trial Desk"):
        do(full_office, control.change_agent, full_office.by_name[name].agent_id, "pause")
    job = job_after(full_office)
    assert (job["status"], job["reason"]) == ("failed", "agent_stopped: Trial Desk is paused")


def test_a_job_that_was_cut_off_by_a_crash_is_closed_at_the_next_start(full_office, tmp_path):
    job_id = do(full_office, jobs.create, full_office.lead.agent_id, "test", [])
    with DirectOffice(tmp_path) as restarted, restarted.network.db.transaction() as conn:
        job = views.job(conn, job_id)
        assert (job["status"], job["reason"]) == ("failed", "the server was restarted")
