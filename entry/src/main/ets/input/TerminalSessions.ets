// SPDX-License-Identifier: GPL-2.0-only
import guest, { TerminalRun } from 'libharmosail.so';
import { util } from '@kit.ArkTS';
import type { FileEntry } from '../runtime/FileView';
import { TerminalLine, splitTerminalLine } from './TerminalLine';

export class TerminalSession {
  id: string;
  name: string;
  draft: string = '';
  line: TerminalLine = splitTerminalLine([]);
  exited: boolean = false;
  unread: boolean = false;
  following: boolean = true;
  offset: number = 0;
  decoder: util.TextDecoder = util.TextDecoder.create('UTF-8');
  render: (text: string) => TerminalRun[];

  constructor(id: string, reply: (text: string) => void) {
    this.id = id;
    this.name = '终端 ' + id;
    this.render = guest.terminalCreateStyledScreen(reply);
  }
}

export interface LinuxInfo {
  distribution: string; kernel: string; architecture: string;
  totalBytes: number; usedBytes: number; freeBytes: number;
  memoryBytes: number; memoryUsedBytes: number; cpus: number;
}

export interface BrokerEvent {
  url?: string;
  entries?: FileEntry[];
  writable?: boolean;
  truncated?: boolean;
  more?: boolean;
  size?: number;
  offset?: number;
  info?: LinuxInfo;
  phase?: string;
  app?: string;
  kind: string;
  id: string;
  data?: string;
  busy?: boolean;
  message?: string;
  code?: number;
  seq?: number;
}
export interface BrokerCommand {
  ports?: number[];
  path?: string;
  hidden?: boolean;
  name?: string;
  size?: number;
  offset?: number;
  op: string;
  id: string;
  data?: string;
  seq?: number;
}

// This controller keeps inactive PTYs drained and their independent parsers alive.
// The serial link is private to this app; no network listener or guest credentials.
export class TerminalSessions {
  sessions: TerminalSession[] = [];
  activeId: string = '';
  ready: boolean = false;
  private wire: string = '';
  onScreenChange?: () => void;
  onService: (event: BrokerEvent) => void = () => {};
  private pendingSeq: number = 0;
  private complete: (event: BrokerEvent) => void = () => {};
  private waiting: boolean = false;

  private previewSeq: number = 0;
  private previews: Map<number, (ok: boolean) => void> = new Map();

  syncPreviewPorts(ports: number[]): Promise<boolean> {
    if (!this.ready) return Promise.resolve(false);
    return new Promise<boolean>((resolve) => {
      const seq = ++this.previewSeq;
      const timer = setTimeout(() => {
        this.previews.delete(seq);
        resolve(false);
      }, 5000);
      this.previews.set(seq, (ok: boolean) => {
        clearTimeout(timer);
        this.previews.delete(seq);
        resolve(ok);
      });
      this.enqueue({ op: 'preview_ports', id: '0', ports: ports, seq: seq });
    });
  }

  service(op: string): void {
    if (this.ready) this.enqueue({ op: op, id: 'dsh' });
  }

  exchange(command: BrokerCommand): Promise<BrokerEvent> {
    return new Promise<BrokerEvent>((resolve, reject) => {
      if (!this.ready || this.waiting) {
        reject(new Error('文件通道暂不可用'));
        return;
      }
      this.waiting = true;
      command.seq = ++this.pendingSeq;
      const timer = setTimeout(() => {
        this.waiting = false;
        this.service('cancel');
        reject(new Error('文件传输超时，请重试'));
      }, 30000);
      this.complete = (event: BrokerEvent) => {
        clearTimeout(timer);
        this.waiting = false;
        if (event.message) reject(new Error(event.message));
        else resolve(event);
      };
      this.enqueue(command);
    });
  }

  onSystemInfo: (info: LinuxInfo) => void = () => {};
  requestSystemInfo(): void {
    if (this.ready) this.enqueue({ op: 'system_info', id: '0' });
  }

  private nextId: number = 1;
  private opening: number = 0;
  private queue: string[] = [];
  private base64: util.Base64Helper = new util.Base64Helper();
  private sequence: number = 0;
  private wireDecoder: util.TextDecoder = util.TextDecoder.create('UTF-8');

  private changed: () => void;
  private error: (message: string) => void;
  private closeStatus: (id: string, busy: boolean) => void;

  constructor(changed: () => void, error: (message: string) => void,
    closeStatus: (id: string, busy: boolean) => void) {
    this.changed = changed;
    this.error = error;
    this.closeStatus = closeStatus;
  }

  active(): TerminalSession | undefined {
    return this.sessions.find((session: TerminalSession) => session.id === this.activeId);
  }

  isOpening(): boolean {
    return this.opening > 0;
  }

