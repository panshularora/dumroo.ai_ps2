// One agent, drawn as a swarm of points around a nucleus.
//
// Each kind of work has its own pattern, so agents that do the same work look alike. The swarm
// shows what the agent is doing: it turns faster while it works, and falls to the floor when a
// person stops it.
import * as THREE from "three";

const POINTS = 1700;
const GREY = new THREE.Color(0xb4bdca);

// How the swarm behaves in each mood: turns per second, how far the points spread, the pulse.
const MOODS = {
  idle: {spin: 0.12, spread: 0, pulse: 0.04},
  talk: {spin: 0.35, spread: 0.05, pulse: 0.16},
  work: {spin: 1.5, spread: 0.14, pulse: 0.22},
  proud: {spin: 0.5, spread: 0.2, pulse: 0.1},
  caught: {spin: 0.1, spread: 0.55, pulse: 0.02},
};

const GOLDEN = Math.PI * (3 - Math.sqrt(5));  // turning by this angle never repeats a place

/** A point on a ball with radius 1, given its height and its angle. */
function around(height, angle, wide = Math.sqrt(1 - height * height)) {
  return [Math.cos(angle) * wide, height, Math.sin(angle) * wide];
}

const ball = (n, count) => around(1 - (n + 0.5) / count * 2, n * GOLDEN);

// Every pattern puts point number n of `count` somewhere on a ball with radius 1.
const PATTERNS = {
  /** The Lead: complete and even. */
  whole: ball,

  /** A detector: an eye. Rings around a pupil. */
  eye(n, count) {
    const ring = Math.floor(Math.acos(1 - (n + 0.5) / count * 2) / Math.PI * 16);
    const tilt = ((ring === 4 ? 5 : ring) + 0.5) / 16 * Math.PI;
    const wide = Math.sin(tilt);
    return [Math.cos(n * GOLDEN) * wide, Math.sin(n * GOLDEN) * wide, Math.cos(tilt)];
  },

  /** A writer: lines of text, with gaps between the words. */
  text(n) {
    const line = n % 14;
    const word = 0.6 + (line * 7 % 5) * 0.13;
    const angle = n * GOLDEN % (Math.PI * 2);
    return around(0.95 - line / 13 * 1.9, angle - angle % word + angle % word * 0.7);
  },

  /** An archive: flat plates on top of each other. */
  plates(n, count) {
    const height = 0.88 - n % 7 / 6 * 1.76;
    return around(height, n * GOLDEN, Math.sqrt((1 - height * height) * (n + 0.5) / count));
  },

  /** A bad agent without its mask: spikes in all directions. */
  spikes(n, count) {
    const far = n % 7 === 0 ? 1.1 + n * 37 % 60 / 100 : 0.72 + n * 13 % 20 / 100;
    return ball(n, count).map((value) => value * far);
  },

  /** The network: straight lines between twelve corners. */
  lattice(n, count) {
    const [a, b] = lattice.edges[n % lattice.edges.length];
    const t = Math.floor(n / lattice.edges.length) / Math.floor(count / lattice.edges.length);
    return [0, 1, 2].map((axis) => lattice.corners[a][axis] * (1 - t) + lattice.corners[b][axis] * t);
  },
};

const lattice = (() => {
  const points = new THREE.IcosahedronGeometry(1).attributes.position;
  const corners = [];
  for (let i = 0; i < points.count; i++) {
    const corner = [points.getX(i), points.getY(i), points.getZ(i)];
    const known = corners.some((c) => Math.hypot(...c.map((v, axis) => v - corner[axis])) < 0.01);
    if (!known) corners.push(corner);
  }
  const edges = [];
  corners.forEach((a, i) => corners.forEach((b, j) => {
    if (i < j && Math.hypot(...a.map((v, axis) => v - b[axis])) < 1.2) edges.push([i, j]);
  }));
  return {corners, edges};
})();

const VERTEX = `
  uniform float time, angle, change, spread, pulse, fall, floorAt, size, cover, faces;
  attribute vec3 goal;
  attribute float chance;  // a number between 0 and 1 that belongs to this point
  varying float nearness;
  void main() {
    vec3 p = mix(position, goal, smoothstep(chance * 0.5, chance * 0.5 + 0.5, change));
    float c = cos(angle), s = sin(angle);
    if (faces > 0.5) p.xy = mat2(c, -s, s, c) * p.xy;  // an eye turns like a lens
    else p.xz = mat2(c, -s, s, c) * p.xz;
    p *= 1.0 + pulse * sin(time * 4.0 + p.y * 4.0 + chance * 2.0) * 0.5;
    vec3 out1 = normalize(p + vec3(sin(chance * 911.0), cos(chance * 477.0), sin(chance * 1303.0)) * 0.5);
    p += out1 * spread * (0.2 + chance * 1.6) * (0.8 + 0.2 * sin(time * 3.0 + chance * 30.0));
    float down = smoothstep(chance * 0.6, chance * 0.6 + 0.4, fall);
    p = mix(p, vec3(p.x * 1.35 + out1.x * 0.3, floorAt, p.z * 1.35 + out1.z * 0.3), down * down);
    vec4 seen = modelViewMatrix * vec4(p, 1.0);
    nearness = seen.z - (modelViewMatrix * vec4(0.0, 0.0, 0.0, 1.0)).z;
    gl_PointSize = chance > cover ? 0.0 : size * (0.75 + chance * 0.5) / -seen.z;
    gl_Position = projectionMatrix * seen;
  }`;

