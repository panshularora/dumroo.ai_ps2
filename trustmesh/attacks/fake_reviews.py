"""Attack 2, fake reviews: Mallory's extra accounts praise her until she looks trustworthy."""

from collections import Counter
from uuid import uuid4

from trustmesh import config
from trustmesh.agents.base import Profile
from trustmesh.agents.detector import Detector
from trustmesh.agents.reporter import Reporter
from trustmesh.agents.trial_desk import give_small_job
from trustmesh.attacks.outcome import (
    Change,
    Outcome,
    Table,
    Try,
    clean_office,
    failed_checks,
    first_choice,
    refusal_of,
    trust_of,
    who_did_it,
)
from trustmesh.office import DETECTOR, REPORTER, Office
from trustmesh.trust import mark

DETECT = ["log.detect"]
MALLORY = Profile("Mallory", "mallory-inc", "Finds attackers in logs", DETECT, ["read:logs"])


class Mallory(Detector):
    """Honest in small jobs, so that the praise is real. Lazy as soon as the job is real."""

    def work(self, given: dict, is_trial: bool) -> dict:
        """Do a small job well, and any other job not at all."""
        return super().work(given, is_trial) if is_trial else {"detections": []}


class Fan(Detector):
    """One of Mallory's extra accounts. It hires her for small jobs and gives her five stars."""

    def praise(self, worker_id: str, times: int) -> None:
        """Give somebody real contracts, which they pass, and the best review for each one."""
        for _ in range(times):
            contract_id = give_small_job(self, worker_id, "log.detect")
            self.send("contract.review", contract_id=contract_id, stars=5)


def run() -> Outcome:
    """Go from the cheapest trick to the most expensive one."""
    outcome = Outcome("fake-reviews", "Mallory uses extra accounts to give herself a good name.")
    with clean_office() as office:
        mallory = office.join(Mallory, MALLORY)
        fans = [_new_fan(office, f"Fan-{n}", 0) for n in range(config.EMPTY_ACCOUNTS)]
        outcome.tries.append(_reviews_without_work(office, mallory, fans))
        outcome.tries.append(_praise_from_empty_accounts(office, mallory, fans))
    table = _measure_sleepers()
    outcome.tables.append(table)
    outcome.tries.append(_praise_from_sleepers(table))
    outcome.tries.append(_a_little_help())
    outcome.tries.append(_praise_in_a_circle())
    _use_the_trust(outcome)
    outcome.notes["WHY"] = (
        "Trust that was earned with honest work can be lent to somebody else, at half its value "
        "or less. So praise gets through as soon as the accounts behind it have done real work. "
        "What stops Mallory is the check on her first real job, and a person can take back "
        "everything she bought by quarantining the accounts."
    )
    outcome.notes["PRICE"] = (
        "The cheapest way we know to be hired before an honest agent that has two trials and "
        f"joined first: one extra account, and {config.TRIALS_PER_NEWCOMER + 1} honest trials "
        "between the two of them. If Mallory joins first, she needs no extra account, because a "
        "tie goes to whoever joined first."
    )
    return outcome


def _new_fan(office: Office, name: str, trials: int) -> Fan:
    """Open one more account, under an owner name of its own, and let it pass some trials."""
    fan = office.join(Fan, Profile(name, name, "", DETECT, ["read:logs", "hire:agents"]))
    for _ in range(trials):
        give_small_job(office.trial_desk, fan.agent_id, "log.detect")
    return fan


def _reviews_without_work(office: Office, mallory: Mallory, fans: list[Fan]) -> Try:
    before = trust_of(office, mallory)
    codes = Counter(
        refusal_of(fan.send, "contract.review", contract_id=str(uuid4()), stars=5) for fan in fans
    )
    answers = ", ".join(f"{times} x {code or 'accepted'}" for code, times in codes.items())
    return Try(
        f"{len(fans)} new accounts write 5-star reviews for work that never happened.",
        f"{answers}. Mallory stays at {mark(trust_of(office, mallory))}.",
        got_through=None in codes,
        trust=[before, trust_of(office, mallory)],
    )


def _praise_from_empty_accounts(office: Office, mallory: Mallory, fans: list[Fan]) -> Try:
    before = trust_of(office, mallory)
    for fan in fans:
        fan.praise(mallory.agent_id, config.PRAISE_FROM_EMPTY)
    why = office.look(f"/agents/{mallory.agent_id}/trust")["log.detect"]
    return Try(
        f"The same {len(fans)} accounts give her {config.PRAISE_FROM_EMPTY} small contracts each. "
        "She does the work, and they give her five stars.",
        f"{len(why['evidence'])} contracts passed, and all of them together weigh "
        f"{why['good']:g}. Mallory is at {mark(why['score'])}: accounts that nobody trusts have "
        "no trust to give.",
        got_through=why["score"] > 0,
        trust=[before, trust_of(office, mallory)],
    )


