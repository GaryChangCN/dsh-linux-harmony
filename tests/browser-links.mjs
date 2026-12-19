// SPDX-License-Identifier: GPL-2.0-only
import assert from 'node:assert/strict'
import { runInNewContext } from 'node:vm'
import { WEB_ORIGIN, LOGIN_POPUP, isLoginLink, isExternalLink } from '../entry/src/main/ets/runtime/BrowserLinks.ts'

const login = 'https://platform.deepseek.com/dsh/authorize?request=fixture&theme=dark'
const calls = []
const location = { origin: WEB_ORIGIN, assign: url => calls.push(url) }
const window = { location, open: url => calls.push(url) }
window.top = window
runInNewContext(LOGIN_POPUP, {window, location, URL})
const popup = () => window.open('about:blank', '_blank')
const pending = popup()
pending.opener = null
assert.equal(pending.closed, false)
assert.deepEqual(calls, [])
await Promise.resolve()
pending.location.replace(login)
pending.location.replace(login)
const cancelled = popup()
cancelled.close()
cancelled.location.replace(login)
assert.equal(isLoginLink(login), true)
for (const link of ['javascript:alert(1)', WEB_ORIGIN + '/?token=fixture', 'file:///data/test',
  'https://platform.deepseek.com@other.test/dsh/authorize', 'https://platform.deepseek.com.evil.test/dsh/authorize',
  'https://platform.deepseek.com/dsh/authorize#bad']) {
  popup().location.replace(link)
  assert.equal(isLoginLink(link), false)
}
assert.deepEqual(calls, [login])
window.open('https://example.com/', '_blank')
assert.equal(calls.pop(), 'https://example.com/')
assert.equal(isExternalLink('https://example.com/'), true)
for (const link of [WEB_ORIGIN, 'http://localhost:8080', 'file:///data/test', 'javascript:alert(1)', 'https://a@b.com/']) {
  assert.equal(isExternalLink(link), false)
}

// A failed dispatch is retryable only briefly. Success, timeout, a newer
// attempt or a service restart must never bring back an older destination.
const { LoginHandoff } = await import('../entry/src/main/ets/runtime/BrowserLinks.ts')
const handoff = new LoginHandoff()
assert.equal(handoff.begin('https://example.com/', 0), -1)
assert.equal(handoff.takeRetry(10), '')
const older = handoff.begin(login, 100)
const newer = handoff.begin(login + '&attempt=2', 200)
assert.equal(handoff.finish(older, false), false)
assert.equal(handoff.finish(newer, false), true)
assert.equal(handoff.takeRetry(300), login + '&attempt=2')
assert.equal(handoff.takeRetry(301), '')
assert.equal(handoff.finish(handoff.begin(login, 400), true), true)
assert.equal(handoff.takeRetry(401), '')
handoff.finish(handoff.begin(login, 500), false)
assert.equal(handoff.takeRetry(60500), '')
const stale = handoff.begin(login, 61000)
handoff.reset()
assert.equal(handoff.finish(stale, false), false)
assert.equal(handoff.takeRetry(62000), '')

const { THEME_OBSERVER, themeMessage, frameDark } = await import('../entry/src/main/ets/theme/WebTheme.ts')
function observe(origin, top = true, actions) {
  const messages = []
  let mode = 'system', update, click, time = 0
  const root = {getAttribute(name) { assert.equal(name, 'data-ds-theme-source'); return mode }}
  class MutationObserver {
    constructor(fn) { update = fn }
    observe(el, options) {
      assert.equal(el, root)
      assert.deepEqual([...options.attributeFilter], ['data-ds-theme-source'])
    }
  }
  const document = {documentElement: root, addEventListener(name, fn, capture) {
    if (name === 'click') { assert.equal(capture, true); click = fn; return }
    assert.equal(name, 'DOMContentLoaded')
    fn()
  }}
  const location = {origin}
  const window = {location, open() {}}
  window.top = top ? window : {}
  runInNewContext(LOGIN_POPUP + THEME_OBSERVER, {
    window, location, document, MutationObserver, performance: {now: () => time}, console: {debug: s => messages.push(s)}
  })
  if (actions) {
    for (const action of actions) {
      if (typeof action === 'number') time += action
      else if (action?.startsWith('click')) {
        click({isTrusted: action !== 'click:synthetic', target: {closest(selector) {
          assert.equal(selector, 'button[aria-pressed][class*="_themeCube"]')
          if (action === 'click:other') return null
          return {getAttribute(name) { assert.equal(name, 'aria-pressed'); return 'false' }}
        }}})
      } else { mode = action; update() }
    }
    return messages
  }
  for (const next of ['dark', 'dark', 'light', 'unknown']) { mode = next; update?.() }
  return messages.map(themeMessage)
}
assert.deepEqual(observe(WEB_ORIGIN), ['system', 'dark', 'light', 'system'])
assert.deepEqual(observe(WEB_ORIGIN, false), [])
assert.deepEqual(observe('https://example.com'), [])
assert.equal(themeMessage('dsh:canvas:dark:unexpected'), '')
// A trusted Web appearance choice briefly applies, then the host restores
// the old value. Intentional reversals and navigation must stay quiet.
assert.deepEqual(observe(WEB_ORIGIN, true, ['click', 'light', 3400, 'system', 'system']),
  ['dsh:canvas:system', 'dsh:canvas:light', 'dsh:canvas:system', 'dsh:theme:reverted'])
