// The front page. While somebody scrolls, the 3D world shows what the text is about.
import { $, call, make, topOfPicture } from "./page.js";
import { lessons } from "./lessons.js";
import { Player } from "./player.js";
import { Stage } from "./stage.js";
import { marks, score } from "./trust.js";
import { CAST, CHECKS, RIGHTS, company } from "./words.js";
import { FROM_ABOVE, NETWORK, YOU } from "./world.js";

const RED = 0xe0193f;
const GREY = 0x8b98ab;
const {rules} = await call("/status");
const profiles = await call("/agents");
const stage = new Stage($("world"), $("tags"), rules.bar);
const {world} = stage;

// Trust after two test jobs, and after a real job for somebody else.
const [TWO, THREE] = [1 + rules.repeat, 2 + rules.repeat].map((good) => score(good, 0, rules));
const CAUGHT = score(1 + rules.repeat, rules.failure, rules);  // two good test jobs, and one bad job
const FIVE = {Lead: null, Detector: TWO, Reporter: TWO, "Detector-B": 0, Archivist: 0};

const STRANGERS = Array.from({length: 18}, (_, n) => `stranger ${n}`);
const FANS = STRANGERS.slice(8);
const front = (look) => ({look, side: 140});

for (const [name, trust] of Object.entries(FIVE)) stage.add(name, name, CAST[name], trust);
STRANGERS.forEach((name, n) => world.add(name, {pattern: "whole", color: GREY, radius: 0.5}, n * 20 + 10, 0));
stage.add("Echo", "Echo", front({pattern: "spikes", color: RED}));
stage.add("Mallory", "Mallory", front({pattern: "eye", color: RED}));
stage.add("Shoddy", "Shoddy", front({pattern: "eye", color: RED, cover: 0.5}));
stage.name(NETWORK, "The network");
const trust = lessons(stage, rules, "Lead").filter((lesson) => !lesson.onlyLive);

// --- One scene for each section. The names are the ones in data-scene. --------------------------

/** Every scene begins in the same way: only these agents, at rest, where their trust puts them. */
function set(cast, trusts = FIVE) {
  world.controls.autoRotate = false;
  world.mood(null);
  world.show(cast);
  for (const [name, trust] of Object.entries(trusts)) {
    world.setTrust(name, trust);
    world.setStopped(name, false);
    stage.note(name, name === "Lead" ? "works for you" : null);
  }
}

const five = () => set(Object.keys(FIVE));

const SCENES = {
  async hero() {
    five();
    await world.look({distance: 34});
    world.controls.autoRotate = true;
  },
  async problem() {
    set(["Lead", ...STRANGERS]);
    world.look({distance: 38, tilt: 0.62});
    for (const n of [1, 9, 4, 14, 7, 17, 11]) {
      stage.send(STRANGERS[n], "Lead", "I am the best", {color: GREY, seconds: 2.4});
      await world.wait(0.7);
    }
  },
  async agents() {
    five();
    await world.look({distance: 32, tilt: 0.3});
  },
  async agent({agent}) {
    five();
    world.mood(agent, "talk");
    await world.lookAt(agent);
  },
  async task() {
    five();
    await world.look();
    world.mood("Lead", "talk");
    await stage.send(YOU, "Lead", "Who attacked our server?", {seconds: 2.2});
    await world.flash(true, "Lead");
  },
  async split() {
    five();
    world.mood("Lead", "work");
    await world.lookAt("Lead", 18);
    await stage.send("Lead", NETWORK, "Login list with 3 traps", {traps: 3, seconds: 3});
  },
  async choose() {
    five();
    await world.look();
    await stage.send("Lead", NETWORK, "Who can find the attackers?");
    for (const [name, answer] of [["Archivist", "may not read login lists"], ["Detector-B", "too little trust"],
                                  ["Detector", "gets the job"]]) {
      stage.note(name, answer);
      await world.flash(name === "Detector", name);
    }
    await stage.send(NETWORK, "Detector", "Login list with 3 traps", {traps: 3});
    world.mood("Detector", "work");
  },
  async check() {
    five();
    world.mood("Detector", "work");
    world.look({distance: 28, tilt: 0.36});
    await stage.send("Detector", NETWORK, "The finished work", {seconds: 2});
    await world.showChecks([true, true, true, true, true]);
    await world.flash(true);
    await world.moveTrust("Detector", TWO, THREE);
  },
  async report() {
    five();
    world.setTrust("Detector", THREE);
    await world.look();
    await stage.send("Reporter", NETWORK, "The report");
    await world.showChecks([true, true, true]);
    await stage.send(NETWORK, "Lead", "The report");
    await stage.send("Lead", YOU, "The report", {seconds: 2});
  },
  async distance() {
    five();
    await world.look(FROM_ABOVE);
  },
  async lesson({lesson}) {
    five();
    await trust[lesson].play();
  },
  async echo() {
    set(["Detector", "Echo"], {...FIVE, Echo: TWO});
    await world.look(FROM_ABOVE);
    await world.disguise("Echo", CAST.Detector.look);
    await stage.send("Echo", NETWORK, "I am Detector", {color: RED, seconds: 2});
    world.flash(false);
    world.mood("Echo", "caught");
    await world.disguise("Echo");
    await world.moveTrust("Echo", TWO, CAUGHT);
    stage.note("Echo", "blocked");
  },
  async mallory() {
    set(["Detector", "Mallory", ...FANS], {...FIVE, Mallory: 0});
    await world.look(FROM_ABOVE);
    await Promise.all(FANS.map((fan) => stage.send(fan, "Mallory", "★★★★★", {color: RED, seconds: 2.4})));
    await world.flash(false, "Mallory");
  },
  async shoddy() {
    set(["Detector-B", "Shoddy"], {...FIVE, Shoddy: TWO});
    await world.look(FROM_ABOVE);
    await stage.send("Shoddy", NETWORK, "Nothing found", {color: RED});
    await world.showChecks([true, true, true, true, false]);
    world.mood("Shoddy", "caught");
    await Promise.all([world.flash(false), world.moveTrust("Shoddy", TWO, CAUGHT)]);
  },
  async stop() {
    five();
    await world.look({tilt: 0.36});
    for (const name of Object.keys(FIVE)) {
      world.setStopped(name, true);
      stage.note(name, "stopped");
    }
    await world.wait(4);
    five();
  },
};

