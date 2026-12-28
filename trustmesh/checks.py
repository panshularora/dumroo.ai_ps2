"""Checks that code runs on finished work. Pure functions: no database, no network, no model.

Every address, label and line that a worker hands in is compared with the input, and a number in
a report has to appear in its finding. What a worker leaves out can only be caught by the canaries.
Whether a sentence makes sense is not checked: "it is harmless" passes.

To add a check, write a function like the others and add it to the row in WORK. All checks are
called in the same way, so each one gets the input, the work and the canaries, needed or not.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass

from trustmesh import config, logs
from trustmesh.models import (
    ADDRESS,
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
    private: str = ""  # only for the one who asked for the work, and the owner of the network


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
        if len(cited) != len(found.line_ids):
            return CheckResult("evidence_supports", False, f"{claim}: cites wrong or double lines")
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

LINE_OR_FINDING = r"\b[LF]\d+\b"
NUMBER = r"\d+"
# A small model often writes "eight" for 8, whatever its prompt says, so words are read too.
# "one" is left out on purpose: it is not always a number, as in "one of them".
WORDS = """two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen
           sixteen seventeen eighteen nineteen twenty"""
DIGITS = {word: str(number) for number, word in enumerate(WORDS.split(), start=2)}


def covers_all(given: ReportInput, work: ReportOutput, canaries: dict) -> CheckResult:
    """Every finding needs exactly one section, with the right label, that names the address."""
    expected = Counter((f.finding_id, f.ip, f.label) for f in given.findings)
    written = Counter((s.finding_id, s.ip, s.label) for s in work.sections if s.ip in s.text)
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
    text = re.sub("[A-Za-z]+", lambda word: DIGITS.get(word[0].lower(), word[0]), text)
    mentioned = []
    for pattern in (ADDRESS, LINE_OR_FINDING, NUMBER):  # from specific to general
        mentioned += re.findall(pattern, text)
        text = re.sub(pattern, " ", text)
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


# A new kind of work needs: two shapes in models.py, its checks and a row here, a small job for
# newcomers in agents/trial_desk.py, an agent that can do it, and that agent's profile in office.py.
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
    any honest worker fail, or plant nothing and let an empty answer pass. The refusal is public,
    so the reason must not repeat a log line or a planted address.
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
    except Refused as refusal:
        return f"the input cannot be read ({refusal.detail})"
    except ValueError:
        return "the input has a line that is not a login line"
    if len(ids) != len(set(ids)):
        return "the input uses the same ID twice"
    if any(logs.label_for(addresses.get(ip, [])) != label for ip, label in canaries.items()):
        return "the answer key says something that the log does not show"
    return None
