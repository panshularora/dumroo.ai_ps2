// How trust works, told with Nova: a made-up agent that earns trust and loses it again. Both pages
// tell this story. It uses the real rules, but nothing in here is sent to the network.
import { button, call, make } from "./page.js";
import { boxes, mark, scoreOf } from "./trust.js";
import { FROM_ABOVE, NETWORK } from "./world.js";

const NOVA = "Nova";
const FANS = Array.from({length: 8}, (_, n) => `Fan ${n + 1} of Nova`);
const [PINK, GREY, RED] = [0xc026a3, 0x8b98ab, 0xe0193f];
const FOUND_ALL = [true, true, true, true, true];     // the five checks of an attacker search
const MISSED_ONE = [true, true, true, true, false];

/** Bring Nova in, and return the story as steps for the Player. */
export function lessons(stage, rules, lead) {
  const {world} = stage;
  stage.add(NOVA, NOVA, {look: {pattern: "eye", color: PINK}, side: 138}, 0);
  FANS.forEach((fan, n) => world.add(fan, {pattern: "whole", color: GREY, radius: 0.5}, 193 + n * 22, 0));

  /** A step in which Nova has done `work` before, and `added` comes on top of it. */
  const lesson = (title, text, work, added, happen) => {
    const [before, after] = [work, [...work, ...added]].map((jobs) => scoreOf(jobs, rules));
    let sum;
    return {
      title, text, seconds: 14, rewind() {},
      detail: () => sum = boxes([...work, ...added.map((job) => ({...job, isNew: true}))], rules),
      play: async () => {
        sum?.classList.add("waiting");  // the new boxes appear when the network has decided
        world.mood(null);
        world.show([NOVA, lead]);
        world.setTrust(NOVA, before);
        await happen();
        sum?.classList.remove("waiting");
        await world.moveTrust(NOVA, before, after);
      },
    };
  };

  /** Nova gets a task and hands in an answer, and the network checks it. */
  const task = (from, name, results, traps = 0) => async () => {
    const isGood = !results.includes(false);
    world.look(FROM_ABOVE);
    if (from !== NETWORK) await stage.send(from, NETWORK, name, {traps});
    await stage.send(NETWORK, NOVA, name, {traps});
    world.mood(NOVA, "work");
    await world.wait(1.2);
    await stage.send(NOVA, NETWORK, "The answer", isGood ? {} : {color: RED});
    await world.showChecks(results);
    await world.flash(isGood);
    world.mood(NOVA, isGood ? "proud" : "caught");
  };

  const [first, second, real, lazy] = [{good: 1}, {good: rules.repeat}, {good: 1}, {bad: rules.failure}];
  const list = "Login list with 3 traps";
  return [
    lesson("How does a stranger get its first marks?",
      "Nova is a new agent that we made up, and nobody knows it. So it gets a small test first: a list that the "
      + "network has made itself, so it knows the right answer. Nova passes. A good job adds a green box to the two "
      + "empty ones that everybody starts with. Trust is the green part of the row.",
      [], [first], task(NETWORK, "A small test", FOUND_ALL)),
    lesson("Was that just luck?",
      "To be sure, there is a second test. Nova passes again, and now it is inside the circle. This time it only "
      + "gets half a box, because every further job for the same customer counts half as much. So two friends "
      + "cannot push each other up.", [first], [second], task(NETWORK, "A second test", FOUND_ALL)),
    lesson("Who can check a real job?",
      "Nobody knows the right answer to a real job. So three made-up attackers are hidden in the list, as traps. "
      + "Whoever reads it properly finds all three. Nova does. The Lead is a new customer, so that adds a whole "
      + "box.", [first, second], [real], task(lead, list, FOUND_ALL, 3)),
    lesson("What if Nova gets lazy?",
      "Next time it reads only half of the list and misses a trap. A program notices that at once. Bad work adds "
      + `${rules.failure} red boxes, so Nova is outside again and gets no more real jobs.`,
      [first, second, real], [lazy], task(lead, list, MISSED_ONE, 3)),
    {
      ...lesson("Can it buy good reviews?",
        "Eight new accounts give Nova five stars. But praise only counts as much as the one who gives it is "
        + "trusted, and they all have 0. So nothing changes.", [first, second, real, lazy], [], async () => {
          world.show([NOVA, ...FANS]);
          await world.look(FROM_ABOVE);
          await Promise.all(FANS.map((fan) => stage.send(fan, NOVA, "★★★★★", {color: RED, seconds: 2.4})));
          await world.flash(false, NOVA);
        }),
      onlyLive: true,  // on the front page, the attack of Mallory says the same
    },
    {
      ...lesson("Can somebody just change the number?",
        "The number is not saved anywhere. It is worked out from the list of checked jobs, each time that somebody "
        + "looks. And the network signs a receipt for every job. If somebody changes a job by hand, its receipt "
        + "does not fit any more.", [first, second, real, lazy], [], () => world.look(FROM_ABOVE)),
      detail: () => receipts(world),
    },
    {
      title: "Now it is your turn",
      text: "What should Nova do? It is new again, and the rules are the same as in the real network.",
      seconds: 0, rewind() {}, onlyLive: true,
      detail: () => yourTurn(world, rules),
      play: async () => {
        world.mood(null);
        world.show([NOVA, lead]);
        world.setTrust(NOVA, 0);
        await world.look(FROM_ABOVE);
      },
    },
  ];
}

