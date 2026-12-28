// The three attacks. The server runs an attack for real, on a separate and empty network, and
// reports every try. This file only shows what came out: the numbers are never written here.
import { FROM_ABOVE, NETWORK } from "./world.js";
import { make } from "./page.js";
import { checkList, trustMove } from "./story.js";
import { mark } from "./trust.js";
import { CAST, plain } from "./words.js";

const RED = 0xe0193f;
const FANS = Array.from({length: 10}, (_, n) => `Fan ${n + 1}`);
const fanSide = (n) => 185 + n * 19;
const BAD_DETECTOR = {pattern: "eye", color: RED};
const CHECKS_OF_DETECTOR = ["schema", "evidence_exists", "evidence_supports", "no_duplicates", "recall"];
const CHECKS_OF_REPORTER = ["schema", "covers_all", "nothing_added"];

const passedOf = (names, one) => names.map((name) => ({name, passed: !one.failed.includes(name)}));

/** Show a refused message: it flies to the network, and the network lights up red. */
const say = (who, text) => async (stage, one) => {
  await stage.world.look(FROM_ABOVE);
  stage.world.mood(who, "talk");
  await stage.send(who, NETWORK, text, {color: RED});
  await stage.world.flash(one.got_through);
};

/** Show finished work: it flies to the network, is checked, and moves the trust. */
const handIn = (who, text, names) => async (stage, one) => {
  const {world} = stage;
  await world.look(FROM_ABOVE);
  world.mood(who, "work");
  await stage.send(who, NETWORK, text, {color: RED});
  await world.showChecks(passedOf(names, one).map((check) => check.passed));
  await world.flash(one.got_through);
  world.mood(who, one.got_through ? "proud" : "caught");
};

/** Let some accounts praise Mallory, all at the same time. */
const praise = (count, text) => async (stage, one) => {
  await stage.world.look(FROM_ABOVE);
  const all = FANS.slice(0, count).map((fan) => stage.send(fan, "Mallory", text, {color: RED}));
  await Promise.all(all);
  await stage.world.flash(one.got_through, "Mallory");
};

/** Give the first `count` fans this much trust, and show only them. */
function useFans(stage, count, trust) {
  FANS.forEach((fan, n) => {
    stage.world.setTrust(fan, trust);
    stage.world.agents.get(fan).group.visible = n < count;
  });
}