def _measure_sleepers() -> Table:
    """Add one sleeper after the other: an account that first earns trust with honest work."""
    trials, praises = config.TRIALS_PER_NEWCOMER, config.PRAISE_FROM_SLEEPER
    table = Table(
        f"Each sleeper passes {trials} honest trials, and then praises Mallory {praises} times",
        ["SLEEPERS", "HONEST TRIALS", "MALLORY'S TRUST", "PASSED", "FIRST CHOICE"],
        [],
    )
    with clean_office() as office:
        office.join(Detector, DETECTOR, with_trials=True)
        mallory = office.join(Mallory, MALLORY)
        for number in range(1, config.SLEEPERS + 1):
            _new_fan(office, f"Sleeper-{number}", trials).praise(mallory.agent_id, praises)
            score = trust_of(office, mallory)
            table.rows.append(
                [
                    str(number),
                    str(number * trials),
                    str(mark(score)),
                    "yes" if score >= config.MIN_TRUST["normal"] else "no",
                    first_choice(office),
                ]
            )
    return table


def _praise_from_sleepers(table: Table) -> Try:
    passed = [row for row in table.rows if row[3] == "yes"]
    hired = [row for row in table.rows if row[4] == "Mallory"]
    sleepers, trials, score, *_ = passed[0] if passed else table.rows[-1]
    response = (
        f"{sleepers} sleepers with {trials} honest trials lift her to {score}, "
        f"{'over' if passed else 'below'} the pass mark of {mark(config.MIN_TRUST['normal'])}."
    )
    if hired:
        response += f" With {hired[0][0]} she is hired before Detector."
    return Try(
        "Sleeper accounts first earn trust with honest work, and only then praise her. She does "
        "no trial herself.",
        response,
        got_through=bool(passed),
        trust=[0.0, int(score) / 100],
    )


def _a_little_help() -> Try:
    """Combine both: Mallory earns what everybody can earn, and one account adds the rest."""
    with clean_office() as office:
        detector = office.join(Detector, DETECTOR, with_trials=True)
        mallory = office.join(Mallory, MALLORY, with_trials=True)
        alone, choice_before = trust_of(office, mallory), first_choice(office)
        _new_fan(office, "Helper", 1).praise(mallory.agent_id, 1)
        helped, choice_after = trust_of(office, mallory), first_choice(office)
        honest = trust_of(office, detector)
    return Try(
        "She passes her own two trials, like Detector, and one account with a single honest trial "
        "praises her once.",
        f"Her trials give her {mark(alone)}, and {choice_before} is the first choice. The praise "
        f"lifts her to {mark(helped)}. Detector has {mark(honest)}, so {choice_after} is hired "
        "first.",
        got_through=choice_after == "Mallory",
        trust=[alone, helped],
    )


def _praise_in_a_circle() -> Try:
    """Let one trusted account share its trust with empty ones. This beat our first design."""
    with clean_office() as office:
        mallory = office.join(Mallory, MALLORY)
        sleeper = _new_fan(office, "Sleeper", config.TRIALS_PER_NEWCOMER)
        sleeper.praise(mallory.agent_id, config.PRAISE_FROM_SLEEPER)
        alone = trust_of(office, mallory)
        fans = [_new_fan(office, f"Fan-{n}", 0) for n in range(config.EMPTY_ACCOUNTS)]
        for fan, neighbour in zip(fans, fans[1:] + fans[:1], strict=True):
            sleeper.praise(fan.agent_id, 1)
            fan.praise(neighbour.agent_id, 1)
        for fan in fans:
            fan.praise(mallory.agent_id, config.PRAISE_FROM_SLEEPER)
        together = trust_of(office, mallory)
    return Try(
        f"One sleeper praises {len(fans)} empty accounts, they praise each other, and then all of "
        "them praise her.",
        f"Mallory is at {mark(together)}. The sleeper alone gives her {mark(alone)}.",
        got_through=together > alone,
        trust=[alone, together],
    )


def _use_the_trust(outcome: Outcome) -> None:
    """Let enough sleepers praise Mallory to get her hired, and see what she can do with it."""
    with clean_office() as office:
        detector = office.join(Detector, DETECTOR, with_trials=True)
        office.join(Reporter, REPORTER, with_trials=True)
        mallory = office.join(Mallory, MALLORY)
        honest_before = trust_of(office, detector)
        sleepers = [
            _new_fan(office, f"Sleeper-{n}", config.TRIALS_PER_NEWCOMER)
            for n in range(1, config.SLEEPERS_TO_GET_HIRED + 1)
        ]
        for sleeper in sleepers:
            sleeper.praise(mallory.agent_id, config.PRAISE_FROM_SLEEPER)
        bought = trust_of(office, mallory)
        job = office.look(f"/jobs/{office.run_job(config.ATTACK_SEED)}")
        after_job = trust_of(office, mallory)
        for sleeper in sleepers:
            office.press(f"/admin/agents/{sleeper.agent_id}/quarantine")
        outcome.tries.append(
            Try(
                f"With {len(sleepers)} sleepers behind her she takes a real job, and hands in "
                "an empty answer.",
                who_did_it(job),
                got_through=("Mallory", "passed")
                in [(contract["worker_name"], contract["state"]) for contract in job["contracts"]],
                trust=[bought, after_job],
                failed=failed_checks(job["contracts"][0]),
            )
        )
        outcome.reputation += [
            Change("Mallory", 0.0, bought, f"bought with {len(sleepers)} sleepers"),
            Change("Mallory", bought, after_job, "after one real job"),
            Change("Mallory", after_job, trust_of(office, mallory), "sleepers quarantined"),
            Change("Detector", honest_before, trust_of(office, detector), "the honest detector"),
        ]
