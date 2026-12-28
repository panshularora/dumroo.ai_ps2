// The live page. It asks the server what has happened, and shows it in the 3D world.
import { $, button, call, make, token, topOfPicture } from "./page.js";
import { FROM_ABOVE, NETWORK } from "./world.js";
import { Stage } from "./stage.js";
import { Player } from "./player.js";
import { Story } from "./story.js";
import { ATTACKS, enter, introduction, stepsOf } from "./attacks.js";
import { lessons } from "./lessons.js";
import { mark, marks } from "./trust.js";
import { agentCard, diary } from "./card.js";
import { CAST, strangerLike } from "./words.js";

const CARD = 400;  // pixels that the card on the right needs

let status = await call("/status");
const stage = new Stage($("world"), $("tags"), status.rules.bar);
const {world} = stage;
const player = new Player(world, draw);
const agents = new Map();  // what the network says about each agent
const events = [];         // everything that has happened, oldest first
let mode = "job";          // what the left side is about: job, trust or attacks
let story = null;          // the job that is being told
let attack = null;         // the attack that is being told
let attackIsOver = false;  // the server has sent the result
let shown = null;          // draws what is open on the right side, or null

// --- What the server knows ----------------------------------------------------------------------

/** An agent has a score for each kind of work. The best one decides where it stands. */
function trustOf(agent) {
  return agent.is_seed ? null : Math.max(0, ...Object.values(agent.trust));
}

async function readAgents() {
  for (const agent of await call("/agents")) {
    const {agent_id: id, display_name: name} = agent;
    const known = agents.get(id);
    const isCopy = [...agents.values()].some((other) => other.display_name === name);
    agent.character = known?.character ?? (isCopy ? null : CAST[name]) ?? strangerLike(agent);
    agents.set(id, agent);
    if (agent.capabilities.includes("trial.run")) continue;  // the exam desk is part of the network
    if (!known) stage.add(id, name, agent.character);
    if (!story) world.setTrust(id, trustOf(agent));
    const isStopped = agent.status !== "active" || status.all_stopped;
    world.setStopped(id, isStopped);
    stage.note(id, agent.status === "paused" ? "paused by you" : agent.status === "quarantined" ? "blocked"
      : isStopped ? "stopped" : agent.is_seed ? "works for you" : null);
  }
}

/** Ask for news. The page does this all the time. */
async function poll() {
  const wasStopped = status.all_stopped;
  status = await call("/status");
  const news = await call(`/events?after=${events.at(-1)?.event_id ?? 0}`);
  const isFirstTime = events.length === 0;
  events.push(...news);
  const mayHaveChanged = status.all_stopped !== wasStopped
    || news.some((event) => ["joined", "control", "settled"].includes(event.kind));
  if (isFirstTime || mayHaveChanged) {
    await readAgents();
    if (!player.step) draw();
  }
  for (const event of isFirstTime ? [] : news) await tell(event);
  if (isFirstTime && isRunning()) await openJob(status.job.job_id);
  drawButtons();
  if (news.length) shown?.();
}

async function keepAsking() {
  try {
    await poll();
    $("lost").hidden = true;
  } catch (error) {
    $("lost").hidden = false;
    console.error(error);
  }
  setTimeout(keepAsking, 600);
}

/** Show an event, if it belongs to the job on the stage. */
async function tell(event) {
  const isStart = event.kind === "job" && event.details.status === "running";
  if (isStart && mode === "job") return openJob(event.job_id);
  if (!story || event.job_id !== story.id || !(event.kind in Story.prototype)) return;
  if (event.kind === "job") await readFiles(story);
  player.add(story.step(event));
  if (["stopped", "failed"].includes(event.details.status)) player.go(player.steps.length - 1);
}

/** The login list and the report are for the owner only. */
async function readFiles({id, files}) {
  if (status.is_owner) Object.assign(files, await call(`/jobs/${id}`));
}

