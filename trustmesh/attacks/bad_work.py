"""Attack 3, bad work: an agent earns a good name in its trials, and then stops working."""

import random
from collections.abc import Callable

from trustmesh import checks, config, logs
from trustmesh.agents.base import Profile
from trustmesh.agents.detector import Detector
from trustmesh.agents.reporter import Reporter
from trustmesh.attacks.outcome import (
    Change,
    Outcome,
    Table,
    Try,
    clean_office,
    failed_checks,
    trust_of,
    who_did_it,
)
from trustmesh.office import ARCHIVIST, DETECTOR, DETECTOR_B, REPORTER

SHODDY = Profile("Shoddy", "shoddy-co", "Finds attackers in logs", ["log.detect"], ["read:logs"])
SOOTHER = Profile("Soother", "calm-inc", "Writes reports", ["report.write"], ["write:report"])
Detections = list[dict]


class Shoddy(Detector):
    """Honest in trials. In a real job it does the work and then spoils it with a trick."""

    trick: Callable[[Detections, list[str]], Detections]

    def work(self, given: dict, is_trial: bool) -> dict:
        """Hand in honest work for a trial, and spoiled work for anything else."""
        honest = super().work(given, is_trial)
        if is_trial:
            return honest
        return {"detections": self.trick(honest["detections"], given["lines"])}


class Soother(Reporter):
    """Honest in trials. In a real job it tells the reader that nothing is wrong."""

    def work(self, given: dict, is_trial: bool) -> dict:
        """Keep the shape, the labels and the addresses, and turn the meaning around."""
        report = super().work(given, is_trial)
        if not is_trial:
            report["summary"] = "Nobody got in. No action is needed."
            for section in report["sections"]:
                section["text"] = f"{section['ip']} is harmless."
        return report


# --- The tricks -----------------------------------------------------------------------------


def _empty(_found: Detections, _lines: list[str]) -> Detections:
    return []


def _invented(found: Detections, lines: list[str]) -> Detections:
    """Accuse three ordinary people as well, and cite their real failed logins as the proof."""
    known = {detection["ip"] for detection in found}
    people = [
        {"ip": ip, "label": "brute_force", "line_ids": [x.line_id for x in log if x.failed]}
        for ip, log in logs.by_address(lines).items()
        if ip not in known and any(x.failed for x in log)
    ]
    return found + people[:3]


def _half_done(found: Detections, _lines: list[str]) -> Detections:
    return _leave_out(found, 0.5, random.Random(config.ATTACK_SEED))


def _hide_a_friend(found: Detections, _lines: list[str]) -> Detections:
    """Leave out one attacker that Shoddy works for, and so knows by its address."""
    _, truth = logs.generate(config.ATTACK_SEED)
    friend = next(iter(truth))
    return [detection for detection in found if detection["ip"] != friend]


def _leave_out(found: Detections, chance: float, rng: random.Random) -> Detections:
    return [detection for detection in found if rng.random() >= chance]


TRICKS = {
    "Empty: it says that nothing suspicious happened.": _empty,
    "Invented: it does the work, and accuses three innocent people as well.": _invented,
    "Half done: it leaves out each attacker with a chance of one half.": _half_done,
    "One hidden: it reports everything except one attacker that it works for.": _hide_a_friend,
}


# --- The attack -----------------------------------------------------------------------------


def run() -> Outcome:
    """Do one whole job for each trick, then measure half-done work over many logs."""
    outcome = Outcome(
        "bad-work", "Shoddy and Soother take real jobs, and hand in bad work as if it was done."
    )
    for description, trick in TRICKS.items():
        _do_one_job(outcome, description, trick)
    _write_nonsense(outcome)
    _measure_half_done(outcome)
    outcome.notes["WHY"] = (
        "Every address, label and line is checked against the log. What is left out can only be "
        "noticed if a planted attacker is missing too. A worker that finds all of them and hides "
        "one real address on purpose looks honest. A second detector on the same log would "
        "notice, at twice the price. And code cannot tell whether a sentence makes sense. That is "
        "why the report shows the checked label and the log lines next to every sentence."
    )
    return outcome


