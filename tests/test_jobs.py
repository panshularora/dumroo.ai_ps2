"""Three agents finish a real job together, also when something goes wrong."""

import threading

import pytest
from nacl.signing import SigningKey

from trustmesh import config, control, jobs, logs, views
from trustmesh.agents.base import Agent, Profile
from trustmesh.agents.detector import Detector
from trustmesh.agents.reporter import Reporter
from trustmesh.models import Refused
from trustmesh.office import DETECTOR_B, REPORTER

# Seconds for one contract. Not 1: the network's clock counts whole seconds, so an honest agent
# could then get almost no time at all.
LITTLE_TIME = 2


def result_of(office, job_id):
    with office.network.db.transaction() as conn:
        return views.job(conn, job_id)


def pause(office, name):
    with office.network.db.transaction() as conn:
        control.change_agent(conn, office.by_name[name].agent_id, "pause")


def pause_when_chosen(office, asker, name):
    """Press Pause in the short moment between the recommendation and the contract."""
    send = asker.send

    def send_and_press(action, **body):
        answer = send(action, **body)
        if action == "discover" and answer["choice"] and answer["choice"]["display_name"] == name:
            pause(office, name)
        return answer

    asker.send = send_and_press


def workers_of(job):
    return [(contract["worker_name"], contract["state"]) for contract in job["contracts"]]


def test_three_agents_finish_a_job_and_the_report_is_right(full_office):
    job = result_of(full_office, full_office.run_job(7))
    assert job["status"] == "done"
    assert workers_of(job) == [("Detector", "passed"), ("Reporter", "passed")]
    _, truth = logs.generate(7)
    assert {f["ip"]: f["label"] for f in job["findings"]} == truth  # and not one canary
    assert len(job["report"]["sections"]) == len(truth)


def test_every_finding_points_at_the_right_lines_of_the_real_log(full_office):
    job = result_of(full_office, full_office.run_job(7))
    lines = {line.split()[0]: line for line in job["lines"]}
    for finding in job["findings"]:
        assert finding["line_ids"]
        assert all(f"ip={finding['ip']}" in lines[line_id] for line_id in finding["line_ids"])


def test_many_different_jobs_in_a_row(full_office):
    for seed in range(10):
        assert result_of(full_office, full_office.run_job(seed))["status"] == "done"


def test_an_agent_that_failed_is_not_asked_again_for_the_same_job(full_office):
    """Not even if it has earned so much trust that it is still above the bar."""
    detector = full_office.by_name["Detector"]
    full_office.run_job(1)
    full_office.run_job(2)
    detector.work = lambda given, is_trial: {"detections": []}
    job = result_of(full_office, full_office.run_job(3))
    assert full_office.score(detector) == 0.375
    assert workers_of(job)[:2] == [("Detector", "failed"), ("Detector-B", "passed")]


def test_the_lead_reviews_good_and_bad_work(full_office):
    full_office.by_name["Detector"].work = lambda given, is_trial: {"detections": []}
    full_office.run_job(7)
    assert full_office.messages("review") == [
        "Lead gave Detector 1 of 5 stars.",
        "Lead gave Detector-B 5 of 5 stars.",
        "Lead gave Reporter 5 of 5 stars.",
    ]


def test_when_the_best_agent_is_paused_a_newcomer_is_tested_and_hired(full_office):
    """The bar stays where it is. The newcomer has to pass two trials first."""
    pause(full_office, "Detector")
    job = result_of(full_office, full_office.run_job(7))
    assert workers_of(job) == [("Detector-B", "passed"), ("Reporter", "passed")]
    assert full_office.score(full_office.by_name["Detector-B"]) == 0.556


def test_an_agent_that_is_paused_just_before_it_is_hired_is_replaced(full_office):
    """The network checks it again when the offer comes. The Lead then asks for somebody else."""
    pause_when_chosen(full_office, full_office.lead, "Detector")
    job = result_of(full_office, full_office.run_job(7))
    assert workers_of(job) == [("Detector-B", "passed"), ("Reporter", "passed")]


def test_a_newcomer_that_is_paused_just_before_its_trial_is_replaced(full_office):
    pause(full_office, "Detector")
    full_office.join(Detector, Profile("Late", "late", "", ["log.detect"], ["read:logs"]))
    pause_when_chosen(full_office, full_office.trial_desk, "Detector-B")
    job = result_of(full_office, full_office.run_job(7))
    assert workers_of(job)[0] == ("Late", "passed")


def test_newcomers_are_tested_until_one_of_them_passes(full_office):
    """The first one does bad work, the second one never answers, and the third one is good."""
    pause(full_office, "Detector")
    for name in ("Silent", "Detector-C"):
        profile = Profile(name, f"{name}-owner", "", ["log.detect"], ["read:logs"])
        full_office.by_name[name] = full_office.join(Detector, profile)
    full_office.by_name["Detector-B"].work = lambda given, is_trial: {"detections": []}
    full_office.by_name["Silent"].take = lambda contract_id: None
    job = result_of(full_office, full_office.run_job(7))
    assert workers_of(job)[0] == ("Detector-C", "passed")


def test_when_nobody_can_do_it_the_job_ends_with_the_reason(full_office):
    pause(full_office, "Detector")
    pause(full_office, "Detector-B")
    job = result_of(full_office, full_office.run_job(7))
    assert (job["status"], job["reason"]) == (
        "failed",
        "nobody on the network qualifies for log.detect",
    )


