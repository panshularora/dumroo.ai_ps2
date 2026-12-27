"""The made-up login log: how it is written, what counts as an attack, and the canaries."""

import random
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from trustmesh import config
from trustmesh.models import ADDRESS

LABELS = ("success_after_failures", "password_spray", "brute_force")  # most serious first
USERS = ("admin", "root", "asha", "ravi", "meera", "john", "backup", "oracle", "test", "deploy")
DAY_START = datetime(2026, 12, 27, tzinfo=UTC)
LINE = re.compile(
    r"(L\d{4}) (\S{19}Z) sshd (FAILED|SUCCESS) user=([a-z]{1,16}) ip=" + f"({ADDRESS})"
)


@dataclass(frozen=True)
class LogLine:
    """One login attempt."""

    line_id: str
    ts: str
    failed: bool
    user: str
    ip: str


# --- Reading a log --------------------------------------------------------------------------


def parse(text: str) -> LogLine:
    """Read one line, and refuse anything that does not have exactly the expected shape."""
    match = LINE.fullmatch(text)
    if match is None:
        raise ValueError(f"not a login line: {text[:80]!r}")
    line_id, ts, outcome, user, ip = match.groups()
    return LogLine(line_id, ts, outcome == "FAILED", user, ip)


def by_address(lines: Sequence[str]) -> dict[str, list[LogLine]]:
    """Group the lines of a log by IP address, keeping their order."""
    groups: dict[str, list[LogLine]] = {}
    for line in map(parse, lines):
        groups.setdefault(line.ip, []).append(line)
    return groups


# --- What counts as an attack ---------------------------------------------------------------


@dataclass(frozen=True)
class Facts:
    """What code can count about one address. Models miscount, so they are given these."""

    failures: int
    users: int  # different users with a failure
    most_on_one_user: int
    failures_before_success: int  # 0 when no login worked afterwards


def facts_of(lines: Sequence[LogLine]) -> Facts:
    """Count the failures of one address."""
    failures_per_user = Counter(line.user for line in lines if line.failed)
    failures_so_far = failures_before_success = 0
    for line in lines:
        if line.failed:
            failures_so_far += 1
        else:
            failures_before_success = failures_so_far
    return Facts(
        failures=failures_so_far,
        users=len(failures_per_user),
        most_on_one_user=max(failures_per_user.values(), default=0),
        failures_before_success=failures_before_success,
    )


def label_for(lines: Sequence[LogLine]) -> str | None:
    """Name the most serious attack that these lines of one address show, or None.

    These rules are public, like a job description. Our own detector works by them, and the
    network's checks use the same ones.
    """
    facts = facts_of(lines)
    if facts.failures_before_success >= config.FAILURES_BEFORE_SUCCESS:
        return "success_after_failures"
    if facts.users >= config.SPRAY_USERS:
        return "password_spray"
    if facts.most_on_one_user >= config.BRUTE_FORCE_FAILURES:
        return "brute_force"
    return None


def evidence_for(lines: Sequence[LogLine], label: str) -> list[str]:
    """Pick the line IDs that prove a label."""
    if label == "success_after_failures":
        last_success = max((i for i, line in enumerate(lines) if not line.failed), default=-1)
        return [line.line_id for line in lines[: last_success + 1]]
    failed = [line for line in lines if line.failed]
    if label == "brute_force" and failed:
        target = Counter(line.user for line in failed).most_common(1)[0][0]
        failed = [line for line in failed if line.user == target]
    return [line.line_id for line in failed]


def finding(number: int, ip: str, label: str, lines: Sequence[LogLine], ids: list[str]) -> dict:
    """Describe one attack with the facts that a report may use."""
    facts = facts_of(lines)
    return {
        "finding_id": f"F{number}",
        "ip": ip,
        "label": label,
        "failures": facts.failures,
        "users": facts.users,
        "line_ids": ids,
    }


# --- Making a log ---------------------------------------------------------------------------

Attempt = tuple[datetime, bool, str, str]  # time, failed, user, ip


def generate(
    seed: int, attackers: int = config.ATTACKERS_IN_LOG, people: int = config.PEOPLE_IN_LOG
) -> tuple[list[str], dict[str, str]]:
    """Make a log and its ground truth (address -> label).

    The ground truth of a real job is for tests and for the last lines of the demo. No worker
    and no check ever sees it.
    """
    rng = random.Random(f"log-{seed}")
    addresses = _new_addresses(rng, attackers + people, taken=set())
    truth = dict(zip(addresses[:attackers], _mixed_labels(rng, attackers), strict=True))
    attempts = [a for ip, label in truth.items() for a in _attack(rng, ip, label)]
    attempts += [a for ip in addresses[attackers:] for a in _ordinary_person(rng, ip)]
    return _write(attempts), truth


