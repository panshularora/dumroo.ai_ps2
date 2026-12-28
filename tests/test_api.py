"""The real web server: who may see what, and who may press the buttons."""

import json
import re
from pathlib import Path

import httpx
import pytest

from trustmesh import api, config, control, jobs, views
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
    with httpx.Client(base_url=finished.url, trust_env=False, headers=token, timeout=30) as client:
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


def test_a_public_demo_lets_every_visitor_press_the_buttons(finished, visitor, monkeypatch):
    """Only if somebody asks for it: without the setting, the buttons are locked."""
    assert visitor.get("/status").json()["is_owner"] is False
    monkeypatch.setattr(config, "OPEN_TO_ALL", True)
    assert visitor.get("/status").json()["is_owner"] is True
    assert visitor.get(f"/jobs/{finished.job_id}").status_code == 200


def test_anybody_can_ask_why_an_agent_has_its_score(visitor):
    detector = next(a for a in visitor.get("/agents").json() if a["display_name"] == "Detector")
    why = visitor.get(f"/agents/{detector['agent_id']}/trust").json()["log.detect"]
    assert (why["good"], why["bad"]) == (2.5, 0)  # two trials, 1 + 0.5, and one real job
    assert why["score"] == detector["trust"]["log.detect"] == 2.5 / 4.5
    assert [row["requester_name"] for row in why["evidence"]] == ["Trial Desk"] * 2 + ["Lead"]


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


def test_an_attack_from_the_website_does_not_touch_this_network(owner, visitor):
    before = visitor.get("/agents").text
    assert owner.post("/attacks/impersonation").json()["result"] == "BLOCKED"
    assert visitor.get("/agents").text == before
    assert owner.post("/attacks/unknown").json()["code"] == "not_found"


# When the port is taken, uvicorn ends its own thread with SystemExit.
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_starting_the_server_twice_by_accident_does_not_end_the_running_job(finished):
    """The second one cannot get the port. It must not clean up after a crash that never was."""
    with finished.network.db.transaction() as conn:
        job_id = jobs.create(conn, finished.lead.agent_id, "test", [])
    with (
        pytest.raises(SystemExit, match="could not start"),
        Office(finished.folder, port=finished.port),
    ):
        pass
    with finished.network.db.transaction() as conn:
        assert views.job(conn, job_id)["status"] == "running"
        control.stop_job(conn, job_id)


def test_a_refusal_carries_its_code(visitor):
    reply = visitor.post("/messages", json={"agent_id": "x"})
    assert (reply.status_code, reply.json()["code"]) == (403, "bad_request")


def test_new_events_can_be_asked_for_alone(visitor):
    events = visitor.get("/events").json()
    newer = visitor.get("/events", params={"after": events[-3]["event_id"]}).json()
    assert newer == events[-2:]
    assert visitor.get("/events", params={"after": 10**20}).status_code == 422


def test_a_job_without_a_number_gets_a_log_that_nobody_can_guess():
    assert len({api.JobRequest().seed for _ in range(20)}) == 20
    assert api.JobRequest(seed=7).seed == 7


def test_anybody_can_check_the_receipts(visitor):
    answer = visitor.get("/receipts").json()
    assert answer["count"] > 0 and answer["problem"] is None


def test_both_pages_find_every_file_that_they_need(visitor):
    """Nothing comes from another server, so the site also works without the internet."""
    waiting, seen = ["/", "/network"], set()
    while waiting:
        path = waiting.pop()
        seen.add(path)
        reply = visitor.get(path)
        assert reply.status_code == 200, path
        if path.endswith(".js"):  # a browser refuses to run a module that has another type
            assert reply.headers["content-type"].startswith("text/javascript")
        if path.startswith("/static/vendor/"):
            continue
        assert not re.search(r"""["'(]https?://(?!www\.w3\.org)""", reply.text), path
        files = set(re.findall(r"""["'(](/static/[\w./-]+\.\w+)""", reply.text))
        files |= {f"/static/js/{name}" for name in re.findall(r'from "\./(.+?)"', reply.text)}
        waiting += files - seen
    assert {"/static/js/front.js", "/static/js/network.js", "/static/site.css"} <= seen


def test_the_site_never_puts_text_from_agents_in_as_html():
    dangerous = r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\("
    for page in [*api.STATIC.glob("*.html"), *api.STATIC.glob("js/*.js")]:
        assert not re.search(dangerous, page.read_text(encoding="utf-8")), page.name


def test_the_front_page_says_what_the_attacks_really_did():
    """These three numbers are written in the page, so they have to fit the stored results."""
    page = (api.STATIC / "index.html").read_text(encoding="utf-8")
    measured = []
    for name in ["impersonation", "fake-reviews", "bad-work"]:
        tries = json.loads(Path(f"results/{name}.json").read_text(encoding="utf-8"))["tries"]
        measured.append(f"{sum(one['got_through'] for one in tries)} of {len(tries)}")
    assert re.findall(r"(\d+ of \d+) tries got through", page) == measured


def test_the_site_has_plain_words_for_every_check_and_every_right(owner):
    words = (api.STATIC / "js" / "words.js").read_text(encoding="utf-8")
    events = owner.get("/events").json()
    names = {check["name"] for e in events for check in e.get("private", {}).get("checks", [])}
    rights = {right for agent in owner.get("/agents").json() for right in agent["permissions"]}
    assert names and rights
    for word in names | rights:
        is_known = re.search(rf"""["']?{word}["']?: \"""", words)
        assert is_known, f"static/js/words.js does not say in plain words what {word} means"
