// SPDX-License-Identifier: GPL-2.0-only
// DSH boot-theme.ts and design-platform.css use these same two canvas colors.
export const DARK_CANVAS = '#151517';
export const LIGHT_CANVAS = '#FFFFFF';

// The Web UI can override prefers-color-scheme without a navigation. Listen
// only for the built-in theme attribute, never for page text or account data.
export const THEME_OBSERVER = `(() => {
  if (window !== window.top || location.origin !== 'http://127.0.0.1:8080') return;
  document.addEventListener('DOMContentLoaded', () => {
    const root = document.documentElement;
    let previous = '';
    const update = () => {
      const mode = root.getAttribute('data-ds-theme-source');
      const next = mode === 'dark' || mode === 'light' ? mode : 'system';
      if (previous !== next) console.debug('dsh:canvas:' + next);
      previous = next;
    };
    new MutationObserver(update).observe(root, { attributes: true, attributeFilter: ['data-ds-theme-source'] });
    update();
  }, { once: true });
})();`;

export function themeMessage(message: string): string {
  switch (message) {
    case 'dsh:canvas:dark': return 'dark';
    case 'dsh:canvas:light': return 'light';
    case 'dsh:canvas:system': return 'system';
    default: return '';
  }
}

export function frameDark(nativeDark: boolean, inChat: boolean, webMode: string): boolean {
  if (!inChat || webMode === 'system') return nativeDark;
  return webMode === 'dark' || (webMode !== 'light' && nativeDark);
}