for (const actions of [
  ['dark', 'system'], ['click:synthetic', 'light', 'system'], ['click:other', 'dark', 'system'],
  ['click', 'light', 'click', 'system'], ['click', 'light', 16000, 'system'],
  ['click', 2100, 'dark', 'system'], ['click', 'light', null, 'system'], ['click', 'dark', 'light']
]) {
  assert.ok(!observe(WEB_ORIGIN, true, actions).includes('dsh:theme:reverted'))
}
for (const dark of [true, false]) {
  assert.equal(frameDark(dark, true, 'system'), dark)
  assert.equal(frameDark(dark, true, 'dark'), true)
  assert.equal(frameDark(dark, true, 'light'), false)
  assert.equal(frameDark(dark, false, dark ? 'light' : 'dark'), dark)
}

// A cancelled or superseded Web popup cannot navigate or invalidate the new
// attempt. The two lifecycle markers never contain the authorization URL.
const signals = []
const navigation = []
const origin = {origin: WEB_ORIGIN, assign: url => navigation.push(url)}
const browser = {open() {}, location: origin}
browser.top = browser
runInNewContext(LOGIN_POPUP, {
  window: browser, location: origin, URL, console: {debug: message => signals.push(message)}
})
const first = browser.open('about:blank', '_blank')
const second = browser.open('about:blank', '_blank')
first.location.replace(login)
first.close()
second.location.replace(login)
second.close()
second.close()
assert.deepEqual(navigation, [login])
assert.deepEqual(signals, ['dsh:popup:begin', 'dsh:popup:begin', 'dsh:popup:close'])

// Exercise the real ArkTS monitor with an in-memory NetworkKit stand-in.
const { readFileSync } = await import('node:fs')
const { stripTypeScriptTypes } = await import('node:module')
const code = readFileSync(new URL('../entry/src/main/ets/runtime/NetworkMonitor.ets', import.meta.url), 'utf8')
const watchers = [], queries = [], changes = []
const connection = {
  hasDefaultNet() { return new Promise((resolve, reject) => queries.push({resolve, reject})) },
  createNetConnection() {
    const watcher = {
      register(done) { this.registered = done },
      on(event, fn) { this[event] = fn },
      unregister() { this.stopped = true }
    }
    watchers.push(watcher)
    return watcher
  }
}
let delayed
const NetworkMonitor = runInNewContext(stripTypeScriptTypes(code
  .replace("import { connection } from '@kit.NetworkKit';", '')
  .replace('export class NetworkMonitor', 'class NetworkMonitor')) + '\nNetworkMonitor', {
  connection,
  setTimeout(fn) { delayed = fn; return 1 },
  clearTimeout() { delayed = undefined }
})
const monitor = new NetworkMonitor(offline => changes.push(offline))
const settle = () => new Promise(resolve => setImmediate(resolve))
monitor.start()
monitor.start()
assert.equal(watchers.length, 1)
watchers[0].registered()
queries[1].resolve(false)
await settle()
queries[0].resolve(true)
await settle()
assert.deepEqual(changes, [true])
watchers[0].netAvailable()
queries[2].resolve(true)
await settle()
assert.deepEqual(changes, [true, false])
watchers[0].netLost()
assert.equal(typeof delayed, 'function')
watchers[0].netAvailable()
assert.equal(delayed, undefined)
queries[3].resolve(true)
await settle()
watchers[0].netLost()
delayed()
queries[4].resolve(false)
await settle()
assert.equal(changes.at(-1), true)
const manual = monitor.check()
queries[5].resolve(true)
assert.equal(await manual, true)
watchers[0].netUnavailable()
monitor.stop()
queries[6].resolve(false)
await settle()
assert.equal(changes.at(-1), false)
assert.equal(watchers[0].stopped, true)
monitor.start()
monitor.stop()
watchers[1].registered()
assert.equal(watchers[1].stopped, true)
monitor.start()
watchers[2].registered(new Error('registration denied'))
queries[8].reject(new Error('unknown network status'))
await settle()
assert.equal(changes.at(-1), false)
monitor.stop()
