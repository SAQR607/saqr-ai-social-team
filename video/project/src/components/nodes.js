// Workflow nodes + connectors (the spine of S3/S6)
import { C } from '../design/tokens.js';
import { rr, panel } from './panels.js';
import { clamp } from '../animation/ease.js';

// workflow node box; active lights the border gold and lifts the interior
export function node(ctx, x, y, w, h, { active = 0, alpha = 1 } = {}) {
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  rr(ctx, x, y, w, h, 16);
  ctx.fillStyle = active > 0.5 ? C.panelHi : C.panel;
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = active > 0 ? blend(C.line, C.gold, clamp(active)) : C.line;
  ctx.stroke();
  ctx.restore();
}

function blend(a, b, p) {
  // both used as rgba/hex — for our two constants parse hex only
  const pa = hex(a), pb = hex(b);
  const m = (i) => Math.round(pa[i] + (pb[i] - pa[i]) * p);
  return `rgb(${m(0)},${m(1)},${m(2)})`;
}
function hex(h) {
  const s = h.replace('#', '');
  return [parseInt(s.slice(0, 2), 16), parseInt(s.slice(2, 4), 16), parseInt(s.slice(4, 6), 16)];
}

// straight connector drawn from (x0,y0)→(x1,y1) with progress 0..1;
// pulse: 0..1 position of a gold light running along it (after draw)
export function link(ctx, x0, y0, x1, y1, { progress = 1, active = false, pulse = -1, width = 2, alpha = 1 } = {}) {
  if (progress <= 0 || alpha <= 0) return;
  const p = clamp(progress);
  const xe = x0 + (x1 - x0) * p, ye = y0 + (y1 - y0) * p;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.lineWidth = width;
  ctx.lineCap = 'round';
  ctx.strokeStyle = active ? C.gold : C.line;
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(xe, ye);
  ctx.stroke();
  if (pulse >= 0 && pulse <= 1 && p >= 1) {
    const L = Math.hypot(x1 - x0, y1 - y0);
    const head = pulse * L, tail = Math.max(0, head - 70);
    const g = ctx.createLinearGradient(
      x0 + (x1 - x0) * (tail / L), y0 + (y1 - y0) * (tail / L),
      x0 + (x1 - x0) * (head / L), y0 + (y1 - y0) * (head / L));
    g.addColorStop(0, 'rgba(244,189,57,0)');
    g.addColorStop(1, 'rgba(244,189,57,0.95)');
    ctx.strokeStyle = g;
    ctx.lineWidth = width + 1;
    ctx.beginPath();
    ctx.moveTo(x0 + (x1 - x0) * (tail / L), y0 + (y1 - y0) * (tail / L));
    ctx.lineTo(x0 + (x1 - x0) * (head / L), y0 + (y1 - y0) * (head / L));
    ctx.stroke();
  }
  ctx.restore();
}

// broken stub connector (S1 dead end): dashed line that stops short
export function stub(ctx, x0, y0, x1, y1, { alpha = 1, broken = false } = {}) {
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.setLineDash(broken ? [10, 14] : []);
  ctx.strokeStyle = C.line;
  ctx.lineWidth = 2;
  ctx.lineCap = 'round';
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(x1, y1);
  ctx.stroke();
  ctx.restore();
}

// pulse dot traveling a link
export function dot(ctx, x, y, { r = 7, alpha = 1, color = C.goldHi } = {}) {
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

export { panel };
