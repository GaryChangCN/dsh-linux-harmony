// SPDX-License-Identifier: GPL-2.0-only
export interface PortRule {
  host: number;
  guest: number;
}

export function portRules(values: number[]): PortRule[] {
  const rules: PortRule[] = [];
  for (let i = 0; i + 1 < values.length; i += 2) {
    rules.push({ host: values[i], guest: values[i + 1] });
  }
  return rules;
}

export function portError(code: number): string {
  switch (code) {
    case -2: return '手机端口已被占用，请释放端口后重试';
    case -3: return '未能关闭映射，请重试';
    case -4: return '最多开启 16 条开发映射，请先关闭一条';
    case -5: return '端口无效或已保留';
    default: return '端口映射不可用，请检查 Linux 运行状态和运行库版本';
  }
}

export function validatePorts(host: string, guest: string, rules: PortRule[]): string {
  if (!/^\d{1,5}$/.test(guest) || Number(guest) < 1 || Number(guest) > 65535) return 'Linux 端口范围为 1–65535';
  if (!/^\d{1,5}$/.test(host) || Number(host) < 1024 || Number(host) > 65535) return '手机端口范围为 1024–65535';
  if (Number(host) === 8080 || Number(guest) === 8080) return '8080 已为 DSH 对话和登录保留';
  if (rules.some((rule: PortRule) => rule.host === Number(host))) return '该手机端口已有映射';
  return '';
}

export function localPort(link: string): number {
  const match = /^https?:\/\/(?:localhost|127\.0\.0\.1|0\.0\.0\.0|10\.0\.2\.15|\[::1\]):(\d{1,5})(?:[/?#][^\s\\]*)?$/i.exec(link);
  if (!match) return 0;
  const port = Number(match[1]);
  return port === 8080 || port > 65535 ? 0 : port;
}

export function previewLink(link: string, rules: PortRule[]): string {
  const port = localPort(link);
  if (!port) return '';
  const rule = rules.find((item: PortRule) => item.guest === port && item.host !== 8080);
  if (!rule) return '';
  return link.replace(/\/\/[^/?#]+/, '//127.0.0.1:' + rule.host);
}
