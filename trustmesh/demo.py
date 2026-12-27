"""The demo: three agents finish one job together, and every step is printed as it happens."""

import shutil
import textwrap
import time

from trustmesh import config, llm, logs
from trustmesh.office import GOAL, Office

WIDTH = 96


def run(live: bool, seed: int) -> bool:
    """Do one whole job on a new network. Say whether it was finished."""
    folder = config.ROOT / "data" / "demo"
    if folder.exists():
        shutil.rmtree(folder)
    with Office(folder, live=live) as office:
        mode = f"live, with the model {config.LLM_MODEL}" if live else "rules, no model is used"
        print(f"TrustMesh demo. Mode: {mode}. Seed: {seed}.")
        office.bring_in_everybody()
        _show_agents(office)

        _title(f"The job: {GOAL}")
        already_seen = office.look("/events")[-1]["event_id"]
        job_id = office.start_job(seed)
        _follow(office, already_seen)

        job = office.look(f"/jobs/{job_id}")
        if job["report"]:
            _show_report(job)
            _compare_with_truth(job, seed)
        if live:
            print(f"\nModel answers: {llm.usage.calls} new, {llm.usage.replayed} recorded earlier.")
    return job["status"] == "done"


def _show_agents(office: Office) -> None:
    _title("Who is on the network")
    print(f"{'NAME':<12}{'OWNER':<14}{'OFFERS':<15}{'MAY DO':<15}TRUST")
    for agent in office.look("/agents"):
        trust = "seed: trusted by the network itself" if agent["is_seed"] else ""
        for score in agent["trust"].values():
            trust = f"{score:.3f}" + ("" if score else "  new here, no work checked yet")
        offers, may_do = " ".join(agent["capabilities"]), " ".join(agent["permissions"]) or "-"
        print(f"{agent['display_name']:<12}{agent['owner']:<14}{offers:<15}{may_do:<15}{trust}")


def _follow(office: Office, seen: int) -> None:
    """Print each event as soon as it is there, until the job has ended."""
    working = True
    while working:
        working = office.job_thread.is_alive()  # asked first, so the last events are printed too
        for event in office.look("/events", after=seen):
            seen = event["event_id"]
            _show_event(event)
        time.sleep(0.05)


def _show_event(event: dict) -> None:
    print(textwrap.fill(event["message"], WIDTH, initial_indent="* ", subsequent_indent="  "))
    details = event["details"]
    for number, step in enumerate(details.get("steps", []), start=1):
        print(f"      {number}. {step['capability']:<13}{step['why']}")
    for agent in details.get("considered", []):
        verdict = "chosen" if agent == details["choice"] else "ranks lower"
        name, score = agent["display_name"], agent["score"]
        print(f"      {name:<12}{score:.3f}  {agent['left_out'] or verdict}")
    for check in event["private"].get("checks", []):
        mark = "ok  " if check["passed"] else "FAIL"
        print(f"      {mark} {check['name']:<18}{check['private'] or check['reason']}")


def _show_report(job: dict) -> None:
    _title("The report")
    print(textwrap.fill(job["report"]["summary"], WIDTH))
    lines_of = {finding["finding_id"]: finding["line_ids"] for finding in job["findings"]}
    for section in job["report"]["sections"]:
        text = f"{section['finding_id']}  {section['label']}. {section['text']}"
        print("\n" + textwrap.fill(text, WIDTH, subsequent_indent="    "))
        proof = f"Proof: {' '.join(lines_of[section['finding_id']])}"
        print(textwrap.fill(proof, WIDTH, initial_indent="    ", subsequent_indent="    "))
    if not job["findings"]:
        return
    first = job["findings"][0]
    print(f"\nThe log lines behind {first['finding_id']}:")
    for line in job["lines"]:
        if line.split()[0] in first["line_ids"]:
            print(f"    {line}")


def _compare_with_truth(job: dict, seed: int) -> None:
    """Only the log generator knows the right answer. No worker and no check ever sees it."""
    _title("Is it right?")
    _, truth = logs.generate(seed)
    found = {finding["ip"]: finding["label"] for finding in job["findings"]}
    right = sum(found.get(ip) == label for ip, label in truth.items())
    print(f"The log has {len(truth)} real attackers.")
    print(f"The report has {right} of them right, and {len(found) - right} mistakes.")


def _title(text: str) -> None:
    print(f"\n--- {text} ---")
