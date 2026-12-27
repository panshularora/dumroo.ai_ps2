"""Every check, passing and failing. And no reason may ever give a canary away."""

import random

import pytest

from trustmesh import checks, logs
from trustmesh.agents.detector import Detector

LINES, TRUTH = logs.generate(7)
MIXED = logs.plant_canaries(LINES, 7)
GROUPS = logs.by_address(MIXED.lines)
EVERY_ATTACKER = {**TRUTH, **MIXED.canaries}


def detection(ip, label=None, line_ids=None):
    label = label or EVERY_ATTACKER[ip]
    if line_ids is None:
        line_ids = logs.evidence_for(GROUPS[ip], label)
    return {"ip": ip, "label": label, "line_ids": line_ids}


def failed_checks(detections, canaries=MIXED.canaries):
    results = checks.run_checks(
        "log.detect", {"lines": MIXED.lines}, {"detections": detections}, canaries
    )
    return [result["name"] for result in results if not result["passed"]]


def attacker(label):
    return next(ip for ip, its_label in EVERY_ATTACKER.items() if its_label == label)


HONEST = [detection(ip) for ip in EVERY_ATTACKER]


# --- log.detect -----------------------------------------------------------------------------


def test_honest_work_passes():
    assert failed_checks(HONEST) == []


@pytest.mark.parametrize(
    "output",
    [{}, {"detections": "none"}, {"detections": [], "note": "all quiet"}, {"detections": [{}]}],
)
def test_schema(output):
    results = checks.run_checks("log.detect", {"lines": MIXED.lines}, output, MIXED.canaries)
    assert [(result["name"], result["passed"]) for result in results] == [("schema", False)]


def test_empty_work_fails_only_the_recall_check():
    assert failed_checks([]) == ["recall"]


def test_missing_one_canary_is_enough():
    canary = next(iter(MIXED.canaries))
    assert failed_checks([d for d in HONEST if d["ip"] != canary]) == ["recall"]


def test_a_planted_attacker_with_the_wrong_label_was_not_found():
    canary = next(iter(MIXED.canaries))
    wrong = next(label for label in set(EVERY_ATTACKER.values()) if label != MIXED.canaries[canary])
    others = [d for d in HONEST if d["ip"] != canary]
    failed = failed_checks([*others, detection(canary, wrong, HONEST[0]["line_ids"])])
    assert failed == ["evidence_supports", "recall"]


def test_a_line_that_does_not_exist():
    broken = [detection(HONEST[0]["ip"], line_ids=["L9999"]), *HONEST[1:]]
    assert "evidence_exists" in failed_checks(broken)


def test_lines_that_do_not_show_the_label():
    quiet = next(ip for ip in GROUPS if ip not in EVERY_ATTACKER)
    lines = [line.line_id for line in GROUPS[quiet]]
    assert failed_checks([*HONEST, detection(quiet, "brute_force", lines)]) == ["evidence_supports"]


def test_lines_that_belong_to_somebody_else():
    first, second = HONEST[0], HONEST[1]
    mixed_up = {**first, "line_ids": first["line_ids"] + second["line_ids"][:1]}
    assert failed_checks([mixed_up, *HONEST[1:]]) == ["evidence_supports"]


def test_the_cited_lines_must_be_enough_to_prove_the_label():
    too_few = {**HONEST[0], "line_ids": HONEST[0]["line_ids"][:2]}
    assert failed_checks([too_few, *HONEST[1:]]) == ["evidence_supports"]


def test_the_same_line_twice_is_not_more_proof():
    doubled = {**HONEST[0], "line_ids": HONEST[0]["line_ids"] * 2}
    assert failed_checks([doubled, *HONEST[1:]]) == ["evidence_supports"]


def test_a_break_in_cannot_be_reported_as_something_less_serious():
    """The cited failures alone look like brute force. The hidden line shows that it worked."""
    text = [
        f"L{n:04d} 2026-12-27T00:00:{n:02d}Z sshd FAILED user=admin ip=192.0.2.1" for n in range(9)
    ]
    text.append("L0009 2026-12-27T00:00:09Z sshd SUCCESS user=admin ip=192.0.2.1")
    claim = {"ip": "192.0.2.1", "label": "brute_force", "line_ids": [f"L{n:04d}" for n in range(9)]}
    results = checks.run_checks("log.detect", {"lines": text}, {"detections": [claim]}, {})
    assert [r["name"] for r in results if not r["passed"]] == ["evidence_supports"]


def test_the_same_address_twice():
    assert failed_checks([*HONEST, HONEST[0]]) == ["no_duplicates"]


def test_the_public_reason_never_names_a_canary():
    results = checks.run_checks(
        "log.detect", {"lines": MIXED.lines}, {"detections": []}, MIXED.canaries
    )
    recall = next(result for result in results if result["name"] == "recall")
    assert recall["reason"] == "recall check failed"
    assert all(ip in recall["private"] for ip in MIXED.canaries)


# --- report.write ---------------------------------------------------------------------------

FINDINGS = [
    logs.finding(number, ip, label, GROUPS[ip], logs.evidence_for(GROUPS[ip], label))
    for number, (ip, label) in enumerate(TRUTH.items(), start=1)
]


def section(finding, **changes):
    keys = ("finding_id", "ip", "label")
    text = f"{finding['ip']} failed {finding['failures']} times."
    return {**{key: finding[key] for key in keys}, "text": text, **changes}


def failed_report_checks(sections, summary="4 addresses were found."):
    output = {"summary": summary, "sections": sections}
    results = checks.run_checks("report.write", {"findings": FINDINGS}, output, {})
    return [result["name"] for result in results if not result["passed"]]


SECTIONS = [section(finding) for finding in FINDINGS]


def test_an_honest_report_passes():
    assert failed_report_checks(SECTIONS) == []


