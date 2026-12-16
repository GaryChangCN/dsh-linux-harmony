// SPDX-License-Identifier: GPL-2.0-only
export const WEB_ORIGIN = 'http://127.0.0.1:8080';

// DSH BrowserLogin preopens a blank window, then replaces its location after
// the async sign-in RPC. Route that one operation through onLoadIntercept.
// No native JS object, account credentials or callback data cross this shim.
export const LOGIN_POPUP = `(() => {
  if (window !== window.top || location.origin !== 'http://127.0.0.1:8080') return;
  const open = window.open.bind(window);
  window.open = function(url, target, ...rest) {
    if (url !== 'about:blank' || target !== '_blank') return open(url, target, ...rest);
    let closed = false;
    return {
      opener: null,
      get closed() { return closed; },
      close() { closed = true; },
      location: {
        replace(destination) {
          if (closed) return;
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
