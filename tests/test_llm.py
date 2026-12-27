"""Live mode: recorded answers, a hard limit on calls, and never a silent switch to the rules."""

import json
import re

import httpx
import pytest

from tests.conftest import DirectOffice
from trustmesh import config, llm, logs, views
from trustmesh.agents.detector import Verdicts

GOOD_PLAN = json.dumps(
    {
        "steps": [
            {"capability": "log.detect", "why": "Find them."},
            {"capability": "report.write", "why": "Write it up."},
        ]
    }
)


@pytest.fixture
def model(tmp_path, monkeypatch):
    """A pretend model. Set `answer` to what it should say, and look at `questions`."""

    class Model:
        answer = '{"verdicts": []}'
        questions = []

        def post(self, url, json, headers, timeout):
            self.questions.append({"url": url, "headers": headers, **json})
            answer = (
                self.answer(json["messages"][0]["content"])
                if callable(self.answer)
                else self.answer
            )
            body = {"choices": [{"message": {"content": answer}}]}
            return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    fake = Model()
    fake.questions = []
    monkeypatch.setattr(llm.httpx, "post", fake.post)
    monkeypatch.setattr(config, "CACHE_FOLDER", tmp_path / "recordings")
    monkeypatch.setattr(config, "LLM_BASE_URL", "http://model.example/v1/")
    monkeypatch.setattr(config, "LLM_API_KEY", "secret-key")
    llm.start_counting()
    return fake


def test_an_answer_is_recorded_and_then_free(model, monkeypatch):
    model.answer = '{"verdicts": [{"ip": "192.0.2.1", "label": "brute_force"}]}'
    first = llm.ask("question", Verdicts)
    monkeypatch.setattr(config, "LLM_BASE_URL", "")  # from here on there is no model
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    assert llm.ask("question", Verdicts) == first
    assert len(model.questions) == 1
    assert (llm.usage.calls, llm.usage.replayed) == (1, 1)


def test_the_key_is_sent_but_never_written_down(model):
    llm.ask("question", Verdicts)
    assert model.questions[0]["headers"] == {"Authorization": "Bearer secret-key"}
    recordings = list(config.CACHE_FOLDER.iterdir())
    assert len(recordings) == 1
    assert "secret-key" not in recordings[0].read_text(encoding="utf-8")


def test_a_question_without_recording_and_without_model_is_an_error(model, monkeypatch):
    monkeypatch.setattr(config, "LLM_BASE_URL", "")
    with pytest.raises(llm.ModelError, match="LLM_BASE_URL is not set"):
        llm.ask("question", Verdicts)


def test_the_number_of_calls_is_limited(model):
    for number in range(config.MAX_MODEL_CALLS):
        llm.ask(f"question {number}", Verdicts)
    with pytest.raises(llm.ModelError, match="used up its 3 model calls"):
        llm.ask("one more", Verdicts)
    assert len(model.questions) == config.MAX_MODEL_CALLS


@pytest.mark.parametrize("answer", ["not json", '{"verdicts": "none"}', "[]", None])
def test_an_answer_of_the_wrong_shape_is_no_answer_and_is_not_recorded(model, answer):
    model.answer = answer
    assert llm.ask("question", Verdicts) is None
    model.answer = '{"verdicts": []}'  # next time the model does better, and gets its chance
    assert llm.ask("question", Verdicts) == Verdicts(verdicts=[])


@pytest.mark.parametrize("body", [[], {}, {"choices": []}, {"choices": None}, {"error": "busy"}])
def test_a_reply_that_makes_no_sense_ends_the_job_with_a_reason(model, monkeypatch, body):
    reply = httpx.Response(200, json=body, request=httpx.Request("POST", "http://model.example"))
    monkeypatch.setattr(llm.httpx, "post", lambda *_, **__: reply)
    with pytest.raises(llm.ModelError, match="the model did not answer"):
        llm.ask("question", Verdicts)


@pytest.mark.parametrize("url", ["http://model.example/v1", "model.example", "http://a b"])
def test_the_reason_does_not_name_the_address_of_the_model(model, monkeypatch, url):
    """Everybody can read why a job failed."""
    monkeypatch.undo()  # from here on it is the real httpx, and nothing listens there
    monkeypatch.setattr(config, "LLM_BASE_URL", url)
    refused = httpx.Response(401, request=httpx.Request("POST", "http://model.example/v1"))
    if url.endswith("/v1"):
        monkeypatch.setattr(llm.httpx, "post", lambda *_, **__: refused)
    with pytest.raises(llm.ModelError) as problem:
        llm.ask("a question that nobody has recorded", Verdicts)
    assert "example" not in str(problem.value) and "a b" not in str(problem.value)


