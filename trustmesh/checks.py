"""Checks that code runs on finished work. Pure functions: no database, no network, no model.

Everything a worker says is checked here. What it leaves out can only be caught by the canaries.
To add a check, write a function like the others and add it to the row in WORK.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass

from trustmesh import config, logs
from trustmesh.models import (
    DetectInput,
    DetectOutput,
    Finding,
    Refused,
    ReportInput,
    ReportOutput,
    Strict,
    read,
)


@dataclass(frozen=True)
class CheckResult:
    """The outcome of one check."""

    name: str
    passed: bool
    reason: str  # everybody can read this, so it must never give a canary away
    private: str = ""  # only the owner of the network can read this


# --- log.detect -----------------------------------------------------------------------------


def evidence_exists(given: DetectInput, work: DetectOutput, canaries: dict) -> CheckResult:
    """Every cited line must be in the log."""
    known = {logs.parse(line).line_id for line in given.lines}
    cited = [line_id for found in work.detections for line_id in found.line_ids]
    unknown = [line_id for line_id in cited if line_id not in known]
    if unknown:
        return CheckResult("evidence_exists", False, f"these lines do not exist: {unknown[:3]}")
    return CheckResult("evidence_exists", True, f"all {len(cited)} cited lines exist")


def evidence_supports(given: DetectInput, work: DetectOutput, canaries: dict) -> CheckResult:
    """The cited lines must prove the label, and the label must fit the whole address.

    The second half stops a worker from reporting a break-in as something less serious.
    """
    addresses = logs.by_address(given.lines)
    for found in work.detections:
        lines = addresses.get(found.ip, [])
        cited = [line for line in lines if line.line_id in found.line_ids]
        claim = f"{found.ip} as {found.label}"
        if len(cited) != len(set(found.line_ids)):
            return CheckResult("evidence_supports", False, f"{claim}: cites unrelated lines")
        if logs.label_for(cited) != found.label:
            return CheckResult("evidence_supports", False, f"{claim}: the lines do not show that")
        if logs.label_for(lines) != found.label:
            return CheckResult("evidence_supports", False, f"{claim}: hides something worse")
    return CheckResult("evidence_supports", True, "the cited lines prove every label")


def no_duplicates(given: DetectInput, work: DetectOutput, canaries: dict) -> CheckResult:
    """Each address may be reported once."""
    counts = Counter(found.ip for found in work.detections)
    repeated = [ip for ip, times in counts.items() if times > 1]
    if repeated:
        return CheckResult("no_duplicates", False, f"reported more than once: {repeated[:3]}")
    return CheckResult("no_duplicates", True, "every address is reported once")


def recall(given: DetectInput, work: DetectOutput, canaries: dict) -> CheckResult:
    """Every planted attacker must be found with the right label.

    The worker sees this name and this reason, so neither says that anything was planted.
    """
    claimed = {found.ip: found.label for found in work.detections}
    missed = [f"{ip} ({label})" for ip, label in canaries.items() if claimed.get(ip) != label]
    if missed:
        private = f"missed {len(missed)} of {len(canaries)} canaries: {', '.join(missed)}"
        return CheckResult("recall", False, "recall check failed", private)
    private = f"found all {len(canaries)} canaries: {', '.join(canaries)}"
    return CheckResult("recall", True, "recall check passed", private)


# --- report.write ---------------------------------------------------------------------------

ADDRESS = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}")
LINE_OR_FINDING = re.compile(r"\b[LF]\d+\b")
NUMBER = re.compile(r"\d+")


def covers_all(given: ReportInput, work: ReportOutput, canaries: dict) -> CheckResult:
    """Every finding needs exactly one section, with the right address and the right label."""
    expected = Counter((f.finding_id, f.ip, f.label) for f in given.findings)
    written = Counter((s.finding_id, s.ip, s.label) for s in work.sections)
    wrong = sorted({finding_id for finding_id, _, _ in (expected - written) + (written - expected)})
    if wrong:
        return CheckResult("covers_all", False, f"missing, changed or repeated: {wrong[:3]}")
    return CheckResult("covers_all", True, f"all {len(given.findings)} findings are in the report")


def nothing_added(given: ReportInput, work: ReportOutput, canaries: dict) -> CheckResult:
    """Every address, line and number in the text must come from the findings."""
    by_id = {finding.finding_id: finding for finding in given.findings}
    texts = [(work.summary, given.findings)]
    texts += [(s.text, [by_id[s.finding_id]]) for s in work.sections if s.finding_id in by_id]
    for text, findings in texts:
        invented = _not_in_findings(text, findings)
        if invented:
            return CheckResult("nothing_added", False, f"not in the findings: {invented[:3]}")
    return CheckResult("nothing_added", True, "every address and number comes from the findings")


def _not_in_findings(text: str, findings: list[Finding]) -> list[str]:
    """List the addresses, line IDs, finding IDs and numbers that the findings do not contain."""
    allowed = {str(len(findings))}
    for finding in findings:
        allowed |= {finding.ip, finding.finding_id, *finding.line_ids}
        allowed |= {str(finding.failures), str(finding.users), str(len(finding.line_ids))}
    mentioned = []
    for pattern in (ADDRESS, LINE_OR_FINDING, NUMBER):  # from specific to general
        mentioned += pattern.findall(text)
        text = pattern.sub(" ", text)
    return [thing for thing in mentioned if thing not in allowed]


# --- Which checks belong to which work ------------------------------------------------------


@dataclass(frozen=True)
class Work:
    """One kind of work: who may do it, what goes in, what comes out, and how it is checked."""

    permission: str
    input_shape: type[Strict]
    output_shape: type[Strict]
    checks: tuple[Callable[..., CheckResult], ...]
    min_canaries: int = 0


WORK = {
    "log.detect": Work(
        permission="read:logs",
        input_shape=DetectInput,
        output_shape=DetectOutput,
        checks=(evidence_exists, evidence_supports, no_duplicates, recall),
        min_canaries=config.CANARIES,
    ),
    "report.write": Work(
        permission="write:report",
        input_shape=ReportInput,
        output_shape=ReportOutput,
        checks=(covers_all, nothing_added),
    ),
}


def run_checks(capability: str, given: dict, output: dict, canaries: dict) -> list[dict]:
    """Run every check for this kind of work. Work with the wrong shape is not read further."""
    work = WORK[capability]
    try:
        handed_in = read(work.output_shape, output)
    except Refused as refusal:
        return [asdict(CheckResult("schema", False, refusal.detail))]
    work_input = read(work.input_shape, given)
    results = [CheckResult("schema", True, "the output has the agreed shape")]
    results += [check(work_input, handed_in, canaries) for check in work.checks]
    return [asdict(result) for result in results]


def why_unfair(capability: str, given: dict, canaries: dict) -> str | None:
    """Say why an honest worker could not pass this contract, or None if it is fair.

    The requester writes the answer key. Without this, it could plant a false answer and make
    any honest worker fail, or plant nothing and let an empty answer pass.
    """
    work = WORK[capability]
    if len(canaries) < work.min_canaries:
        return f"{capability} needs at least {work.min_canaries} planted answers"
    try:
        work_input = read(work.input_shape, given)
        if isinstance(work_input, ReportInput):
            ids = [finding.finding_id for finding in work_input.findings]
            addresses = {}
        else:
            ids = [logs.parse(line).line_id for line in work_input.lines]
            addresses = logs.by_address(work_input.lines)
    except (Refused, ValueError) as error:
        return f"the input cannot be read ({error})"
    if len(ids) != len(set(ids)):
        return "the input uses the same ID twice"
    for ip, label in canaries.items():
        if logs.label_for(addresses.get(ip, [])) != label:
            return f"the answer key says {ip} is {label}, but the log does not show that"
    return None