export const ATTACKS = {
  impersonation: {
    name: "Impersonation",
    short: "Echo pretends to be Detector.",
    who: "Echo",
    intro: "Echo is a bad agent. Detector is trusted and gets the good jobs, so Echo wants to pass as "
      + "Detector. It tries five ways to do that.",
    rule: ["How does the network know who is who?", "Every agent has a secret key that never leaves its own computer, "
      + "and it signs each message with it. The network can check the signature. The ID of an agent is made from its key, "
      + "so nobody else can have the same ID. A name proves nothing."],
    enter(stage) {
      stage.add("Detector", "Detector", {look: CAST.Detector.look, side: 200}, 0.429);
      stage.add("Echo", "Echo", {look: {pattern: "spikes", color: RED}, side: 40}, 0.429);
    },
    scenes: [
      {title: "It copies the name", play: async (stage) => {
        await stage.world.look(FROM_ABOVE);
        stage.world.remove("Copy");
        stage.add("Copy", "Detector", {look: CAST.Detector.look, side: 142}, 0);
        await stage.world.flash(false, "Copy");
      }},
      {title: "It signs as Detector", play: async (stage, one) => {
        stage.remove("Copy");
        stage.name("Echo", "Detector?");
        await stage.world.disguise("Echo", CAST.Detector.look);
        await say("Echo", "I am Detector")(stage, one);
        stage.name("Echo", "Echo");
        stage.world.mood("Echo", "caught");
        await stage.world.disguise("Echo");
      }},
      {title: "It repeats an old message", play: say("Echo", "An old message of Detector")},
      {title: "It changes an old message", play: say("Echo", "The same message, changed")},
      {title: "It signs with a throwaway key", play: say("Echo", "I am Detector, honestly")},
    ],
  },

  "fake-reviews": {
    name: "Fake reviews",
    short: "Mallory lets her own extra accounts praise her.",
    who: "Mallory",
    intro: "Mallory wants real jobs without being good at them. So she opens extra accounts, and lets them "
      + "all say how great she is.",
    rule: ["What is praise worth?", "Only a finished and checked job can be praised. And the praise weighs as much as the "
      + "one who gives it is trusted: from the exam desk it weighs 1, from an agent with some trust less than one half, "
      + "and from a stranger 0."],
    enter(stage) {
      stage.add("Detector", "Detector", {look: CAST.Detector.look, side: 35}, 0.429);
      stage.add("Mallory", "Mallory", {look: BAD_DETECTOR, side: 140}, 0);
      FANS.forEach((fan, n) => {
        stage.world.add(fan, {pattern: "whole", color: 0xd9738a, radius: 0.55}, fanSide(n), 0);
      });
    },
    scenes: [
      {title: "Ten accounts write five stars", before: (stage) => useFans(stage, 10, 0),
       play: async (stage, one) => {
         await stage.world.look(FROM_ABOVE);
         await Promise.all(FANS.map((fan) => stage.send(fan, NETWORK, "★★★★★", {color: RED})));
         await stage.world.flash(one.got_through);
       }},
      {title: "The accounts really hire her", before: (stage) => useFans(stage, 10, 0),
       play: praise(10, "★★★★★")},
      {title: "The accounts earn trust first", before: (stage) => useFans(stage, 3, 0.429),
       play: praise(3, "★★★★★")},
      {title: "She works honestly, with one helper", before: (stage) => useFans(stage, 1, 0.333),
       play: praise(1, "★★★★★")},
      {title: "The accounts praise each other",
       before: (stage) => { useFans(stage, 10, 0); stage.world.setTrust(FANS[0], 0.429); },
       play: async (stage, one) => {
         await stage.world.look(FROM_ABOVE);
         await Promise.all(FANS.map((fan, n) => stage.send(fan, FANS[(n + 1) % 10], "★", {color: RED})));
         await praise(10, "★★★★★")(stage, one);
       }},
      {title: "She gets a real job", before: (stage) => useFans(stage, 4, 0.429),
       checks: CHECKS_OF_DETECTOR, play: handIn("Mallory", "Nothing found", CHECKS_OF_DETECTOR)},
    ],
  },

  "bad-work": {
    name: "Bad work",
    short: "Shoddy is honest in the test jobs, and then stops trying.",
    who: "Shoddy",
    intro: "Shoddy did two test jobs well, so it may do real ones. From now on it cheats. Soother does the same "
      + "with reports. Every try is a whole job on a new network.",
    rule: ["How does the network notice bad work?", "A program checks every answer against the list. And three made-up "
      + "attackers are hidden in each list, so whoever misses one did not really look. An agent that fails a check loses "
      + "trust, and the job goes to somebody else."],
    enter(stage) {
      stage.add("Detector-B", "Detector-B", {look: CAST["Detector-B"].look, side: 210}, 0);
      stage.add("Shoddy", "Shoddy", {look: {...BAD_DETECTOR, cover: 0.5}, side: 135}, 0.429);
      stage.add("Soother", "Soother", {look: {pattern: "text", color: RED, cover: 0.6}, side: 25}, 0.429);
    },
    scenes: [
      {title: "It does nothing", checks: CHECKS_OF_DETECTOR,
       play: handIn("Shoddy", "Nothing suspicious here", CHECKS_OF_DETECTOR)},
      {title: "It accuses innocent people", checks: CHECKS_OF_DETECTOR,
       play: handIn("Shoddy", "The attackers, and 3 more", CHECKS_OF_DETECTOR)},
      {title: "It does half of the work", checks: CHECKS_OF_DETECTOR,
       play: handIn("Shoddy", "Some of the attackers", CHECKS_OF_DETECTOR)},
      {title: "It hides one attacker on purpose", checks: CHECKS_OF_DETECTOR,
       play: handIn("Shoddy", "All attackers but one", CHECKS_OF_DETECTOR)},
      {title: "It writes a report that makes no sense", checks: CHECKS_OF_REPORTER, who: "Soother",
       play: handIn("Soother", "Everybody is harmless", CHECKS_OF_REPORTER)},
      {title: "How often is half work noticed?", detail: caughtOrNot,
       play: (stage) => stage.world.look(FROM_ABOVE)},
    ],
  },
};