  ensureShell(): void {
    if (!this.sessions.length && !this.opening) this.create();
  }

  create(): void {
    if (!this.ready || this.sessions.length + this.opening >= 8) return;
    this.opening++;
    const id = String(this.nextId++);
    this.enqueue({ op: 'open', id: id });
    this.onScreenChange?.();
  }

  select(id: string): void {
    const session = this.sessions.find((item: TerminalSession) => item.id === id);
    if (!session) return;
    this.activeId = id;
    session.unread = false;
    this.changed();
  }

  rename(id: string, name: string): void {
    const session = this.sessions.find((item: TerminalSession) => item.id === id);
    if (session && name.trim()) { session.name = name.trim().slice(0, 24); this.changed(); }
  }

  checkClose(id: string): void {
    const session = this.sessions.find((item: TerminalSession) => item.id === id);
    if (session?.exited) this.closeStatus(id, false);
    else this.enqueue({ op: 'check', id: id });
  }

  close(id: string): void {
    const session = this.sessions.find((item: TerminalSession) => item.id === id);
    if (session && !session.exited) this.enqueue({ op: 'close', id: id });
    this.sessions = this.sessions.filter((item: TerminalSession) => item.id !== id);
    if (this.activeId === id) {
      this.activeId = this.sessions[0]?.id ?? '';
      if (this.sessions.length) this.sessions[0].unread = false;
    }
    this.changed();
  }

  send(text: string, id: string = this.activeId): boolean {
    const session = this.sessions.find((item: TerminalSession) => item.id === id);
    if (!session || session.exited || this.queue.length > 32) return false;
    const bytes = new util.TextEncoder().encodeInto(text);
    if (bytes.length > 16384) return false;
    for (let offset = 0; offset < bytes.length; offset += 1500) {
      this.enqueue({ op: 'write', id: id, seq: ++this.sequence,
        data: this.base64.encodeToStringSync(bytes.slice(offset, offset + 1500)) });
    }
    return true;
  }

  private enqueue(command: BrokerCommand): void {
    const wire = JSON.stringify(command) + '\n';
    for (let pos = 0; pos < wire.length; pos += 1800) this.queue.push(wire.slice(pos, pos + 1800));
    this.flush();
  }

  flush(): void {
    while (this.queue.length && guest.terminalSend(this.queue[0])) this.queue.shift();
  }

  read(bytes: Uint8Array): void {
    this.wire += this.wireDecoder.decodeToString(bytes, { stream: true });
    const prefix = '\x1eHS1 ';
    for (;;) {
      const start = this.wire.indexOf(prefix);
      if (start < 0) {
        this.wire = this.wire.slice(-16);
        break;
      }
      const end = this.wire.indexOf('\n', start);
      if (end < 0) { this.wire = this.wire.slice(start); break; }
      const line = this.wire.slice(start + prefix.length, end);
      this.wire = this.wire.slice(end + 1);
      try { this.event(JSON.parse(line) as BrokerEvent); }
      catch (_) { this.error('终端会话数据解析失败'); }
    }
    this.flush();
  }

  private event(event: BrokerEvent): void {
    if (event.kind === 'dsh') {
      this.onService(event);
    } else if (event.kind === 'preview_ports' && event.seq !== undefined) {
      this.previews.get(event.seq)?.(!event.message);
    } else if (event.kind === 'file') {
      if (this.waiting && event.seq === this.pendingSeq) this.complete(event);
    } else if (event.kind === 'system_info' && event.info) {
      this.onSystemInfo(event.info);
    } else if (event.kind === 'ready') {
      this.ready = true;
      this.service('start_dsh');
      this.changed();
    } else if (event.kind === 'opened') {
      this.opening = Math.max(0, this.opening - 1);
      const id = event.id;
      this.sessions.push(new TerminalSession(id, (reply: string) => { this.send(reply, id); }));
      this.select(id);
    } else if (event.kind === 'output') {
      const session = this.sessions.find((item: TerminalSession) => item.id === event.id);
      if (!session || !event.data) return;
      const text = session.decoder.decodeToString(this.base64.decodeSync(event.data), { stream: true });
      session.line = splitTerminalLine(session.render(text));
      session.unread = session.id !== this.activeId;
      this.changed();
    } else if (event.kind === 'exited') {
      const session = this.sessions.find((item: TerminalSession) => item.id === event.id);
      if (session) { session.exited = true; this.changed(); }
    } else if (event.kind === 'status') {
      this.closeStatus(event.id, event.busy === true);
    } else if (event.kind === 'error') {
      this.opening = Math.max(0, this.opening - 1);
      this.onScreenChange?.();
      this.error(event.message || '终端操作失败');
    }
  }
}
