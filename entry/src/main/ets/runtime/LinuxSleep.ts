// SPDX-License-Identifier: GPL-2.0-only
// suspend.c reports 1 for guest sleep, 2 for low storage and 3 for host sleep.
export const BACKGROUND_SLEEP = 3;

export class SleepRequest {
  private expires: number = 0;

  begin(now: number): void {
    this.expires = now + 8000;
  }

  cancel(): void {
    this.expires = 0;
  }

  check(now: number, state: number): string {
    if (!this.expires) return 'idle';
    if (state === 0 && now < this.expires) return 'waiting';
    this.cancel();
    return state === BACKGROUND_SLEEP ? 'sleeping' : 'cancel';
  }
}

// Run in the existing top-level page. A fresh response verifies the session
// cookie and DSH across the host forwarder without exposing either credential.
export function resumeProbe(id: number): string {
  return `(() => {
    if (location.origin !== 'http://127.0.0.1:8080') return -1;
    const key = Symbol.for('dsh.linux.resume');
    const previous = window[key];
    if (previous?.id === ${id}) return previous.result;
    const check = window[key] = { id: ${id}, result: 0 };
    fetch('/', { cache: 'no-store', redirect: 'error', mode: 'same-origin',
                 signal: AbortSignal.timeout(5000) })
      .then(async response => {
        const html = response.ok && (await response.text()).toLowerCase().includes('<html');
        check.result = html ? 1 : -1;
      }).catch(() => { check.result = -1; });
    return 0;
  })()`;
}