/** Tell a job from its beginning. */
async function openJob(id) {
  await player.load();
  const first = events.findIndex((event) => event.job_id === id);
  const scores = new Map([...agents].map(([one, agent]) => [one, trustOf(agent)]));
  for (const event of events.slice(first).reverse()) {  // go back in time to before the job
    if (event.kind === "settled") scores.set(event.agent_id, event.details.before);
  }
  scores.forEach((trust, one) => world.setTrust(one, trust));
  story = new Story(stage, agents, id, scores);
  await readFiles(story);
  const mine = events.filter((event) => event.job_id === id && event.kind in Story.prototype);
  player.load(mine.map((event) => story.step(event)));
}

/** Leave what is being told. All actors go, and the real agents stand where their trust puts them. */
async function closeStory() {
  await player.load();
  story = attack = null;
  for (const id of world.agents.keys()) if (!agents.has(id)) stage.remove(id);
  world.show(null);
  world.mood(null);
  for (const [id, agent] of agents) world.setTrust(id, trustOf(agent));
  lookAround();
  draw();
}

/** See the whole network. When it is about trust, see who is inside the circle. */
const lookAround = () => world.look(mode === "trust" ? FROM_ABOVE : {});

// --- The buttons --------------------------------------------------------------------------------

/** Do something that only the owner may do. Without the token, ask for it. */
async function press(path, body) {
  if (!status.is_owner) {
    $("token").showModal();
    return null;
  }
  try {
    return await call(path, "POST", body);
  } catch (error) {
    say(`That did not work: ${error.message}.`);
    return null;
  }
}

function startJob() {
  if (status.all_stopped) return say("Everything is stopped. First press “Let everybody work again”.");
  // An AI model has already answered everything about login list 7, so live mode needs no key for
  // it. Without a model, it is a new list each time.
  return press("/jobs", status.mode === "live" ? {seed: 7} : {});
}

async function startJobWithoutDetector() {
  const detector = [...agents.values()].find((agent) => agent.display_name === "Detector");
  if (await press(`/admin/agents/${detector.agent_id}/pause`)) startJob();
}

async function startAttack(name) {
  if (!status.is_owner) return $("token").showModal();
  attack = ATTACKS[name];
  attackIsOver = false;
  enter(stage, attack);
  const steps = introduction(stage, attack);
  player.load(steps);
  const outcome = await press(`/attacks/${name}`);
  if (player.steps !== steps) return null;  // somebody has left in the meantime
  if (!outcome) return closeStory();
  attackIsOver = true;
  stepsOf(stage, attack, outcome).forEach((step) => player.add(step));
  return null;
}

/** Tell how trust works. The last step is a playground, and one can go there at once. */
function openLessons(toPlayground) {
  stage.add("Lead", "Lead", CAST.Lead);  // an actor, because somebody may have stopped the real one
  player.load(lessons(stage, status.rules, "Lead"));
  player.auto = false;  // everybody reads at their own pace
  if (toPlayground) player.go(player.steps.length - 1);
}

async function open(next) {
  if (next === mode) return;
  mode = next;
  closeSide();
  await closeStory();
  if (mode === "job" && isRunning()) openJob(status.job.job_id);
}

function say(text) {
  $("toast").textContent = text;
  $("toast").classList.add("on");
  clearTimeout(say.timer);
  say.timer = setTimeout(() => $("toast").classList.remove("on"), 4000);
}

// --- The left side ------------------------------------------------------------------------------

function draw() {
  for (const tab of document.querySelectorAll("nav button")) {
    tab.setAttribute("aria-current", tab.dataset.mode === mode);
  }
  turnOrRest();
  const {step} = player;
  // Leave the text of a step alone while it is on the screen: somebody may be reading it.
  if (!step || draw.step !== step || (mode === "job" && draw.wasRunning !== isRunning())) {
    const scrolled = $("text").scrollTop;
    const content = step ? drawStep() : {job: drawIdle, trust: drawTrust, attacks: drawAttacks}[mode]();
    $("text").replaceChildren(...content.filter(Boolean));
    $("text").scrollTop = step ? 0 : scrolled;
  }
  draw.step = step;
  draw.wasRunning = isRunning();
  $("controls").replaceChildren(...(step ? drawControls() : []));
}

