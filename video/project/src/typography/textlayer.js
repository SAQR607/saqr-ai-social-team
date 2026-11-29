// DOM typography layer — all important text lives here, never in canvas
import { ROLES, COLORS } from '../design/tokens.js';
import { clamp, easeOut } from '../animation/ease.js';

export function buildTypeLayer(M) {
  const host = document.getElementById('type');
  const els = new Map();
  for (const e of M.texts) {
    const R = ROLES[e.role];
    const d = document.createElement('div');
    d.className = 't' + (e.runs.every(r => r.l) ? ' ltr' : '');
    Object.assign(d.style, {
      left: e.box[0] + 'px',
      top: e.box[1] + 'px',
      width: e.box[2] - e.box[0] + 'px',
      height: e.box[3] - e.box[1] + 'px',
      fontSize: e.size + 'px',
      fontWeight: String(R.weight),
      lineHeight: String(e.lh ?? R.lh),
      letterSpacing: ((e.ls ?? R.ls) * e.size).toFixed(2) + 'px',
      fontFamily: `${R.css}, sans-serif`,
      justifyContent: e.align === 'start' ? 'flex-start' : e.align === 'end' ? 'flex-end' : 'center',
      textAlign: e.align === 'start' ? 'left' : e.align === 'end' ? 'right' : 'center',
      whiteSpace: e.pre ? 'pre' : 'pre-wrap' // wrap legality is decided by box capacity; fit_check counts lines
    });
    for (const r of e.runs) {
      const s = document.createElement('span');
      if (r.l) s.className = 'ltr';
      s.textContent = r.s;
      if (r.gold) s.style.color = COLORS.gold;
      d.appendChild(s);
    }
    host.appendChild(d);
    d.dataset.id = e.id; // tests/fit_check.mjs measures real text boxes against the manifest
    els.set(e.id, d);
  }

  // t = global seconds; alphaAt(t, sceneId) = crossfade alpha; sceneOf = scene record for an id
  function update(t, alphaAt, sceneOf) {
    for (const e of M.texts) {
      const el = els.get(e.id);
      let op = 0, rise = 1;
      if (t >= e.in && t < e.out) {
        rise = easeOut(clamp((t - e.in) / 0.35));
        const fall = 1 - easeOut(clamp((t - (e.out - 0.3)) / 0.3));
        op = rise * fall * alphaAt(t, sceneOf(e.scene));
      }
      el.style.opacity = op.toFixed(3);
      if (op > 0.001) {
        el.style.transform = `translateY(${((1 - rise) * 18).toFixed(1)}px)`;
        if (e.tw) { // typewriter: clip reveals LTR; TEXTS still reports the full block from `in`
          const p = clamp((t - e.in) / 0.8);
          el.style.clipPath = p >= 1 ? 'none' : `inset(0 ${((1 - p) * 100).toFixed(1)}% 0 0)`;
        }
        let col; // hand-off label: gold inside its window, muted outside (S5/S7)
        if (e.goldWindows) {
          col = e.goldWindows.some(([a, b]) => t >= a && t < b) ? COLORS.gold : COLORS.muted;
        } else {
          col = COLORS[e.color] || COLORS.text;
        }
        el.style.color = col;
      }
    }
  }
  return { update };
}
