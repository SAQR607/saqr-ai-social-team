// The protagonist: a digital task card, shared by S1–S3 (and echoed later)
import { C } from '../design/tokens.js';
import { rr } from './panels.js';

export function taskCard(ctx, x, y, { w = 560, h = 240, alpha = 1, active = true, dup = 0, tilt = 0, scale = 1, stall = 0 } = {}) {
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.translate(x + w / 2, y + h / 2);
  ctx.rotate(tilt);
  ctx.scale(scale, scale);
  ctx.translate(-w / 2, -h / 2);

  // duplicate ghosts behind (stacked copies from manual repetition)
  for (let i = dup; i > 0; i--) {
    ctx.save();
    ctx.globalAlpha = alpha * (0.16 + 0.05 * (dup - i));
    rr(ctx, i * 14, -i * 14, w, h, 20);
    ctx.fillStyle = C.panel;
    ctx.fill();
    ctx.strokeStyle = C.line;
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.restore();
  }

  rr(ctx, 0, 0, w, h, 20);
  ctx.fillStyle = C.panelHi;
  ctx.fill();
  ctx.lineWidth = active ? 2 : 1;
  ctx.strokeStyle = active ? C.gold : C.line;
  ctx.stroke();

  // gold signal edge (left edge = origin side)
  ctx.fillStyle = active ? C.gold : C.lineSolid;
  rr(ctx, 0, 0, 8, h, 4);
  ctx.fill();

  // mono caret + cursor bar (drawn as shapes, not text)
  const cx = 44, cy = h / 2;
  ctx.strokeStyle = active ? C.goldHi : C.muted;
  ctx.lineWidth = 6;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(cx - 4, cy - 16);
  ctx.lineTo(cx + 10, cy);
  ctx.lineTo(cx - 4, cy + 16);
  ctx.stroke();
  const blink = stall > 0.5 ? (Math.floor(stall * 4) % 2 === 0 ? 1 : 0.25) : 1;
  ctx.save();
  ctx.globalAlpha = alpha * blink;
  ctx.fillStyle = C.text;
  ctx.fillRect(cx + 22, cy - 16, 26, 32);
  ctx.restore();

  // content bars (abstract rows — no words on the card)
  ctx.fillStyle = 'rgba(107,125,156,0.55)';
  rr(ctx, 96, cy - 34, w - 140, 14, 7);
  ctx.fill();
  ctx.fillStyle = 'rgba(107,125,156,0.32)';
  rr(ctx, 96, cy + 6, (w - 140) * 0.62, 14, 7);
  ctx.fill();
  if (active) {
    ctx.fillStyle = C.gold;
    rr(ctx, 96, cy + 46, 96, 12, 6);
    ctx.fill();
  }
  ctx.restore();
}
