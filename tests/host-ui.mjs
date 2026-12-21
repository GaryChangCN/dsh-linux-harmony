// SPDX-License-Identifier: GPL-2.0-only
import { keepDraft, startupSteps, startupStep, servicePhase, recoveryAction } from '../entry/src/main/ets/runtime/Startup.ts'
import { NAV_SIZE, navX, navY, navFraction } from '../entry/src/main/ets/runtime/ChatNavigation.ts'
import assert from 'node:assert/strict'
import { splitTerminalLine, terminalInk } from '../entry/src/main/ets/input/TerminalLine.ts'
import { visibleFiles, describePreview, fileType, fileSize, breadcrumbs, pathBar, gridColumns, childPath, parentPath, entryType, HOME, WORKSPACE } from '../entry/src/main/ets/runtime/FileView.ts'

assert.equal(servicePhase('starting', 'failed'), 'failed')
assert.equal(servicePhase('ready', 'failed'), 'interrupted')
assert.equal(servicePhase('ready', 'stopping'), 'stopping')
assert.equal(servicePhase('interrupted', 'starting'), 'starting')
assert.equal(recoveryAction(false, false, 'interrupted', true), '重启 DSH 服务')
assert.equal(recoveryAction(false, false, 'interrupted', false), '重新启动环境')

for (const [width, height] of [[370, 738], [740, 320], [820, 1090], [120, 130], [32, 36]]) {
  const left = navX(width, false)
  const right = navX(width, true)
  assert.equal(navX(width, true, -10000), left)
  assert.equal(navX(width, false, 10000), right)
  assert.ok(left >= 0 && right <= Math.max(0, width - NAV_SIZE))
  const top = navY(height, 0.35, -10000)
  const bottom = navY(height, 0.35, 10000)
  assert.ok(top >= 0 && top <= bottom && bottom <= Math.max(0, height - NAV_SIZE))
  for (const y of [top, bottom, navY(height, 0.35)]) {
    assert.ok(Math.abs(navY(height, navFraction(height, y)) - y) < 0.001)
  }
}
assert.equal(navY(738, 1) + NAV_SIZE, 738 - 144)
assert.ok(navY(320, navFraction(738, navY(738, 1))) + NAV_SIZE <= 320)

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

const source = ['demo.TS', 'image.PNG', 'a.ts', '说明.md', 'z.tar.gz'].map(name => ({ name, kind: 'file' }))
const names = (files, query, order) => visibleFiles(files, query, order).map(f => f.name)
assert.deepEqual(names(source, ' .tS ', '名称升序'), ['a.ts', 'demo.TS'])
assert.deepEqual(names(source, '.ts', '名称降序'), ['demo.TS', 'a.ts'])
assert.deepEqual(names(source, '说明', '类型'), ['说明.md'])
assert.deepEqual(visibleFiles([], '', '类型'), [])
assert.deepEqual(names(source, '***', '类型'), [])
const sorted = names(source, '', '类型')
assert.equal(sorted.indexOf('a.ts') + 1, sorted.indexOf('demo.TS'))
assert.equal(source[0].name, 'demo.TS')
const mixed = [...source, { name: '项目', kind: 'folder' }, { name: 'bin', kind: 'link' }]
for (const order of ['名称升序', '名称降序', '类型']) assert.equal(names(mixed, '', order)[0], '项目')
assert.equal(entryType(mixed.at(-1)), '符号链接')
assert.equal(parentPath('/'), '/')
assert.equal(parentPath('/usr'), '/')
assert.equal(childPath('/', 'usr'), '/usr')
assert.equal(childPath(HOME, '资料 1'), '/home/dsh/资料 1')
assert.deepEqual(breadcrumbs('/'), [{ title: '/', path: '/' }])
assert.equal(breadcrumbs(WORKSPACE).at(-1).path, WORKSPACE)
assert.equal(breadcrumbs(WORKSPACE)[2].path, HOME)
assert.equal(breadcrumbs('/a/a/a').at(-2).path, '/a/a')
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

for (const restart of [false, true]) {
  const phases = restart ? ['starting', 'ready'] : ['disk', 'linux', 'starting', 'ready']
  assert.equal(startupSteps(restart).length, phases.length)
  phases.forEach((phase, i) => assert.equal(startupStep(phase, restart), i))
  assert.equal(startupStep('failed', restart), -1)
  assert.equal(startupStep('stopping', restart), -1)
}

assert.deepEqual(pathBar('/', false), [{ title: '/', path: '/' }])
assert.deepEqual(pathBar(WORKSPACE, false), [{ title: '工作区', path: WORKSPACE }])
assert.deepEqual(pathBar(WORKSPACE + '/src', false).map(item => item.path), [WORKSPACE, WORKSPACE + '/src'])
assert.deepEqual(pathBar(HOME + '/src', false), [{ title: '~', path: HOME }, { title: 'src', path: HOME + '/src' }])
assert.deepEqual(pathBar(WORKSPACE + '-copy', false).at(-1).title, 'default-workspace-copy')
assert.deepEqual(pathBar('/home/dsh-other/src', false), breadcrumbs('/home/dsh-other/src'))
assert.deepEqual(pathBar(WORKSPACE, true), breadcrumbs(WORKSPACE))
assert.deepEqual([320, 358, 359, 366, 600].map(gridColumns), [3, 3, 4, 4, 6])

