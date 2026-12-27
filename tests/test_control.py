"""A person can stop one agent, one job or everything, also in the middle of the work."""

import pytest

from tests.conftest import DirectOffice
from trustmesh import control, jobs, views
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
    assert (job["status"], job["reason"]) == ("stopped", "a person pressed STOP ALL")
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


def test_lifting_stop_all_does_not_free_a_quarantined_agent(full_office):
    detector = full_office.by_name["Detector"]
    do(full_office, control.change_agent, detector.agent_id, "quarantine")
    do(full_office, control.stop_all)
    do(full_office, control.resume_all)
    with pytest.raises(Refused, match="this agent is quarantined"):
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


def test_pausing_the_lead_stops_its_job(full_office):
    lead = full_office.lead
    detector = full_office.by_name["Detector"]
    press_during_work(full_office, detector, control.change_agent, lead.agent_id, "pause")
    job = job_after(full_office)
    assert (job["status"], job["reason"]) == ("stopped", "its Lead was stopped")


def test_a_job_that_was_cut_off_by_a_crash_is_closed_at_the_next_start(full_office, tmp_path):
    job_id = do(full_office, jobs.create, full_office.lead.agent_id, "test", [])
    with DirectOffice(tmp_path) as restarted, restarted.network.db.transaction() as conn:
        job = views.job(conn, job_id)
        assert (job["status"], job["reason"]) == ("failed", "the server was restarted")