/** The world turns slowly, until there is something to look at more closely. */
function turnOrRest() {
  world.controls.autoRotate = !player.step && !shown && mode !== "trust";
}

const isRunning = () => status.job?.status === "running";

function drawIdle() {
  const {job: last, all_stopped: stopped} = status;
  return [
    make("h1", "", "Somebody tried to break into our server last night."),
    make("p", "", "These five agents belong to five different companies and do not know each other. Give the "
      + "Lead the job to find out who it was, and watch how it finds agents that it can trust with the work."),
    stopped ? make("p", "said", "Everything is stopped, because a person pressed “Stop everything”. No agent can "
      + "work now.") : null,
    stopped ? button("Let everybody work again", "main", () => press("/admin/resume-all"))
      : button("Start the job", "main", startJob),
    last ? button("Watch the last job again", "link", () => openJob(last.job_id)) : null,
    make("p", "small", "The server and the break-in are made up. The agents, their messages and all checks are real. "
      + (status.mode === "live" ? "An AI model plans, judges and writes. Its answers were recorded."
                                : "The agents work with fixed rules here, so that every result can be repeated.")
      + (status.open_to_all ? " This is a public demo, so every visitor may press the buttons, also the stop." : ""))];
}

function drawTrust() {
  const pass = mark(status.rules.bar);
  const team = [...agents.values()].filter((agent) => world.agents.has(agent.agent_id)).map((agent) => ({
    id: agent.agent_id, name: agent.display_name, color: agent.character.look.color, score: trustOf(agent)}));
  return [
    make("h1", "", "Trust is a mark, like in school"),
    make("p", "", `It goes from 0 to 100, and the pass mark is ${pass}. In the picture, that is the blue circle: only `
      + "agents inside it get real jobs. No agent can give itself marks. Only work that the network has checked "
      + "counts. The Lead has no mark, because it works for you."),
    marks(team, status.rules, world.onPick),
    make("div", "choices", button("Watch how an agent earns it", "main", () => openLessons(false)),
         button("Try it yourself", "link", () => openLessons(true)))];
}

function drawAttacks() {
  return [
    make("h1", "", "Three ways to cheat. Try them."),
    make("p", "", "A bad agent wants real work without earning it. Each attack below runs for real, on a copy of "
      + "the network, and you see everything it tries. Not everything is stopped, and the page says so."),
    make("ul", "attacks", ...Object.entries(ATTACKS).map(([name, one]) => make(
      "li", "", make("div", "", make("b", "", one.name), make("p", "", one.short)),
      button("Run it", "", () => startAttack(name)))))];
}

/** The server is ready, so there will be no more steps. */
const isOver = () => ({job: !isRunning(), trust: true, attacks: attackIsOver})[mode];

/** Say whether this is the last step, and not only the last one so far. */
const isTheEnd = () => isOver() && player.at === player.steps.length - 1;

function drawStep() {
  const {step, at} = player;
  const detectorIsHere = [...agents.values()].some(
    (agent) => agent.display_name === "Detector" && agent.status === "active");
  return [
    make("p", "step", attack?.name ?? {job: "The job", trust: "Trust"}[mode], make("span", "", `Step ${at + 1}`)),
    make("h1", "", step.title), make("p", "", step.text), step.detail(),
    isTheEnd() && mode === "job" && detectorIsHere && !status.all_stopped
      ? make("div", "next", make("p", "", "What happens if Detector is not there?"),
             button("Pause Detector and do it again", "main", startJobWithoutDetector)) : null];
}

