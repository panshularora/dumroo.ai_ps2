// A real job, told step by step. Each step is one event that the network has written down.
import { NETWORK, YOU } from "./world.js";
import { button, make } from "./page.js";
import { mark } from "./trust.js";
import { ATTACKER_KINDS, CHECKS, WORK, cssColor, plain, whyNot } from "./words.js";

export class Story {
  constructor(stage, agents, id, scores) {
    this.stage = stage;
    this.agents = agents;  // what the network says about each agent, by ID
    this.id = id;
    this.scores = scores;  // the trust of everybody before the next step
    this.files = {};       // the login list and the report, which only the owner may read
  }

  /** Turn an event into a step. */
  step(event) {
    const before = new Map(this.scores);
    const {details, agent_id: worker} = event;
    if (event.kind === "settled") this.scores.set(worker, details.after);
    return {
      seconds: 5,
      detail: () => null,
      rewind: () => before.forEach((trust, id) => this.stage.world.setTrust(id, trust)),
      ...this[event.kind](event, details, worker),
    };
  }

  nameOf(id) {
    return this.agents.get(id)?.display_name ?? "An agent";
  }

  /** The exam desk belongs to the network, so its messages start in the middle. */
  asksForExam(id) {
    return !this.stage.world.agents.has(id);
  }

  /** Every message goes through the network, which looks at its signature first. */
  async pass(from, to, text, options = {}) {
    if (!this.asksForExam(from)) {
      await this.stage.send(from, NETWORK, text, options);
      await this.stage.world.flash(true);
    }
    if (to) await this.stage.send(NETWORK, to, text, options);
  }

  // --- One function for each kind of event --------------------------------------------------

  job({message}, {status}, lead) {
    const {world} = this.stage;
    if (status === "running") {
      return {
        title: "A task arrives",
        text: "You ask the Lead: who attacked our server last night? With the question goes the "
          + "login list of that night. A program wrote it down, one line for each try to log in.",
        seconds: 9,
        detail: () => loginList(this.files.lines),
        play: async () => {
          await this.stage.world.look();
          world.mood(lead, "talk");
          await this.stage.send(YOU, lead, "Who attacked our server?", {seconds: 2});
          await world.flash(true, lead);
        },
      };
    }
    if (status === "done") {
      return {
        title: "Your report is ready",
        text: this.files.report?.summary ?? "The job is done.",
        detail: () => report(this.files),
        play: async () => {
          await this.stage.world.look();
          const id = [...this.agents.values()].find((agent) => agent.display_name === "Lead").agent_id;
          world.mood(id, "proud");
          await this.stage.send(id, YOU, "The report", {seconds: 2});
        },
      };
    }
    const reason = plain(message.replace(/^The job \w+\. /, ""));
    return {
      title: status === "stopped" ? "The job was stopped" : "The job has failed",
      text: status === "stopped" ? `${reason} Whatever the agents still send for it is refused.` : reason,
      play: async () => { world.mood(null); await this.stage.world.look(); },
    };
  }

  plan(_event, {steps}, lead) {
    return {
      title: "The Lead splits the task",
      text: "Two parts, and each one needs a different skill. Before the list leaves its hands, "
        + "the Lead hides three made-up attackers in it. These are traps: whoever misses one did "
        + "not really look.",
      seconds: 9,
      detail: () => make("ol", "parts", ...steps.map((step) => make(
        "li", "", make("b", "", capital(WORK[step.capability].do)), make("span", "", step.why)))),
      play: async () => {
        this.stage.world.mood(lead, "work");
        await this.stage.world.lookAt(lead, 17);
      },
    };
  }

  discovery(_event, {capability, bar, choice, considered}, asker) {
    const isExam = this.asksForExam(asker);
    const task = WORK[capability].do;
    const texts = {
      exam: [`Is there somebody new who can ${task}?`,
             "Somebody without trust may not touch the real task. But a newcomer can take a test "
             + "job first, and the network knows the answer to that one."],
      found: [`Who can ${task}?`,
              "The Lead asks the network, and no person chooses. Whoever may not do this work, or "
              + `has not passed (trust ${mark(bar)}), is left out. The most trusted one gets the job: `
              + `${choice?.display_name}.`],
      nobody: ["Nobody can take this part",
               "Everybody who offers this work is left out. So the network looks for a newcomer "
               + "who can prove itself."],
    };
    const [title, text] = texts[isExam ? "exam" : choice ? "found" : "nobody"];
    return {
      title, text, seconds: 8,
      detail: () => candidates(considered, choice, isExam, this.stage),
      play: async () => {
        await this.stage.world.look();
        this.stage.world.mood(asker, "talk");
        await this.pass(asker, null, `Who can ${task}?`);
        for (const {agent_id: id, left_out} of considered) {
          this.stage.world.flash(!left_out, id);
          await this.stage.world.wait(0.45);
        }
      },
    };
  }

  offered(_event, {requester_id: asker, capability, stake}, worker) {
    const name = this.nameOf(worker);
    const isDetecting = capability === "log.detect";
    const isExam = stake === "trial";
    const parcel = isDetecting ? "Login list with 3 traps" : "The list of attackers";
    const text = isExam
      ? `A small task whose answer the network already knows. If ${name} does it well, it earns `
        + "its first trust. Two test jobs are enough to come inside the blue circle."
      : `The offer goes through the network, which first checks that it was really signed by the `
        + `Lead. ${isDetecting ? `Nobody tells ${name} that there are traps in the list.`
                               : "The traps are out again. Only the real attackers are left."}`;
    return {
      title: isExam ? `${name} gets a test job` : `The Lead hires ${name}`,
      text, seconds: 7,
      play: async () => {
        await this.stage.world.look();
        this.stage.world.mood(asker, "talk");
        await this.pass(asker, worker, isExam ? "A test job" : parcel, {traps: isDetecting ? 3 : 0});
      },
    };
  }

