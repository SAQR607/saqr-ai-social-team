// Boot + deterministic render contract: window.READY / DUR / render(t) / TEXTS(t)
import { buildTypeLayer } from './typography/textlayer.js';

const XF = 0.2; // scene cross-dissolve, matches manifest.crossfade
const M = await (await fetch(new URL('./manifest.json', import.meta.url))).json();
if (M.crossfade !== XF) throw new Error('crossfade mismatch between main.js and manifest.json');

// — font gate: every face must load before READY (Arabic shaping + Latin runs) —
const SAMPLE_AR = 'بتجرّب أدوات AI ومش عارف تعمل بيها إيه بعد كده؟';
const SAMPLE_EN = 'FROM USER TO BUILDER 123 AUTOMATION';
await Promise.all([
  document.fonts.load('400 100px "IBM Plex Sans Arabic"', SAMPLE_AR),
  document.fonts.load('600 100px "IBM Plex Sans Arabic"', SAMPLE_AR),
  document.fonts.load('700 100px "IBM Plex Sans Arabic"', SAMPLE_AR),
  document.fonts.load('700 60px Inter', SAMPLE_EN),
  document.fonts.load('800 60px Inter', SAMPLE_EN),
  document.fonts.load('600 40px "IBM Plex Mono"', SAMPLE_EN)
]);
await document.fonts.ready;

// — scenes: independent modules, selected by manifest `module` (built by scripts/build_film.py) —
const MODULES = new Set(['hook', 'flow', 'cards', 'outro']);
const scenes = [];
for (const s of M.scenes) {
  if (!MODULES.has(s.module)) throw new Error(`scene ${s.id}: unknown layout module ${s.module}`);
  const mod = await import(`./scenes/${s.module}.js`);
  if (typeof mod.draw !== 'function') throw new Error(`scene ${s.id}: no draw()`);
  scenes.push({ ...s, draw: mod.draw });
}
const sceneOf = id => scenes.find(s => s.id === id);

// — type layer —
const type = buildTypeLayer(M);

// — canvas —
const canvas = document.getElementById('c');
const ctx = canvas.getContext('2d', { alpha: true });
const stage = document.getElementById('stage');

function alphaAt(t, sc) {
  let a = 1;
  if (sc.t0 > 0 && t < sc.t0) a = Math.min(a, Math.max(0, (t - (sc.t0 - XF)) / XF));
  if (sc.t1 < M.dur && t >= sc.t1 - XF) a = Math.min(a, Math.max(0, (sc.t1 - t) / XF));
  return a;
}

// stage scaling: fit the 1080-wide stage into the viewport (no per-film camera moves)
const pushAt = () => 1;

function renderGlobal(t) {
  t = Math.max(0, Math.min(M.dur - 1e-9, +t || 0));
  const bx = window.innerWidth / M.width, push = pushAt(t);
  // #stage's transform-origin is 0 0, so the translate keeps the pushed scale centered on the frame
  stage.style.transform =
    `translate(${(bx * (M.width / 2) * (1 - push)).toFixed(3)}px,${(bx * (M.height / 2) * (1 - push)).toFixed(3)}px)` +
    ` scale(${(bx * push).toFixed(6)})`;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, M.width, M.height);
  for (const sc of scenes) {
    if (t < sc.t0 - XF - 1e-9 || t > sc.t1 + 1e-9) continue;
    const a = alphaAt(t, sc);
    if (a <= 0) continue;
    ctx.save();
    ctx.globalAlpha = a;
    sc.draw(ctx, t, sc);
    ctx.restore();
  }
  type.update(t, alphaAt, sceneOf);
}

function textsGlobal(t) {
  const push = pushAt(t), cx = M.width / 2, cy = M.height / 2;
  const out = [];
  for (const e of M.texts) {
    if (t >= e.in && t < e.out) {
      const [x0, y0, x1, y1] = e.box;
      out.push({
        id: e.id, text: e.text,
        x0: cx + (x0 - cx) * push, y0: cy + (y0 - cy) * push,
        x1: cx + (x1 - cx) * push, y1: cy + (y1 - cy) * push
      });
    }
  }
  return out;
}

// — optional per-scene window: ?scene=N renders only that segment (CI segmented render) —
const only = new URLSearchParams(location.search).get('scene');
if (only) {
  const sc = sceneOf(+only);
  if (!sc) throw new Error(`unknown scene ${only}`);
  const start = Math.max(0, sc.t0 - XF);
  window.DUR = sc.t1 - start;
  window.render = lt => renderGlobal(lt + start);
  window.TEXTS = lt => textsGlobal(lt + start);
} else {
  window.DUR = M.dur;
  window.render = renderGlobal;
  window.TEXTS = textsGlobal;
}

window.render(0);
window.READY = true;
