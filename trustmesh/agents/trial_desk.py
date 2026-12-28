"""The Trial Desk belongs to the network. It gives strangers a fair way to earn a first job."""

import secrets

from trustmesh import config, logs
from trustmesh.agents.base import Agent
from trustmesh.models import Refused


class TrialDesk(Agent):
    """A seed agent. The trust of every other agent starts here."""

    def hold_trials(self, job_id: str, capability: str) -> bool:
        """Test newcomers for a job, until one of them passes. Say whether anybody did."""
        tried: list[str] = []
        question = {
            "job_id": job_id,
            "capability": capability,
            "stake": "trial",
            "exclude": tried,  # this very list, so it grows with everybody who fails below
        }
        while newcomer := self.send("discover", **question)["choice"]:
            if self.test(newcomer["agent_id"], capability, job_id):
                return True
            tried.append(newcomer["agent_id"])
        return False

    def test(self, worker_id: str, capability: str, job_id: str | None = None) -> bool:
        """Give one agent its trials, each with a new log. It has to pass all of them."""
        for _ in range(config.TRIALS_PER_NEWCOMER):
            try:
                contract_id = give_small_job(self, worker_id, capability, job_id)
            except Refused as refusal:
                if refusal.code != "not_qualified":
                    raise
                return False  # a person stopped it after it was chosen
            if self.send("contract.read", contract_id=contract_id)["state"] != "passed":
                return False
        return True


def give_small_job(
    requester: Agent, worker_id: str, capability: str, job_id: str | None = None
) -> str:
    """Offer a small contract, let the worker do it, and return the ID of the contract."""
    work_input, answer_key = _make_small_job(capability)
    contract_id = requester.send(
        "contract.offer",
        job_id=job_id,
        worker_id=worker_id,
        capability=capability,
        stake="trial",
        input=work_input,
        answer_key=answer_key,
    )["contract_id"]
    requester.office.deliver(worker_id, contract_id)
    return contract_id


def _make_small_job(capability: str) -> tuple[dict, list[dict]]:
    """Make up a small piece of work. The seed is random, so nobody can prepare for it."""
    seed = secrets.randbelow(10**9)
    if capability == "log.detect":
        lines, _ = logs.generate(seed, attackers=0, people=config.PEOPLE_IN_TRIAL)
        mixed = logs.plant_canaries(lines, seed)
        return {"lines": mixed.lines}, mixed.answer_key()
    if capability == "report.write":
        lines, truth = logs.generate(seed, people=0)
        addresses = logs.by_address(lines)
        findings = [
            logs.finding(number, ip, label, addresses[ip], logs.evidence_for(addresses[ip], label))
            for number, (ip, label) in enumerate(truth.items(), start=1)
        ]
        return {"findings": findings}, []
    raise ValueError(f"the Trial Desk has no small job for {capability}")