// --- The texts that come from somewhere else ----------------------------------------------------

/** Say who an agent is, with what it told the network when it joined. */
function introduce(section) {
  const {agent: name} = section.dataset;
  const {owner, permissions} = profiles.find((agent) => agent.display_name === name);
  section.append(
    make("h2", "", name), make("p", "role", CAST[name].role), make("p", "", CAST[name].about),
    make("dl", "", make("dt", "", "Belongs to"), make("dd", "", company(owner)),
         make("dt", "", "May"), make("dd", "", permissions.map((right) => RIGHTS[right]).join(" and "))));
}
document.querySelectorAll("[data-agent]").forEach(introduce);

$("marks").append(marks(Object.entries(FIVE).map(
  ([name, trust]) => ({id: name, name, score: trust, color: CAST[name].look.color})), rules));
$("lessons").replaceWith(...trust.map((lesson, n) => {
  const section = make("section", "", make("h2", "", lesson.title), make("p", "", lesson.text), lesson.detail());
  Object.assign(section.dataset, {scene: "lesson", lesson: n});
  return section;
}));

const FIVE_CHECKS = ["schema", "evidence_exists", "evidence_supports", "no_duplicates", "recall"];
$("checks").append(...FIVE_CHECKS.map((name) => make("li", "good", CHECKS[name])));

// --- Scrolling ----------------------------------------------------------------------------------

const sections = [...document.querySelectorAll("[data-scene]")];
const player = new Player(world, () => {});
player.auto = false;
player.steps = sections.map(({dataset}) => ({seconds: 0, rewind() {}, play: () => SCENES[dataset.scene](dataset)}));

/** Play the scene of the section that is in the middle of the screen. */
function follow() {
  const at = sections.findLastIndex((section) => section.getBoundingClientRect().top < innerHeight * 0.55);
  if (at === follow.at) return;
  follow.at = at;
  player.go(at);
  $("hint").hidden = sections[at].dataset.scene !== "hero";
  const chapter = sections.slice(0, at + 1).findLast((section) => section.id).id;
  for (const link of document.querySelectorAll("nav a")) {
    link.setAttribute("aria-current", link.hash === `#${chapter}`);
  }
}

function makeRoom() {
  const isWide = innerWidth > 860;  // else the text stands below the picture
  stage.makeRoom({top: topOfPicture(), left: isWide ? Math.min(innerWidth * 0.42, 620) : 0,
                  bottom: isWide ? 0 : innerHeight * 0.45});
}

world.controls.enableZoom = false;  // the wheel scrolls the page
world.canvas.style.touchAction = "pan-y";
world.onPick = (name) => document.querySelector(`[data-agent="${name}"]`)?.scrollIntoView({block: "center"});
addEventListener("scroll", follow, {passive: true});
addEventListener("resize", makeRoom);
makeRoom();
follow();
