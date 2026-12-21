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

export function servicePhase(previous: string, next: string): string {
  return previous === 'ready' && next === 'failed' ? 'interrupted' : next;
}

export function recoveryAction(lowSpace: boolean, pageError: boolean, phase: string, online: boolean): string {
  if (lowSpace) return '恢复 Linux';
  if (pageError) return '重新加载页面';
  if (phase === 'missing') return '';
  if (phase === 'stopped') return '启动 DSH';
  if (phase === 'interrupted' && online) return '重启 DSH 服务';
  return online ? '重试启动服务' : '重新启动环境';
}

// Do not replace the native editor while an IME is composing the first character.
export function keepDraft(text: string, focused: boolean): boolean {
  return text.length > 0 || focused;
}
