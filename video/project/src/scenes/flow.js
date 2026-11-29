// FLOW scene template: workflow nodes connected by links with a travelling gold pulse
import { C } from '../design/tokens.js';
import { node, link } from '../components/nodes.js';
import { icon } from '../components/icons.js';
import { seg, easeOut, clamp } from '../animation/ease.js';

const STEPS = [
  { ic: 'spark' },
  { ic: 'note' },
  { ic: 'grid' },
  { ic: 'check' }
];

export function draw(ctx, t, sc) {
  const d = sc.t1 - sc.t0;
  const at = (f0, f1) => seg(t, sc.t0 + d * f0, sc.t0 + d * f1, easeOut);

  const xs = [100, 340, 580, 820];
  const y = 880, w = 160, h = 150;
  const appear = [0.1, 0.3, 0.5, 0.7];
  const active = [0.3, 0.5, 0.7, 0.9];

  for (let i = 0; i < 4; i++) {
    if (i < 3) {
      const p = at(appear[i + 1] - 0.06, appear[i + 1] + 0.08);
      const pulse = p >= 1 ? ((t - (sc.t0 + d * (appear[i + 1] + 0.08))) / (d * 0.25)) % 1 : -1;
      link(ctx, xs[i] + w, y + h / 2, xs[i + 1], y + h / 2,
        { progress: p, active: p >= 1, pulse, width: 3 });
    }
    const a = at(appear[i], appear[i] + 0.12);
    if (a <= 0) continue;
    node(ctx, xs[i], y, w, h, { active: at(active[i], active[i] + 0.1), alpha: a });
    icon(ctx, STEPS[i].ic, xs[i] + 44, y + 34, 72, C.gold, a);
  }

  // whiteboard bracket under the flow
  const br = at(0.8, 0.95);
  if (br > 0) {
    ctx.save();
    ctx.globalAlpha = 0.6;
    ctx.strokeStyle = 'rgba(238,242,246,0.5)';
    ctx.lineWidth = 4;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(180, 1120);
    ctx.lineTo(180, 1150);
    ctx.lineTo(180 + 720 * br, 1150);
    ctx.stroke();
    ctx.restore();
  }

  // steady progress marker on the rail
  const dotX = 180 + 720 * clamp(at(0.8, 0.98));
  ctx.save();
  ctx.fillStyle = C.goldHi;
  ctx.beginPath();
  ctx.arc(dotX, 1150, 8, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}
