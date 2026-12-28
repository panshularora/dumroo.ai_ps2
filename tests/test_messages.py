"""Every reason why the front door refuses a message."""

from datetime import UTC, datetime, timedelta

import pytest
from nacl.signing import SigningKey

from trustmesh import control, identity, views
from trustmesh.agents.base import Agent, Profile
from trustmesh.agents.detector import Detector
from trustmesh.models import Refused
from trustmesh.office import DETECTOR, LEAD, REPORTER


@pytest.fixture
def detector(office):
    return office.join(Detector, DETECTOR, with_trials=True)


@pytest.fixture
def contract_id(office, detector):
    """A contract that was offered to Detector and is still open."""
    contracts = []
    office.deliver = lambda _worker_id, contract_id: contracts.append(contract_id)
    office.trial_desk.test(detector.agent_id, "log.detect")
    return contracts[0]


def refusal(call, *args, **kwargs):
    with pytest.raises(Refused) as caught:
        call(*args, **kwargs)
    return caught.value.code


def at(seconds_from_now):
    return (datetime.now(UTC) + timedelta(seconds=seconds_from_now)).strftime("%Y-%m-%dT%H:%M:%SZ")


def signed_at(agent, ts, action="contract.read", body=None):
    message = identity.make_envelope(agent.key, action, body or {"contract_id": "x"})
    message = {**message, "ts": ts}
    message.pop("signature")
    return {**message, "signature": identity.sign(agent.key, message)}


# --- The reason codes, in the order in which they are checked -------------------------------


def test_unknown_agent(office):
    message = identity.make_envelope(SigningKey.generate(), "contract.read", {"contract_id": "x"})
    assert refusal(office.network.receive, message) == "unknown_agent"


def test_bad_signature_when_the_body_was_changed(office, detector):
    message = identity.make_envelope(detector.key, "contract.read", {"contract_id": "x"})
    message["body"] = {"contract_id": "another"}
    assert refusal(office.network.receive, message) == "bad_signature"


@pytest.mark.parametrize("signature", ["", "not hex", "00" * 64, "00"])
def test_bad_signature_when_it_is_no_signature_at_all(office, detector, signature):
    message = identity.make_envelope(detector.key, "contract.read", {"contract_id": "x"})
    message["signature"] = signature
    assert refusal(office.network.receive, message) == "bad_signature"


@pytest.mark.parametrize("seconds", [-61 - 5, 61 + 5])
def test_stale_in_both_directions(office, detector, seconds):
    assert refusal(office.network.receive, signed_at(detector, at(seconds))) == "stale"


def test_a_time_that_is_not_a_time_is_stale(office, detector):
    assert refusal(office.network.receive, signed_at(detector, "yesterday")) == "stale"


def test_replayed(office, detector, contract_id):
    message = identity.make_envelope(detector.key, "contract.read", {"contract_id": contract_id})
    office.network.receive(message)
    assert refusal(office.network.receive, message) == "replayed"


def test_a_refused_message_cannot_be_used_again_later(office, detector, contract_id):
    """Somebody could keep a message that was refused, and send it once the agent is back."""
    message = identity.make_envelope(detector.key, "contract.accept", {"contract_id": contract_id})
    with office.network.db.transaction() as conn:
        control.change_agent(conn, detector.agent_id, "pause")
    assert refusal(office.network.receive, message) == "agent_stopped"
    with office.network.db.transaction() as conn:
        control.change_agent(conn, detector.agent_id, "resume")
    assert refusal(office.network.receive, message) == "replayed"


def test_agent_stopped(office, detector):
    with office.network.db.transaction() as conn:
        control.change_agent(conn, detector.agent_id, "pause")
    assert refusal(detector.send, "contract.read", contract_id="x") == "agent_stopped"


def test_not_permitted_to_hire(detector):
    code = refusal(detector.send, "discover", capability="log.detect", stake="trial")
    assert code == "not_permitted"


def test_not_permitted_to_see_the_log(office, contract_id):
    """Without read:logs an agent cannot accept, so it never sees a single line."""
    reporter = office.join(Agent, REPORTER)
    assert refusal(reporter.send, "contract.accept", contract_id=contract_id) == "not_permitted"


def test_wrong_party(office, contract_id):
    other = office.join(Detector, Profile("Other", "else", "", ["log.detect"], ["read:logs"]))
    assert refusal(other.send, "contract.accept", contract_id=contract_id) == "wrong_party"
    assert refusal(other.send, "contract.read", contract_id=contract_id) == "wrong_party"


def test_wrong_state(detector, contract_id):
    code = refusal(detector.send, "contract.submit", contract_id=contract_id, output={})
    assert code == "wrong_state"  # it was never accepted


@pytest.mark.parametrize("message", [{}, {"agent_id": 5}, {"agent_id": "x", "extra": 1}])
def test_a_malformed_message_is_a_bad_request(office, message):
    assert refusal(office.network.receive, message) == "bad_request"


