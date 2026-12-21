// SPDX-License-Identifier: GPL-2.0-only
export const WEB_ORIGIN = 'http://127.0.0.1:8080';

// ArkWeb may drop a blank popup or lose the user gesture during DSH's sign-in
// RPC. Keep the destination in the main document until the host reads it once.
export const TAKE_LINK = "location.origin === '" + WEB_ORIGIN + "' && window.__dshTakeLink?.()";
export const LOGIN_POPUP = `(() => {
  if (window !== window.top || location.origin !== 'http://127.0.0.1:8080' || window.__dshTakeLink) return;
  const open = window.open.bind(window);
  let latest = 0, pending = '';
  Object.defineProperty(window, '__dshTakeLink', {value() {
    const link = pending;
    pending = '';
    return link;
  }});
  function route(value, loginOnly) {
    let link;
    try { link = new URL(value, location.href); } catch { return false; }
    if (!['http:', 'https:'].includes(link.protocol) || link.origin === location.origin ||
        link.username || link.password) return false;
    if (loginOnly && !(link.origin === 'https://platform.deepseek.com' &&
        link.pathname === '/dsh/authorize' && !link.hash)) return false;
    pending = link.href;
    console.info('dsh:browser:open');
    return true;
  }
  window.addEventListener('click', event => {
    if (!event.isTrusted || event.defaultPrevented || event.button !== 0) return;
    const a = event.target?.closest?.('a[href]');
    if (!a || a.hasAttribute('download') || !route(a.href, false)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);
  window.open = function(url, target, ...rest) {
    if ((url && url !== 'about:blank') || (target && target !== '_blank')) {
      if (url && route(url, !navigator.userActivation?.isActive)) return null;
      return open(url, target, ...rest);
    }
    const id = ++latest;
    pending = '';
    console.debug('dsh:popup:begin');
    let closed = false;
    function navigate(destination) {
      if (closed || id !== latest) return;
      closed = true;
      route(destination, true);
    }
    const proxy = { replace: navigate, assign: navigate, set href(value) { navigate(value); } };
    return {
      opener: null,
      get closed() { return closed; },
      get location() { return proxy; },
      set location(value) { navigate(value); },
      close() {
        closed = true;
        if (id === latest) {
          latest++;
          pending = '';
          console.debug('dsh:popup:close');
        }
      }
    };
  };
})();`;

export function isLoginLink(link: string): boolean {
  return /^https:\/\/platform\.deepseek\.com(?::443)?\/dsh\/authorize(?:\?[^\s#\\]*)?$/.test(link);
}

export function isExternalLink(link: string): boolean {
  // Only ordinary web hosts. Never forward the embedded server's bearer URL.
  return /^https?:\/\/(?:[a-z0-9-]+\.)+[a-z]{2,63}(?::[0-9]{1,5})?(?:[/?#][^\s\\]*)?$/i.test(link) &&
    !/^https?:\/\/(?:[^/]+\.)?localhost(?:[:/?#]|$)/i.test(link);
}

// The system browser never receives a DSH authorization, completion or callback URL.
export function isLoginCallback(link: string): boolean {
  return /^http:\/\/127\.0\.0\.1:8080\/oauth\/callback(?:\?[^\s#\\]*)?$/.test(link);
}

export function isLoginCompletion(link: string): boolean {
  return /^https:\/\/platform\.deepseek\.com(?::443)?\/dsh\/authorized(?:\?[^\s#\\]*)?$/.test(link);
}

export function loginNavigation(link: string): boolean {
  return isLoginCallback(link) ||
    /^https:\/\/(?:[a-z0-9-]+\.)*deepseek\.com(?::443)?(?:[/?#][^\s\\]*)?$/i.test(link);
}

export function pageHost(link: string): string {
  const match = /^https?:\/\/([^/?#@\\\s]+)/i.exec(link);
  return match ? match[1] : '';
}

export function isPreview(link: string): boolean {
  const match = /^https?:\/\/127\.0\.0\.1:(\d{1,5})(?:[/?#][^\s\\]*)?$/.exec(link);
  return !!match && Number(match[1]) >= 1024 && Number(match[1]) <= 65535 && Number(match[1]) !== 8080;
}

export function ordinaryPage(link: string): boolean {
  if (isPreview(link)) return true;
  if (!isExternalLink(link)) return false;
  // Do not downgrade malformed or alternate spellings to an ordinary external link.
  return !/^https?:\/\/platform\.deepseek\.com(?::\d+)?\/dsh(?:[/?#]|$)/i.test(link);
}

export function browserDestination(link: string, useSystem: boolean): string {
  if (isLoginLink(link)) return 'login';
  if (!ordinaryPage(link)) return 'blocked';
  return useSystem ? 'system' : 'internal';
}
