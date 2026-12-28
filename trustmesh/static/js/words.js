// Who the agents are, and what everything is called in plain words. Both pages use this file.

// `side` is where an agent stands around the network, in degrees. Nothing is inherited, because
// agents choose their own names, and one could call itself "constructor".
export const CAST = {
  __proto__: null,
  Lead: {
    look: {pattern: "whole", color: 0x0b1b33},
    side: 62,
    role: "Runs the job",
    about: "You give the job to the Lead. It splits the job into parts, hires another agent for "
      + "each part, and puts the results together. It works for you, so it does not need a "
      + "trust score.",
  },
  Detector: {
    look: {pattern: "eye", color: 0x2f49f5},
    side: 168,
    role: "Finds the attackers",
    about: "It reads a list of logins and points at every address that behaves like an attacker. "
      + "It has passed two test jobs, so the network trusts it a little.",
  },
  "Detector-B": {
    look: {pattern: "eye", color: 0x9a6bff},
    side: 234,
    role: "Finds attackers too, but is new",
    about: "It offers the same work as Detector, but nobody has checked its work yet. If Detector "
      + "is away, the network gives it test jobs, and it can step in.",
  },
  Reporter: {
    look: {pattern: "text", color: 0xf07a00},
    side: 12,
    role: "Writes the report",
    about: "It turns a list of attackers into a report that a person can read. It has passed two "
      + "test jobs as well.",
  },
  Archivist: {
    look: {pattern: "plates", color: 0x00937a},
    side: 306,
    role: "Offers everything, proves nothing",
    about: "It says that it can find attackers and write reports. It has never proven either, and "
      + "its owner never asked for the right to read login lists.",
  },
};

/** An agent that somebody else connected gets a neutral look, and a side of its own. */
export function strangerLike(agent) {
  const pattern = agent.capabilities.includes("log.detect") ? "eye" : "text";
  return {look: {pattern, color: 0x64748b}, side: parseInt(agent.agent_id.slice(0, 4), 16) % 360,
          role: "Joined from outside", about: agent.description};
}

export const WORK = {
  "log.detect": {do: "find the attackers", doing: "Finding attackers", noun: "finding attackers"},
  "report.write": {do: "write the report", doing: "Writing reports", noun: "writing reports"},
};

export const RIGHTS = {
  "read:logs": "read login lists",
  "write:report": "write reports",
  "hire:agents": "hire other agents",
};

export const CHECKS = {
  schema: "The answer has the agreed form",
  evidence_exists: "Every line it points to is really in the list",
  evidence_supports: "Those lines really prove the accusation",
  no_duplicates: "Nobody is accused twice",
  recall: "It found all 3 traps",
  covers_all: "Every attacker is in the report",
  nothing_added: "No address and no number was made up",
  on_time: "It was finished in time",
};

export const ATTACKER_KINDS = {
  success_after_failures: "Got in after wrong guesses",
  brute_force: "Kept guessing one password",
  password_spray: "Tried many different users",
};

/** Say in plain words why the network left an agent out. */
export function whyNot(reason) {
  if (reason.startsWith("has too little trust")) return "too little trust";
  const right = reason.match(/^does not hold the permission (\S+)$/);
  if (right) return `may not ${RIGHTS[right[1]] ?? right[1]}`;
  return {
    "is the one who is asking": "is asking itself",
    "has the same owner as the one who is asking": "belongs to the same company",
    "already tried this job": "has already failed this job",
    "is not a newcomer": "is not new here",
    "is paused": "was paused by a person",
    "is quarantined": "is blocked",
  }[reason] ?? reason;
}

// The words that the program uses in its answers, and what they mean.
const PLAIN = {
  __proto__: null,
  bad_signature: "the signature does not fit",
  replayed: "this message was used before",
  agent_stopped: "a person has stopped this agent",
  no_settled_contract: "there is no finished job to praise",
  recall: "a trap was missed",
  evidence_supports: "the proof does not fit",
  contract: "job", contracts: "jobs",
  trial: "test job", trials: "test jobs",
  log: "login list", logs: "login lists",
  quarantined: "blocked", quarantining: "blocking",
  Discovery: "The network",
  "log.detect": "the attacker search", "report.write": "the report",
};

/** Say an answer of the program in plain words. */
export function plain(text) {
  return text.replace(/^Refused \S+ in the name of (.+): \S+ \((.+)\)/, "Refused a message in the name of $1: $2")
    .replace(/set (\S+) to quarantined/, "has blocked $1")
    .replace(/^Trial Desk/, "The exam desk").replace("Trial Desk", "the exam desk")
    .replace("trial contract", "test job")
    .replace(" -> ", " to ")
    .replace(/[A-Za-z_]+(\.[a-z]+)?/g, (word) => PLAIN[word] ?? word)
    .replace(/^[A-Z][a-z]+( [a-z]+)?: ([a-z])/, (_, _more, first) => first.toUpperCase());  // "Empty: it says"
}

/** Turn "pixel-labs" into "Pixel Labs". */
export function company(owner) {
  return owner.split("-").map((word) => word[0].toUpperCase() + word.slice(1)).join(" ");
}

export const cssColor = (color) => `#${color.toString(16).padStart(6, "0")}`;
