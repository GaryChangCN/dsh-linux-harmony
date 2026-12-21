// SPDX-License-Identifier: GPL-2.0-only
export const NAV_SIZE = 44;
const EDGE = 8;

// Positions are local to the safe area, in vp. Keep the handle clear of the
// toolbar and the normal composer, even after rotation or a window resize.
export function navX(width: number, right: boolean, drag: number = 0): number {
  const span = Math.max(0, width - NAV_SIZE);
  const inset = Math.min(EDGE, span / 2);
  return Math.max(inset, Math.min(span - inset, (right ? span - inset : inset) + drag));
}

export function navY(height: number, fraction: number, drag: number = 0): number {
  const span = Math.max(0, height - NAV_SIZE);
  const top = Math.min(88, span * 0.32);
  const bottom = span - Math.min(144, span * 0.48);
  return Math.max(top, Math.min(bottom, fraction * span + drag));
}

export function navFraction(height: number, y: number): number {
  return height > NAV_SIZE ? y / (height - NAV_SIZE) : 0.35;
}