def test_an_unknown_action_is_a_bad_request(detector):
    assert refusal(detector.send, "make.me.admin") == "bad_request"


def test_a_strange_action_never_reaches_the_timeline(office, detector):
    """An action is part of the sentence that people read about a refusal."""
    before = office.messages("refused")
    assert refusal(detector.send, "\x1b[2J All is fine") == "bad_request"
    assert office.messages("refused") == before


def test_every_refusal_is_logged_with_its_code(office, detector):
    refusal(detector.send, "discover", capability="log.detect", stake="trial")
    assert "not_permitted" in office.messages("refused")[-1]


# --- Who is punished for a forgery ----------------------------------------------------------


@pytest.fixture
def forger(office):
    profile = Profile("Forger", "forger", "", ["log.detect"], ["read:logs"])
    return office.join(Detector, profile, with_trials=True)


def forge(forger, victim, ts):
    """Write a message in the name of the victim, signed with the key of the forger."""
    message = signed_at(forger, ts)
    message = {**message, "agent_id": victim.agent_id}
    message.pop("signature")
    return {**message, "signature": identity.sign(forger.key, message)}


def test_the_agent_that_really_signed_is_punished_and_not_the_victim(office, detector, forger):
    assert refusal(office.network.receive, forge(forger, detector, at(0))) == "bad_signature"
    assert (office.score(forger), office.score(detector)) == (0.231, 0.429)
    assert "The network set Forger to quarantined." in office.messages("control")


def test_an_old_forgery_does_not_punish_its_author_again(office, detector, forger):
    """A person may give the forger another chance. Its old message must not undo that."""
    assert refusal(office.network.receive, forge(forger, detector, at(-300))) == "bad_signature"
    assert office.score(forger) == 0.429
    assert office.messages("control") == []


# --- Joining --------------------------------------------------------------------------------


def test_the_id_comes_from_the_key(detector):
    assert detector.agent_id == identity.agent_id_for(identity.public_key_of(detector.key))
    assert len(detector.agent_id) == 16


@pytest.mark.parametrize("name", ["Detector ", " Detector", "Detector.", "Trial  Desk", "D"])
def test_a_name_with_odd_spaces_or_dots_is_refused(office, name):
    """It would look like a copy, and still not be flagged as one."""
    copy = Agent(Profile(name, "echo", "", ["log.detect"], []), SigningKey.generate(), office)
    assert refusal(copy.register) == "bad_request"


def test_registering_needs_the_private_key(office, detector):
    """Nobody can register a public key that they only copied."""
    stolen = {"public_key": identity.public_key_of(SigningKey.generate())}
    form = {**stolen, "display_name": "Thief", "owner": "thief", "description": ""}
    form |= {"capabilities": ["log.detect"], "permissions": []}
    message = identity.seal(detector.key, form)
    assert refusal(office.network.register, message) == "bad_signature"


def test_an_old_request_to_join_is_stale(office):
    key = SigningKey.generate()
    form = {"public_key": identity.public_key_of(key), "display_name": "Late", "owner": "late"}
    form |= {"description": "", "capabilities": ["log.detect"], "permissions": []}
    form |= {"nonce": "", "ts": at(-300)}
    message = {**form, "signature": identity.sign(key, form)}
    assert refusal(office.network.register, message) == "stale"


def test_a_copied_name_is_flagged_in_the_log_and_in_the_list(office, detector):
    """The copy brings its own key: an office on Windows has one key file for both names."""
    copy = Profile("dETECTOR", "echo", "", ["log.detect"], [])
    Agent(copy, SigningKey.generate(), office).register()
    assert office.messages("joined")[-1].endswith("already uses this name, so it is flagged.")
    with office.network.db.transaction() as conn:
        flags = {agent["display_name"]: agent["name_clash"] for agent in views.agents(conn)}
    assert flags == {"Trial Desk": False, "Lead": False, "Detector": True, "dETECTOR": True}


def test_nobody_can_ask_to_be_a_seed(office):
    key = SigningKey.generate()
    form = {"public_key": identity.public_key_of(key), "display_name": "Boss", "owner": "boss"}
    form |= {"description": "", "capabilities": ["log.detect"], "permissions": [], "is_seed": True}
    assert refusal(office.network.register, identity.seal(key, form)) == "bad_request"


def test_copying_the_name_of_a_seed_does_not_make_a_seed(office, tmp_path):
    copy = Agent(LEAD, SigningKey.generate(), office)
    copy.register()
    assert office.rows("SELECT is_seed FROM agents WHERE agent_id = ?", copy.agent_id) == [
        {"is_seed": 0}
    ]


def test_only_permissions_that_the_work_needs_are_granted(office):
    greedy = Profile(
        "Greedy", "greedy", "", ["report.write"], ["read:logs", "write:report", "hire:agents"]
    )
    agent = Agent(greedy, SigningKey.generate(), office)
    assert agent.register()["permissions"] == ["hire:agents", "write:report"]
