// The 3D world: the network in the middle, and the agents around it.
//
// Trust is a distance. A stranger stays outside, checked work brings an agent closer, and only
// inside the blue circle does it get real work. Nothing in here knows about jobs or attacks: the
// pages tell the world what to show.
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { ACCENT, Agent, BAD, CIRCLE, CORE_HEIGHT, Core, GOOD, Stream, distanceFor, makeFloor, mix } from "./shapes.js";

export const NETWORK = "The network";
export const YOU = "You";  // whoever sits in front of the screen
export const PASS_MARK = "The pass mark";  // the blue circle
export const FROM_ABOVE = {at: [0, 0, -0.6], distance: 47, tilt: 0.9};  // shows who is inside the circle
const CALM = matchMedia("(prefers-reduced-motion: reduce)").matches;
const smooth = (t) => t * t * (3 - 2 * t);

export class World {
  /** `bar` is the pass mark: the trust that real work needs. */
  constructor(canvas, bar) {
    this.canvas = canvas;
    this.bar = bar;
    this.agents = new Map();   // name -> Agent
    this.running = new Set();  // everything that is moving right now
    this.hurry = false;        // true: jump to the end of every movement
    this.time = 0;
    // Draw more pixels than the screen has, because small points look rough otherwise.
    this.sharpness = Math.min(Math.max(devicePixelRatio, 1.6), 2);
    this.slowPictures = 0;     // how many in a row
    this.inset = {left: 0, right: 0, top: 0, bottom: 0};  // pixels that a page covers with texts
    this.further = 1;          // how much further away the camera has to be for that
    this.onFrame = () => {};   // called after every picture
    this.onPick = () => {};    // called with a name when somebody clicks on an agent
    this.onPull = () => {};    // called with a name when somebody tries to pull an agent

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xffffff);
    this.scene.fog = new THREE.Fog(0xffffff);  // whatever is far away fades into the white
    this.camera = new THREE.PerspectiveCamera(30, 1, 0.5, 500);
    this.camera.position.set(0, 20, 40);
    this.controls = new OrbitControls(this.camera, canvas);
    Object.assign(this.controls, {enableDamping: true, enablePan: false, minDistance: 8,
                                  minPolarAngle: 0.15, maxPolarAngle: 1.5});
    this.controls.target.set(0, 1.6, 0);
    this.controls.addEventListener("start", () => { this.flight = null; });

