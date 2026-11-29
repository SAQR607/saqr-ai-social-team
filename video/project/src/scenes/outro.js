// OUTRO scene template: gold ring draws on, confirmation mark, closing accents
import { C } from '../design/tokens.js';
import { circ, poly } from '../components/whiteboard.js';
import { icon } from '../components/icons.js';
import { seg, easeOut } from '../animation/ease.js';

export function draw(ctx, t, sc) {
  const d = sc.t1 - sc.t0;
  const at = (f0, f1) => seg(t, sc.t0 + d * f0, sc.t0 + d * f1, easeOut);

  // ring draws on around the closing mark
  circ(ctx, 540, 1000, 190, at(0.1, 0.5), { width: 6, color: C.gold });
  // confirmation tick inside (whiteboard stroke)
  poly(ctx, [462, 1000, 520, 1060, 626, 930], at(0.45, 0.65), { width: 14, color: C.goldHi });
  // radiating closing accents
  const rays = at(0.55, 0.8);
  if (rays > 0) {
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * Math.PI * 2 + Math.PI / 12;
      const r0 = 230, r1 = 230 + 42 * rays;
      poly(ctx, [540 + r0 * Math.cos(a), 1000 + r0 * Math.sin(a),
                 540 + r1 * Math.cos(a), 1000 + r1 * Math.sin(a)], 1,
        { width: 5, color: 'rgba(238,242,246,0.55)' });
    }
  }
  // underline sweep under the closing headline
  const ul = at(0.7, 0.9);
  ctx.save();
  ctx.fillStyle = C.gold;
  ctx.globalAlpha = 0.9;
  ctx.beginPath();
  ctx.roundRect(340, 545, 400 * ul, 8, 4);
  ctx.fill();
  ctx.restore();

  icon(ctx, 'spark', 486, 1290, 108, C.gold, at(0.75, 0.95));
}