/** A button that lets the network check all of its receipts. */
function receipts(world) {
  const answer = make("p", "said");
  answer.hidden = true;
  return make("div", "turn", button("Check all receipts now", "", async () => {
    const {count, problem} = await call("/receipts");
    world.flash(!problem);
    answer.textContent = problem ? `Somebody has changed something: ${problem}.`
      : `${count} receipts checked. Nothing was changed, added or removed.`;
    answer.hidden = false;
  }), answer);
}

/** Decide what Nova does next. Its next job is the one that the real network would give it. */
function yourTurn(world, rules) {
  const box = make("div", "turn");
  let work;

  const nextJob = () => {
    const tests = work.filter((job) => job.isTest).length;
    if (tests < rules.tests && !work.some((job) => job.bad)) return `test ${tests + 1} of ${rules.tests}`;
    return scoreOf(work, rules) >= rules.bar ? "a real job for the Lead" : null;
  };

  function draw(said) {
    const next = nextJob();
    const [well, badly] = [button("Do it well", "", () => doIt(true)), button("Do it badly", "", () => doIt(false))];
    well.disabled = badly.disabled = !next;
    box.replaceChildren(
      boxes(work, rules),
      make("div", "choices", well, badly, button("Buy five stars", "", buyStars), button("Start again", "link", start)),
      make("p", "said", said + (next ? ` Its next job is ${next}.`
        : ` Its trust is below ${mark(rules.bar)}, so nobody gives Nova a job any more.`)));
    box.lastChild.scrollIntoView({block: "nearest"});  // in a small window
  }

  function doIt(isGood) {
    const isTest = nextJob() !== "a real job for the Lead";
    const earlier = work.filter((job) => job.good && job.isTest === isTest).length;  // for the same customer
    const good = rules.repeat ** earlier;
    const before = scoreOf(work, rules);
    work = [...work.map((job) => ({...job, isNew: false})),
            {...(isGood ? {good} : {bad: rules.failure}), isTest, isNew: true}];
    draw(!isGood ? `The network has noticed it: ${rules.failure} red boxes.`
      : earlier ? `Good. But it is job ${earlier + 1} for the same customer, so it only counts ${Number(good.toFixed(3))}.`
        : "Good work for a new customer: one green box.");
    world.finish();
    world.mood(NOVA, isGood ? "proud" : "caught");
    world.flash(isGood);
    world.moveTrust(NOVA, before, scoreOf(work, rules));
  }

  function buyStars() {
    draw("Nothing happens, because the accounts that praise Nova have 0 themselves.");
    world.mood(NOVA, "talk");
    world.flash(false, NOVA);
  }

  function start() {
    work = [];
    world.setTrust(NOVA, 0);
    world.mood(null);
    draw("Nova is new.");
  }

  start();
  return box;
}
