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

module.exports = async function testAccount(context, reopen) {
  const account = context.get('deepseekAccount')
  const { status } = await account.getState()
  if (reopen) {
    assert.equal(status, 'credential-stored')
    return verifyReply(context.get('llm'))
  }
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
  await verifyReply(context.get('llm'))
}

// A stored grant must also reach the official account adapter after restore.
// Only synthetic traffic is accepted. Never delegate to the original fetch.
async function verifyReply(llm) {
  const model = 'deepseek-v4-pro'
  const offline = globalThis.fetch
  let calls = 0
  globalThis.fetch = async (url, options) => {
    const { pathname } = new URL(url)
    assert.equal(new Headers(options.headers).get('x-dsh-auth-token'), 'offline-test-grant')
    if (pathname === '/models') return Response.json({ data: [{ id: model, api_capabilities: { anthropic_messages: {} } }] })
    assert.ok(pathname.endsWith('/v1/messages'))
    const request = JSON.parse(options.body)
    assert.equal(request.stream, true)
    assert.equal(request.model, model)
    assert.equal(request.messages.at(-1).content[0].text, 'sample')
    calls++
    const events = [
      { type: 'message_start', message: { usage: { input_tokens: 1, output_tokens: 0 } } },
      { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } },
      { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'sample reply' } },
      { type: 'content_block_stop', index: 0 },
      { type: 'message_delta', delta: { stop_reason: 'end_turn' }, usage: { output_tokens: 2 } },
      { type: 'message_stop' }
    ]
    return new Response(events.map(e => 'event: ' + e.type + '\ndata: ' + JSON.stringify(e) + '\n\n').join(''),
      { headers: { 'content-type': 'text/event-stream' } })
  }
  try {
    let text = ''
    let finished = false
    for await (const chunk of llm.stream({
      provider: 'deepseek-account', model, sessionId: 'offline-account-test', signal: AbortSignal.timeout(5000),
      messages: [{ id: 'example', role: 'user', content: [{ type: 'text', text: 'sample' }] }]
    })) {
      if (chunk.type === 'text-delta') text += chunk.text
      if (chunk.type === 'finish') finished = chunk.reason.kind === 'stop'
    }
    assert.equal(calls, 1)
    assert.equal(text, 'sample reply')
    assert.ok(finished)
  } finally {
    globalThis.fetch = offline
  }
}
