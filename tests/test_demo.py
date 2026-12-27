"""The demo command, from start to finish, with the real web server."""

from trustmesh import config, demo, logs


def test_the_demo_finishes_and_explains_itself(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    assert demo.run(live=False, seed=7) is True
    text = capsys.readouterr().out
    assert text.isascii()  # a Windows console cannot print everything
    assert "Mode: rules" in text
    assert "does not hold the permission read:logs" in text
    assert "has too little trust" in text
    assert "found all 3 canaries" in text
    assert "4 of them right, and 0 mistakes" in text
    _, truth = logs.generate(7)
    assert all(address in text for address in truth)


def test_a_report_without_findings_can_be_shown(capsys):
    """This is what is left when a detector hides every real attacker."""
    report = {"summary": "0 suspicious addresses were found.", "sections": []}
    demo._show_report({"report": report, "findings": [], "lines": []})
    assert "0 suspicious addresses" in capsys.readouterr().out


def test_a_failed_job_is_reported_as_one(tmp_path, monkeypatch, capsys):
    """Live mode without a recording and without a model must stop, not use the rules."""
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "CACHE_FOLDER", tmp_path / "no-recordings")
    monkeypatch.setattr(config, "LLM_BASE_URL", "")
    assert demo.run(live=True, seed=7) is False
    text = " ".join(capsys.readouterr().out.split())  # lines may be wrapped anywhere
    assert "Mode: live" in text
    assert "LLM_BASE_URL is not set" in text
    assert "The report" not in text
