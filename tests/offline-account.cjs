// SPDX-License-Identifier: GPL-2.0-only
// Test process only. Exercise DSH's registration, callback and grant store
// on loopback. Platform requests have no network transport.
const assert = require('node:assert/strict')
const http = require('node:http')
const origin = 'http://127.0.0.1:8080'

async function waitFor(account, phase) {
  for (let i = 0; i < 150; ++i) {
    const { attempt } = await account.getState()
    if (attempt?.phase === phase) return attempt
    await new Promise(resolve => setTimeout(resolve, 20))
  }
  throw Error('account phase timeout')
}

function callback(state) {
  return new Promise((resolve, reject) => {
    const query = new URLSearchParams({ state, code: 'fixture-code' })
    const request = http.get(origin + '/oauth/callback?' + query, { agent: false }, res => {
      res.resume()
      res.once('end', () => resolve(res.statusCode))
    })
    request.setTimeout(3000, () => request.destroy())
    request.once('error', reject)
  })
}

module.exports = async function testAccount(account, reopen) {
  const { status } = await account.getState()
  if (reopen) return assert.equal(status, 'credential-stored')
  assert.equal(status, 'signed-out')
  const client = { locale: 'zh-CN', version: '1.0.0', timezoneOffsetSeconds: 0 }
  await account.startSignIn(client, origin, 'web')
  await waitFor(account, 'failed')
  assert.equal((await account.getState()).status, 'signed-out')

  const offline = globalThis.fetch
  let state
  let exchanges = 0
  globalThis.fetch = async (url, options) => {
    const { pathname } = new URL(url)
    const body = JSON.parse(options.body)
    assert.equal(body.redirect_uri, origin + '/oauth/callback')
    let result
    if (pathname === '/auth-api/v0/dsh/auth_init') {
      state = body.state
      result = { authorize_url: account.origin + '/dsh/authorize', authorize_id: 'fixture', expires_in: 30 }
    } else {
      assert.equal(pathname, '/auth-api/v0/dsh/auth_exchange')
      assert.equal(body.code, 'fixture-code')
      exchanges++
      result = { token: 'offline-test-grant', authorized_url: account.origin + '/dsh/authorized' }
    }
    return Response.json({ code: 0, data: { biz_code: 0, biz_data: result } })
  }
  try {
    await account.startSignIn(client, origin, 'web')
    await waitFor(account, 'waiting-browser')
    assert.equal(await callback(state), 302)
    await waitFor(account, 'succeeded')
    assert.equal(exchanges, 1)
    assert.equal((await account.getState()).status, 'credential-stored')
  } finally {
    globalThis.fetch = offline
  }
}