def test_a_worker_that_walks_away_is_replaced(full_office, monkeypatch):
    """It accepts and never answers. The network closes the contract, and it costs trust."""
    lazy = full_office.by_name["Detector"]
    monkeypatch.setattr(config, "ATTEMPT_SECONDS", LITTLE_TIME)
    lazy.take = lambda contract_id: lazy.send("contract.accept", contract_id=contract_id)
    job = result_of(full_office, full_office.run_job(7))
    assert workers_of(job)[:2] == [("Detector", "failed"), ("Detector-B", "passed")]
    assert job["status"] == "done"
    assert full_office.score(lazy) == 0.231


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_worker_that_crashes_is_replaced(full_office, monkeypatch):
    def crash(given, is_trial):
        raise KeyError("a bug in the agent")

    monkeypatch.setattr(config, "ATTEMPT_SECONDS", LITTLE_TIME)
    full_office.by_name["Detector"].work = crash
    job = result_of(full_office, full_office.run_job(7))
    assert workers_of(job)[:2] == [("Detector", "failed"), ("Detector-B", "passed")]
    assert job["status"] == "done"


def test_a_worker_that_hangs_is_replaced(full_office, monkeypatch):
    """Nobody waits for it longer than the contract allows."""
    let_go = threading.Event()
    detector = full_office.by_name["Detector"]
    came_back = []

    def hang(given, is_trial):
        let_go.wait(30)
        came_back.append("too late")
        return {"detections": []}

    monkeypatch.setattr(config, "ATTEMPT_SECONDS", LITTLE_TIME)
    detector.work = hang
    job = result_of(full_office, full_office.run_job(7))
    assert came_back == []  # the job was done without it
    let_go.set()
    assert workers_of(job)[:2] == [("Detector", "failed"), ("Detector-B", "passed")]
    assert full_office.score(detector) == 0.231


def test_an_agent_from_another_computer_does_not_get_in_the_way(full_office):
    """It can join and be offered a trial, but nobody here can give it its turn."""
    profile = Profile("Outsider", "elsewhere", "", ["log.detect"], ["read:logs"])
    pause(full_office, "Detector")
    pause(full_office, "Detector-B")
    Detector(profile, SigningKey.generate(), full_office).register()
    full_office.join(Detector, Profile("Late", "late", "", ["log.detect"], ["read:logs"]))
    job = result_of(full_office, full_office.run_job(7))
    assert workers_of(job)[0] == ("Late", "passed")


def test_a_newcomer_that_the_lead_may_not_hire_does_not_block_the_next_one(office):
    """It says that it belongs to the owner of the Lead. It passes its trials, and is no help."""
    office.join(Reporter, REPORTER, with_trials=True)
    office.join(Detector, Profile("Cuckoo", "northwind", "", ["log.detect"], ["read:logs"]))
    office.join(Detector, DETECTOR_B)
    job = result_of(office, office.run_job(7))
    assert workers_of(job)[0] == ("Detector-B", "passed")


def test_two_agents_in_one_office_need_different_names(full_office):
    """The key file has the name of the agent, so they would share one key."""
    with pytest.raises(ValueError, match="Detector-B already has a desk"):
        full_office.join(Detector, DETECTOR_B)


def test_after_three_bad_attempts_the_job_ends(office):
    class Hopeless(Detector):
        def work(self, given, is_trial):
            return super().work(given, is_trial) if is_trial else {"detections": []}

    for number in range(4):
        profile = Profile(f"Hopeless{number}", f"owner{number}", "", ["log.detect"], ["read:logs"])
        office.join(Hopeless, profile, with_trials=True)
    job = result_of(office, office.run_job(7))
    assert [state for _, state in workers_of(job)] == ["failed"] * 3
    assert job["reason"] == "3 attempts at log.detect did not work out"


def test_all_attempts_get_the_same_log(full_office):
    """Two workers that compare their logs must not find out which attackers were planted."""
    full_office.by_name["Detector"].work = lambda given, is_trial: {"detections": []}
    job_id = full_office.run_job(7)
    query = """SELECT input_hash FROM contracts
               WHERE job_id = ? AND stake = 'normal' AND capability = 'log.detect'"""
    hashes = [row["input_hash"] for row in full_office.rows(query, job_id)]
    assert len(hashes) == 2 and len(set(hashes)) == 1


def test_only_the_lead_of_a_job_can_act_for_it(full_office):
    outsider = full_office.join(
        Agent, Profile("Outsider", "nobody", "", ["log.detect"], ["hire:agents"])
    )
    with full_office.network.db.transaction() as conn:
        job_id = jobs.create(conn, full_office.lead.agent_id, "test", [])
    question = {"job_id": job_id, "capability": "log.detect", "stake": "normal"}
    trial = {**question, "stake": "trial"}
    for agent in (outsider, full_office.trial_desk):
        with pytest.raises(Refused, match="wrong_party"):
            agent.send("discover", **question)
        with pytest.raises(Refused, match="wrong_party"):
            agent.send("job.finish", job_id=job_id, status="done")
    with pytest.raises(Refused, match="wrong_party"):
        outsider.send("discover", **trial)
    full_office.trial_desk.send("discover", **trial)  # a seed may test newcomers for the job
    full_office.lead.send("discover", **question)


def test_one_job_at_a_time(full_office):
    with full_office.network.db.transaction() as conn:
        jobs.create(conn, full_office.lead.agent_id, "test", [])
    with pytest.raises(Refused, match="still running"):
        full_office.run_job(7)
