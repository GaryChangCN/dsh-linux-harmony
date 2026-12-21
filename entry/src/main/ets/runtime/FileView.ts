// SPDX-License-Identifier: GPL-2.0-only
export const HOME = '/home/dsh';
export const DOCUMENTS = HOME + '/Documents';
export const WORKSPACE = DOCUMENTS + '/deepseek-harness/default-workspace';

export interface FileEntry {
  name: string;
  kind: string;
}

export interface Place {
  path: string;
  title: string;
}

export const PLACES: Place[] = [
  { path: WORKSPACE, title: '工作区' },
  { path: HOME, title: '主目录' },
  { path: DOCUMENTS, title: '文档' },
  { path: '/', title: '根目录' }
];

export interface Folder {
  path: string;
  entries: FileEntry[];
  writable: boolean;
  hidden: boolean;
  truncated: boolean;
}

export function emptyFolder(path: string = WORKSPACE, hidden: boolean = false): Folder {
  return { path, entries: [], writable: false, hidden, truncated: false };
}

export function childPath(path: string, name: string): string {
  return (path === '/' ? '' : path) + '/' + name;
}

export function parentPath(path: string): string {
  return path.slice(0, path.lastIndexOf('/')) || '/';
}

export function breadcrumbs(path: string): Place[] {
  const result: Place[] = [{ path: '/', title: '/' }];
  let current = '/';
  for (const part of path.split('/')) {
    if (!part) continue;
    current = childPath(current, part);
    result.push({ path: current, title: current === WORKSPACE ? '工作区' : part });
  }
  return result;
}

// Compact paths at a known location, keeping every target absolute.
export function pathBar(path: string, wide: boolean): Place[] {
  const items = breadcrumbs(path);
  if (wide) return items;
  const workspace = items.findIndex((item: Place) => item.path === WORKSPACE);
  if (workspace >= 0) return items.slice(workspace);
  if (path.startsWith(HOME + '/')) {
    return [{ title: '~', path: HOME }, ...items.slice(3)];
  }
  return items;
}

export function gridColumns(width: number): number {
  // 10 vp outer margins, 5 vp gutters, 81 vp minimum tile width.
  return Math.max(3, Math.floor((width - 15) / 86));
}

export function entryType(item: FileEntry): string {
  switch (item.kind) {
    case 'folder': return '文件夹';
    case 'link': return '符号链接';
    case 'file': return fileType(item.name);
    default: return '特殊文件';
  }
}

export function fileType(name: string): string {
  const ext = name.substring(name.lastIndexOf('.') + 1).toLowerCase();
  if (!name.includes('.')) return '文件';
  if (['png', 'jpg', 'jpeg', 'webp', 'gif', 'heic', 'svg', 'bmp'].includes(ext)) return '图片';
  if (['zip', 'gz', 'tar', 'bz2', 'xz', 'zst', '7z', 'rar'].includes(ext)) return '压缩包';
  if (['m4a', 'mp3', 'wav', 'flac', 'ogg'].includes(ext)) return '音频';
  if (['mp4', 'mov', 'webm', 'mkv'].includes(ext)) return '视频';
  if (['js', 'jsx', 'mjs', 'cjs', 'ts', 'tsx', 'vue', 'svelte', 'ets', 'c', 'cpp', 'h', 'rs', 'go', 'sh', 'py', 'java', 'html', 'css', 'scss', 'sql'].includes(ext)) return '代码';
  if (['md', 'mdx', 'txt', 'log', 'csv', 'json', 'yaml', 'yml', 'xml', 'toml'].includes(ext)) return '文本';
  if (['pdf', 'doc', 'docx', 'xlsx', 'pptx'].includes(ext)) return '文档';
  return '文件';
}

export function fileSummary(count: number, total: number, query: string): string {
  return query.trim() ? count + ' / ' + total + ' 项' : total + ' 项';
}

export function visibleFiles(files: FileEntry[], query: string, order: string): FileEntry[] {
  const term = query.trim().toLowerCase();
  return files.filter((item: FileEntry) => item.name.toLowerCase().includes(term)).sort((a: FileEntry, b: FileEntry) => {
    if ((a.kind === 'folder') !== (b.kind === 'folder')) return a.kind === 'folder' ? -1 : 1;
    if (order === '类型') {
      const type = entryType(a).localeCompare(entryType(b));
      if (type) return type;
    }
    return order === '名称降序' ? b.name.localeCompare(a.name) : a.name.localeCompare(b.name);
  });
}

export interface FilePreview {
  size: number;
  text: string;
  truncated: boolean;
  binary: boolean;
}

export function describePreview(size: number, bytes: number, text: string): FilePreview {
  if (!Number.isSafeInteger(size) || size < bytes || bytes < 0 || (size > 0 && !bytes)) {
    throw new Error('读取不完整，请刷新重试');
  }
  const binary = /[\x00-\x08\x0b\x0e-\x1f\ufffd]/.test(text);
  return { size, text: binary ? '' : text, truncated: size > bytes, binary };
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KiB';
  return (bytes / 1048576).toFixed(1) + ' MiB';
}

// Never resolve paths on the phone. Leave spaces intact and refuse parent
// traversal, just as the guest broker does when opening each component.
export function directoryPath(input: string): string {
  const path = input === '~' || input.startsWith('~/') ? HOME + input.slice(1) : input;
  if (!path.startsWith('/') || /[\u0000\r\n]/.test(path)) return '';
  const parts = path.split('/').filter((part: string) => !!part && part !== '.');
  if (parts.includes('..')) return '';
  return '/' + parts.join('/');
}
