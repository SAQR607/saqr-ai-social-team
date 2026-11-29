// SAQR Dark Systems Explainer — design tokens (single source for colors/typography roles)
// Palette: docs/BRAND_VISUAL_IDENTITY.md — only these 7 colours exist.
const tint = (hex, k) => '#' + [1, 3, 5].map(i => {
  const c = parseInt(hex.substr(i, 2), 16);
  return Math.round(c + (255 - c) * k).toString(16).padStart(2, '0');
}).join('').toUpperCase();

export const C = {
  bg: '#05080F',
  navy: '#0A1224',
  panel: '#171E2C',
  panelHi: tint('#171E2C', 0.05), // active-surface tint of the panel, not a new colour
  line: 'rgba(107,125,156,0.25)',
  lineSolid: '#6B7D9C',
  text: '#EEF2F6',
  muted: '#6B7D9C',
  gold: '#E1A714',
  goldHi: '#F4BD39',
  dark: '#05080F'
};

// role → font stack/weight/line-height/letter-spacing (see DESIGN_SYSTEM.md §3)
export const ROLES = {
  'ar-display':  { css: '"IBM Plex Sans Arabic"', weight: 700, lh: 1.25, ls: 0 },
  'ar-headline': { css: '"IBM Plex Sans Arabic"', weight: 700, lh: 1.3,  ls: 0 },
  'ar-body':     { css: '"IBM Plex Sans Arabic"', weight: 400, lh: 1.35, ls: 0 },
  'ar-panel':    { css: '"IBM Plex Sans Arabic"', weight: 600, lh: 1.3,  ls: 0 },
  'en-display':  { css: 'Inter',                  weight: 800, lh: 1.1,  ls: 0.04 },
  'en-label':    { css: 'Inter',                  weight: 700, lh: 1.15, ls: 0.08 },
  'mono':        { css: '"IBM Plex Mono"',        weight: 600, lh: 1.2,  ls: 0.1 },
  'numeral':     { css: 'Inter',                  weight: 800, lh: 1.05, ls: -0.02 }
};

export const COLORS = { text: C.text, muted: C.muted, gold: C.gold, bg: C.dark };
