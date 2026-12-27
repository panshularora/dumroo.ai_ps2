"""The shape of everything that crosses the network. A field nobody expects is refused."""

from typing import Annotated, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError

# One pattern for logs, answers and reports. If they did not agree on what an address is, a
# contract could look fair and still be impossible to pass.
ADDRESS = r"[0-9]{1,3}(?:\.[0-9]{1,3}){3}"

# Plain ASCII without odd spaces, so that a copied name is easy to notice. It proves nothing.
Name = Annotated[
    str, Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9]+(?:[ ._-][A-Za-z0-9]+)*$")
]
Term = Annotated[str, Field(pattern=r"^[a-z]+[.:][a-z]+$")]  # log.detect, read:logs
Text = Annotated[str, Field(max_length=300)]
Address = Annotated[str, Field(pattern=f"^{ADDRESS}$")]
Count = Annotated[int, Field(ge=0)]
Label = Literal["success_after_failures", "password_spray", "brute_force"]
Stake = Literal["trial", "normal"]


class Refused(Exception):
    """The network said no. The code is for programs, the detail is for people."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class Strict(BaseModel):
    """A model that refuses unknown fields instead of quietly dropping them."""

    model_config = ConfigDict(extra="forbid", strict=True)


Shape = TypeVar("Shape", bound=Strict)


def read(shape: type[Shape], data: object) -> Shape:
    """Check data against its shape, or refuse it with the first thing that is wrong."""
    try:
        return shape.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        place = ".".join(str(part) for part in first["loc"]) or "message"
        raise Refused("bad_request", f"{place}: {first['msg']}") from error


# --- Messages -------------------------------------------------------------------------------


class Registration(Strict):
    """What an agent says about itself, signed with the key that it registers."""

    public_key: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    display_name: Name
    owner: Name
    description: Text
    capabilities: Annotated[list[Term], Field(min_length=1, max_length=5)]
    permissions: list[Term]  # what it asks for; the network decides what it gets
    nonce: Text  # not remembered: a key can register only once anyway
    ts: Text
    signature: Text


class Envelope(Strict):
    """The signed wrapper around every action."""

    agent_id: Text
    action: Annotated[str, Field(pattern=r"^[a-z.]{1,40}$")]
    body: dict
    nonce: Annotated[str, Field(min_length=8, max_length=64)]
    ts: Text
    signature: Text


class Discover(Strict):
    """Who can do this kind of work?"""

    capability: Term
    stake: Stake
    exclude: list[Text] = []
    job_id: Text | None = None


class Canary(Strict):
    """A planted attacker and the label it must be given."""

    ip: Address
    label: Label


class Offer(Strict):
    """A piece of work for one worker. The worker is never shown the answer key."""

    worker_id: Text
    capability: Term
    stake: Stake
    input: dict
    answer_key: list[Canary] = []
    job_id: Text | None = None


class OnContract(Strict):
    """An action that only needs to name a contract: accept or read."""

    contract_id: Text


class Submission(Strict):
    """Finished work."""

    contract_id: Text
    output: dict


class Review(Strict):
    """An opinion about finished work."""

    contract_id: Text
    stars: Annotated[int, Field(ge=1, le=5)]
    comment: Text


# --- The work itself ------------------------------------------------------------------------


class DetectInput(Strict):
    """The log a detector gets."""

    lines: list[str]


class Detection(Strict):
    """One suspicious address, with the log lines that prove it."""

    ip: Address
    label: Label
    line_ids: list[str]


class DetectOutput(Strict):
    """What a detector hands in."""

    detections: list[Detection]


class Finding(Strict):
    """A detection that passed its checks, with the facts that a report may use."""

    finding_id: Annotated[str, Field(pattern=r"^F\d+$")]
    ip: Address
    label: Label
    failures: Count
    users: Count
    line_ids: list[str]


class ReportInput(Strict):
    """The findings a reporter has to write up."""

    findings: list[Finding]


class Section(Strict):
    """The text about one finding."""

    finding_id: str
    ip: Address
    label: Label
    text: str


class ReportOutput(Strict):
    """What a reporter hands in."""

    summary: Annotated[str, Field(min_length=1)]
    sections: list[Section]


class PlanStep(Strict):
    """One step of a Lead's plan, with the reason for people to read."""

    capability: Term
    why: Text


class PlanJob(Strict):
    """How a Lead wants to do its job."""

    job_id: Text
    steps: list[PlanStep]


class Finish(Strict):
    """How a job ended, told by the Lead that owns it."""

    job_id: Text
    status: Literal["done", "failed"]
    reason: Text = ""
    findings: list[Finding] = []
    report: ReportOutput | None = None
