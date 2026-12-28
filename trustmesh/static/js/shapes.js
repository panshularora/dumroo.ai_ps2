// What the 3D world is made of: agents, the network in the middle, messages and the floor.
import * as THREE from "three";
import { Swarm } from "./swarm.js";

export const [HEIGHT, CORE_HEIGHT] = [1.6, 2.7];  // of the agents and of the network, above the floor
export const CIRCLE = 8.2;                        // how far from the middle the pass mark is
export const INK = 0x0b1b33;
export const [GOOD, BAD, ACCENT, QUIET] = [0x0f9d6b, 0xe0193f, 0x3a2be0, 0xd5dce6];

const SEED_TRUST = 0.55;  // where to draw an agent that is trusted from the start

export const mix = (a, b, t) => a + (b - a) * t;

/** How far from the middle an agent stands. At the pass mark there is a gap, so that one can see
 *  on which side of the circle it is. */
export const distanceFor = (trust, bar) =>
  trust < bar ? mix(11.8, 10, trust / bar) : mix(6.8, 2.4, (trust - bar) / (1 - bar));

const see = (color, more) => new THREE.MeshBasicMaterial({color, side: THREE.DoubleSide, ...more});

/** One agent: its swarm, the ring that shows its trust, and its place above the floor. */
export class Agent {
  constructor(look, side, bar, pixels) {
    this.side = side;  // its direction from the middle
    this.bar = bar;
    this.group = new THREE.Group();
    this.home = new THREE.Vector3();
    this.pulled = new THREE.Vector3();  // how far somebody has pulled it away from home
    this.swarm = new Swarm(look, pixels);
    const size = look.radius ?? 1.2;

    this.gauge = new THREE.Group();  // always turned to the viewer
    this.arc = new THREE.Mesh(new THREE.RingGeometry(size * 1.33, size * 1.43, 120, 1), see(look.color));
    const full = new THREE.Mesh(new THREE.RingGeometry(size * 1.36, size * 1.4, 120, 1), see(QUIET));
    for (const ring of [full, this.arc]) {
      ring.rotation.z = Math.PI / 2;  // start at the top
      ring.scale.y = -1;              // and go clockwise
    }
    const mark = new THREE.Mesh(new THREE.PlaneGeometry(0.05, size * 0.2), see(INK));
    const angle = Math.PI / 2 - bar * Math.PI * 2;
    mark.position.set(Math.cos(angle) * size * 1.38, Math.sin(angle) * size * 1.38, 0.01);
    mark.rotation.z = angle - Math.PI / 2;
    this.gauge.add(full, this.arc, mark);

    this.halo = makeHalo(size);
    this.shadow = makeShadow(size * 1.5);
    this.link = new Link(look.color, pixels);
    this.stem = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(0, 1, 0)]),
      new THREE.LineBasicMaterial({color: 0xc3ccd9}));
    this.group.add(this.swarm.group, this.gauge, this.halo, this.shadow, this.stem, this.link.group);
  }

  /** Trust decides how far an agent is from the middle. Without a number it is a seed. */
  setTrust(trust, far = distanceFor(trust ?? SEED_TRUST, this.bar)) {
    this.trust = trust;
    this.home.set(Math.cos(this.side) * far, HEIGHT, Math.sin(this.side) * far);
    this.gauge.visible = trust !== null;
    this.arc.geometry.setDrawRange(0, Math.round((trust ?? 0) * 120) * 6);
  }

  update(time, passed, viewer, camera) {
    this.group.position.copy(this.home).add(this.pulled);
    this.group.position.y += Math.sin(time * 0.9 + this.side * 5) * 0.16;
    const {y} = this.group.position;
    this.shadow.position.y = 0.02 - y;
    this.stem.position.y = -y;
    this.stem.scale.y = y - this.swarm.radius * 1.1;
    this.gauge.quaternion.copy(camera.quaternion);
    this.swarm.update(time, passed, viewer, camera, y);
    this.link.update(time, this.group.position);
    this.link.dots.visible = !this.swarm.stopped;  // whoever is stopped has nothing to say
  }
}

/** The thin line between an agent and the network, with a few points that never stop moving. */
class Link {
  constructor(color, pixels) {
    this.group = new THREE.Group();
    const ends = Array.from({length: 25}, () => new THREE.Vector3());
    this.line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(ends),
                               new THREE.LineBasicMaterial({color: 0xd3dae5}));
    this.line.frustumCulled = false;
    this.dots = cloud(16, color, pixels * 0.0036);
    this.group.add(this.line, this.dots);
  }

  /** The link belongs to the agent, so the network is at minus its position. */
  update(time, {x, y, z}) {
    const put = (points, n, t) => points.setXYZ(
      n, -x * t, (CORE_HEIGHT - y) * t + Math.sin(t * Math.PI) * 0.7, -z * t);
    const [line, dots] = [this.line, this.dots].map((part) => part.geometry.attributes.position);
    for (let n = 0; n < line.count; n++) put(line, n, n / (line.count - 1));
    for (let n = 0; n < dots.count; n++) {
      const t = (n / dots.count + time * 0.05) % 1;
      put(dots, n, n % 2 ? t : 1 - t);  // half of them go each way
    }
    line.needsUpdate = dots.needsUpdate = true;
  }
}

