"""The Lead owns a job: it plans, hires, plants the canaries and puts the result together."""

import time

from pydantic import BaseModel

from trustmesh import config, llm, logs
from trustmesh.agents.base import Agent
from trustmesh.models import Refused

PROMPT = """You lead a team of agents. Split this goal into steps that you can hire others for.

Goal: {goal}

The kinds of work you can hire:
- log.detect: finds suspicious addresses in a login log
- report.write: writes a report from the findings of an earlier step

Answer with JSON only: {{"steps": [{{"capability": "...", "why": "..."}}]}}"""


class Step(BaseModel):
    """One step of the plan."""

    capability: str
    why: str


class Plan(BaseModel):
    """The answer that the model has to give."""

    steps: list[Step]


PLAN_WITHOUT_MODEL = Plan(
    steps=[
        Step(capability="log.detect", why="Find the suspicious addresses and prove each one."),
        Step(capability="report.write", why="Turn the findings into a report people can read."),
    ]
)


class JobFailed(Exception):
    """The job cannot be finished, for a reason that a person should read."""


class Lead(Agent):
    """A seed agent: it is run by the person who asks for the work."""

    def run(self, job_id: str, goal: str, lines: list[str], seed: int) -> None:
        """Do a whole job and tell the network how it ended."""
        try:
            self._plan(job_id, goal)
            findings = self._investigate(job_id, lines, seed)
            report = self._hire(job_id, "report.write", {"findings": findings})
        except JobFailed as problem:
            self.send("job.finish", job_id=job_id, status="failed", reason=str(problem))
        else:
            self.send("job.finish", job_id=job_id, status="done", findings=findings, report=report)

    def _plan(self, job_id: str, goal: str) -> None:
        """Let the model split the goal into steps, and let code check that they make sense."""
        plan = PLAN_WITHOUT_MODEL
        if self.office.live:
            plan = llm.ask(PROMPT.format(goal=goal), Plan) or Plan(steps=[])
        if [step.capability for step in plan.steps] != ["log.detect", "report.write"]:
            raise JobFailed("the model's plan does not lead to a checked report")
        self.send("job.plan", job_id=job_id, steps=plan.model_dump()["steps"])

    def _investigate(self, job_id: str, lines: list[str], seed: int) -> list[dict]:
        """Hire a detector for a log with planted attackers, then take them out again.

        The log is mixed once for the whole job. If every attempt had new canaries, two
        workers could compare their logs and see which attackers were planted.
        """
        mixed = logs.plant_canaries(lines, seed)
        work = {"lines": mixed.lines}
        output = self._hire(job_id, "log.detect", work, mixed.answer_key())
        addresses = logs.by_address(mixed.lines)
        real = [found for found in output["detections"] if found["ip"] not in mixed.canaries]
        return [
            logs.finding(
                number,
                found["ip"],
                found["label"],
                addresses[found["ip"]],
                [mixed.original_id[line_id] for line_id in found["line_ids"]],
            )
            for number, found in enumerate(real, start=1)
        ]

    def _hire(
        self, job_id: str, capability: str, work: dict, answer_key: list[dict] | None = None
    ) -> dict:
        """Find a worker and give it the contract. If the work fails, try somebody else."""
        tried: list[str] = []
        for _ in range(config.MAX_ATTEMPTS):
            worker_id = self._find(job_id, capability, tried)
            tried.append(worker_id)
            try:
                contract_id = self.send(
                    "contract.offer",
                    job_id=job_id,
                    worker_id=worker_id,
                    capability=capability,
                    stake="normal",
                    input=work,
                    answer_key=answer_key or [],
                )["contract_id"]
            except Refused as refusal:
                if refusal.code != "not_qualified":
                    raise
                continue  # a person stopped it after it was chosen, so ask for somebody else
            self.office.deliver(worker_id, contract_id)
            contract = self._wait_for(contract_id)
            if contract["state"] == "passed":
                self._review(contract_id, 5, "All checks passed.")
                return contract["output"]
            if contract["state"] == "failed":
                self._review(contract_id, 1, "The work did not pass its checks.")
        raise JobFailed(f"{config.MAX_ATTEMPTS} attempts at {capability} did not work out")

    def _find(self, job_id: str, capability: str, tried: list[str]) -> str:
        """Ask the network who fits best. As long as nobody does, let newcomers be tested."""
        question = {
            "job_id": job_id,
            "capability": capability,
            "stake": "normal",
            "exclude": tried,
        }
        choice = self.send("discover", **question)["choice"]
        while choice is None and self.office.hold_trials(job_id, capability):
            choice = self.send("discover", **question)["choice"]
        if choice is None:
            raise JobFailed(f"nobody on the network qualifies for {capability}")
        return choice["agent_id"]

    def _wait_for(self, contract_id: str) -> dict:
        """Wait until the contract is closed. The network closes it when time runs out."""
        while True:
            contract = self.send("contract.read", contract_id=contract_id)
            if contract["state"] in ("passed", "failed", "cancelled"):
                return contract
            time.sleep(0.2)

    def _review(self, contract_id: str, stars: int, comment: str) -> None:
        self.send("contract.review", contract_id=contract_id, stars=stars, comment=comment)