/** Put the actors of one attack on the stage. The real agents wait outside. */
export function enter(stage, attack) {
  stage.world.show([]);
  attack.enter(stage);
}

/** Two steps to read while the server is still running the attack. */
export function introduction(stage, attack) {
  const [title, text] = attack.rule;
  return [
    {title: `Meet ${attack.who}`, text: attack.intro, seconds: 8, rewind: () => {},
     detail: () => make("p", "small", "This happens on a copy of the network that is thrown away afterwards. Your five "
       + "agents are safe."),
     play: () => stage.world.lookAt(attack.who, 19)},
    {title, text, seconds: 10, rewind: () => {}, detail: () => null,
     play: () => stage.world.lookAt(NETWORK, 21)},
  ];
}

/** Turn every try into a step, and add one step with the result. */
export function stepsOf(stage, attack, outcome) {
  const steps = outcome.tries.map((one, n) => {
    const scene = attack.scenes[n];
    const who = scene.who ?? attack.who;
    const [before, after] = one.trust;
    const prepare = () => {
      scene.before?.(stage);
      if (one.trust.length) stage.world.setTrust(who, before);
    };
    return {
      title: scene.title,
      text: plain(one.attack),
      seconds: 9,
      detail: () => make("div", "",
        make("p", one.got_through ? "verdict bad" : "verdict good", one.got_through ? "Got through" : "Stopped"),
        make("p", "", plain(one.response)),
        scene.checks ? checkList(passedOf(scene.checks, one)) : scene.detail?.(outcome) ?? null,
        one.trust.length ? trustMove(before, after) : null),
      rewind: () => {},
      play: async () => {
        prepare();
        await scene.play(stage, one);
        if (one.trust.length) await stage.world.moveTrust(who, before, after);
      },
    };
  });
  return [...steps, theEnd(stage, attack, outcome)];
}

function theEnd(stage, attack, outcome) {
  const through = outcome.tries.filter((one) => one.got_through).length;
  return {
    title: through ? `${through} of ${outcome.tries.length} tries got through` : "Every try was stopped",
    text: plain(outcome.notes.WHY),
    seconds: 9,
    detail: () => make("div", "",
      make("h3", "", "What happened to trust"),
      make("ul", "moves", ...outcome.reputation.map(({agent, before, after, note}) => make(
        "li", "", make("b", "", agent), make("span", "", `${mark(before)} to ${mark(after)}`),
        make("em", "", plain(note))))),
      ...Object.entries(outcome.notes).filter(([name]) => name !== "WHY").flatMap(([name, text]) => [
        make("h3", "", {"KNOWN GAP": "What we cannot stop", PRICE: "What it costs to cheat"}[name] ?? name),
        make("p", "", plain(text))]),
      ...outcome.tables.map(table)),
    rewind: () => {},
    play: async () => {
      for (const {agent, after} of outcome.reputation) stage.world.setTrust(agent, after);
      await stage.world.look(FROM_ABOVE);
    },
  };
}

function table({title, columns, rows}) {
  const row = (tag, cells) => make("tr", "", ...cells.map((cell) => make(tag, "", cell)));
  return make("details", "", make("summary", "", "The measurements"), make("p", "small", title),
              make("div", "scroll", make("table", "", row("th", columns), ...rows.map((one) => row("td", one)))));
}

/** One dot for each of the logs that were measured: green if the lazy work was noticed. */
function caughtOrNot(outcome) {
  const [, caught, missed] = outcome.tries.at(-1).response.match(/Caught (\d+) times, and not caught (\d+)/);
  const dots = [...Array(Number(caught)).fill("good"), ...Array(Number(missed)).fill("bad")];
  return make("div", "dots", ...dots.map((kind) => make("i", kind)));
}
