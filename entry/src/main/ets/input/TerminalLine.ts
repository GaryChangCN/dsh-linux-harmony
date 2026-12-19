// SPDX-License-Identifier: GPL-2.0-only
import type { TerminalRun } from 'libharmosail.so';

export interface TerminalLine {
  history: TerminalRun[];
  line: TerminalRun[];
  hasHistory: boolean;
}

// Keep the live line beside the editor, even when a color change splits the prompt.
export function splitTerminalLine(runs: TerminalRun[]): TerminalLine {
  for (let i = runs.length - 1; i >= 0; --i) {
    const run = runs[i];
    const end = run.text.lastIndexOf('\n');
    if (end < 0) continue;
    const history = runs.slice(0, i);
    const line = runs.slice(i + 1);
    if (end > 0) history.push(part(run, run.text.slice(0, end)));
    if (end + 1 < run.text.length) line.unshift(part(run, run.text.slice(end + 1)));
    return { history, line, hasHistory: true };
  }
  return { history: [], line: runs, hasHistory: false };
}

function part(run: TerminalRun, text: string): TerminalRun {
  return { text, foreground: run.foreground, background: run.background, bold: run.bold };
}

// ANSI palettes often assume a dark terminal. Keep explicit foreground/background
// pairs intact and adjust only low-contrast ink on the theme's default canvas.
export function terminalInk(rgb: number, background: number, dark: boolean): number {
  if (background >= 0) return rgb;
  const r = rgb >>> 16;
  const g = (rgb >>> 8) & 255;
  const b = rgb & 255;
  const brightness = (r * 299 + g * 587 + b * 114) / 1000;
  if (dark && brightness < 116) {
    const lift = (126 - brightness) / (255 - brightness);
    return (Math.round(r + (255 - r) * lift) << 16) |
      (Math.round(g + (255 - g) * lift) << 8) | Math.round(b + (255 - b) * lift);
  }
  if (!dark && brightness > 106) {
    const scale = 106 / brightness;
    return (Math.round(r * scale) << 16) | (Math.round(g * scale) << 8) | Math.round(b * scale);
  }
  return rgb;
}

// A pasted newline can submit commands even when the user only taps Tab
// or an arrow. Check the draft on every write, including a trailing newline.
export function needsConfirmation(draft: string): boolean {
  return /[\r\n]/.test(draft);
}
