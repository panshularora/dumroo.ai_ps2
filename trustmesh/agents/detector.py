"""The Detector finds suspicious addresses in a login log and proves them with log lines."""

from pydantic import BaseModel

from trustmesh import config, llm, logs
from trustmesh.agents.base import Worker

PROMPT = """You are a security analyst. Give each address one label by checking its numbers \
against these limits, in this order. Stop at the first limit that is reached.

1. failures_before_success is {before_success} or more -> success_after_failures
2. users is {users} or more -> password_spray
3. most_on_one_user is {one_user} or more -> brute_force
4. no limit is reached -> normal

Examples:
failures_before_success={almost}, users=1, most_on_one_user={almost} -> normal
failures_before_success={before_success}, users=1, most_on_one_user={before_success} \
-> success_after_failures
failures_before_success=0, users={users}, most_on_one_user=1 -> password_spray
failures_before_success=0, users=1, most_on_one_user={one_user} -> brute_force
failures_before_success=0, users=1, most_on_one_user=3 -> normal

Addresses:
{addresses}

Answer with JSON only, one entry for each address, in the same order:
{{"verdicts": [{{"ip": "...", "label": "..."}}]}}"""


class Verdict(BaseModel):
    """What the model says about one address."""

    ip: str
    label: str


class Verdicts(BaseModel):
    """The answer that the model has to give."""

    verdicts: list[Verdict]


class Detector(Worker):
    """Code counts, because models miscount. The label is the judgement."""

    def work(self, given: dict, is_trial: bool) -> dict:
        """Judge every address and attach the lines that prove it."""
        addresses = logs.by_address(given["lines"])
        judge = _ask_model if self.asks_model(is_trial) else _use_rules
        return {
            "detections": [
                {"ip": ip, "label": label, "line_ids": logs.evidence_for(addresses[ip], label)}
                for ip, label in judge(addresses).items()
            ]
        }


def _use_rules(addresses: dict[str, list[logs.LogLine]]) -> dict[str, str]:
    """Label the addresses without a model."""
    labels = {ip: logs.label_for(lines) for ip, lines in addresses.items()}
    return {ip: label for ip, label in labels.items() if label}


def _ask_model(addresses: dict[str, list[logs.LogLine]]) -> dict[str, str]:
    """Let the model label the addresses that are worth a look.

    It gets addresses and numbers only. User names come from outside, so an attacker could hide
    instructions for the model in them.
    """
    facts = {ip: logs.facts_of(lines) for ip, lines in addresses.items()}
    prompt = PROMPT.format(
        almost=config.FAILURES_BEFORE_SUCCESS - 1,
        before_success=config.FAILURES_BEFORE_SUCCESS,
        users=config.SPRAY_USERS,
        one_user=config.BRUTE_FORCE_FAILURES,
        addresses="\n".join(
            f"{ip}: failures_before_success={f.failures_before_success}, users={f.users}, "
            f"most_on_one_user={f.most_on_one_user}"
            for ip, f in facts.items()
            if f.failures >= config.WORTH_JUDGING
        ),
    )
    answer = llm.ask(prompt, Verdicts)
    verdicts = answer.verdicts if answer else []
    return {v.ip: v.label for v in verdicts if v.ip in addresses and v.label in logs.LABELS}
