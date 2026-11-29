// CARDS scene template: stacked surfaces slide in from the right (RTL), content bars fill
import { C } from '../design/tokens.js';
import { panel, rr } from '../components/panels.js';
import { icon } from '../components/icons.js';
import { seg, easeOut } from '../animation/ease.js';

const CARDS = [
  { y: 660, ic: 'note' },
  { y: 900, ic: 'bolt' },
  { y: 1140, ic: 'telegram' }
];

export function draw(ctx, t, sc) {
  const d = sc.t1 - sc.t0;
  const at = (f0, f1) => seg(t, sc.t0 + d * f0, sc.t0 + d * f1, easeOut);

  CARDS.forEach((c, i) => {
    const p = at(0.1 + i * 0.14, 0.34 + i * 0.14);
    if (p <= 0) return;
    const x = 900 - 760 * p; // slide in from the right edge
    panel(ctx, x, c.y, 760, 190, { r: 20, alpha: p, active: i === 1 });
    icon(ctx, c.ic, x + 32, c.y + 55, 80, i === 1 ? C.gold : C.muted, p);
    // abstract content bars (never words - text lives in the type layer)
    ctx.save();
    ctx.globalAlpha *= p;
    ctx.fillStyle = 'rgba(107,125,156,0.5)';
    rr(ctx, x + 150, c.y + 62, 470, 14, 7);
    ctx.fill();
    ctx.fillStyle = 'rgba(107,125,156,0.3)';
    rr(ctx, x + 150, c.y + 104, 330, 14, 7);
    ctx.fill();
    if (i === 1) {
      ctx.fillStyle = C.gold;
      rr(ctx, x + 150, c.y + 140, 96, 12, 6);
      ctx.fill();
    }
    ctx.restore();
  });

  // gold rail connecting the three cards
  const rail = at(0.6, 0.85);
  if (rail > 0) {
    ctx.save();
    ctx.globalAlpha = 0.8;
    ctx.strokeStyle = C.gold;
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(880, 755);
    ctx.lineTo(880, 755 + 490 * rail);
    ctx.stroke();
    ctx.restore();
  }
}