def live_job(tmp_path, seed=7):
    """Do a whole job in live mode, and return it with the network's messages."""
    with DirectOffice(tmp_path / "office", live=True) as office:
        office.bring_in_everybody()
        job_id = office.run_job(seed)
        with office.network.db.transaction() as conn:
            return views.job(conn, job_id)


def workers_of(job):
    return [(contract["worker_name"], contract["state"]) for contract in job["contracts"]]


def answer_well(prompt):
    """Answer like a model that makes no mistakes."""
    if "Split this goal" in prompt:
        return GOOD_PLAN
    if "security analyst" in prompt:
        lines, _ = logs.generate(7)
        mixed = logs.plant_canaries(lines, 7)
        labels = {ip: logs.label_for(log) for ip, log in logs.by_address(mixed.lines).items()}
        return json.dumps({"verdicts": [{"ip": ip, "label": str(x)} for ip, x in labels.items()]})
    addresses = re.findall(r"address (\S+),", prompt)
    return json.dumps({"summary": "They tried.", "sentences": [f"{ip} did." for ip in addresses]})


def test_a_full_job_takes_three_calls(model, tmp_path):
    model.answer = answer_well
    job = live_job(tmp_path)
    assert job["status"] == "done"
    assert workers_of(job) == [("Detector", "passed"), ("Reporter", "passed")]
    assert len(model.questions) == 3


def test_a_mistake_of_the_model_is_caught_and_a_script_takes_over(model, tmp_path):
    model.answer = lambda p: '{"verdicts": []}' if "security analyst" in p else answer_well(p)
    job = live_job(tmp_path)
    assert workers_of(job)[:2] == [("Detector", "failed"), ("Detector-B", "passed")]
    assert job["status"] == "done"


def test_a_plan_that_makes_no_sense_ends_the_job(model, tmp_path):
    model.answer = '{"steps": [{"capability": "report.write", "why": "skip the work"}]}'
    job = live_job(tmp_path)
    assert (job["status"], job["reason"]) == (
        "failed",
        "the model's plan does not lead to a checked report",
    )


def test_when_the_model_is_down_the_job_fails_instead_of_using_the_rules(
    model, tmp_path, monkeypatch
):
    def refuse(url, **_):
        raise httpx.ConnectError("no connection")

    monkeypatch.setattr(llm.httpx, "post", refuse)
    job = live_job(tmp_path)
    assert job["status"] == "failed"
    assert "the model did not answer (ConnectError" in job["reason"]


def test_when_the_model_goes_down_during_the_work_nobody_takes_over(model, tmp_path):
    """Detector-B could do it without a model, but then live mode would not be live any more."""

    def answer(prompt):
        if "security analyst" in prompt:
            raise httpx.ConnectError("no connection")
        return answer_well(prompt)

    model.answer = answer
    job = live_job(tmp_path)
    assert (job["status"], job["reason"]) == ("failed", "the model did not answer (ConnectError)")
    assert workers_of(job) == [("Detector", "cancelled")]


@pytest.mark.parametrize(
    ("seed", "detectors"),
    [
        (7, [("Detector", "passed")]),
        (6, [("Detector", "failed"), ("Detector-B", "passed")]),  # the real model erred here
    ],
)
def test_the_recordings_in_the_repository_still_work(tmp_path, monkeypatch, seed, detectors):
    """Without a key and without a model. If this fails, a prompt changed: record it again."""
    recording = next(config.CACHE_FOLDER.glob("*.json")).read_text(encoding="utf-8")
    monkeypatch.setattr(config, "LLM_MODEL", json.loads(recording)["model"])
    monkeypatch.setattr(config, "LLM_BASE_URL", "")
    job = live_job(tmp_path, seed)
    assert (job["status"], job["reason"]) == ("done", "")
    assert workers_of(job) == [*detectors, ("Reporter", "passed")]


def test_user_names_never_reach_the_model(model, tmp_path):
    """An attacker chooses the user name it tries, so it could hide an instruction there."""
    model.answer = answer_well
    live_job(tmp_path)
    names = {logs.parse(line).user for line in logs.generate(7)[0]}
    question = next(q for q in model.questions if "security analyst" in str(q["messages"]))
    assert names and not names & set(re.findall(r"[a-z]+", str(question["messages"])))
