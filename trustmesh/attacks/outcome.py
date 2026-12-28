"""What an attack reports: every try, what the network did, and what happened to trust.

Nobody writes a result by hand. The responses are built from what the network answered or
measured, and the result is counted from the tries.
"""

import json
import tempfile
import textwrap
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

from trustmesh import config
from trustmesh.agents.base import Agent
from trustmesh.models import Refused
from trustmesh.office import Office
from trustmesh.trust import mark


@dataclass
class Try:
    """One thing the bad agent tried."""

    attack: str
    response: str
    got_through: bool
    trust: list[float] = field(default_factory=list)  # of the bad agent, before and after
    failed: list[str] = field(default_factory=list)  # the checks that caught its work


@dataclass
class Change:
    """What happened to the trust of one agent."""

    agent: str
    before: float
    after: float
    note: str


@dataclass
class Table:
    """Measurements that do not fit into a sentence."""

    title: str
    columns: list[str]
    rows: list[list[str]]


@dataclass
class Outcome:
    """The whole story of one attack."""

    attack: str
    goal: str
    tries: list[Try] = field(default_factory=list)
    reputation: list[Change] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    notes: dict[str, str] = field(default_factory=dict)

    @property
    def result(self) -> str:
        """Say how it ended, by counting the tries that got through."""
        through = sum(one.got_through for one in self.tries)
        if through == 0:
            return "BLOCKED"
        return "GOT THROUGH" if through == len(self.tries) else "PARTLY GOT THROUGH"

    def attempt(self, office: Office, liar: Agent, attack: str, message: dict) -> None:
        """Send a message that should be refused, and write down what the network really did."""
        before = trust_of(office, liar)
        seen = office.look("/events")[-1]["event_id"]
        code = refusal_of(office.post, "/messages", message)
        response = f"Refused: {code}." if code else "Accepted."
        for event in office.look("/events", after=seen):
            if event["kind"] == "control":  # the network acted against somebody
                response += f" {event['message']}"
        trust = [before, trust_of(office, liar)]
        self.tries.append(Try(attack, response, got_through=code is None, trust=trust))

    def as_dict(self) -> dict:
        """Return the outcome as plain data, for the results folder and the website."""
        return {**asdict(self), "result": self.result}


# --- Running an attack ----------------------------------------------------------------------


@contextmanager
def clean_office() -> Iterator[Office]:
    """Open an office with an empty database, and throw it away afterwards.

    Attacks always use the rules. They test the network, not a model.
    """
    with tempfile.TemporaryDirectory() as folder, Office(Path(folder)) as office:
        yield office


def refusal_of(action: Callable, *args: object, **kwargs: object) -> str | None:
    """Do something, and return the reason code if the network refused it."""
    try:
        action(*args, **kwargs)
    except Refused as refusal:
        return refusal.code
    return None


def trust_of(office: Office, agent: Agent, capability: str = "log.detect") -> float:
    """Ask the network how much it trusts an agent with this kind of work."""
    return office.look(f"/agents/{agent.agent_id}/trust")[capability]["score"]


def first_choice(office: Office) -> str:
    """Ask the network which detector it would hire now."""
    question = {"capability": "log.detect", "stake": "normal"}
    return office.lead.send("discover", **question)["choice"]["display_name"]


def who_did_it(job: dict, capability: str = "log.detect") -> str:
    """Say who did this kind of work, in order, and how each contract and the job ended."""
    steps = []
    for contract in job["contracts"]:
        if contract["capability"] == capability:
            failed = failed_checks(contract)
            because = f" ({' and '.join(failed)})" if failed else ""
            steps.append(f"{contract['worker_name']} {contract['state']}{because}")
    ending = "is done" if job["status"] == "done" else job["status"]
    return f"{', then '.join(steps)}. The job {ending}."


def failed_checks(contract: dict) -> list[str]:
    """Name the checks that caught bad work."""
    return [check["name"] for check in contract["checks"] if not check["passed"]]


def status_of(office: Office, agent: Agent) -> str:
    """Ask the network whether an agent is active, paused or quarantined."""
    return next(a["status"] for a in office.look("/agents") if a["agent_id"] == agent.agent_id)


# --- Showing it -----------------------------------------------------------------------------


def show(outcome: Outcome) -> None:
    """Print the outcome for people."""
    print(f"\n=== {outcome.attack} ===  (mode: rules, clean network, seed {config.ATTACK_SEED})")
    _paragraph("ATTACK", outcome.goal)
    for number, one in enumerate(outcome.tries, start=1):
        print()
        _paragraph(f"{number}. tried", one.attack)
        mark = "GOT THROUGH. " if one.got_through else ""
        _paragraph("RESPONSE", mark + one.response)
    print()
    for number, change in enumerate(outcome.reputation):
        _paragraph("REPUTATION" if number == 0 else "", _moved(change))
    for table in outcome.tables:
        _show_table(table)
    through = sum(one.got_through for one in outcome.tries)
    _paragraph("RESULT", f"{outcome.result}. {through} of {len(outcome.tries)} tries got through.")
    for label, text in outcome.notes.items():
        _paragraph(label, text)


def show_summary(outcomes: list[Outcome]) -> None:
    """Print the results of all attacks in one table."""
    print(f"\n{'ATTACK':<16}{'RESULT':<21}TRUST BEFORE AND AFTER")
    for outcome in outcomes:
        head = f"{outcome.attack:<16}{outcome.result:<21}"
        for change in outcome.reputation:
            print(f"{head}{_moved(change)}")
            head = " " * len(head)


def save(outcome: Outcome) -> Path:
    """Write the outcome to the results folder. The same code always writes the same file."""
    path = config.ROOT / "results" / f"{outcome.attack}.json"
    path.parent.mkdir(exist_ok=True)
    text = json.dumps(outcome.as_dict(), indent=2) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _moved(change: Change) -> str:
    return f"{change.agent:<11}{mark(change.before):>3} -> {mark(change.after):<3}   {change.note}"


def _paragraph(label: str, text: str) -> None:
    print(textwrap.fill(text, 98, initial_indent=f"{label:<13}", subsequent_indent=" " * 13))


def _show_table(table: Table) -> None:
    print(f"\n{table.title}")
    widths = [max(map(len, column)) for column in zip(table.columns, *table.rows, strict=True)]
    for row in [table.columns, *table.rows]:
        cells = [cell.ljust(width) for cell, width in zip(row, widths, strict=True)]
        print("   ".join(cells).rstrip())
    print()