/** The network in the middle. It passes on every message, and it checks all work. */
export class Core {
  constructor(pixels) {
    this.group = new THREE.Group();
    this.group.position.set(0, CORE_HEIGHT, 0);
    this.swarm = new Swarm({pattern: "lattice", color: INK, radius: 1.75}, pixels);
    this.halo = makeHalo(1.5);
    this.segments = new THREE.Group();  // one for each check, always turned to the viewer
    const shadow = makeShadow(2.6);
    shadow.position.y = 0.02 - CORE_HEIGHT;
    this.group.add(this.swarm.group, this.halo, this.segments, shadow);
  }

  /** Draw a ring of grey segments around the network, one for each check. */
  setChecks(count) {
    this.segments.clear();
    const wide = Math.PI * 2 / count;
    for (let n = 0; n < count; n++) {
      const start = Math.PI / 2 - (n + 1) * wide + 0.04;
      const shape = new THREE.RingGeometry(2.15, 2.38, 32, 1, start, wide - 0.08);
      this.segments.add(new THREE.Mesh(shape, see(QUIET)));
    }
  }

  update(time, passed, viewer, camera) {
    this.swarm.update(time, passed, viewer, camera, CORE_HEIGHT);
    this.segments.quaternion.copy(camera.quaternion);
  }
}

/** A message: a small swarm that follows a path. Traps travel in it as a few large red points. */
export class Stream {
  constructor(path, color, traps, pixels) {
    this.path = path.getSpacedPoints(80);
    this.group = new THREE.Group();
    this.group.add(cloud(150, color, pixels * 0.0034));
    if (traps) this.group.add(cloud(traps, BAD, pixels * 0.011));
    this.move(0);
  }

  move(t) {
    for (const points of this.group.children) {
      const {position} = points.geometry.attributes;
      for (let n = 0; n < position.count; n++) {
        const own = Math.min(1, Math.max(0, t * 1.4 - (n + 0.5) / position.count * 0.4));
        const at = own * (this.path.length - 1);
        const [a, b] = [this.path[Math.floor(at)], this.path[Math.ceil(at)]];
        const wide = Math.sin(own * Math.PI) * 0.34;
        position.setXYZ(n, mix(a.x, b.x, at % 1) + Math.sin(n * 12.9) * wide,
                        mix(a.y, b.y, at % 1) + Math.sin(n * 78.2) * wide,
                        mix(a.z, b.z, at % 1) + Math.sin(n * 37.7) * wide);
      }
      position.needsUpdate = true;
    }
  }

  dispose() {
    for (const points of this.group.children) {
      points.geometry.dispose();
      points.material.dispose();
    }
  }
}

/** Round points of one colour. Somebody else says where they are. */
function cloud(count, color, size) {
  const shape = new THREE.BufferGeometry().setAttribute(
    "position", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  const points = new THREE.Points(shape, new THREE.PointsMaterial(
    {color, size, sizeAttenuation: false, map: DOT, alphaTest: 0.5, transparent: true}));
  points.frustumCulled = false;
  return points;
}

/** Circles around the middle, one for each tenth of trust, and the blue circle at the pass mark. */
export function makeFloor(bar) {
  const lay = (shape, color, y) => {
    const mesh = new THREE.Mesh(shape.rotateX(-Math.PI / 2), see(color));
    mesh.position.y = y;
    return mesh;
  };
  const circle = (far, wide, color, y) =>
    lay(new THREE.RingGeometry(far - wide / 2, far + wide / 2, 160), color, y);
  const tenths = Array.from({length: 10}, (_, n) => circle(distanceFor(n / 10, bar), 0.03, 0xdde3ec, 0.006));
  return [lay(new THREE.CircleGeometry(CIRCLE, 128), 0xf9f8ff, 0), circle(CIRCLE, 0.08, ACCENT, 0.012),
          ...tenths];
}

/** Paint a small square picture. */
function paint(size, draw) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  draw(canvas.getContext("2d"));
  return new THREE.CanvasTexture(canvas);
}

const DOT = paint(32, (pen) => {
  pen.fillStyle = "white";
  pen.arc(16, 16, 15, 0, Math.PI * 2);
  pen.fill();
});

const SHADOW = paint(128, (pen) => {
  const soft = pen.createRadialGradient(64, 64, 0, 64, 64, 64);
  soft.addColorStop(0, "rgba(11, 27, 51, .2)");
  soft.addColorStop(1, "rgba(11, 27, 51, 0)");
  pen.fillStyle = soft;
  pen.fillRect(0, 0, 128, 128);
});

/** A ball that nobody sees until it flashes. */
function makeHalo(size) {
  return new THREE.Mesh(new THREE.SphereGeometry(size, 48, 32),
                        see(INK, {transparent: true, opacity: 0, depthWrite: false}));
}

function makeShadow(size) {
  const shape = new THREE.PlaneGeometry(size * 2, size * 2).rotateX(-Math.PI / 2);
  return new THREE.Mesh(shape, new THREE.MeshBasicMaterial(
    {map: SHADOW, transparent: true, depthWrite: false}));
}