function drawControls() {
  const {steps, at, auto} = player;
  const isEnd = isTheEnd();
  const go = (text, action, isOff) => Object.assign(button(text, "", action), {disabled: isOff});
  const dots = make("ol", "steps", ...steps.map((one, n) => {
    const dot = button("", n === at ? "here" : n < at ? "past" : "", () => { player.auto = false; player.go(n); });
    dot.title = one.title;
    dot.setAttribute("aria-label", `Step ${n + 1}: ${one.title}`);
    return make("li", "", dot);
  }));
  const waiting = !isEnd && at === steps.length - 1;
  return [dots, make("div", "",
    go("Back", () => player.back(), at === 0),
    isEnd ? null : go(auto ? "Pause" : "Play", () => player.toggle(), false),
    go(!waiting ? "Next" : attack ? "The attack is running" : "Working…", () => player.next(), at === steps.length - 1),
    isOver() ? button("Close", "link", closeStory) : null,
    mode === "job" && isRunning()
      ? button("Stop this job", "link bad", () => press(`/admin/jobs/${status.job.job_id}/stop`)) : null)];
}

function drawButtons() {
  const {all_stopped: stopped, is_owner: isOwner} = status;
  $("stop").textContent = stopped ? "Let everybody work again" : "Stop everything";
  $("stop").onclick = ({detail: clicks}) => {
    if (clicks > 1) return;  // the second half of a double click must not undo the first
    press(stopped ? "/admin/resume-all" : "/admin/stop-all");
  };
  $("stop").classList.toggle("on", stopped);
  $("stop").hidden = !isOwner;
  $("unlock").hidden = isOwner;
  if (draw.wasRunning !== isRunning()) draw();
}

// --- The right side: an agent, or the diary -----------------------------------------------------

function openSide(show) {
  shown = async () => {
    const now = shown;
    const content = await show();
    if (shown !== now) return;  // something else was opened in the meantime
    $("side").replaceChildren(button("Close", "link close", () => { closeSide(); lookAround(); }), ...content);
    $("side").hidden = false;
  };
  shown();
  makeRoom();
  turnOrRest();
}

function closeSide() {
  shown = null;
  $("side").hidden = true;
  makeRoom();
  turnOrRest();
}

function makeRoom() {
  const text = document.querySelector("main");
  const isWide = innerWidth > 860;  // else the text stands below the picture
  stage.makeRoom({top: topOfPicture(), left: isWide ? text.offsetWidth + 20 : 0,
                  bottom: isWide ? 0 : text.offsetHeight, right: shown && innerWidth > 1100 ? CARD : 0});
}

world.onPick = (id) => {
  if (!agents.has(id)) return;
  world.lookAt(id, 18);
  openSide(async () => agentCard(agents.get(id), await call(`/agents/${id}/trust`), status.rules, press));
};

world.onPull = (id) => {
  const name = agents.get(id)?.display_name ?? "an agent";
  say(`You cannot pull ${name} closer. Only checked work can.`);
};

// --- Start --------------------------------------------------------------------------------------

for (const tab of document.querySelectorAll("nav button")) tab.onclick = () => open(tab.dataset.mode);
$("diary").onclick = () => openSide(() => diary(events));
$("unlock").onclick = () => $("token").showModal();
$("token").querySelector("form").onsubmit = async () => {
  token.set($("token").querySelector("input").value);
  status = await call("/status");
  say(status.is_owner ? "Unlocked. The buttons are yours." : "That is not the admin token.");
  drawButtons();
};
addEventListener("keydown", (event) => {
  if (!player.step || event.target.closest("input, dialog")) return;
  if (event.key === "ArrowRight") player.next();
  if (event.key === "ArrowLeft") player.back();
});
addEventListener("resize", makeRoom);
makeRoom();
stage.name(NETWORK, "The network");
stage.note(NETWORK, "checks every message and all work");
draw();
await keepAsking();
world.look({}, 2);
