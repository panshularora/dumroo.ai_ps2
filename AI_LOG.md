# AI log

Most of this project was written with AI, and that includes the first plan. This file says what AI
was used for, what it got wrong, and what was changed or rejected. Only mistakes that really
happened are listed.

## What AI was used for

| Step | What the AI did | How it was checked |
|---|---|---|
| The first build spec | Written together with an AI chat, before any code | Reviewed twice: its numbers were recalculated, and a second AI reviewed it on its own. 17 problems, listed in [docs/PLAN.md](docs/PLAN.md) |
| Plan, code and tests | A coding agent (Claude Code) wrote them in eight milestones, one commit or more for each | Tests, a linter, and running every command after each milestone |
| Dashboard | Written by the same agent | Used from start to finish in a real browser |
| Code review | A second agent read the code without having written it | Its findings were tried out before anything was changed |
| README, one-pager, this log | Drafted by the coding agent | A test compares every trust score in them with the measured results |
| Inside the product, only with `--live` | A small language model plans the job, labels addresses and words the report | By the network's checks, like any other worker |

No model decides who is hired, whether work is good, or how trust moves. That is code.

## What it got wrong

### In the first plan

- **It claimed that a thousand new accounts add nothing to trust. That was false.** If one account
  in the group had passed one trial, the others could vouch in a circle. We measured a score of
  0.857 for the attacker with 20 empty accounts. Now an account's praise counts only as far as a
  seed agent has checked its own work.
- It claimed that a bad agent gains nothing by starting again with a new identity. It does: 0.429
  instead of 0.286. We kept the formula and report the price instead.
- The hidden answers were not hidden. One check was called `canary_recall`, and the open job page
  showed the original log, so a worker could have compared the two.
- The agent that asks for work also writes the answer key. It could have planted a false answer to
  ruin an honest worker. The network now tests the key first.

### In the code

- One import line in the web API made the framework unable to read the admin check, and 16 tests
  failed at once.
- The first fake-review attack beat itself. The helper accounts praised each other so much that one
  of them was hired instead of the attacker, did honest work, and the script crashed.
- The first dashboard rebuilt every agent card once a second, so a click could get lost.
- When the network itself quarantined an agent, the log said that "a person" had done it.
- One test did not check what its name said.
- The limits for an attack stood in the log generator as well as in the settings, so changing the
  settings would have broken the tests.

### The language model

- Asked to label all 28 addresses of a log at once, all three small models we tried made mistakes.
  Code now drops the quiet addresses, and the prompt shows five worked examples.
- That did not make it perfect. On 12 logs, the model we chose got one address wrong in 3 of them.
  The network's checks caught all 3. `python -m trustmesh demo --live --seed 6` replays one.
- It wrote "failed eight times", but the check for invented numbers can only read digits. The prompt
  now asks for digits, and gives an example.

## What was changed or rejected

Suggestions from the reviewing AI that were **not** followed:

- Drop the model call for the plan. Kept, because splitting up the job is real agent work.
- Give the second detector its trials in advance. Rejected: a newcomer that is tested when it is
  needed shows the trust system better, and nobody has to step in.
- Make the demo keys from the agent names. Rejected: a key that can be guessed is not a key.
- Leave the attack buttons off the dashboard. Kept, because judges should be able to press them.

### The author's own part

<!-- To be filled in by the author, in their own words. Remove this comment afterwards. -->

- What I decided myself, and why:
- What I changed or threw away from the AI's work:
- What I would do differently next time:
