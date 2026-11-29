// Deterministic easing + timing helpers (no randomness anywhere)
export const clamp = (v, a = 0, b = 1) => (v < a ? a : v > b ? b : v);
export const lerp = (a, b, p) => a + (b - a) * p;
// progress of t across [a,b] with easing applied
export const seg = (t, a, b, ease = easeOut) => (b <= a ? (t >= b ? 1 : 0) : ease(clamp((t - a) / (b - a))));
export const easeOut = p => 1 - Math.pow(1 - p, 3);              // cubic out — expo-ish, precise
export const easeInOut = p => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2);
export const easeExpoOut = p => (p >= 1 ? 1 : 1 - Math.pow(2, -10 * p));
// gold pulse position along a path of length L at time t since pulseStart (0.9 s travel)
export const pulsePos = (t, start, L) => clamp((t - start) / 0.9) * L;
// deterministic bob: fixed-phase sine, identical every render
export const bob = (t, amp, period, phase = 0) => Math.sin((t / period + phase) * Math.PI * 2) * amp;