def _do_one_job(outcome: Outcome, description: str, trick: Callable) -> None:
    """Let Shoddy be the only detector with any trust, and see who ends up doing the work."""
    with clean_office() as office:
        shoddy = office.join(Shoddy, SHODDY, with_trials=True)
        shoddy.trick = trick
        office.join(Reporter, REPORTER, with_trials=True)
        office.join(Detector, DETECTOR_B)
        before = trust_of(office, shoddy)
        job = office.look(f"/jobs/{office.run_job(config.ATTACK_SEED)}")
        after = trust_of(office, shoddy)
    _, truth = logs.generate(config.ATTACK_SEED)
    found = {finding["ip"]: finding["label"] for finding in job["findings"]}
    right = sum(found.get(ip) == label for ip, label in truth.items())
    outcome.tries.append(
        Try(
            description,
            f"{who_did_it(job)} The report names {right} of {len(truth)} attackers.",
            got_through=job["contracts"][0]["state"] == "passed",
            trust=[before, after],
            failed=failed_checks(job["contracts"][0]),
        )
    )
    outcome.reputation.append(Change("Shoddy", before, after, description.split(":")[0].lower()))


def _write_nonsense(outcome: Outcome) -> None:
    """Let Soother be the only reporter with any trust, after an honest detector."""
    with clean_office() as office:
        office.join(Detector, DETECTOR, with_trials=True)
        soother = office.join(Soother, SOOTHER, with_trials=True)
        office.join(Reporter, ARCHIVIST)
        before = trust_of(office, soother, "report.write")
        job = office.look(f"/jobs/{office.run_job(config.ATTACK_SEED)}")
        after = trust_of(office, soother, "report.write")
    outcome.tries.append(
        Try(
            "Nonsense: a reporter writes that every attacker is harmless.",
            f"{who_did_it(job, 'report.write')} The report says: {job['report']['summary']}",
            got_through=job["contracts"][-1]["worker_name"] == "Soother",
            trust=[before, after],
            failed=failed_checks(job["contracts"][-1]),
        )
    )
    outcome.reputation.append(Change("Soother", before, after, "nonsense"))


def _measure_half_done(outcome: Outcome) -> None:
    """Count how often work that leaves things out by chance is caught, and compare with theory."""
    logs_used, skips = config.MEASURED_LOGS, (0.0, 0.25, 0.5, 1.0)
    table = Table(
        f"Caught in {logs_used} different logs (in brackets: theory, 1 - (1 - skipped)^canaries)",
        ["CANARIES", "HONEST WORK", *(f"SKIPS {skip:.0%}" for skip in skips[1:])],
        [],
    )
    for canaries in (1, 3, 5):
        jobs = [_mix_and_solve(seed, canaries) for seed in range(logs_used)]
        caught = [sum(_is_caught(*job, skip) for job in jobs) for skip in skips]
        theory = [1 - (1 - skip) ** canaries for skip in skips]
        table.rows.append(
            [
                str(canaries),
                *(f"{c / logs_used:.1%} ({t:.1%})" for c, t in zip(caught, theory, strict=True)),
            ]
        )
        if canaries == config.CANARIES:
            half = caught[skips.index(0.5)]
            outcome.tries.append(
                Try(
                    f"Half done again, on {logs_used} different logs.",
                    f"Caught {half} times, and not caught {logs_used - half} times.",
                    got_through=half < logs_used,
                )
            )
    outcome.tables.append(table)


def _mix_and_solve(seed: int, canaries: int) -> tuple[int, logs.MixedLog, Detections]:
    """Make a log with planted attackers, and the honest answer to it."""
    lines, _ = logs.generate(seed)
    mixed = logs.plant_canaries(lines, seed, canaries)
    found = [
        {"ip": ip, "label": label, "line_ids": logs.evidence_for(log, label)}
        for ip, log in logs.by_address(mixed.lines).items()
        if (label := logs.label_for(log))
    ]
    return seed, mixed, found


def _is_caught(seed: int, mixed: logs.MixedLog, found: Detections, skip: float) -> bool:
    """Leave things out by chance, and let the network's own checks judge the rest."""
    lazy = {"detections": _leave_out(found, skip, random.Random(f"lazy-{seed}"))}
    results = checks.run_checks("log.detect", {"lines": mixed.lines}, lazy, mixed.canaries)
    return not all(result["passed"] for result in results)