  accepted(_event, {capability}, worker) {
    const name = this.nameOf(worker);
    return {
      title: `${name} gets to work`,
      text: capability === "log.detect"
        ? "It goes through the list and looks for addresses that behave like an attacker: many "
          + "wrong passwords, or many different users. For each one it has to point at the lines "
          + "that prove it."
        : "It writes one sentence for each attacker, and a short summary.",
      seconds: 6,
      play: async () => {
        await this.stage.send(worker, NETWORK, "I accept");
        this.stage.world.mood(worker, "work");
        await this.stage.world.lookAt(worker);
      },
    };
  }

  settled(event, {passed, before, after}, worker) {
    const name = this.nameOf(worker);
    const checks = event.private?.checks ?? [];  // only the owner sees them
    return {
      title: passed ? `The work of ${name} is good` : `The work of ${name} is not good`,
      text: passed
        ? "The network takes nobody's word for it. A program goes through the work and checks it. "
          + `${name} passed everything, so it gets closer to the middle.`
        : `A check has failed. ${name} loses trust, and somebody else has to do this part. One bad `
          + "job weighs as much as three good ones.",
      seconds: 9,
      detail: () => make("div", "", checkList(checks), trustMove(before, after)),
      play: async () => {
        const {world} = this.stage;
        await this.stage.world.look();
        await Promise.all([world.lookAt(NETWORK, 21), this.stage.send(worker, NETWORK, "The finished work")]);
        await world.showChecks(checks.map((check) => check.passed));
        await world.flash(passed);
        world.mood(worker, passed ? "proud" : "caught");
        await Promise.all([world.look(), world.moveTrust(worker, before, after)]);
      },
    };
  }

  review(_event, {requester_id: asker, stars}, worker) {
    return {
      title: `The Lead gives ${stars} of 5 stars`,
      text: "Stars only change the points of checked work a little. They can never create trust, "
        + "so it does not help to collect praise.",
      seconds: 5,
      play: async () => {
        await this.stage.world.look();
        this.stage.world.mood(worker, "proud");
        await this.pass(asker, null, "★".repeat(stars) + "☆".repeat(5 - stars));
      },
    };
  }

  cancelled({message}) {
    return {title: "The offer is cancelled", text: plain(message), play: () => this.stage.world.look()};
  }
}

// --- What the panel shows below the text --------------------------------------------------------

const capital = (text) => text[0].toUpperCase() + text.slice(1);

/** "L0007 2026-12-27T00:41:10Z sshd FAILED user=root ip=203.0.113.175" as cells of a table. */
function loginRow(line) {
  const [, when, , result, user, ip] = line.split(" ");
  const isWrong = result === "FAILED";
  return make("tr", isWrong ? "wrong" : "right", make("td", "", when.slice(11, 19)),
              make("td", "", user.slice(5)), make("td", "", ip.slice(3)),
              make("td", "", isWrong ? "wrong password" : "logged in"));
}

function loginTable(lines) {
  const head = make("tr", "", ...["Time", "User", "Address", ""].map((text) => make("th", "", text)));
  return make("table", "logins", head, ...lines.map(loginRow));
}

function loginList(lines) {
  if (!lines) return make("p", "small", "Only the owner of the network may read the list.");
  return make("div", "", make("p", "small", `The whole list has ${lines.length} lines. It starts like this:`),
              make("div", "scroll", loginTable(lines)));
}

/** One line for each agent that offers the work, and what the network decided. */
function candidates(considered, choice, isExam, stage) {
  return make("ul", "candidates", ...considered.map(({agent_id: id, display_name: name, score, left_out}) => {
    const isChosen = id === choice?.agent_id;
    const dot = make("i");
    dot.style.background = cssColor(stage.world.agents.get(id)?.swarm.color.getHex() ?? 0x64748b);
    const verdict = isChosen ? (isExam ? "may take the test" : "gets the job") : left_out ? whyNot(left_out) : "has less trust";
    return make("li", isChosen ? "chosen" : "", dot, make("b", "", name), make("span", "", String(mark(score))),
                make("em", "", verdict));
  }));
}

export function checkList(checks) {
  return make("ul", "checks", ...checks.map(({name, passed}) => make(
    "li", passed ? "good" : "bad", CHECKS[name] ?? name)));
}

export function trustMove(before, after) {
  const colour = after > before ? "good" : after < before ? "bad" : "";
  return make("p", "trust-move", "Trust ", make("b", "", String(mark(before))), " to ",
              make("b", colour, String(mark(after))));
}

/** The finished report. Each sentence can show the lines that prove it. */
function report({lines, findings, report: text}) {
  if (!text) return make("p", "small", "Only the owner of the network may read the report.");
  const byId = new Map(lines.map((line) => [line.split(" ")[0], line]));
  return make("div", "report", ...text.sections.map((section) => {
    const {label, line_ids: ids} = findings.find((one) => one.finding_id === section.finding_id);
    const proof = make("div", "scroll", loginTable(ids.map((id) => byId.get(id))));
    proof.hidden = true;
    const toggle = button(`Show the ${ids.length} lines that prove it`, "link", () => {
      proof.hidden = !proof.hidden;
      toggle.textContent = proof.hidden ? `Show the ${ids.length} lines that prove it` : "Hide the lines";
    });
    return make("section", "", make("b", "", ATTACKER_KINDS[label] ?? label), make("p", "", section.text),
                toggle, proof);
  }));
}
