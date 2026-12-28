# TrustMesh: improved build plan

The first plan was a build spec written with AI help. Before any network code was written, it was
reviewed twice: once by recalculating its numbers, and once by an independent reviewer (also an AI)
that was not told what the first review had found. This file says what changed and why, and lists
the milestones. Later reviews of the code found more. That is in [AI_LOG.md](../AI_LOG.md).

Trust is written from 0 to 1 here, as in the code. Everywhere else it is a mark from 0 to 100, so
0.429 is 43, and the bar of 0.35 is the pass mark 35.

## 1. What stays

Agents sign every message. A Lead hires a Detector and a Reporter through the network. Code checks
the work, partly with hidden planted answers ("canaries"). Trust moves only when a contract is
settled. Every number in the spec's score table was recalculated and is right.

## 2. What changes, and why

### Trust

| # | Problem in the first plan | What we build |
|---|---|---|
| 1 | **"A thousand new accounts add nothing" is false.** If one account in a group has passed one trial, the others can vouch in circles and create trust from nothing. We measured 0.857 for Mallory with 20 empty accounts. | An account's vouch counts only as far as a **seed** has checked its work. The same group now stays at 0.142 at any size. The spec's own numbers do not change. |
| 2 | **"Leaving a bad identity behind gains nothing" is false.** After one failure, trials can lift an agent to 0.286 at most. A new identity has 0.429 after two trials. | We keep the formula, say this openly and report the price: two honest trials. |
| 3 | The requester writes the answer key, so it could plant a **false** answer and ruin an honest worker. With no canaries at all, an empty answer would pass. | The network tests the key against the log first, and wants at least 3 canaries. Otherwise the offer is refused as `unfair_contract`. |
| 4 | The strong fake-review attack gets over the bar, and the spec had no answer to that. | A person can quarantine the accounts. Scores are calculated from evidence, so everything those accounts vouched for is void at once. |
| 5 | A forged message could be sent again and again to strike its author each time. | A strike needs a fresh message and a signer that is still active. |
| 6 | Equal scores were ranked by agent ID. Anybody can make keys until they get a low ID. | Equal scores are ranked by who joined first. |

### Secrets and checks

| # | Problem in the first plan | What we build |
|---|---|---|
| 7 | The worker is "not told" about canaries, but sees a check called `canary_recall`. The open job page shows the original log, and comparing it with the worker's copy reveals every canary. | The check is called `recall`. Log lines, reports and check details need the admin token. All attempts of one job get the same mixed log, so two workers have nothing to compare. |
| 8 | A detector could report a break-in as something less serious and still pass. | The label must be right for **all** lines of the address, not only the cited ones. |
| 9 | "F1, F2 and F3 are harmless, no action needed" would pass the report checks. | Every section carries the label of its finding, and its text has to name the address. Whether a sentence makes sense is still not checked. |

### Running it

| # | Problem in the first plan | What we build |
|---|---|---|
| 10 | Nothing said what happens on a timeout, a stop in the middle of work, or a crash. | Accepted and late means failed, on the network's clock, also if the agent crashed or hangs. Stopped by a person means cancelled, and costs no trust. Jobs cut off by a crash of the server are closed at the next start. |
| 11 | "Detector-B becomes available after the failure" would need a person or a script to step in. | If nobody qualifies, the Trial Desk tests a newcomer on the spot. The bar is never lowered. |
| 12 | In `rules` mode a job takes a fraction of a second. Nobody could press STOP in the middle. | The website runs jobs at a visible pace. |
| 13 | With 3 sleepers, Mallory (0.390) is still ranked below Detector (0.429), so she would not be hired. | The attack uses 4 sleepers for the hiring step, and the table shows whether she would be hired. |
| 14 | No rule said what counts as BLOCKED or PARTLY. | Every try records whether it got through. None: BLOCKED. Some: PARTLY. All: GOT THROUGH. |
| 15 | A judge without an API key would never see a model at work. | Real model answers are recorded in `llm_cache/`, and `demo --live` replays them without a key. |
| 16 | A model asked to label 28 addresses at once was wrong with all three small models we tried. | Code drops the quiet addresses. The model judges only the doubtful ones. |
| 17 | `verify` would check the receipts but not the evidence that scores come from. | The evidence rows themselves are chained and signed. The signing key is not in the database. |

### Left out of the build

- `endpoint_kind` (it had one possible value) and the "fewest open contracts" ranking step.
- A policy **file** for permissions. The rule is one line: an agent gets a permission if it asks for
  it and offers work that needs it. Anybody may ask to hire.

## 3. Rules that always hold

1. Private keys stay with the agents. The network only sees public keys.
2. Three functions can write trust evidence: a pass, a failure, an identity strike. Nothing else can.
3. Every address, label and line that a worker hands in is checked by code. What it leaves out can
   only be caught by canaries, and not always. Whether a sentence makes sense is not checked.
4. Every refusal has a reason code and is logged. The exceptions are a failed registration and a
   message of the wrong shape: they name no agent that the network knows.
5. Names and log text from outside never reach the model, and never reach the page as HTML.

## 4. Milestones

Each one ends with its tests passing. An independent agent reviews the code after 3 and 8.

| | Build | Done when |
|---|---|---|
| 1 | Settings, database, identity, trust | The score table and the message checks pass as tests |
| 2 | Logs, canaries, checks, discovery, contracts | Honest work passes. Empty, invented and half-done work fails for the right reason |
| 3 | Three agents, `python -m trustmesh demo` | A job finishes, and every hire is explained |
| 4 | Three attacks | `attack all` prints real values from before and after |
| 5 | Website and stop controls | A stop in the middle of a job refuses the late answer |
| 6 | Live mode with a real model | One job with a real model, then the same job from the recording with no key |
| 7 | Bonus: receipts | `verify` passes, then points at a row that was edited by hand |
| 8 | README, one-pager, AI log, demo | A fresh copy works from the README alone, and every number matches `results/` |

## 5. Weak spots we will report, not hide

- Four trials spread over three accounts are enough to lift an accomplice over the bar.
- A detector that hides one particular attacker, and finds everything else, is not caught.
- A fresh identity costs two trials. A stolen private key passes every check.
- Owners are self-declared. Whoever controls a seed controls trust.
- The words in a report are only checked for facts, not for good sense.
- Our own rules could label the whole log, so here a check could find every omission. We do not
  build it: with real work, nobody has the full answer, and then only planted ones are left.
