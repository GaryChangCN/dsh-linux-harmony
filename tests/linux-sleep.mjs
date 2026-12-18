// SPDX-License-Identifier: GPL-2.0-only
import assert from 'node:assert/strict'
import { createContext, runInContext } from 'node:vm'
import { SleepRequest, resumeProbe } from '../entry/src/main/ets/runtime/LinuxSleep.ts'
import { WEB_ORIGIN } from '../entry/src/main/ets/runtime/BrowserLinks.ts'

const request = new SleepRequest()
assert.equal(request.check(0, 3), 'idle')
request.begin(10)
assert.equal(request.check(20, 0), 'waiting')
assert.equal(request.check(50, 3), 'sleeping')
assert.equal(request.check(60, 3), 'idle')
for (const state of [1, 2]) {
  request.begin(80)
  assert.equal(request.check(100, state), 'cancel')
}
request.begin(150)
assert.equal(request.check(8150, 0), 'cancel')
request.begin(8200)
request.cancel()
assert.equal(request.check(8300, 3), 'idle')

const context = createContext({ window: {}, location: { origin: WEB_ORIGIN }, AbortSignal })
const check = id => runInContext(resumeProbe(id), context)
let calls = 0
let respond
context.fetch = (path, opts) => {
  assert.equal(path, '/')
  assert.equal(opts.mode, 'same-origin')
  assert.equal(opts.redirect, 'error')
  assert.equal(opts.cache, 'no-store')
  calls++
  return new Promise(resolve => { respond = resolve })
}
const done = () => new Promise(resolve => setImmediate(resolve))
assert.equal(check(1), 0)
assert.equal(check(1), 0)
assert.equal(calls, 1)
const late = respond
assert.equal(check(2), 0)
late({ ok: true, text: async () => '<html>' })
await done()
assert.equal(check(2), 0)
respond({ ok: true, text: async () => '<!DOCTYPE html><html lang="zh">' })
await done()
assert.equal(check(2), 1)
assert.equal(check(3), 0)
respond({ ok: false })
await done()
assert.equal(check(3), -1)
context.fetch = async () => { throw new Error() }
assert.equal(check(4), 0)
await done()
assert.equal(check(4), -1)
context.location.origin = 'https://example.invalid'
assert.equal(check(5), -1)
