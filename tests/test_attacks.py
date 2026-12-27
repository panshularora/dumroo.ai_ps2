"""The three attacks, run for real. The numbers in results/ must be what the code does today."""

import json

import pytest

from trustmesh import config
from trustmesh.attacks import ATTACKS, outcome
from trustmesh.attacks.outcome import Outcome, Try


@pytest.fixture(scope="module", params=ATTACKS)
def attack(request):
    return ATTACKS[request.param]()


def test_the_saved_results_are_up_to_date(attack):
    saved = config.ROOT / "results" / f"{attack.attack}.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == attack.as_dict()


def test_the_output_is_plain_text(attack, capsys):
    outcome.show(attack)
    outcome.show_summary([attack])
    text = capsys.readouterr().out
    assert text.isascii()
    assert attack.result in text and "mode: rules" in text


def moves(attack):
    return [(change.agent, change.before, change.after) for change in attack.reputation]


def test_what_each_attack_does_to_trust(attack):
    expected = {
        "impersonation": [("Echo", 0.429, 0.231), ("Detector", 0.429, 0.429)],
        "fake-reviews": [
            ("Mallory", 0.0, 0.461),
            ("Mallory", 0.461, 0.255),
            ("Mallory", 0.255, 0.0),
            ("Detector", 0.429, 0.556),
        ],
        "bad-work": [("Shoddy", 0.429, 0.231)] * 3
        + [("Shoddy", 0.429, 0.556), ("Soother", 0.429, 0.556)],
    }
    assert moves(attack) == expected[attack.attack]


def test_which_tries_get_through(attack):
    expected = {
        "impersonation": (False, False, False, False, False),
        "fake-reviews": (False, False, True, True, False, False),
        "bad-work": (False, False, False, True, True, True),
    }
    assert tuple(one.got_through for one in attack.tries) == expected[attack.attack]


def test_the_measured_rates_are_close_to_the_theory():
    saved = config.ROOT / "results" / "bad-work.json"  # checked against the code above
    for row in json.loads(saved.read_text(encoding="utf-8"))["tables"][0]["rows"]:
        for cell in row[1:]:
            measured, theory = cell.replace("%", "").replace(")", "").split(" (")
            assert abs(float(measured) - float(theory)) < 7


@pytest.mark.parametrize(
    ("tries", "result"),
    [
        ([False, False], "BLOCKED"),
        ([False, True], "PARTLY GOT THROUGH"),
        ([True, True], "GOT THROUGH"),
    ],
)
def test_the_result_is_counted_from_the_tries(tries, result):
    assert Outcome("x", "", [Try("", "", through) for through in tries]).result == result
