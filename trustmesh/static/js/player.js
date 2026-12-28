// Plays a story one step at a time. A step is an object with
//   title, text    what the panel says
//   seconds        how long it takes to read that
//   detail()       makes the element below the text, if there is one
//   rewind()       puts everybody where they stood before this step
//   play()         moves the 3D world, and returns a promise
export class Player {
  /** `show` draws the panel. It is called whenever something has changed. */
  constructor(world, show) {
    this.world = world;
    this.show = show;
    this.load();
  }

  /** Begin another story, or none. */
  async load(steps = []) {
    this.turn = {};
    this.steps = steps;
    this.at = -1;
    this.auto = true;       // go on without being asked
    this.isWaiting = true;  // everything there is has been played
    await (steps.length ? this.go(0) : this.endStep());
  }

  /** Let the step that is playing run to its end at once, so that nothing of it happens later. */
  async endStep() {
    this.world.hurry = true;
    this.world.finish();
    await Promise.allSettled([this.playing]);
    this.world.hurry = false;
    this.world.core.setChecks(0);
  }

  /** The network did something new: it becomes the next step. */
  add(step) {
    this.steps.push(step);
    if (this.auto && this.isWaiting) this.go(this.steps.length - 1);
    else this.show();
  }

  get step() {
    return this.steps[this.at];
  }

  async go(index) {
    if (!this.steps[index]) return;
    const turn = this.turn = {};  // whoever comes later changes it, and then this one gives up
    this.isWaiting = false;
    await this.endStep();
    if (turn !== this.turn) return;
    if (index !== this.at + 1) this.steps[index].rewind();
    this.at = index;
    this.show();
    this.playing = this.step.play();
    await Promise.all([this.playing, this.world.wait(this.step.seconds)]);
    if (turn !== this.turn) return;
    if (this.auto && this.steps[index + 1]) this.go(index + 1);
    else this.isWaiting = true;
  }

  next() {
    this.go(this.at + 1);
  }

  back() {
    this.auto = false;
    this.go(this.at - 1);
  }

  /** Stop going on alone, or start again. */
  toggle() {
    this.auto = !this.auto;
    if (this.auto && this.isWaiting) this.next();
    this.show();
  }
}