const { directoryPath } = await import('../entry/src/main/ets/runtime/FileView.ts')
assert.equal(directoryPath('~'), HOME)
assert.equal(directoryPath('~/中文 文件/./'), HOME + '/中文 文件')
assert.equal(directoryPath('/usr//local/'), '/usr/local')
assert.equal(directoryPath('///'), '/')
assert.equal(directoryPath('/space '), '/space ')
for (const path of ['', 'file', '../etc', '~/../etc', '/tmp/..', '~someone', '/etc\n', '/bad\x00name']) {
  assert.equal(directoryPath(path), '')
}
const { needsConfirmation } = await import('../entry/src/main/ets/input/TerminalLine.ts')
assert.equal(needsConfirmation('uname -m'), false)
for (const command of ['ls\n', 'ls\rwhoami', 'pwd\r\nls']) assert.equal(needsConfirmation(command), true)
assert.equal(recoveryAction(true, true, 'ready', true), '恢复 Linux')
assert.equal(recoveryAction(false, true, 'ready', true), '重新加载页面')
assert.equal(recoveryAction(false, false, 'stopped', true), '启动 DSH')
assert.equal(recoveryAction(false, false, 'failed', true), '重试启动服务')
assert.equal(recoveryAction(false, false, 'failed', false), '重新启动环境')
assert.equal(recoveryAction(false, false, 'missing', false), '')

const { DARK_CANVAS, LIGHT_CANVAS } = await import('../entry/src/main/ets/theme/WebTheme.ts')
const { readFileSync } = await import('node:fs')

