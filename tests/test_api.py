"""The real web server: who may see what, and who may press the buttons."""

import re
from pathlib import Path

import httpx
import pytest

from trustmesh import api
from trustmesh.office import Office

ADDRESS = re.compile(r"\d+\.\d+\.\d+\.\d+")


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """A real server where one job has been done."""
    with Office(tmp_path_factory.mktemp("office")) as office:
        office.bring_in_everybody()
        office.job_id = office.run_job(7)
        yield office


@pytest.fixture
def visitor(finished):
    with httpx.Client(base_url=finished.url, trust_env=False) as client:
        yield client


@pytest.fixture
def owner(finished):
    token = {"X-Admin-Token": finished.admin_token}
    with httpx.Client(base_url=finished.url, trust_env=False, headers=token) as client:
        yield client


def test_visitors_see_agents_trust_and_events_but_no_log_data(finished, visitor):
    """A worker could compare the real log with its own copy and find the planted attackers."""
    agents = visitor.get("/agents").json()
    pages = [visitor.get(f"/agents/{agent['agent_id']}/trust").text for agent in agents]
    pages += [visitor.get(path).text for path in ("/status", "/agents", "/events")]
    for page in pages:
        assert not ADDRESS.search(page)
        assert "canar" not in page and "private" not in page
    assert visitor.get(f"/jobs/{finished.job_id}").status_code == 401


def test_the_owner_sees_the_report_the_log_and_the_canaries(finished, owner):
    job = owner.get(f"/jobs/{finished.job_id}").json()
    assert job["report"]["sections"] and job["lines"]
    assert "found all 3 canaries" in str(job["contracts"])
    assert "found all 3 canaries" in owner.get("/events").text


@pytest.mark.parametrize(
    "path",
    [
        "/jobs",
        "/attacks/impersonation",
        "/admin/jobs/x/stop",
        "/admin/agents/x/pause",
        "/admin/stop-all",
        "/admin/resume-all",
    ],
)
@pytest.mark.parametrize("token", ["", "wrong", "caf\u00e9"])
def test_every_button_needs_the_token(finished, path, token):
    headers = {"X-Admin-Token": token.encode("utf-8")}
    reply = httpx.post(f"{finished.url}{path}", headers=headers, json={}, trust_env=False)
    assert reply.status_code == 401


def test_the_buttons_work(finished, owner, visitor):
    agent = visitor.get("/agents").json()[-1]
    owner.post(f"/admin/agents/{agent['agent_id']}/pause").raise_for_status()
    assert visitor.get("/agents").json()[-1]["status"] == "paused"
    owner.post(f"/admin/agents/{agent['agent_id']}/resume").raise_for_status()
    owner.post("/admin/stop-all").raise_for_status()
    assert visitor.get("/status").json()["all_stopped"] is True
    owner.post("/admin/resume-all").raise_for_status()
    assert visitor.get("/status").json()["all_stopped"] is False


def test_an_attack_from_the_dashboard_does_not_touch_this_network(owner, visitor):
    before = visitor.get("/agents").text
    assert owner.post("/attacks/impersonation").json()["result"] == "BLOCKED"
    assert visitor.get("/agents").text == before
    assert owner.post("/attacks/unknown").json()["code"] == "not_found"


def test_a_refusal_carries_its_code(visitor):
    reply = visitor.post("/messages", json={"agent_id": "x"})
    assert (reply.status_code, reply.json()["code"]) == (403, "bad_request")


def test_new_events_can_be_asked_for_alone(visitor):
    events = visitor.get("/events").json()
    newer = visitor.get("/events", params={"after": events[-3]["event_id"]}).json()
    assert newer == events[-2:]


def test_the_page_never_puts_text_from_agents_in_as_html(visitor):
    assert visitor.get("/").status_code == 200
    source = Path(api.PAGE).read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", source)
