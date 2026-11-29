// HOOK scene template: whiteboard sheet draws itself on, idea glyph, gold accent
import { C } from '../design/tokens.js';
import { rr } from '../components/panels.js';
import { circ, rrect, poly } from '../components/whiteboard.js';
import { icon } from '../components/icons.js';
import { seg, easeOut } from '../animation/ease.js';

export function draw(ctx, t, sc) {
  const d = sc.t1 - sc.t0;
  const at = (f0, f1) => seg(t, sc.t0 + d * f0, sc.t0 + d * f1, easeOut);

  // whiteboard sheet outline draws on (whiteboard animation)
  rrect(ctx, 140, 640, 800, 800, 28, at(0.05, 0.35),
    { width: 6, color: 'rgba(238,242,246,0.5)' });

  // idea bulb sketch in the middle of the sheet
  const bulb = at(0.3, 0.55);
  circ(ctx, 540, 950, 92, bulb, { width: 7, color: C.gold });
  const rays = at(0.5, 0.65);
  if (rays > 0) {
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2 + Math.PI / 8;
      const r0 = 124, r1 = 124 + 48 * rays;
      poly(ctx, [540 + r0 * Math.cos(a), 950 + r0 * Math.sin(a),
                 540 + r1 * Math.cos(a), 950 + r1 * Math.sin(a)], 1,
        { width: 6, color: C.gold, alpha: 0.85 });
    }
  }
  // bulb base
  poly(ctx, [494, 1046, 586, 1046, 574, 1096, 506, 1096, 494, 1046], at(0.6, 0.72),
    { width: 7, color: 'rgba(238,242,246,0.65)' });

  // gold accent underline under the headline zone (whiteboard marker stroke)
  const ul = at(0.7, 0.9);
  ctx.save();
  ctx.fillStyle = C.gold;
  rr(ctx, 340, 540, 400 * ul, 8, 4);
  ctx.fill();
  ctx.restore();

  icon(ctx, 'cursor', 468, 890, 144, C.gold, at(0.65, 0.8));
}
