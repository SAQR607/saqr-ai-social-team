// Pictogram system — one 96-grid, 2 px-stroke family (Pictogram Motion)
// every icon draws into an s×s box at (x,y); strokes scale with the box
import { C } from '../design/tokens.js';

function begin(ctx, x, y, s, color, alpha = 1) {
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.translate(x, y);
  ctx.scale(s / 96, s / 96);
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = 5;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  return { done: () => ctx.restore() };
}
const P = (ctx, pts, close = false) => {
  ctx.beginPath();
  ctx.moveTo(pts[0], pts[1]);
  for (let i = 2; i < pts.length; i += 2) ctx.lineTo(pts[i], pts[i + 1]);
  if (close) ctx.closePath();
};

export function icon(ctx, name, x, y, s, color = C.muted, alpha = 1) {
  const b = begin(ctx, x, y, s, color, alpha);
  switch (name) {
    case 'chat':
      ctx.beginPath(); ctx.roundRect(8, 16, 80, 56, 14); ctx.stroke();
      P(ctx, [28, 72, 28, 88, 48, 72]); ctx.stroke();
      ctx.beginPath(); ctx.arc(32, 44, 5, 0, 7); ctx.fill();
      ctx.beginPath(); ctx.arc(52, 44, 5, 0, 7); ctx.fill();
      ctx.beginPath(); ctx.arc(72, 44, 5, 0, 7); ctx.fill();
      break;
    case 'grid':
      ctx.beginPath(); ctx.roundRect(10, 18, 76, 60, 8); ctx.stroke();
      P(ctx, [10, 38, 86, 38]); ctx.stroke();
      P(ctx, [10, 58, 86, 58]); ctx.stroke();
      P(ctx, [48, 18, 48, 78]); ctx.stroke();
      break;
    case 'envelope': // ring/stage names (the mail glyph)
    case 'mail':
      ctx.beginPath(); ctx.roundRect(8, 22, 80, 52, 8); ctx.stroke();
      P(ctx, [12, 28, 48, 54, 84, 28]); ctx.stroke();
      break;
    case 'note':
      ctx.beginPath(); ctx.roundRect(16, 12, 64, 72, 8); ctx.stroke();
      P(ctx, [30, 36, 66, 36]); ctx.stroke();
      P(ctx, [30, 52, 66, 52]); ctx.stroke();
      P(ctx, [30, 68, 52, 68]); ctx.stroke();
      break;
    case 'calendar':
      ctx.beginPath(); ctx.roundRect(10, 20, 76, 64, 8); ctx.stroke();
      P(ctx, [10, 40, 86, 40]); ctx.stroke();
      P(ctx, [32, 10, 32, 28]); ctx.stroke();
      P(ctx, [64, 10, 64, 28]); ctx.stroke();
      ctx.beginPath(); ctx.arc(48, 60, 7, 0, 7); ctx.fill();
      break;
    case 'cursor':
      P(ctx, [24, 14, 24, 74, 42, 58, 54, 84, 66, 78, 54, 52, 78, 48], true);
      ctx.stroke();
      ctx.beginPath(); ctx.arc(70, 26, 12, 0, 7); ctx.stroke();
      break;
    case 'bell':
      ctx.beginPath();
      ctx.moveTo(22, 66);
      ctx.quadraticCurveTo(22, 26, 48, 26);
      ctx.quadraticCurveTo(74, 26, 74, 66);
      ctx.lineTo(82, 76, ); ctx.lineTo(14, 76);
      ctx.closePath(); ctx.stroke();
      ctx.beginPath(); ctx.arc(48, 84, 7, 0, 7); ctx.fill();
      P(ctx, [48, 14, 48, 24]); ctx.stroke();
      break;
    case 'bolt':
      P(ctx, [54, 8, 26, 52, 46, 52, 40, 88, 70, 42, 50, 42, 58, 8], true);
      ctx.stroke();
      break;
    case 'spark':
      P(ctx, [48, 6, 58, 38, 90, 48, 58, 58, 48, 90, 38, 58, 6, 48, 38, 38], true);
      ctx.stroke();
      break;
    case 'db':
      ctx.beginPath(); ctx.ellipse(48, 24, 34, 13, 0, 0, 7); ctx.stroke();
      P(ctx, [14, 24, 14, 70]); ctx.stroke();
      P(ctx, [82, 24, 82, 70]); ctx.stroke();
      ctx.beginPath(); ctx.ellipse(48, 70, 34, 13, 0, 0, Math.PI); ctx.stroke();
      ctx.beginPath(); ctx.ellipse(48, 47, 34, 13, 0, 0, Math.PI); ctx.stroke();
      break;
    case 'telegram':
      P(ctx, [8, 48, 88, 16, 66, 84, 48, 60, 30, 68, 34, 48], true);
      ctx.stroke();
      P(ctx, [34, 48, 66, 32]); ctx.stroke();
      break;
    case 'clock':
      ctx.beginPath(); ctx.arc(48, 50, 36, 0, 7); ctx.stroke();
      P(ctx, [48, 28, 48, 50, 66, 58]); ctx.stroke();
      break;
    case 'shield':
      P(ctx, [48, 8, 82, 22, 82, 50, 48, 86, 14, 50, 14, 22], true);
      ctx.stroke();
      P(ctx, [34, 48, 45, 60, 64, 36]); ctx.stroke();
      break;
    case 'check':
      P(ctx, [16, 50, 40, 74, 80, 24]); ctx.stroke();
      break;
    case 'record':
      ctx.beginPath(); ctx.arc(48, 48, 36, 0, 7); ctx.stroke();
      ctx.beginPath(); ctx.arc(48, 48, 16, 0, 7); ctx.fill();
      break;
    case 'wave':
      for (let i = 0; i < 5; i++) {
        const h = [22, 44, 66, 40, 26][i];
        P(ctx, [16 + i * 16, 48 - h / 2, 16 + i * 16, 48 + h / 2]);
        ctx.stroke();
      }
      break;
    case 'play':
      P(ctx, [34, 22, 78, 48, 34, 74], true);
      ctx.stroke();
      break;
  }
  b.done();
}