    const light = new THREE.DirectionalLight(0xffffff, 2.6);
    light.position.set(-8, 16, 12);
    this.core = new Core(this.pixels());
    this.scene.add(light, new THREE.HemisphereLight(0xffffff, 0xdfe6f2, 1.6), ...makeFloor(bar),
                   this.core.group);
    try {
      this.renderer = new THREE.WebGLRenderer({canvas, antialias: true});
    } catch {
      this.renderer = null;  // no 3D on this computer: the texts and the name tags still work
    }
    this.watchThePointer();
    addEventListener("resize", () => this.resize());
    this.resize();
    requestAnimationFrame((now) => this.frame(now));
  }

  // --- Moving things ------------------------------------------------------------------------

  /** Call step(0 to 1) for some seconds. The promise is kept when it is over. */
  animate(seconds, step) {
    if (this.hurry) {
      step(1);
      return Promise.resolve();
    }
    return new Promise((done) => this.running.add({seconds, step, done, start: this.time}));
  }

  wait(seconds) {
    return this.animate(seconds, () => {});
  }

  /** Jump to the end of everything that is moving. */
  finish() {
    for (const one of [...this.running]) {
      this.running.delete(one);
      one.step(1);
      one.done();
    }
  }

  frame(now) {
    requestAnimationFrame((next) => this.frame(next));
    const passed = Math.min((now - (this.last ?? now)) / 1000, 0.1);
    this.last = now;
    this.time += passed;
    this.keepUp(passed);
    for (const one of [...this.running]) {
      const t = Math.min((this.time - one.start) / one.seconds, 1);
      one.step(smooth(t));
      if (t === 1) {
        this.running.delete(one);
        one.done();
      }
    }
    const viewer = this.controls.getAzimuthalAngle();
    for (const thing of [this.core, ...this.agents.values()]) {
      thing.update(this.time, passed, viewer, this.camera);
    }
    this.controls.update();
    const away = this.controls.getDistance();
    Object.assign(this.scene.fog, {near: away + 3, far: away + 57});
    this.renderer?.render(this.scene, this.camera);
    this.onFrame();
  }

  /** On a slow computer, draw fewer pixels: smooth is better than sharp. */
  keepUp(passed) {
    const isSlow = passed > 0.035 && document.hasFocus();  // a page in the background is always slow
    this.slowPictures = isSlow ? this.slowPictures + 1 : 0;
    if (this.slowPictures < 30 || this.sharpness === 1) return;
    this.sharpness = 1;
    this.resize();
  }

  // --- Agents -------------------------------------------------------------------------------

  /** Put an agent into the world. `side` is its direction from the middle, in degrees. */
  add(name, look, side, trust = null) {
    const agent = new Agent(look, side / 180 * Math.PI, this.bar, this.pixels());
    agent.setTrust(trust);
    this.agents.set(name, agent);
    this.scene.add(agent.group);
  }

  remove(name) {
    const agent = this.agents.get(name);
    if (!agent) return;
    this.agents.delete(name);
    this.scene.remove(agent.group);
    agent.swarm.dispose();
  }

  /** Show only these agents, or all of them. */
  show(names) {
    for (const [name, agent] of this.agents) agent.group.visible = !names || names.includes(name);
  }

  setTrust(name, trust) {
    this.agents.get(name)?.setTrust(trust);
  }

  /** Let an agent come closer, or push it away. */
  async moveTrust(name, before, after) {
    this.setTrust(name, before);
    const [from, to] = [before, after].map((trust) => distanceFor(trust, this.bar));
    await this.animate(1.8, (t) => this.agents.get(name)?.setTrust(mix(before, after, t), mix(from, to, t)));
  }

  /** A stopped agent falls to the floor and loses its colour. */
  setStopped(name, stopped) {
    if (this.agents.has(name)) this.agents.get(name).swarm.stopped = stopped;
  }

  /** Set the mood of one agent, and let the others rest. */
  mood(name, mood) {
    for (const agent of this.agents.values()) agent.swarm.mood = "idle";
    if (this.agents.has(name)) this.agents.get(name).swarm.mood = mood;
  }

  /** An agent puts on the looks of another one, or its mask comes off. */
  disguise(name, look = {pattern: "spikes", color: BAD}) {
    const {swarm} = this.agents.get(name);
    return swarm.become(look, (...args) => this.animate(...args));
  }

  // --- Messages -----------------------------------------------------------------------------

  place(name) {
    const inFront = (high, far) =>  // of the network, wherever the camera is
      new THREE.Vector3(0, high, far).applyAxisAngle(this.scene.up, this.controls.getAzimuthalAngle());
    if (name === YOU) return inFront(1, 15);
    if (name === PASS_MARK) return inFront(0, CIRCLE);
    return (this.agents.get(name) ?? this.core).group.position;
  }

  /** Let a message stream from one agent to another. `follow` is told where its head is. */
  async send(from, to, {color = ACCENT, traps = 0, seconds = 1.5, follow = () => {}} = {}) {
    const [start, end] = [this.place(from).clone(), this.place(to).clone()];
    const middle = start.clone().lerp(end, 0.5);
    middle.y += 1.3 + start.distanceTo(end) * 0.1;
    const path = new THREE.QuadraticBezierCurve3(start, middle, end);
    const stream = new Stream(path, color, traps, this.pixels());
    this.scene.add(stream.group);
    await this.animate(seconds, (t) => {
      stream.move(t);
      follow(t < 1 ? this.onScreen(path.getPoint(Math.min(1, t * 1.25))) : null);
    });
    this.scene.remove(stream.group);
    stream.dispose();
  }

  /** Light up green or red. The network does it for each message that it lets in or refuses. */
  flash(isGood, name = NETWORK) {
    const {halo} = this.agents.get(name) ?? this.core;
    halo.material.color.set(isGood ? GOOD : BAD);
    return this.animate(0.9, (t) => {
      halo.material.opacity = Math.sin(t * Math.PI) * 0.4;
      halo.scale.setScalar(1 + t * 0.6);
    });
  }

  /** Colour one segment around the network for each check of finished work. */
  async showChecks(results) {
    this.core.setChecks(results.length);
    for (const [n, passed] of results.entries()) {
      await this.wait(0.35);
      this.core.segments.children[n].material.color.set(passed ? GOOD : BAD);
    }
  }

  // --- The camera ---------------------------------------------------------------------------

  /** Fly to a view: how far away, from which side, and how high (both in radians). */
  look({at = [0, 1.2, 0], distance = 35, turn = 0, tilt = 0.54} = {}, seconds = 1.7) {
    const start = new THREE.Spherical().setFromVector3(
      this.camera.position.clone().sub(this.controls.target));
    const [target, goal] = [this.controls.target.clone(), new THREE.Vector3(...at)];
    const way = Math.atan2(Math.sin(turn - start.theta), Math.cos(turn - start.theta));
    const flight = this.flight = {};
    return this.animate(CALM ? 0.01 : seconds, (t) => {
      if (this.flight !== flight) return;  // somebody turned the camera by hand, or a new flight
      const now = new THREE.Spherical(mix(start.radius, distance * this.further, t),
                                      mix(start.phi, Math.PI / 2 - tilt, t), start.theta + way * t);
      this.controls.target.lerpVectors(target, goal, t);
      this.camera.position.setFromSpherical(now).add(this.controls.target);
    });
  }

  /** Fly close to one agent. The rest of the network stays in the background. */
  lookAt(name, distance = 15) {
    if (name === NETWORK) return this.look({at: [0, CORE_HEIGHT, 0], distance: distance + 2, tilt: 0.3});
    const {x, y, z} = this.place(name);
    const beside = Math.asin(Math.min(1, 3.8 / Math.hypot(x, z)));  // so that the network is not behind it
    return this.look({at: [x, y - 0.2, z], distance, tilt: 0.26, turn: Math.atan2(x, z) - Math.sign(x) * beside});
  }

  /** The page covers a part of the picture with texts. Glide into the middle of what is free. */
  setInset(inset) {
    const before = {...this.inset};
    this.animate(CALM ? 0.01 : 0.5, (t) => {
      for (const side in inset) this.inset[side] = mix(before[side], inset[side], t);
      this.aim();
    });
  }

  /** The height of the picture. The size of a point depends on it. */
  pixels() {
    return innerHeight * this.sharpness;
  }

  resize() {
    this.renderer?.setPixelRatio(this.sharpness);
    this.renderer?.setSize(innerWidth, innerHeight, false);
    for (const thing of [this.core, ...this.agents.values()]) thing.swarm.setPixels(this.pixels());
    this.aim();
  }

  /** Point the camera at the free part of the picture. If that is narrow, step back. */
  aim() {
    const [width, height] = [innerWidth, innerHeight];
    const {left, right, top, bottom} = this.inset;
    this.camera.aspect = width / height;
    this.camera.setViewOffset(width, height, (right - left) / 2, (bottom - top) / 2, width, height);
    this.camera.updateProjectionMatrix();
    const before = this.further;
    this.further = Math.max(1, 0.95 * height / (width - left - right), 0.68 * height / (height - top - bottom));
    const {target} = this.controls;
    this.controls.maxDistance = 80 * this.further;
    this.camera.position.sub(target).multiplyScalar(this.further / before).add(target);
  }

  /** Where a point of the world is on the screen, in pixels, or null if it is behind the viewer. */
  onScreen(point) {
    const seen = point.clone().project(this.camera);
    if (seen.z > 1) return null;
    return {x: (seen.x + 1) / 2 * innerWidth, y: (1 - seen.y) / 2 * innerHeight};
  }

  /** Where the name of something belongs: just above it, and how far away that is. */
  labelFor(name) {
    if (this.agents.get(name)?.group.visible === false) return null;
    const higher = {[NETWORK]: 2.7, [PASS_MARK]: 0}[name] ?? 2.1;
    const up = new THREE.Vector3().setFromMatrixColumn(this.camera.matrixWorld, 1);  // on the screen
    const place = this.place(name).clone().addScaledVector(up, higher);
    const spot = this.onScreen(place);
    return spot && {...spot, away: place.distanceTo(this.camera.position)};
  }

  // --- The pointer --------------------------------------------------------------------------

  /** Click on an agent to pick it. Pull one, and it returns to where its trust puts it. */
  watchThePointer() {
    const ray = new THREE.Raycaster();
    const aim = (event) => ray.setFromCamera(new THREE.Vector2(
      event.clientX / innerWidth * 2 - 1, 1 - event.clientY / innerHeight * 2), this.camera);
    const under = (event) => {
      aim(event);
      const away = (agent) => agent.group.position.distanceTo(this.camera.position);
      return [...this.agents]
        .filter(([, agent]) => agent.group.visible
          && ray.ray.distanceToPoint(agent.group.position) < agent.swarm.radius * 1.3)
        .sort(([, a], [, b]) => away(a) - away(b))[0]?.[0];
    };
    let held = null;
    this.canvas.addEventListener("pointerdown", (event) => {
      const name = under(event);
      if (!name) return;
      held = {name, x: event.clientX, y: event.clientY, moved: false};
      this.controls.enabled = false;
    }, {capture: true});  // before the camera controls see it
    addEventListener("pointermove", (event) => {
      if (!held) {
        if (event.target === this.canvas) this.canvas.style.cursor = under(event) ? "pointer" : "grab";
        return;
      }
      if (!held.moved) {
        if (Math.hypot(event.clientX - held.x, event.clientY - held.y) < 6) return;
        held.moved = true;
        this.onPull(held.name);
      }
      aim(event);
      const agent = this.agents.get(held.name);
      const level = new THREE.Plane(new THREE.Vector3(0, 1, 0), -agent.group.position.y);
      const point = ray.ray.intersectPlane(level, new THREE.Vector3());
      if (point) agent.pulled.copy(point.sub(agent.home).setY(0).clampLength(0, 9));
    });
    addEventListener("pointerup", () => {
      if (!held) return;
      const {name, moved} = held;
      held = null;
      this.controls.enabled = true;
      if (moved) this.letGo(name);
      else this.onPick(name);
    });
  }

  /** Nobody can give trust by hand: the agent swings back. */
  letGo(name) {
    const agent = this.agents.get(name);
    const from = agent.pulled.clone();
    this.animate(1.1, (t) => {
      agent.pulled.copy(from).multiplyScalar(Math.exp(-5 * t) * Math.cos(t * 11) * (1 - t));
    });
  }
}
