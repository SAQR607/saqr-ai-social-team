// Panels, backdrops, strips — shared surface primitives
import { C } from '../design/tokens.js';

export function bg(ctx) {
  ctx.fillStyle = C.bg;
  ctx.fillRect(0, 0, 1080, 1920);
  const g = ctx.createLinearGradient(0, 1920, 0, 760);
  g.addColorStop(0, 'rgba(10,18,36,0.6)');
  g.addColorStop(1, 'rgba(10,18,36,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 760, 1080, 1160);
}

export function rr(ctx, x, y, w, h, r) {
  const k = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + k, y);
  ctx.arcTo(x + w, y, x + w, y + h, k);
  ctx.arcTo(x + w, y + h, x, y + h, k);
  ctx.arcTo(x, y + h, x, y, k);
  ctx.arcTo(x, y, x + w, y, k);
  ctx.closePath();
}

// rounded surface; active = gold hairline + inner lift
export function panel(ctx, x, y, w, h, { r = 20, active = false, fill = C.panel, alpha = 1 } = {}) {
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  rr(ctx, x, y, w, h, r);
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.lineWidth = active ? 2 : 1;
  ctx.strokeStyle = active ? C.gold : C.line;
  ctx.stroke();
  if (active) {
    rr(ctx, x + 4, y + 4, w - 8, h - 8, Math.max(0, r - 4));
    ctx.fillStyle = C.panelHi;
    ctx.fill();
  }
  ctx.restore();
}

// panel header strip with bottom hairline
export function header(ctx, x, y, w, h) {
  ctx.save();
  ctx.strokeStyle = C.line;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(x + 1, y + h);
  ctx.lineTo(x + w - 1, y + h);
  ctx.stroke();
  ctx.restore();
}

// horizontal demonstration strip (S7)
export function strip(ctx, x, y, w, h, { alpha = 1, active = false } = {}) {
  panel(ctx, x, y, w, h, { r: 16, alpha, active: false });
  if (alpha > 0) {
    ctx.save();
    ctx.globalAlpha *= alpha;
    ctx.strokeStyle = active ? 'rgba(225,167,20,0.45)' : C.line;
    ctx.lineWidth = active ? 2 : 1;
    ctx.beginPath();
    ctx.moveTo(x + 24, y + h);
    ctx.lineTo(x + w - 24, y + h);
    ctx.stroke();
    ctx.restore();
  }
}

// small pill badge outline (label text comes from the type layer)
export function badge(ctx, x, y, w, h, { alpha = 1 } = {}) {
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  rr(ctx, x, y, w, h, h / 2);
  ctx.fillStyle = 'rgba(225,167,20,0.08)';
  ctx.fill();
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = C.gold;
  ctx.stroke();
  ctx.restore();
}

// vertical divider used between label/demo columns
export function divider(ctx, x, y0, y1, alpha = 1) {
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.strokeStyle = C.line;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(x, y0);
  ctx.lineTo(x, y1);
  ctx.stroke();
  ctx.restore();
}
