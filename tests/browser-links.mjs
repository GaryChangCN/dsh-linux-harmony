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
