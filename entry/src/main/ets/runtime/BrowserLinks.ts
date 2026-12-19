// SPDX-License-Identifier: GPL-2.0-only
export const WEB_ORIGIN = 'http://127.0.0.1:8080';

// DSH BrowserLogin preopens a blank window, then replaces its location after
// the async sign-in RPC. Route that one operation through onLoadIntercept.
// No native JS object, account credentials or callback data cross this shim.
export const LOGIN_POPUP = `(() => {
  if (window !== window.top || location.origin !== 'http://127.0.0.1:8080') return;
  const open = window.open.bind(window);
  let latest = 0;
  window.open = function(url, target, ...rest) {
    if (url !== 'about:blank' || target !== '_blank') return open(url, target, ...rest);
    const id = ++latest;
    console.debug('dsh:popup:begin');
    let closed = false;
    return {
      opener: null,
      get closed() { return closed; },
      close() {
        closed = true;
        if (id === latest) {
          latest++;
          console.debug('dsh:popup:close');
        }
      },
      location: {
        replace(destination) {
          if (closed || id !== latest) return;
          closed = true;
          const link = new URL(destination);
          if (link.origin === 'https://platform.deepseek.com' && link.pathname === '/dsh/authorize'
              && !link.username && !link.password && !link.hash) window.location.assign(link.href);
        }
      }
    };
  };
})();`;

export function isLoginLink(link: string): boolean {
  return /^https:\/\/platform\.deepseek\.com\/dsh\/authorize(?:\?[^\s#]*)?$/.test(link);
}

export function isExternalLink(link: string): boolean {
  // Only ordinary web hosts. Never forward the embedded server's bearer URL.
  return /^https?:\/\/(?:[a-z0-9-]+\.)+[a-z]{2,63}(?::[0-9]{1,5})?(?:[/?#][^\s\\]*)?$/i.test(link) &&
    !/^https?:\/\/(?:[^/]+\.)?localhost(?:[:/?#]|$)/i.test(link);
}

// Keep a failed handoff in memory only. A new attempt or a service change
// invalidates late openLink completions and any previously offered retry.
export class LoginHandoff {
  private sequence: number = 0;
  private destination: string = '';
  private expires: number = 0;

  begin(link: string, now: number): number {
    this.reset();
    if (!isLoginLink(link)) return -1;
    this.destination = link;
    this.expires = now + 60000;
    return this.sequence;
  }

  finish(attempt: number, opened: boolean): boolean {
    if (attempt !== this.sequence || !this.destination) return false;
    if (opened) this.reset();
    return true;
  }

  takeRetry(now: number): string {
    const link = now < this.expires ? this.destination : '';
    this.reset();
    return link;
  }

  reset(): void {
    this.sequence++;
    this.destination = '';
    this.expires = 0;
  }
}