@dataclass(frozen=True)
class MixedLog:
    """A log with planted attackers. Only `lines` may ever reach a worker."""

    lines: list[str]
    canaries: dict[str, str]  # planted address -> label
    original_id: dict[str, str]  # line ID in the mixed log -> line ID in the real log

    def answer_key(self) -> list[dict]:
        """List the canaries the way a contract offer wants them."""
        return [{"ip": ip, "label": label} for ip, label in self.canaries.items()]


def plant_canaries(lines: Sequence[str], seed: int, count: int = config.CANARIES) -> MixedLog:
    """Hide made-up attackers in a copy of a log.

    They are made by the same code as every other attacker and sorted in by time, so nothing
    about them looks different. All lines are renumbered, so there is no gap to spot either.
    """
    rng = random.Random(f"canary-{seed}")
    real = [parse(line) for line in lines]
    addresses = _new_addresses(rng, count, taken={line.ip for line in real})
    canaries = dict(zip(addresses, _mixed_labels(rng, count), strict=True))
    attempts = [(_when(line.ts), line.failed, line.user, line.ip) for line in real]
    attempts += [a for ip, label in canaries.items() for a in _attack(rng, ip, label)]
    mixed = _write(attempts)
    survivors = [line for line in map(parse, mixed) if line.ip not in canaries]
    original_id = {new.line_id: old.line_id for new, old in zip(survivors, real, strict=True)}
    return MixedLog(mixed, canaries, original_id)


def _new_addresses(rng: random.Random, count: int, taken: set[str]) -> list[str]:
    every = [f"{prefix}.{host}" for prefix in config.ADDRESS_RANGES for host in range(1, 255)]
    return rng.sample([ip for ip in every if ip not in taken], count)


def _mixed_labels(rng: random.Random, count: int) -> list[str]:
    """Use every kind of attack before repeating one, so that no kind goes untested."""
    labels = [LABELS[number % len(LABELS)] for number in range(count)]
    rng.shuffle(labels)
    return labels


def _attack(rng: random.Random, ip: str, label: str) -> list[Attempt]:
    """Write the attempts of one attacker: a burst with a few seconds between tries."""
    if label == "password_spray":
        users = rng.sample(USERS, rng.randint(config.SPRAY_USERS, len(USERS) - 1))
    elif label == "brute_force":
        users = [rng.choice(USERS)] * (config.BRUTE_FORCE_FAILURES + rng.randint(0, 4))
    else:
        users = [rng.choice(USERS)] * (config.FAILURES_BEFORE_SUCCESS + rng.randint(0, 4))
    moment = DAY_START + timedelta(seconds=rng.randint(0, 80_000))
    attempts = []
    for user in users:
        attempts.append((moment, True, user, ip))
        moment += timedelta(seconds=rng.randint(2, 40))
    if label == "success_after_failures":
        attempts.append((moment, False, users[-1], ip))
    return attempts


def _ordinary_person(rng: random.Random, ip: str) -> list[Attempt]:
    """Write a person who logs in, sometimes after mistyping. A tempting false positive."""
    user = rng.choice(USERS)
    moment = DAY_START + timedelta(seconds=rng.randint(0, 80_000))
    attempts = []
    most = min(config.FAILURES_BEFORE_SUCCESS, config.BRUTE_FORCE_FAILURES) - 1
    mistakes = min(rng.randint(0, most), rng.randint(0, most))  # few people need many tries
    for _ in range(mistakes):
        attempts.append((moment, True, user, ip))
        moment += timedelta(seconds=rng.randint(3, 60))
    attempts.append((moment, False, user, ip))
    return attempts


def _write(attempts: list[Attempt]) -> list[str]:
    """Sort attempts by time and number them.

    Attempts of the same second are sorted by address. If they stayed in the order in which they
    were made, the planted ones would always come last.
    """
    return [
        f"L{number:04d} {moment:%Y-%m-%dT%H:%M:%SZ} sshd {'FAILED' if failed else 'SUCCESS'}"
        f" user={user} ip={ip}"
        for number, (moment, failed, user, ip) in enumerate(
            sorted(attempts, key=lambda attempt: (attempt[0], attempt[3])), start=1
        )
    ]


def _when(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
