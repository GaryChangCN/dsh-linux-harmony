// SPDX-License-Identifier: GPL-2.0-only
// DSH boot-theme.ts and design-platform.css use these same two canvas colors.
export const DARK_CANVAS = '#151517';
export const LIGHT_CANVAS = '#FFFFFF';

// The Web UI can override prefers-color-scheme without a navigation. Listen
// for the built-in theme attribute and explicit AppearanceRow selections.
export const THEME_OBSERVER = `(() => {
  if (window !== window.top || location.origin !== 'http://127.0.0.1:8080') return;
  document.addEventListener('DOMContentLoaded', () => {
    const root = document.documentElement;
    let previous = '';
    let choice;
    // DSH publishes the choice optimistically, then adopts the host value.
    // Observe a visible reversal only. Never infer a disk error or write back.
    document.addEventListener('click', event => {
      if (!event.isTrusted) return;
      const button = event.target.closest?.('button[aria-pressed][class*="_themeCube"]');
      if (!button) return;
      choice = button.getAttribute('aria-pressed') === 'false' ?
        { before: previous, at: performance.now(), changed: false } : undefined;
    }, true);
    const update = () => {
      const mode = root.getAttribute('data-ds-theme-source');
      const next = mode === 'dark' || mode === 'light' ? mode : 'system';
      if (mode !== next) choice = undefined;
      if (previous === next) return;
      previous = next;
      console.debug('dsh:canvas:' + next);
      if (!choice) return;
      const elapsed = performance.now() - choice.at;
      if (!choice.changed && elapsed < 1000) {
        choice.changed = true;
        return;
      }
      if (choice.changed && elapsed < 15000 && choice.before === next) {
        console.debug('dsh:theme:reverted');
      }
      choice = undefined;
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
