// SPDX-License-Identifier: GPL-2.0-only
import { fileIo as fs, picker, fileUri } from '@kit.CoreFileKit';
import { common } from '@kit.AbilityKit';
import { util } from '@kit.ArkTS';
import { TerminalSessions } from '../input/TerminalSessions';

const BLOCK = 12288;

export class Workspace {
  private channel: TerminalSessions;
  private selector: picker.DocumentViewPicker;
  private cache: string;
  private codec: util.Base64Helper = new util.Base64Helper();

  constructor(channel: TerminalSessions, context: common.UIAbilityContext) {
    this.channel = channel;
    this.cache = context.cacheDir + '/dsh-export.tmp';
    this.selector = new picker.DocumentViewPicker(context);
  }

  async upload(progress: (value: number) => void): Promise<string> {
    const uris = await this.selector.select({ maxSelectNumber: 1 });
    if (!uris.length) return '';
    const name = new fileUri.FileUri(uris[0]).name;
    const file = await fs.open(uris[0], fs.OpenMode.READ_ONLY);
    try {
      const size = (await fs.stat(file.fd)).size;
      await this.channel.exchange({ id: 'dsh', op: 'import', name: name, size: size });
      let offset = 0;
      do {
        const buffer = new ArrayBuffer(Math.min(BLOCK, size - offset));
        const n = size === 0 ? 0 : await fs.read(file.fd, buffer);
        if (n === 0 && size !== 0) throw new Error('读取文件失败');
        const data = n === 0 ? '' : this.codec.encodeToStringSync(new Uint8Array(buffer, 0, n));
        const result = await this.channel.exchange({ id: 'dsh', op: 'write_file', offset: offset, data: data });
        offset += n;
        if (result.offset !== offset) throw new Error('文件长度不符');
        progress(size ? Math.round(100 * offset / size) : 100);
      } while (offset < size);
      return name;
    } finally {
      await fs.close(file);
    }
  }

  async download(name: string, progress: (value: number) => void): Promise<boolean> {
    // Buffer the guest transfer before the system picker creates any file.
    try {
      await this.receive(name, progress);
      const uris = await this.selector.save({ newFileNames: [name] });
      if (!uris.length) return false;
      const dest = await fs.open(uris[0], fs.OpenMode.WRITE_ONLY | fs.OpenMode.TRUNC);
      try {
        await fs.copyFile(this.cache, dest.fd);
      } finally {
        await fs.close(dest);
      }
      return true;
    } finally {
      if (fs.accessSync(this.cache)) await fs.unlink(this.cache);
    }
  }

  private async receive(name: string, progress: (value: number) => void): Promise<void> {
    const result = await this.channel.exchange({ id: 'dsh', op: 'export', name: name });
    const size = result.size ?? 0;
    const file = await fs.open(this.cache, fs.OpenMode.CREATE | fs.OpenMode.WRITE_ONLY | fs.OpenMode.TRUNC);
    try {
      let offset = 0;
      do {
        const reply = await this.channel.exchange({ id: 'dsh', op: 'read_file', offset: offset });
        if (reply.data) {
          const bytes = this.codec.decodeSync(reply.data);
          const n = await fs.write(file.fd, bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
          if (n !== bytes.length) throw new Error('写入不完整');
          offset += n;
        } else if (size) throw new Error('文件传输中断');
        if (reply.offset !== offset) throw new Error('文件长度不符');
        progress(size ? Math.round(100 * offset / size) : 100);
      } while (offset < size);
    } finally {
      await fs.close(file);
    }
  }
}
