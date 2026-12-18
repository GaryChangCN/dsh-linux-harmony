// SPDX-License-Identifier: GPL-2.0-only
const PHASES: string[] = ['disk', 'linux', 'starting', 'ready'];
const STEPS: string[] = ['镜像', 'Linux', '服务', '页面'];

export function startupSteps(restart: boolean): string[] {
  return restart ? STEPS.slice(2) : STEPS;
}

// The broker's ready event starts the Web load. No elapsed-time estimates.
export function startupStep(phase: string, restart: boolean): number {
  return Math.max(-1, PHASES.indexOf(phase) - (restart ? 2 : 0));
}
