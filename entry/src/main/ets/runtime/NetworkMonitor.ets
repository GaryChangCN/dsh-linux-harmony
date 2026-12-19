// SPDX-License-Identifier: GPL-2.0-only
import { connection } from '@kit.NetworkKit';

// Observe the system's default network only. Neither the Linux control channel
// nor the loopback Web server implies Internet access.
export class NetworkMonitor {
  private watcher?: connection.NetConnection;
  private lifetime: number = 0;
  private active: boolean = false;
  private lostTimer: number = -1;
  private generation: number = 0;
  private changed: (offline: boolean) => void;

  constructor(changed: (offline: boolean) => void) {
    this.changed = changed;
  }

  start(): void {
    if (this.active) return;
    this.active = true;
    this.check();
    try {
      const watcher = connection.createNetConnection();
      const lifetime = this.lifetime;
      const refresh = (): void => {
        if (this.watcher === watcher) this.check();
      };
      watcher.register((error) => {
        if (error) return;
        if (this.lifetime !== lifetime) {
          this.unregister(watcher);
          return;
        }
        this.watcher = watcher;
        try {
          watcher.on('netAvailable', refresh);
          // Wi-Fi to cellular handover reports loss before availability.
          watcher.on('netLost', () => {
            if (this.watcher !== watcher) return;
            this.cancelLoss();
            this.lostTimer = setTimeout(refresh, 500);
          });
          watcher.on('netUnavailable', refresh);
          refresh();
        } catch (_) {
          this.watcher = undefined;
          this.unregister(watcher);
        }
      });
    } catch (_) {
      // Foreground and user-initiated checks still work without events.
      this.watcher = undefined;
    }
  }

  async check(): Promise<boolean | undefined> {
    if (!this.active) return undefined;
    this.cancelLoss();
    const request = ++this.generation;
    let available: boolean | undefined = undefined;
    try { available = await connection.hasDefaultNet(); } catch (_) {}
    if (request !== this.generation) return undefined;
    // A failed system query cannot establish that the phone is offline.
    this.changed(available === false);
    return available;
  }

  private cancelLoss(): void {
    if (this.lostTimer >= 0) clearTimeout(this.lostTimer);
    this.lostTimer = -1;
  }

  stop(): void {
    this.cancelLoss();
    this.lifetime++;
    this.active = false;
    this.generation++;
    const previous = this.watcher;
    this.watcher = undefined;
    if (previous) this.unregister(previous);
  }

  private unregister(watcher: connection.NetConnection): void {
    try { watcher.unregister(() => {}); } catch (_) {}
  }
}
