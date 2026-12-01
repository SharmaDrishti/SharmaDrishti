// Capture geometry and animation uniforms from the supplied upstream lilies.html.
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { runInNewContext } from 'node:vm';

const [input, output] = process.argv.slice(2);
const source = readFileSync(input, 'utf8').match(/<script>([\s\S]*?)<\/script>/)?.[1];
if (!source) throw new Error('Expected the original Lily HTML with an inline script.');

const buffers = [];
const uniforms = {};
let pendingFrame;
const noop = () => {};
const gl = new Proxy({
  POINTS: 0, LINES: 1,
  createBuffer: () => ({}),
  bufferData(_target, values) { buffers.push(values); },
  getShaderParameter: () => true,
  getUniformLocation: (_program, name) => name,
  uniform1f: (name, value) => { uniforms[name] = value; },
  uniformMatrix3fv: (name, _transpose, value) => { uniforms[name] = value; },
}, { get: (target, key) => target[key] ?? noop });
const canvas = { getContext: () => gl };
const environment = {
  document: { getElementById: () => canvas },
  innerWidth: 420, innerHeight: 343, window: { devicePixelRatio: 1 },
  performance: { now: () => 0 },
  addEventListener: noop,
  requestAnimationFrame: callback => { pendingFrame = callback; },
};

runInNewContext(source, environment, { filename: 'lilies.html' });
const frames = [];
for (let i = 0; i <= 144; i++) {
  pendingFrame(i * 50);
  frames.push({ t: uniforms.uT, rotation: uniforms.uR, hair: uniforms.uHair });
}

function saveGeometry(name, geometry) {
  geometry.forEach((values, i) => {
    writeFileSync(join(output, `${name}-${i}.bin`), Buffer.from(new Float32Array(values).buffer));
  });
}

saveGeometry('bouquet', buffers);
const blooms = runInNewContext(`
  function singleFlower(seed, lean) {
    PTS.length = HAIR.length = CONN.length = surfSamples.length = 0;
    _s = seed;
    addLily([0, 0, 0], [0.33 * lean, 0.11, 0.94], 1.12);
    return [PTS.slice(), HAIR.slice(), CONN.slice()];
  }
  [
    singleFlower(84328, -1),
    singleFlower(34818, 1),
  ];
`, environment);
blooms.forEach((geometry, i) => saveGeometry(`bloom-${i}`, geometry));
writeFileSync(join(output, 'motion.json'), JSON.stringify(frames));
