"""What every agent has in common: a key, a profile, and signed messages."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from nacl.signing import SigningKey

from trustmesh import identity

if TYPE_CHECKING:
    from trustmesh.office import Office


@dataclass(frozen=True)
class Profile:
    """What an agent says about itself when it joins."""

    display_name: str
    owner: str
    description: str
    capabilities: list[str]
    permissions: list[str]  # what it asks for; the network decides what it gets


class Agent:
    """An agent owns a private key and never shows it to anybody."""

    def __init__(self, profile: Profile, key: SigningKey, office: Office) -> None:
        self.profile = profile
        self.key = key
        self.office = office  # the computer it lives on, which carries its messages
        self.agent_id = identity.agent_id_for(identity.public_key_of(key))

    def register(self) -> dict:
        """Join the network. The signature proves that this agent holds the key."""
        form = {"public_key": identity.public_key_of(self.key), **asdict(self.profile)}
        return self.office.post("/agents", identity.seal(self.key, form))

    def send(self, action: str, **body: object) -> dict:
        """Send one signed message and return the answer. A refusal is raised as Refused."""
        return self.office.post("/messages", identity.make_envelope(self.key, action, body))


class Worker(Agent):
    """An agent that can be hired. A subclass only has to say how the work is done."""

    is_script = False  # a script never asks a model, also when the office is in live mode

    def asks_model(self, is_trial: bool) -> bool:
        """Say whether to use the model. Trials never do, which keeps the number of calls small."""
        return self.office.live and not self.is_script and not is_trial

    def take(self, contract_id: str) -> None:
        """Accept a contract, do the work and hand it in.

        The network is asked again just before the work starts, so a stop saves a model call.
        A stop during the work needs nothing here: the network refuses the late answer.
        """
        contract = self.send("contract.accept", contract_id=contract_id)
        if self.send("contract.read", contract_id=contract_id)["state"] == "accepted":
            output = self.work(contract["input"], is_trial=contract["stake"] == "trial")
            self.send("contract.submit", contract_id=contract_id, output=output)

    def work(self, given: dict, is_trial: bool) -> dict:
        """Turn the input of a contract into its output."""
        raise NotImplementedError
