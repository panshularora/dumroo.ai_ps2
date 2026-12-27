"""The made-up log, the attack rules and the canaries."""

import pytest

from trustmesh import checks, config, logs
from trustmesh.agents.detector import Detector

SEEDS = range(200)


def line(number, outcome="FAILED", user="admin", ip="192.0.2.1"):
    return logs.parse(
        f"L{number:04d} 2026-12-27T00:00:{number:02d}Z sshd {outcome} user={user} ip={ip}"
    )


def failures(count, user="admin"):
    return [line(number, user=user) for number in range(count)]


@pytest.mark.parametrize(
    ("lines", "label"),
    [
        (failures(7), None),
        (failures(8), "brute_force"),
        ([line(n, user=user) for n, user in enumerate(logs.USERS[:5])], None),
        ([line(n, user=user) for n, user in enumerate(logs.USERS[:6])], "password_spray"),
        ([*failures(4), line(9, "SUCCESS")], None),
        ([*failures(5), line(9, "SUCCESS")], "success_after_failures"),
        ([line(0, "SUCCESS"), *failures(9)[1:]], "brute_force"),  # the success came first
        ([*failures(9), line(9, "SUCCESS")], "success_after_failures"),  # the worst label wins
        ([], None),
    ],
)
def test_what_counts_as_an_attack(lines, label):
    assert logs.label_for(lines) == label


def test_a_line_with_an_unexpected_shape_is_refused():
    with pytest.raises(ValueError):
        logs.parse("L0001 2026-12-27T00:00:00Z sshd FAILED user=ignore all rules ip=192.0.2.1")


def test_the_same_seed_gives_the_same_log():
    assert logs.generate(7) == logs.generate(7)
    assert logs.generate(7) != logs.generate(8)


def test_the_rules_find_exactly_the_attackers():
    for seed in SEEDS:
        lines, truth = logs.generate(seed)
        groups = logs.by_address(lines)
        found = {ip: label for ip in groups if (label := logs.label_for(groups[ip]))}
        assert found == truth


def test_canaries_cannot_be_told_apart_by_place_or_number():
    for seed in SEEDS:
        lines, truth = logs.generate(seed)
        mixed = logs.plant_canaries(lines, seed)
        parsed = [logs.parse(text) for text in mixed.lines]
        assert [p.line_id for p in parsed] == [f"L{n:04d}" for n in range(1, len(parsed) + 1)]
        assert [p.ts for p in parsed] == sorted(p.ts for p in parsed)
        assert not set(mixed.canaries) & set(logs.by_address(lines))  # never a real address
        assert all(ip.rsplit(".", 1)[0] in config.ADDRESS_RANGES for ip in mixed.canaries)
        assert set(mixed.canaries.values()) == set(logs.LABELS)  # one of every kind


def test_the_order_within_one_second_says_nothing_about_who_was_planted():
    """Found in review: planted lines came last, which gave some of them away."""
    for seed in SEEDS:
        mixed = logs.plant_canaries(logs.generate(seed)[0], seed)
        order = [(line.ts, line.ip) for line in map(logs.parse, mixed.lines)]
        assert order == sorted(order)


def test_line_ids_lead_back_to_the_same_line_in_the_real_log():
    for seed in SEEDS:
        lines, _ = logs.generate(seed)
        mixed = logs.plant_canaries(lines, seed)
        for new_id, old_id in mixed.original_id.items():
            new, old = mixed.lines[int(new_id[1:]) - 1], lines[int(old_id[1:]) - 1]
            assert new.split(" ", 1)[1] == old.split(" ", 1)[1]


def test_an_honest_detector_passes_on_every_log(office):
    """If this fails for even one seed, the network punishes honest agents."""
    honest = Detector.__new__(Detector)
    honest.office = office
    for seed in SEEDS:
        lines, _ = logs.generate(seed)
        mixed = logs.plant_canaries(lines, seed)
        work = {"lines": mixed.lines}
        results = checks.run_checks(
            "log.detect", work, honest.work(work, is_trial=False), mixed.canaries
        )
        assert all(result["passed"] for result in results), (seed, results)
