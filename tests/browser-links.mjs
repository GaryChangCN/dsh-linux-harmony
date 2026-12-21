// SPDX-License-Identifier: GPL-2.0-only
import assert from 'node:assert/strict'
import { runInNewContext } from 'node:vm'
import { WEB_ORIGIN, LOGIN_POPUP, TAKE_LINK, isLoginLink, isExternalLink, browserDestination,
  isLoginCallback, isLoginCompletion, loginNavigation, ordinaryPage, pageHost, isPreview } from '../entry/src/main/ets/runtime/BrowserLinks.ts'

const login = 'https://platform.deepseek.com/dsh/authorize?request=fixture&theme=dark'
const calls = []
let click
const location = { origin: WEB_ORIGIN, href: WEB_ORIGIN + '/' }
const navigator = { userActivation: { isActive: true } }
const window = { location, open: url => { throw Error('Unexpected native popup') },
  addEventListener(type, handler, capture) {
    assert.equal(type, 'click')
    assert.equal(capture, true)
    click = handler
  }
}
window.top = window
const sandbox = {window, location, URL, navigator, console: {debug() {}, info(message) {
  assert.equal(message, 'dsh:browser:open')
  calls.push(runInNewContext(TAKE_LINK, sandbox))
  assert.equal(runInNewContext(TAKE_LINK, sandbox), '')
}}}
runInNewContext(LOGIN_POPUP, sandbox)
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
for (const setter of [w => { w.location = login }, w => w.location.assign(login), w => { w.location.href = login }]) {
  setter(window.open('', '_blank'))
  assert.equal(calls.pop(), login)
}
const anchor = (href, trusted, download = false) => {
  let prevented = false
  click({ isTrusted: trusted, button: 0, target: {closest: () => ({href, hasAttribute: () => download})},
    preventDefault() { prevented = true }, stopImmediatePropagation() {} })
  return prevented
}
assert.equal(anchor(login, true), true)
assert.equal(calls.pop(), login)
assert.equal(anchor('http://localhost:5173/demo?x=1', true), true)
assert.equal(calls.pop(), 'http://localhost:5173/demo?x=1')
assert.equal(anchor('https://example.org', false), false)
assert.equal(anchor('https://example.org', true, true), false)
assert.equal(anchor(WEB_ORIGIN + '/?token=fixture', true), false)
assert.equal(anchor('javascript:alert(1)', true), false)
assert.equal(anchor('https://user@example.org', true), false)
assert.deepEqual(calls, [login])
assert.equal(isExternalLink('https://example.com/'), true)
for (const link of [WEB_ORIGIN, 'http://localhost:8080', 'file:///data/test', 'javascript:alert(1)', 'https://a@b.com/']) {
  assert.equal(isExternalLink(link), false)
}

