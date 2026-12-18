// SPDX-License-Identifier: GPL-2.0-only
import assert from 'node:assert/strict'
import { splitTerminalLine, terminalInk } from '../entry/src/main/ets/input/TerminalLine.ts'
import { visibleFiles, describePreview, fileType, fileSize } from '../entry/src/main/ets/runtime/FileView.ts'

const plain = { text: 'hello', foreground: -1, background: -1, bold: false }
const color = { text: 'world\nready\nuser', foreground: 0xabcdef, background: 0x123456, bold: true }
const prompt = { ...plain, text: '$ ' }
const screen = splitTerminalLine([plain, color, prompt])
assert.deepEqual(screen.history, [plain, { ...color, text: 'world\nready' }])
assert.deepEqual(screen.line, [{ ...color, text: 'user' }, prompt])
assert.equal(screen.hasHistory, true)
assert.equal(color.text, 'world\nready\nuser')
assert.deepEqual(splitTerminalLine([prompt]), { history: [], line: [prompt], hasHistory: false })
assert.deepEqual(splitTerminalLine([{ ...plain, text: '\n' }]), { history: [], line: [], hasHistory: true })
assert.deepEqual(splitTerminalLine([]), { history: [], line: [], hasHistory: false })

assert.equal(terminalInk(0x97e5bf, -1, true), 0x97e5bf)
assert.equal(terminalInk(0x101010, -1, false), 0x101010)
assert.equal(terminalInk(0x97e5bf, 0x000000, false), 0x97e5bf)
assert.ok(terminalInk(0x97e5bf, -1, false) < 0x97e5bf)
assert.ok(terminalInk(0x101010, -1, true) > 0x101010)

const source = ['demo.TS', 'image.PNG', 'a.ts', '说明.md', 'z.tar.gz']
assert.deepEqual(visibleFiles(source, ' .tS ', '名称升序'), ['a.ts', 'demo.TS'])
assert.deepEqual(visibleFiles(source, '.ts', '名称降序'), ['demo.TS', 'a.ts'])
assert.deepEqual(visibleFiles(source, '说明', '类型'), ['说明.md'])
assert.deepEqual(visibleFiles([], '', '类型'), [])
assert.deepEqual(visibleFiles(source, '***', '类型'), [])
const sorted = visibleFiles(source, '', '类型')
assert.equal(sorted.indexOf('a.ts') + 1, sorted.indexOf('demo.TS'))
assert.equal(source[0], 'demo.TS')
assert.equal(fileType('image.PNG'), '图片')
assert.equal(fileType('z.tar.gz'), '压缩包')
assert.equal(fileType('txt'), '文件')
assert.equal(fileSize(0), '0 B')
assert.equal(fileSize(12288), '12.0 KiB')
assert.equal(fileSize(33554432), '32.0 MiB')
assert.deepEqual(describePreview(0, 0, ''), { size: 0, text: '', truncated: false, binary: false })
assert.deepEqual(describePreview(10, 6, '示例'), { size: 10, text: '示例', truncated: true, binary: false })
for (const text of ['\x00data', 'bad\ufffd', '\x1b[31m']) {
  assert.equal(describePreview(10, 5, text).binary, true)
  assert.equal(describePreview(10, 5, text).text, '')
}
assert.throws(() => describePreview(1, 0, ''))
assert.throws(() => describePreview(0, 4, 'more'))
assert.throws(() => describePreview(-1, 0, ''))
