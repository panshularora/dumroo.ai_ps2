"""The documents may only claim what the attacks really measured."""

import json
import re

import pytest

from trustmesh import config

SCORE = re.compile(r"\b0\.\d{3}\b")
RESULTS = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))  # test_attacks.py checks these files
    for path in sorted((config.ROOT / "results").glob("*.json"))
}


@pytest.mark.parametrize("name", ["README.md", "ONE_PAGER.md"])
def test_every_trust_score_was_measured(name):
    claimed = set(SCORE.findall((config.ROOT / name).read_text(encoding="utf-8")))
    assert claimed
    assert claimed <= set(SCORE.findall(json.dumps(RESULTS)))


@pytest.mark.parametrize("attack", RESULTS)
def test_the_readme_says_how_many_tries_got_through(attack):
    readme = (config.ROOT / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith(f"| `{attack}`"))
    tries = RESULTS[attack]["tries"]
    assert f"{sum(one['got_through'] for one in tries)} of {len(tries)} tries" in row
