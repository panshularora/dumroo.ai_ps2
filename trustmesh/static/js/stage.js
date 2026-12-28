// The stage: the 3D world with names above the agents, and a label on every message.
import { PASS_MARK, World } from "./world.js";
import { make } from "./page.js";
import { mark } from "./trust.js";

export class Stage {
  /** `box` is the element that holds the names. It lies on top of the canvas. */
  constructor(canvas, box, bar) {
    this.world = new World(canvas, bar);
    this.box = box;
    this.tags = new Map();   // id of an agent -> the element above it
    this.notes = new Map();  // id of an agent -> what to say instead of its trust
    this.world.onFrame = () => this.placeTags();
    this.name(PASS_MARK, `pass mark ${mark(bar)}`);
    this.tags.get(PASS_MARK).classList.add("sign");
  }

  add(id, name, {look, side}, trust = null) {
    this.world.add(id, look, side, trust);
    this.name(id, name);
  }

  name(id, name) {
    this.tags.get(id)?.remove();
    this.tags.set(id, make("div", "tag", make("b", "", name), make("span")));
    this.box.append(this.tags.get(id));
  }

  remove(id) {
    this.world.remove(id);
    this.tags.get(id)?.remove();
    this.tags.delete(id);
    this.notes.delete(id);
  }

  /** Say something else than the trust under a name. Without a text, show the trust again. */
  note(id, text = null) {
    if (text === null) this.notes.delete(id);
    else this.notes.set(id, text);
  }

  noteFor(id) {
    if (this.notes.has(id)) return this.notes.get(id);
    const trust = this.world.agents.get(id)?.trust ?? null;
    return trust === null ? "" : `trust ${mark(trust)}`;
  }

  /** Keep the world, and the short messages, in the middle of what the texts leave free. */
  makeRoom({left = 0, right = 0, top = 0, bottom = 0}) {
    this.world.setInset({left, right, top, bottom});
    document.body.style.setProperty("--middle", `${(innerWidth + left - right) / 2}px`);
  }

  /** Follow the agents. Where two names would cover each other, the nearer one stays. */
  placeTags() {
    const all = [...this.tags].map(([id, tag]) => ({id, tag, spot: this.world.labelFor(id)}));
    all.sort((a, b) => (a.spot?.away ?? 0) - (b.spot?.away ?? 0));
    const taken = [];
    for (const {id, tag, spot} of all) {
      if (!spot) {
        tag.style.opacity = 0;
        continue;
      }
      tag.lastChild.textContent = this.noteFor(id);
      const [wide, high] = [tag.offsetWidth, tag.offsetHeight];
      const box = {left: spot.x - wide / 2, right: spot.x + wide / 2, top: spot.y - high, bottom: spot.y};
      const isCovered = taken.some((other) => box.left < other.right && box.right > other.left
                                              && box.top < other.bottom && box.bottom > other.top);
      if (!isCovered) taken.push(box);
      tag.style.opacity = isCovered ? 0 : 1;
      tag.style.transform = `translate(${box.left}px, ${box.top}px)`;
    }
  }

  /** Send a message through the world, with a label that says what is in it. */
  async send(from, to, text, options = {}) {
    const label = make("div", "message", text);
    label.hidden = true;
    this.box.append(label);
    const follow = (spot) => {
      label.hidden = !spot;
      if (spot) label.style.transform = `translate(${spot.x}px, ${spot.y - 40}px) translateX(-50%)`;
    };
    await this.world.send(from, to, {...options, follow});
    label.remove();
  }
}
