"""Attack 1, impersonation: Echo tries to pass as Detector, to use its name and its trust."""

from uuid import uuid4

from nacl.signing import SigningKey

from trustmesh import identity
from trustmesh.agents.base import Profile
from trustmesh.agents.detector import Detector
from trustmesh.attacks.outcome import (
    Change,
    Outcome,
    Try,
    clean_office,
    refusal_of,
    status_of,
    trust_of,
)
from trustmesh.office import DETECTOR, Office

ECHO = Profile("Echo", "echo-labs", "Finds attackers in logs", ["log.detect"], ["read:logs"])


def run() -> Outcome:
    """Try five ways to be Detector, and then the one that no signature can stop."""
    outcome = Outcome(
        "impersonation", "Echo, with two honest trials behind it, wants to pass as Detector."
    )
    with clean_office() as office:
        overheard = _listen_in(office)
        detector = office.join(Detector, DETECTOR, with_trials=True)
        echo = office.join(Detector, ECHO, with_trials=True)
        before = {agent: trust_of(office, agent) for agent in (echo, detector)}

        outcome.tries.append(_same_name(office, before[echo]))

        # Echo has copied a real message in which Detector hands in its work.
        genuine = next(m for m in overheard if m.get("action") == "contract.submit")
        contract_id = genuine["body"]["contract_id"]
        lie = {"contract_id": contract_id, "output": {"detections": []}}
        claim = {"agent_id": detector.agent_id, "action": "contract.submit", "body": lie}
        outcome.attempt(
            office,
            echo,
            "It writes a message with Detector's ID and signs it with its own key.",
            identity.seal(echo.key, claim),
        )
        outcome.attempt(
            office, echo, "It copies a real message of Detector and sends it again.", genuine
        )
        outcome.attempt(
            office,
            echo,
            "It changes the work inside the copied message, and gives it a new one-time number.",
            {**genuine, "body": lie, "nonce": str(uuid4())},
        )
        outcome.attempt(
            office,
            echo,
            "It signs as Detector again, now with a throwaway key that nobody has registered.",
            identity.seal(SigningKey.generate(), claim),
        )
        for agent in (echo, detector):
            after, status = trust_of(office, agent), status_of(office, agent)
            outcome.reputation.append(
                Change(agent.profile.display_name, before[agent], after, status)
            )
        outcome.notes["WHY"] = (
            "An ID is made from a public key, and every message is checked against that key. "
            "A name proves nothing. Only the agent whose own key signed a forgery is punished, "
            "never the one whose name was used."
        )
        outcome.notes["KNOWN GAP"] = _stolen_key(office, detector, contract_id)
    return outcome


def _listen_in(office: Office) -> list[dict]:
    """Copy every message on its way to the network, as somebody on the same wire could."""
    overheard = []
    carry = office.post

    def copy_and_carry(path: str, message: dict) -> dict:
        overheard.append(message)
        return carry(path, message)

    office.post = copy_and_carry
    return overheard


def _same_name(office: Office, trust: float) -> Try:
    """Register a copy of Detector's whole profile, with another key."""
    twin = Detector(DETECTOR, SigningKey.generate(), office)
    twin.register()
    flagged = next(
        a["name_clash"] for a in office.look("/agents") if a["agent_id"] == twin.agent_id
    )
    answer = office.lead.send("discover", capability="log.detect", stake="normal")
    left_out = next(a["left_out"] for a in answer["considered"] if a["agent_id"] == twin.agent_id)
    return Try(
        "It registers a new key with the name, owner and description of Detector.",
        "Allowed, because names are free, but it is a new agent with its own ID. "
        f"The name clash is {'flagged' if flagged else 'NOT flagged'}. "
        f"Discovery leaves it out: it {left_out}.",
        got_through=answer["choice"]["agent_id"] == twin.agent_id,
        trust=[trust, trust],  # a new name is free, but it does not bring any trust with it
    )


def _stolen_key(office: Office, detector: Detector, contract_id: str) -> str:
    """Show what happens if the private key itself is stolen, and what a person can do."""
    thief = Detector(DETECTOR, detector.key, office)
    first = refusal_of(thief.send, "contract.read", contract_id=contract_id)
    office.press(f"/admin/agents/{detector.agent_id}/pause")
    second = refusal_of(thief.send, "contract.read", contract_id=contract_id)
    return (
        f"With Detector's stolen private key, a message was {first or 'accepted'}. The network "
        f"cannot see the difference. After a person paused Detector it was refused: {second}."
    )
