// What opens on the right side: everything about one agent, or the diary of the network.
import { button, make } from "./page.js";
import { boxes, mark } from "./trust.js";
import { RIGHTS, WORK, company, plain } from "./words.js";

const points = (number) => Number(number.toFixed(2)).toString();

/** Who an agent is, what it may do, why it has its score, and the buttons that stop it. */
export function agentCard(agent, trust, rules, press) {
  const {agent_id: id, character: {role, about}} = agent;
  const rights = agent.permissions.map((right) => RIGHTS[right] ?? right).join(" and ");
  const change = (action) => () => press(`/admin/agents/${id}/${action}`);
  return [
    make("h2", "", agent.display_name),
    make("p", "role", role),
    make("p", "", about),
    make("dl", "",
      make("dt", "", "Belongs to"), make("dd", "", `${company(agent.owner)}, a made-up company`),
      make("dt", "", "May"), make("dd", "", rights || "nothing"),
      make("dt", "", "Its ID"), make("dd", "", `${id} (made from its key, so nobody can copy it)`)),
    ...Object.entries(trust).map(([capability, sum]) => whyThisScore(WORK[capability].noun, sum, rules)),
    make("div", "choices",
      agent.status === "active"
        ? button("Pause it", "", change("pause"))
        : button("Let it work again", "", change("resume")),
      agent.status === "quarantined" ? null : button("Block it", "danger", change("quarantine"))),
    make("p", "small", "A paused agent cannot do anything until you let it work again. If you block it, all praise "
      + "that it ever gave to others stops counting too."),
  ];
}

/** The boxes behind a score, with one line for each checked job. */
function whyThisScore(work, {score, evidence}, rules) {
  const rows = evidence.map((row) => {
    const customer = row.requester_name === "Trial Desk" ? "Test job" : row.requester_name
      ? `Job for ${row.requester_name}` : "Caught lying";
    const weight = row.void ? "void" : row.bad ? `-${points(row.bad)}` : `+${points(row.good)}`;
    return make("li", row.bad ? "bad" : "good", make("b", "", weight), `${customer}: ${plain(row.why)}`);
  });
  return make("section", "why",
    make("h3", "", `Trust for ${work}`),
    make("p", "score", String(mark(score)), make("span", "", score >= rules.bar ? "passed: it may do real jobs"
      : `not passed: real jobs need ${mark(rules.bar)}`)),
    boxes(evidence, rules),
    rows.length ? make("ul", "evidence", ...rows) : make("p", "small", "Nobody has checked any work of it yet."));
}

/** Everything that has happened, newest first. */
export function diary(events) {
  return [
    make("h2", "", "Diary"),
    make("p", "", "The network writes down everything that the agents do and why, and everything that it refuses."),
    make("ol", "diary", ...events.slice(-300).reverse().map((event) => make("li", event.kind,
      make("time", "", new Date(event.created_at).toLocaleTimeString()), make("span", "", plain(event.message))))),
  ];
}