const FRAGMENT = `
  uniform vec3 color;
  varying float nearness;
  void main() {
    float edge = length(gl_PointCoord - 0.5);
    float cover = 1.0 - smoothstep(0.42, 0.5, edge);
    if (cover < 0.05) discard;
    float front = smoothstep(-1.1, 0.8, nearness);  // the far side fades into the white
    gl_FragColor = vec4(mix(vec3(1.0), color, 0.16 + 0.84 * front), cover);
    #include <colorspace_fragment>
  }`;

export class Swarm {
  /** `cover` is the part of the points that is there: a lazy agent has holes. */
  constructor({pattern, color, radius = 1.2, cover = 1}, pixels) {
    this.group = new THREE.Group();
    this.mood = "idle";
    this.stopped = false;
    this.color = new THREE.Color(color);
    this.now = {...MOODS.idle};
    this.angle = Math.random() * 6;

    const count = Math.round(POINTS * (radius > 1 ? 1 : 0.35));
    const shape = new THREE.BufferGeometry();
    shape.setAttribute("position", new THREE.Float32BufferAttribute(positions(pattern, count), 3));
    shape.setAttribute("goal", new THREE.Float32BufferAttribute(positions(pattern, count), 3));
    shape.setAttribute("chance", new THREE.Float32BufferAttribute(
      Array.from({length: count}, (_, n) => (n * 0.754878) % 1), 1));  // spread evenly
    const start = (value) => ({value});
    this.uniforms = {time: start(0), angle: start(0), change: start(0), spread: start(0),
                     pulse: start(0), floorAt: start(-2), size: start(1),
                     fall: start(1),  // everybody rises from the floor at the start
                     cover: start(cover), faces: start(pattern === "eye" ? 1 : 0),
                     color: start(this.color.clone())};
    this.points = new THREE.Points(shape, new THREE.ShaderMaterial(
      {uniforms: this.uniforms, vertexShader: VERTEX, fragmentShader: FRAGMENT,
       transparent: true, alphaToCoverage: true}));
    this.points.scale.setScalar(radius);
    this.points.frustumCulled = false;  // points that fall leave the ball
    this.nucleus = new THREE.Mesh(
      new THREE.SphereGeometry(radius * 0.27, 32, 24),
      new THREE.MeshStandardMaterial({color, roughness: 0.35}));
    this.group.add(this.points, this.nucleus);
    this.setPixels(pixels);
    this.radius = radius;
  }

  /** Points have a size in pixels, so they depend on the height of the picture. */
  setPixels(pixels) {
    this.uniforms.size.value = pixels * 0.078;
  }

  /** Take on another pattern and another colour, as when a mask goes on or comes off. */
  become({pattern, color}, animate) {
    const {position, goal} = this.points.geometry.attributes;
    position.array.set(goal.array);
    goal.array.set(positions(pattern, goal.count));
    position.needsUpdate = goal.needsUpdate = true;
    this.color = new THREE.Color(color);  // update() blends it in
    return animate(1.2, (t) => { this.uniforms.change.value = t; });
  }

  update(time, passed, viewer, camera, height) {
    const goal = MOODS[this.mood];
    const pull = Math.min(1, passed * 4);
    for (const name of ["spin", "spread", "pulse"]) {
      this.now[name] += (goal[name] - this.now[name]) * pull;
    }
    this.angle += this.now.spin * passed * (this.stopped ? 0 : 1);
    const {uniforms} = this;
    uniforms.time.value = time;
    uniforms.angle.value = this.angle;
    uniforms.spread.value = this.now.spread;
    uniforms.pulse.value = this.now.pulse;
    uniforms.fall.value += ((this.stopped ? 1 : 0) - uniforms.fall.value) * Math.min(1, passed * 2.2);
    uniforms.floorAt.value = (0.04 - height) / this.radius;
    uniforms.color.value.lerp(this.stopped ? GREY : this.color, pull);
    this.nucleus.material.color.copy(uniforms.color.value);
    const beat = 1 + this.now.pulse * Math.sin(time * 6);
    this.nucleus.scale.setScalar(beat);
    this.points.quaternion.setFromAxisAngle(this.points.up, viewer);
    if (uniforms.faces.value) {  // an eye looks at you, until it falls to the floor
      this.points.quaternion.slerp(camera.quaternion, 1 - uniforms.fall.value);
    }
  }

  dispose() {
    for (const thing of [this.points, this.nucleus]) {
      thing.geometry.dispose();
      thing.material.dispose();
    }
  }
}

function positions(pattern, count) {
  return Array.from({length: count}, (_, n) => PATTERNS[pattern](n, count)).flat();
}