// Browser preference is only for ordinary links and already mapped previews.
const callback = WEB_ORIGIN + '/oauth/callback?state=fixture&code=fixture'
const completion = 'https://platform.deepseek.com/dsh/authorized?login_source=web'
const ordinary = 'https://example.org/page?q=1'
const preview = 'http://127.0.0.1:18080/preview?value=1'
for (const system of [true, false]) {
  assert.equal(browserDestination(login, system), 'login')
  assert.equal(browserDestination(ordinary, system), system ? 'system' : 'internal')
  assert.equal(browserDestination(preview, system), system ? 'system' : 'internal')
  for (const url of [callback, completion, WEB_ORIGIN + '/?token=fixture', 'file:///private',
    'https://platform.deepseek.com/dsh/authorize?foo=1#bad', 'http://platform.deepseek.com/dsh/authorize',
    'https://platform.deepseek.com:443/dsh/authorize#bad', 'https://user@example.org/']) {
    assert.equal(browserDestination(url, system), 'blocked')
  }
}
assert.equal(pageHost(login), 'platform.deepseek.com')
assert.equal(pageHost(callback), '127.0.0.1:8080')
assert.equal(isLoginCallback(callback), true)
assert.equal(isLoginCompletion(completion), true)
assert.equal(isLoginCompletion(login), false)
assert.equal(isLoginCallback(callback.replace('callback?', 'callback/other?')), false)
assert.equal(isPreview('http://127.0.0.1:08080'), false)
assert.equal(isPreview('http://127.0.0.1:65536/'), false)
for (const url of [login, callback, completion, 'https://accounts.deepseek.com/login']) {
  assert.equal(loginNavigation(url), true)
}
for (const url of [ordinary, preview, 'https://deepseek.com.evil.test/', 'https://bad@deepseek.com/',
  'https://deepseek.com:8443/login', WEB_ORIGIN + '/', WEB_ORIGIN + '/oauth/callback/extra',
  'http://127.0.0.1:8000/oauth/callback', 'file:///data/file', 'javascript:void(0)']) {
  assert.equal(loginNavigation(url), false)
}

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
  const window = {location, open() {}, addEventListener() {}}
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
const browser = {open() {}, location: origin, addEventListener() {}}
browser.top = browser
runInNewContext(LOGIN_POPUP, {
  window: browser, location: origin, URL, console: {debug: message => signals.push(message), info(message) {
    assert.equal(message, 'dsh:browser:open')
    navigation.push(browser.__dshTakeLink())
  }}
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

const { localPort, previewLink, portRules, validatePorts } = await import('../entry/src/main/ets/runtime/Ports.ts')
const rules = portRules([8080,8080, 15000,5173, 3000,3000])
assert.equal(validatePorts('8080','5000',[]).length > 0, true)
for (const [host, target] of [['5000','8080'],['15000','3000'],['3000','3000'],['80','80'],
  ['1024','0'],['-1','30'],['10000','65536'],['65536','80'],['1e4','40'],['4000','']]) {
  assert.ok(validatePorts(host, target, rules))
}
assert.equal(validatePorts('1024','80',rules), '')
assert.equal(validatePorts('65535','65535',rules), '')
for (const host of ['127.0.0.1','localhost','[::1]','0.0.0.0','10.0.2.15']) {
  assert.equal(previewLink('http://' + host + ':5173/demo?a=b#c', rules), 'http://127.0.0.1:15000/demo?a=b#c')
  assert.equal(localPort('http://' + host + ':8080/?token=fixture'), 0)
}
for (const url of ['https://localhost:3001','http://localhost:5173@bad.test', 'http://evil@localhost:5173/',
  'http://127.0.0.1:8080/', 'http://localhost:65536/', 'file://localhost:5173/file']) {
  assert.equal(previewLink(url, rules), '')
}
const apps = readFileSync(new URL('../entry/src/main/ets/runtime/ExternalApps.ets', import.meta.url), 'utf8')
const { launchBrowser, openHarmoSail } = runInNewContext(stripTypeScriptTypes(
  apps.replace(/^import .*$/gm, '').replace(/^export /gm, '')) + '\n({launchBrowser,openHarmoSail})', { ordinaryPage })
const launches = []
const context = { async startAbility(want) { launches.push(want) }, async openLink(uri) { launches.push({uri}) } }
for (const restricted of [login, callback, completion, WEB_ORIGIN + '/?token=fixture']) {
  await assert.rejects(launchBrowser(context, restricted))
}
assert.equal(launches.length, 0)
await launchBrowser(context, ordinary)
assert.equal(launches.pop().uri, ordinary)
await openHarmoSail(context)
assert.equal(launches.pop().uri, 'store://appgallery.huawei.com/app/detail?id=cn.garychang.harmonsail')
context.startAbility = async () => { throw Error('unavailable') }
await openHarmoSail(context)
assert.equal(launches.pop().uri, 'https://appgallery.huawei.com/app/detail?id=cn.garychang.harmonsail')
await launchBrowser(context, preview)
assert.equal(launches.pop().uri, preview)

// Exercise the login window separately from the authenticated conversation.
// Only replace ArkUI decorators/builders and the native controller.
const mini = readFileSync(new URL('../entry/src/main/ets/components/MiniBrowser.ets', import.meta.url), 'utf8')
const model = mini.slice(mini.indexOf('export class BrowserSession'), mini.indexOf('  @Builder'))
  .replace('export class BrowserSession', 'class BrowserSession')
  .replace('@Component', '').replace('export struct MiniBrowser', 'class MiniBrowser')
  .replace(/^  @StorageLink.*$/gm, '').replaceAll('@State ', '') + '\n}'
const { BrowserSession, MiniBrowser } = runInNewContext(stripTypeScriptTypes(model) + '\n({BrowserSession, MiniBrowser})', {
  webview: { WebviewController: class {} }, isLoginLink, pageHost, loginNavigation, ordinaryPage,
  isPreview, isLoginCallback, isLoginCompletion
})
const popupView = new MiniBrowser()
popupView.session = new BrowserSession(login)
popupView.aboutToAppear()
let dismissed = 0
popupView.dismiss = session => { assert.equal(session, popupView.session); dismissed++ }
popupView.external = () => assert.fail('Login opened an external browser')
popupView.session.controller.refresh = () => assert.fail('Replayed an authorization code')
assert.equal(popupView.host, 'platform.deepseek.com')
assert.equal(popupView.intercept(login), false)
assert.equal(popupView.intercept(ordinary), true)
popupView.openExternal()
assert.equal(popupView.intercept(callback), false)
popupView.reload()
assert.equal(popupView.session.back(), false)
assert.equal(dismissed, 0)
assert.equal(popupView.intercept(completion), true)
popupView.close()
assert.equal(dismissed, 1)
const previewView = new MiniBrowser()
previewView.session = new BrowserSession(preview)
previewView.aboutToAppear()
assert.equal(previewView.intercept(preview), false)
assert.equal(previewView.intercept('http://127.0.0.1:8080/'), true)
assert.equal(previewView.intercept('http://127.0.0.1:2222/'), true)
assert.equal(previewView.intercept(callback), true)
assert.equal(previewView.intercept(login), true)

// Optional check against the exact BrowserLogin source shipped with the pinned CLI.
if (process.env.DSH_TEST_BIN) {
  const { realpathSync } = await import('node:fs')
  const { resolve, dirname } = await import('node:path')
  const file = resolve(dirname(realpathSync(process.env.DSH_TEST_BIN)),
    '../../dsh-client-ui-settings-account/src/client/browser-login.ts')
  const source = readFileSync(file, 'utf8').replace('export class BrowserLogin', 'class BrowserLogin')
  const BrowserLogin = runInNewContext(stripTypeScriptTypes(source, {mode: 'transform'}) + '\nBrowserLogin', {window})
  const client = new BrowserLogin(link => link)
  navigator.userActivation.isActive = false
  calls.length = 0
  const attempt = {id: 'fixture', phase: 'waiting-browser', authorizeUrl: login}
  await client.start(async () => ({attempt: {...attempt, authorizeUrl: undefined}}), () => ({attempt}))
  client.update({attempt})
  assert.deepEqual(calls, [login])
  client.dispose()
}
