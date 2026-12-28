"""The documents may only claim what the attacks really measured."""

import json
import re

import pytest

from trustmesh import config, trust

# A line of the example in the readme: green, red and empty boxes, the sum, and the trust.
EXAMPLE = re.compile(r"\| ([\d.]+) \| (\d) \| (\d) \| ([\d.]+) of ([\d.]+).*: \*\*(\d+)\*\* \|")
MOVE = re.compile(r"\b(\d+) -> (\d+)\b")  # what an attack did to the trust of somebody
RESULTS = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))  # test_attacks.py checks these files
    for path in sorted((config.ROOT / "results").glob("*.json"))
}


def test_the_sums_in_the_readme_are_right():
    """The readme shows newcomers how trust moves, line by line, so that they can check it."""
    rows = EXAMPLE.findall((config.ROOT / "README.md").read_text(encoding="utf-8"))
    assert len(rows) == 5
    for row in rows:
        good, bad, empty, green, boxes, claimed = map(float, row)
        assert (green, boxes, empty) == (good, good + bad + empty, config.PRIOR)
        assert trust.mark(trust.score(good, bad)) == claimed


@pytest.mark.parametrize("name", ["README.md", "ONE_PAGER.md"])
def test_every_move_of_trust_was_measured(name):
    measured = {
        (trust.mark(one["before"]), trust.mark(one["after"]))
        for result in RESULTS.values()
        for one in result["reputation"]
    }
    claimed = MOVE.findall((config.ROOT / name).read_text(encoding="utf-8"))
    assert claimed
    for before, after in claimed:
        assert (int(before), int(after)) in measured


@pytest.mark.parametrize("attack", RESULTS)
def test_the_readme_says_how_many_tries_got_through(attack):
    readme = (config.ROOT / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith(f"| `{attack}`"))
    tries = RESULTS[attack]["tries"]
    assert f"{sum(one['got_through'] for one in tries)} of {len(tries)} tries" in row
