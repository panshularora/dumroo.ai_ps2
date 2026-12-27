# AI log

Most of this project was written with AI, and that includes the first plan. This file says what AI
was used for, what it got wrong, and what was changed or rejected. Only mistakes that really
happened are listed.

## What AI was used for

| Step | What the AI did | How it was checked |
|---|---|---|
| The first build spec | Written together with an AI chat, before any code | Reviewed twice: its numbers were recalculated, and a second AI reviewed it on its own. 17 problems, listed in [docs/PLAN.md](docs/PLAN.md) |
| Plan, code and tests | A coding agent (Claude Code) wrote them in eight milestones | Tests, a linter, and running every command after each milestone |
| Dashboard | Written by the same agent | Used from start to finish in a real browser |
| Code review | A second agent that had not written the code tried to break it | Each finding was reproduced first, then fixed, and got a test that fails on the old code |
| README, one-pager, this log | Drafted by the coding agent | A test compares every trust score in the README and the one-pager with the measured results |
| Last review | A third agent judged the finished project like a judge of this hackathon | Its findings are below |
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

### In the code, found by the second AI

All tests were green when it started. These are its ten main findings, and all of them were real:

- **Stopping one job could kill the next one.** The end of a stopped job closed everything that was
  open on the network, also the job that a person had just started.
- **An agent that crashed took the whole job down, and lost no trust.** One that hung blocked the
  Lead for ever. Now every agent works in a thread of its own, and the network closes the contract
  when the time is up.
- **Some contracts looked fair, but no honest agent could pass them.** An address like `1234.1.1.1`
  was fine in a log and forbidden in an answer. That is a way to ruin good agents. There is now one
  rule for addresses, and a test that sends hundreds of strange logs.
- One tiny contract from a stranger took away a newcomer's right to its trials.
- The number of a log was easy to guess, and with our generator a worker could then tell planted
  attackers from real ones. The server now picks a random number.
- An empty report passed all checks, and so did "It is harmless, no action needed". Now each text
  has to name its address. A wrong sentence still passes, and the third attack shows it.
- A late answer was refused, but the failure was never saved: the refusal undid it.
- An agent that was quarantined and then paused got its fake praise back.
- A useless answer of the model was recorded, and then came back every time.
- A newcomer that claimed to belong to the Lead's owner passed its trials, could not be hired, and
  so kept the next newcomer from being tested.

### In the finished project, found by the third AI

- **The price for cheating was wrong.** We wrote that the cheapest way over the bar takes three
  extra accounts. The attack had never let the attacker do its own trials. With them, one extra
  account is enough to be hired before an honest agent. The attack now tries this too.
- **A stop between a newcomer's two trials ended its career.** After one trial it was below the bar,
  but no longer counted as a newcomer.
- "Stop this job" did not stop the trials that were held for the job. They belong to it now.
- Some sentences claimed too much: that every number in a report has to be right, that every change
  of trust gets a receipt, and that a test checks the scores in this log.

### In the code, found on the way

- One import line in the web API made the framework unable to read the admin check, and 16 tests
  failed at once.
- The first fake-review attack beat itself. The helper accounts praised each other so much that one
  of them was hired instead of the attacker, did honest work, and the script crashed.
- The first dashboard rebuilt every agent card once a second, so a click could get lost.
- When the network itself quarantined an agent, the log said that "a person" had done it.
- One test did not check what its name said.
- The first film said that Detector's late answer was refused, but its picture showed the refusal of
  another message. The film was made again, and now shows what it says.
- The limits for an attack stood in the log generator as well as in the settings, so changing the
  settings would have broken the tests.

### The language model

- Asked to label all 28 addresses of a log at once, all three small models we tried made mistakes.
  Code now drops the quiet addresses, and the prompt shows five worked examples.
- That did not make it perfect. On 12 logs, the model we chose got one address wrong in 3 of them.
  The network's checks caught all 3. `python -m trustmesh demo --live --seed 6` replays one.
- It wrote "failed eight times", but the check for invented numbers could only read digits. Fixing
  that in the prompt went wrong three times. An example with the number 8 made the model write 8 for
  a finding that had 9. Two stricter wordings made it add up all failures, and it got 31 instead of
  29. The check caught both, but no prompt could promise digits. So the check now reads number words
  as well.

## What was changed or rejected

Suggestions from the reviewing AI that were **not** followed:

- Drop the model call for the plan. Kept, because splitting up a job is agent work. It adds little,
  though: with two kinds of work only one plan makes sense, and code accepts no other.
- Give the second detector its trials in advance. Rejected: a newcomer that is tested when it is
  needed shows the trust system better, and nobody has to step in.
- Make the demo keys from the agent names. Rejected: a key that can be guessed is not a key.
- Leave the attack buttons off the dashboard. Kept, because judges should be able to press them.
- Let the network label the whole log by itself, so that no attacker can be left out. Rejected: then
  the network does the work, and nobody needs a Detector. With real work, nobody has the full
  answer. So we check every claim, and plant a few answers to catch what is left out.
- Let no agent join while STOP ALL is on. Rejected: joining is harmless, because it cannot do
  anything yet, and our own agents could not come back after a restart.
- Limit the size and the number of messages. Left out for now, and listed in the README.

### The author's own part

<!-- To be filled in by the author, in their own words. Remove this comment afterwards. -->

- What I decided myself, and why:
- What I changed or threw away from the AI's work:
- What I would do differently next time:
