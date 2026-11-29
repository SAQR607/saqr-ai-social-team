// Whiteboard draw-on strokes: a path reveals progressively as if hand-drawn.
// Deterministic only - no randomness, so every render frame is identical.
import { clamp } from '../animation/ease.js';

function polyLen(pts) {
  let L = 0;
  for (let i = 2; i < pts.length; i += 2) L += Math.hypot(pts[i] - pts[i - 2], pts[i + 1] - pts[i - 1]);
  return L;
}

export function poly(ctx, pts, p, { width = 5, color = '#EEF2F6', alpha = 1 } = {}) {
  p = clamp(p);
  if (p <= 0 || pts.length < 4) return;
  const L = polyLen(pts);
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.lineWidth = width;
  ctx.strokeStyle = color;
  ctx.beginPath();
  ctx.moveTo(pts[0], pts[1]);
  for (let i = 2; i < pts.length; i += 2) ctx.lineTo(pts[i], pts[i + 1]);
  if (p < 1) { ctx.setLineDash([L, L]); ctx.lineDashOffset = L * (1 - p); }
  ctx.stroke();
  ctx.restore();
}

// rounded-rect perimeter as a sampled polyline (corner arcs included)
export function rrectPts(x, y, w, h, r) {
  const pts = [];
  const steps = Math.max(6, Math.round(r * 1.4));
  const arc = (cx, cy, a0, a1) => {
    for (let i = 0; i <= steps; i++) {
      const a = a0 + (a1 - a0) * (i / steps);
      pts.push(cx + r * Math.cos(a), cy + r * Math.sin(a));
    }
  };
  pts.push(x + r, y, x + w - r, y);
  arc(x + w - r, y + r, -Math.PI / 2, 0);
  pts.push(x + w, y + h - r);
  arc(x + w - r, y + h - r, 0, Math.PI / 2);
  pts.push(x + r, y + h);
  arc(x + r, y + h - r, Math.PI / 2, Math.PI);
  pts.push(x, y + r);
  arc(x + r, y + r, Math.PI, Math.PI * 1.5);
  pts.push(x + r, y);
  return pts;
}

export function circPts(cx, cy, r, n = 56) {
  const pts = [];
  for (let i = 0; i <= n; i++) {
    const a = (i / n) * Math.PI * 2;
    pts.push(cx + r * Math.cos(a), cy + r * Math.sin(a));
  }
  return pts;
}

export function rrect(ctx, x, y, w, h, r, p, o) { poly(ctx, rrectPts(x, y, w, h, r), p, o); }
export function circ(ctx, cx, cy, r, p, o) { poly(ctx, circPts(cx, cy, r), p, o); }