// The first frame accepts input, even when Linux or DSH is still cold.
assert.equal(keepDraft('', false), false)
assert.equal(keepDraft('', true), true) // composing with an IME
assert.equal(keepDraft('项目需求', false), true)
assert.equal(keepDraft('  ', false), true)
const host = name => readFileSync(new URL('../entry/src/main/ets/' + name + '.ets', import.meta.url), 'utf8')
const page = host('pages/Index')
const startView = page.slice(page.indexOf('  draftEditor()'), page.indexOf('  conversation()'))
assert.match(startView, /TextArea[\s\S]+startup-draft/)
assert.doesNotMatch(startView, /LoadingProgress|waitSeconds/)
assert.match(page, /private chatReady[\s\S]*?!keepDraft\(this.draft, this.editingDraft\)/)
for (const pane of ['WorkspacePane', 'SettingsPanel', 'TerminalPane']) {
  const arrows = [...host('components/' + pane).matchAll(/sys\.symbol\.chevron_(?:right|down)'\)\)\.fontSize\((\d+)\)\.width\((\d+)\)\.height\((\d+)\)/g)]
  assert.ok(arrows.length >= (pane === 'TerminalPane' ? 1 : 2), pane)
  for (const [,size,w,h] of arrows) {
    // HarmonyOS measured the right chevron at half its nominal font size.
    assert.ok(Number(size) >= 20 && Number(w) >= 16 && Number(h) >= 20)
  }
}
for (const [mode, color] of [['base', LIGHT_CANVAS], ['dark', DARK_CANVAS]]) {
  const file = new URL(`../entry/src/main/resources/${mode}/element/color.json`, import.meta.url)
  const { color: colors } = JSON.parse(readFileSync(file, 'utf8'))
  assert.equal(colors.find(c => c.name === 'start_bg').value, color)
}
assert.equal(DARK_CANVAS, '#151517')
assert.equal(LIGHT_CANVAS, '#FFFFFF')

// Run native preference handling with a fallible in-memory storage adapter.
// A failed mode change must not ride along with a later accent write.
const { runInNewContext } = await import('node:vm')
const { stripTypeScriptTypes } = await import('node:module')
{
  const source = page.slice(page.indexOf('  private async copyDraft()'), page.indexOf('  @Builder\n  draftEditor()'))
  const copied = []
  let finish
  const pasteboard = {
    MIMETYPE_TEXT_PLAIN: 'text/plain',
    ShareOption: { LOCALDEVICE: 'local' },
    createData(type, text) {
      return { type, text, getProperty: () => ({}), setProperty(p) { this.scope = p.shareOption } }
    },
    getSystemPasteboard: () => ({
      setData(data) {
        copied.push([data.type, data.text, data.scope])
        return new Promise((resolve, reject) => { finish = ok => ok ? resolve() : reject(new Error()) })
      }
    })
  }
  const editor = runInNewContext(stripTypeScriptTypes('class Editor {\n' + source + '\n}\nnew Editor()'), { pasteboard })
  editor.toast = () => {}
  editor.draft = 'one'
  let completion = editor.copyDraft()
  await editor.copyDraft()
  assert.deepEqual(copied, [['text/plain', 'one', 'local']])
  editor.draft = 'two'
  finish(true)
  await completion
  assert.equal(editor.draft, 'two')
  completion = editor.copyDraft()
  finish(false)
  await completion
  assert.equal(editor.draft, 'two')
  completion = editor.copyDraft()
  finish(true)
  await completion
  assert.equal(editor.draft, '')
  assert.equal(editor.copyingDraft, false)
}
const appearance = readFileSync(new URL('../entry/src/main/ets/theme/Appearance.ets', import.meta.url), 'utf8')
const app = new Map()
let disk = new Map([['mode', 'dark'], ['accent', 'green']])
let cache = new Map(disk), fault = '', writes = 0
const prefs = {
  getSync: (key, fallback) => cache.get(key) ?? fallback,
  putSync(key, value) {
    if (fault === 'put') throw new Error('write unavailable')
    cache.set(key, value)
  },
  deleteSync: key => cache.delete(key),
  flushSync() {
    if (fault === 'flush') throw new Error('disk full')
    disk = new Map(cache)
    writes++
  }
}
const context = {config: {colorMode: 0}, getApplicationContext: () => ({setColorMode() {}})}
const {initializeAppearance, applyAppearance, saveAppearance} = runInNewContext(
  stripTypeScriptTypes(appearance.replace(/^import .*$/gm, '').replace(/^export /gm, '')) +
    '\n({initializeAppearance, applyAppearance, saveAppearance})', {
    AppStorage: {get: key => app.get(key), setOrCreate: (key, value) => app.set(key, value)},
    DARK_CANVAS, LIGHT_CANVAS, frameDark: dark => dark,
    window: {getLastWindow: () => Promise.reject(new Error('no native window'))},
    ConfigurationConstant: {ColorMode: {COLOR_MODE_DARK: 0, COLOR_MODE_LIGHT: 1, COLOR_MODE_NOT_SET: -1}},
    preferences: {getPreferencesSync() {
      if (fault === 'read') throw new Error('no preferences')
      return prefs
    }}
  })
fault = 'read'
initializeAppearance(context)
applyAppearance(context)
assert.equal(writes, 0)
fault = ''
initializeAppearance(context)
applyAppearance(context)
assert.equal(writes, 0)
for (fault of ['read', 'put', 'flush']) {
  assert.equal(saveAppearance(context, 'mode', 'light'), false)
  assert.equal(app.get('appearanceMode'), 'dark')
  assert.equal(app.get('appPalette').dark, true)
  assert.equal(cache.get('mode'), 'dark')
}
fault = ''
assert.equal(saveAppearance(context, 'accent', 'purple'), true)
assert.equal(disk.get('mode'), 'dark')
assert.equal(disk.get('accent'), 'purple')
assert.equal(saveAppearance(context, 'mode', 'light'), true)
assert.equal(disk.get('mode'), 'light')
assert.equal(app.get('appPalette').dark, false)
assert.equal(writes, 2)

const { fileSummary } = await import('../entry/src/main/ets/runtime/FileView.ts')
assert.equal(fileSummary(18, 18, '  '), '18 项')
assert.equal(fileSummary(0, 18, 'test'), '0 / 18 项')
assert.equal(fileSummary(5, 8192, '中文'), '5 / 8192 项')
for (const file of ['App.tsx', 'main.jsx', 'Home.VUE', 'style.scss', 'page.svelte', 'server.mjs']) {
  assert.equal(fileType(file), '代码')
}

// Only report the state of the local DSH composer. A tool row left in the
// transcript after the turn closes must not keep the native UI busy.
const { CHAT_ACTIVITY, activityLabel } = await import('../entry/src/main/ets/runtime/ChatActivity.ts')
{
  const messages = []
  let change, tick, pending = false, running = false, tool = false
  const top = {}
  const environment = {
    location: { origin: 'http://127.0.0.1:8080' }, window: top,
    console: { info: msg => messages.push(msg) },
    setTimeout: fn => { assert.equal(tick, undefined); tick = fn },
    document: {
      addEventListener: (type, fn) => { assert.equal(type, 'DOMContentLoaded'); fn() },
      querySelector: selector => {
        if (selector.includes('[data-approval-key]')) return pending
        if (selector.includes('[data-chat-running]')) return running
        if (selector.includes('[data-tool]')) return tool
        assert.fail(selector)
      }
    },
    MutationObserver: class {
      constructor(fn) { change = fn }
      observe() {}
    }
  }
  top.top = top
  runInNewContext(CHAT_ACTIVITY, { ...environment, window: { top } })
  runInNewContext(CHAT_ACTIVITY, { ...environment, location: { origin: 'http://127.0.0.1:8765' } })
  assert.deepEqual(messages, [])
  runInNewContext(CHAT_ACTIVITY, environment)
  const flush = () => { change(); change(); tick(); tick = undefined }
  running = true; flush(); flush()
  tool = true; flush()
  pending = true; flush()
  pending = false; flush()
  running = false; flush()
  assert.deepEqual(messages.map(activityLabel), ['', '生成中', '执行中', '待审批', '执行中', ''])
  assert.equal(activityLabel('dsh:activity:approval:unknown'), '')
  assert.doesNotMatch(CHAT_ACTIVITY, /textContent|innerText|innerHTML|getAttribute|\.click\(/)
}
