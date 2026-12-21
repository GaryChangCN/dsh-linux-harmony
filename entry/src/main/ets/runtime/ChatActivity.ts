// SPDX-License-Identifier: GPL-2.0-only
// DSH 0.2.2-rc.5 exposes these structural markers in the conversation view.
// Never read command text, paths, request keys or messages. No action bridge.
export const CHAT_ACTIVITY = `(() => {
  if (window !== window.top || location.origin !== 'http://127.0.0.1:8080') return;
  document.addEventListener('DOMContentLoaded', () => {
    let previous = '', pending = false;
    function update() {
      pending = false;
      const approval = document.querySelector('[data-composer-seat] [data-approval-key]:not([aria-busy="true"])');
      const running = document.querySelector('[data-chat-running]:not([data-holding]), [data-composer-card] button[aria-label="停止生成"], [data-composer-card] button[aria-label="Stop generating"]');
      let state = 'idle';
      if (approval) state = 'approval';
      else if (running) {
        const tool = document.querySelector('[data-tool][data-state="running"], [data-tool][data-state="preparing"]');
        state = tool ? 'tool' : 'running';
      }
      if (previous === state) return;
      previous = state;
      console.info('dsh:activity:' + state);
    }
    new MutationObserver(() => {
      if (pending) return;
      pending = true;
      setTimeout(update, 160);
    }).observe(document.body, { subtree: true, childList: true, attributes: true,
      attributeFilter: ['aria-busy', 'data-holding', 'data-state', 'aria-label'] });
    update();
  }, { once: true });
})();`;

export function activityLabel(message: string): string {
  switch (message) {
    case 'dsh:activity:approval': return '待审批';
    case 'dsh:activity:tool': return '执行中';
    case 'dsh:activity:running': return '生成中';
    default: return '';
  }
}
