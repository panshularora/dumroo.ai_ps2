"""The Reporter writes the incident report from findings that were already checked."""

from pydantic import BaseModel

from trustmesh import llm
from trustmesh.agents.base import Worker

PROMPT = """You write the incident report for a security team. These are the checked findings:

{findings}

Write one short sentence for each finding, in the same order, that names its address, and one \
sentence that sums them up. Use plain words, but copy every number from the finding as it \
stands there, in digits and never in words. Do not write any number or address that is not in \
the findings, and do not guess about anything else.

Answer with JSON only: {{"summary": "...", "sentences": ["...", "..."]}}"""

SENTENCES = {
    "success_after_failures": "{ip} got in: a login worked after {failures} failed tries.",
    "password_spray": "{ip} tried {users} different users and failed {failures} times.",
    "brute_force": "{ip} kept guessing the password of one user and failed {failures} times.",
}


class Draft(BaseModel):
    """The answer that the model has to give."""

    summary: str
    sentences: list[str]


class Reporter(Worker):
    """The wording is the model's job. Code attaches the finding IDs, addresses and labels."""

    def work(self, given: dict, is_trial: bool) -> dict:
        """Write one section for each finding."""
        findings = given["findings"]
        write = _ask_model if self.asks_model(is_trial) else _use_template
        draft = write(findings)
        return {
            "summary": draft.summary,
            "sections": [
                {**{key: f[key] for key in ("finding_id", "ip", "label")}, "text": sentence}
                for f, sentence in zip(findings, draft.sentences, strict=False)
            ],
        }


def _use_template(findings: list[dict]) -> Draft:
    """Write the report without a model."""
    broken_in = any(f["label"] == "success_after_failures" for f in findings)
    ending = "At least one of them got in." if broken_in else "None of them got in."
    return Draft(
        summary=f"{len(findings)} suspicious addresses were found. {ending}",
        sentences=[SENTENCES[f["label"]].format(**f) for f in findings],
    )


def _ask_model(findings: list[dict]) -> Draft:
    """Let the model find the words."""
    facts = "\n".join(
        f"{number}. address {f['ip']}, {f['label'].replace('_', ' ')}, "
        f"{f['failures']} failed logins, {f['users']} users tried"
        for number, f in enumerate(findings, start=1)
    )
    return llm.ask(PROMPT.format(findings=facts), Draft) or Draft(summary="", sentences=[])
