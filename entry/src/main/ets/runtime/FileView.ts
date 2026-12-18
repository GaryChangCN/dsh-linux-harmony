// SPDX-License-Identifier: GPL-2.0-only
export const WORKSPACE = '~/Documents/deepseek-harness/default-workspace';

export function fileType(name: string): string {
  const ext = name.substring(name.lastIndexOf('.') + 1).toLowerCase();
  if (!name.includes('.')) return '文件';
  if (['png', 'jpg', 'jpeg', 'webp', 'gif', 'heic', 'svg', 'bmp'].includes(ext)) return '图片';
  if (['zip', 'gz', 'tar', 'bz2', 'xz', 'zst', '7z', 'rar'].includes(ext)) return '压缩包';
  if (['m4a', 'mp3', 'wav', 'flac', 'ogg'].includes(ext)) return '音频';
  if (['mp4', 'mov', 'webm', 'mkv'].includes(ext)) return '视频';
  if (['js', 'ts', 'ets', 'c', 'cpp', 'h', 'rs', 'go', 'sh', 'py', 'java', 'html', 'css'].includes(ext)) return '代码';
  if (['md', 'txt', 'log', 'csv', 'json', 'yaml', 'yml', 'xml', 'toml'].includes(ext)) return '文本';
  if (['pdf', 'doc', 'docx', 'xlsx', 'pptx'].includes(ext)) return '文档';
  return '文件';
}

export function visibleFiles(files: string[], query: string, order: string): string[] {
  const term = query.trim().toLowerCase();
  return files.filter((name: string) => name.toLowerCase().includes(term)).sort((a: string, b: string) => {
    if (order === '类型') {
      const type = fileType(a).localeCompare(fileType(b));
      if (type) return type;
    }
    return order === '名称降序' ? b.localeCompare(a) : a.localeCompare(b);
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
