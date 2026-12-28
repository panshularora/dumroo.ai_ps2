// How trust is worked out, and how both pages draw it. The sum is the same as in trust.py.
import { make } from "./page.js";
import { cssColor } from "./words.js";

export const score = (good, bad, {prior}) => good / (good + bad + prior);

/** What people see: a mark from 0 to 100, like in school. */
export const mark = (score) => Math.round(score * 100);

const total = (work, kind) => work.reduce((sum, job) => sum + (job[kind] ?? 0), 0);
const short = (number) => Number(number.toFixed(2)).toString();

/** The score of an agent that has done this work. Each job is {good: 1} or {bad: 3}. */
export const scoreOf = (work, rules) => score(total(work, "good"), total(work, "bad"), rules);

/** The trust of everybody as bars, with a line at the pass mark. `pick` is called with an ID. */
export function marks(team, {bar}, pick) {
  const rows = team.filter((agent) => agent.score !== null).sort((a, b) => b.score - a.score);
  const list = make("ul", "marks", ...rows.map(({id, name, color, score}) => {
    const track = make("span", "track", make("i"));
    track.firstChild.style.cssText = `width: ${mark(score)}%; background: ${cssColor(color)}`;
    const row = make(pick ? "button" : "div", "", make("b", "", name), track, make("span", "", String(mark(score))));
    if (pick) Object.assign(row, {type: "button", title: `Why does ${name} have this mark?`, onclick: () => pick(id)});
    return make("li", score >= bar ? "passed" : "", row);
  }));
  const chart = make("div", "chart", make("p", "pass-mark", make("span", "", `pass mark ${mark(bar)}`)), list);
  chart.style.setProperty("--pass", `${mark(bar)}%`);
  return chart;
}

/** The sum as a row of boxes: green for good work, red for bad work, and the empty ones that
 *  everybody starts with. Trust is the green part of the row. */
export function boxes(work, rules) {
  const row = [];
  const put = (kind, size, isNew) => {
    for (let left = size; left > 0; left -= 1) {
      const box = make("i", isNew ? `${kind} new` : kind);
      box.style.setProperty("--part", Math.min(left, 1));  // half a box is half as wide
      row.push(box);
    }
  };
  for (const kind of ["good", "bad"]) work.forEach((job) => put(kind, job[kind] ?? 0, job.isNew));
  put("empty", rules.prior);
  const [good, bad] = [total(work, "good"), total(work, "bad")];
  const trust = make("b", "", `trust ${mark(score(good, bad, rules))}`);
  return make("div", "sum", make("div", "boxes", ...row),
              make("p", "", `${short(good)} of ${short(good + bad + rules.prior)} boxes `
                            + `${good === 1 ? "is" : "are"} green: `, trust));
}