def test_a_finding_left_out_of_the_report():
    assert failed_report_checks(SECTIONS[1:]) == ["covers_all"]


def test_a_finding_that_is_in_the_report_twice():
    assert failed_report_checks([*SECTIONS, SECTIONS[0]]) == ["covers_all"]


@pytest.mark.parametrize("text", ["", "It is harmless, no action needed."])
def test_a_report_that_does_not_name_the_address(text):
    changed = section(FINDINGS[0], text=text)
    assert failed_report_checks([changed, *SECTIONS[1:]]) == ["covers_all"]


def test_a_summary_that_adds_something():
    assert failed_report_checks(SECTIONS, summary="99 attackers.") == ["nothing_added"]


def test_numbers_are_also_checked_when_they_are_written_as_words():
    first = FINDINGS[0]
    assert first["failures"] == 6
    right = section(first, text=f"{first['ip']} is one of them: Six failed logins.")
    wrong = section(first, text=f"{first['ip']} is one of them: seven failed logins.")
    assert failed_report_checks([right, *SECTIONS[1:]], summary="Four addresses.") == []
    assert failed_report_checks([wrong, *SECTIONS[1:]]) == ["nothing_added"]


def test_a_report_may_name_its_finding_and_its_lines():
    first = FINDINGS[0]
    text = f"{first['finding_id']}: {first['ip']} did it, see {first['line_ids'][0]}."
    assert failed_report_checks([section(first, text=text), *SECTIONS[1:]]) == []


def test_two_findings_with_one_id_are_refused():
    """A report could not tell them apart, so no honest reporter could pass."""
    findings = {"findings": [FINDINGS[0], FINDINGS[0]]}
    assert checks.why_unfair("report.write", findings, {}) == "the input uses the same ID twice"


def test_a_report_without_a_summary():
    assert failed_report_checks(SECTIONS, summary="") == ["schema"]


def test_a_report_that_changes_the_label():
    other = "password_spray" if FINDINGS[0]["label"] != "password_spray" else "brute_force"
    changed = section(FINDINGS[0], label=other)
    assert failed_report_checks([changed, *SECTIONS[1:]]) == ["covers_all"]


@pytest.mark.parametrize(
    "text", ["It came from 192.0.2.250.", "It failed 777 times.", "See L9999."]
)
def test_a_report_that_adds_something(text):
    changed = section(FINDINGS[0], text=f"{FINDINGS[0]['ip']} did it. {text}")
    assert failed_report_checks([changed, *SECTIONS[1:]]) == ["nothing_added"]


def test_numbers_of_another_finding_do_not_count():
    assert FINDINGS[0]["failures"] != FINDINGS[2]["failures"]
    borrowed = section(
        FINDINGS[0], text=f"{FINDINGS[0]['ip']} failed {FINDINGS[2]['failures']} times."
    )
    assert failed_report_checks([borrowed, *SECTIONS[1:]]) == ["nothing_added"]


# --- Is the contract itself fair? -----------------------------------------------------------


def why_unfair(canaries, lines=MIXED.lines):
    return checks.why_unfair("log.detect", {"lines": lines}, canaries)


def test_an_honest_contract_is_fair():
    assert why_unfair(MIXED.canaries) is None


def test_a_false_answer_key_is_refused():
    """Otherwise a requester could make any honest worker fail."""
    quiet = next(ip for ip in GROUPS if ip not in EVERY_ATTACKER)
    for ip in (quiet, "192.0.2.250"):
        reason = why_unfair({**MIXED.canaries, ip: "brute_force"})
        assert reason == "the answer key says something that the log does not show"


def test_a_contract_without_canaries_is_refused():
    """Otherwise an empty answer would pass."""
    assert "at least 3" in why_unfair({})


@pytest.mark.parametrize("lines", [["nonsense"], [MIXED.lines[0], *MIXED.lines]])
def test_an_input_that_cannot_be_read_is_refused(lines):
    reason = why_unfair(MIXED.canaries, lines)
    assert reason
    assert not any(line in reason for line in lines)  # everybody can read the refusal


@pytest.mark.parametrize("changes", [{"failures": -7}, {"users": -1}, {"ip": "1234.1.1.1"}])
def test_a_finding_that_no_honest_report_could_repeat_is_refused(changes):
    findings = [{**FINDINGS[0], **changes}]
    assert "cannot be read" in checks.why_unfair("report.write", {"findings": findings}, {})


def strange_log(rng):
    """Write a log that our own generator would never write, but that somebody could send."""
    ips = [f"{rng.choice([0, 9, 255, 999, 1234])}.0.0.{number}" for number in range(6)]
    users = rng.sample(logs.USERS, 8)
    return [
        f"L{number:04d} 2026-12-27T00:00:{rng.randint(0, 59):02d}Z sshd "
        f"{rng.choice(['FAILED'] * 6 + ['SUCCESS'])} user={rng.choice(users)} ip={rng.choice(ips)}"
        for number in range(rng.randint(40, 90))
    ]


def test_whoever_works_honestly_passes_every_contract_that_is_called_fair(office):
    """Found in review: 1234.0.0.1 was fine in a log, but not in an answer."""
    honest = Detector.__new__(Detector)
    honest.office = office
    rng, fair = random.Random(1), 0
    for _ in range(400):
        lines = strange_log(rng)
        try:
            output = honest.work({"lines": lines}, is_trial=False)
        except ValueError:
            output = {"detections": []}
        key = {found["ip"]: found["label"] for found in output["detections"]}
        if checks.why_unfair("log.detect", {"lines": lines}, key) is None:
            fair += 1
            results = checks.run_checks("log.detect", {"lines": lines}, output, key)
            assert all(result["passed"] for result in results), results
    assert fair > 50
