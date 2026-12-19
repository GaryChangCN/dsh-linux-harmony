// SPDX-License-Identifier: GPL-2.0-only
// Opt-in offline integration check on a new test disk. Never package in daily builds.
const fs = require('node:fs')
const assert = require('node:assert/strict')
const path = require('node:path')

module.exports = async function check(ctx, documents) {
  const root = process.env.DSH_HOME
  const marker = path.join(root, '.checkpoint-test')
  const phase = fs.existsSync(marker) ? Number(fs.readFileSync(marker, 'utf8')) : 0
  assert.ok(Number.isSafeInteger(phase) && phase >= 0)
  const cwd = path.join(documents, 'deepseek-harness/default-workspace')
  const file = path.join(cwd, 'checkpoint-example.txt')
  const credentials = ctx.get('credentials')
  const account = ctx.get('deepseekAccount')
  const settings = ctx.get('settings')
  const registry = ctx.get('workspaceRegistry')
  const store = ctx.get('sessionPersistence')
  const key = 'deepseek-account-platform/default'
  const token = 'dsh_mock_checkpoint'
  const id = 'checkpoint-session'
  // An unrelated synthetic cache slot exercises the persisted projection
  // table without ever supplying cached answers to the conversation above.
  const cache = ctx.get('sessionProjectionCache')
  const identity = { formatVersion: 1, createdAt: 1, inheritedEventCount: 0, isSeeded: false }
  const slot = 'checkpoint-projection'
  const writeCache = val => ctx.get('storageDomain').get('session_projcache').table('sessions')
    .put(slot, { identity, rows: { example: { ver: 1, seq: 0, val } } })
  const theme = () => settings.describe({ redactSecrets: true }).find(item => item.ns === 'ui-theme').value
  async function append(handle, seq) {
    const role = seq === 1 ? 'assistant' : 'user'
    const message = { id: 'checkpoint-' + seq, role, content: [{ type: 'text', text: 'sample ' + seq }] }
    message.source = { kind: 'user' }
    if (role === 'assistant') message.source = { kind: 'model', provider: 'example', model: 'example' }
    const time = Date.now()
    await handle.append(role === 'user' ? [
      { seq: seq === 0 ? 0 : 6, time, type: 'user/message', data: message, surfaceOp: 'append' }
    ] : [
      { seq: 1, time, type: 'turn/start', data: { turn: 1 } },
      { seq: 2, time, type: 'step/start', data: { turn: 1, step: 1 } },
      { seq: 3, time, type: 'assistant/message', data: { turn: 1, step: 1, message }, surfaceOp: 'append' },
      { seq: 4, time, type: 'step/end', data: { turn: 1, step: 1 } },
      { seq: 5, time, type: 'turn/end', data: { turn: 1, reason: { kind: 'completed' } } }
    ])
  }

  if (!phase) {
    assert.equal((await account.getState()).status, 'signed-out')
    assert.equal((await store.list()).length, 0)
    assert.equal(registry.list().length, 0)
    assert.ok(!fs.existsSync(path.join(root, '.credentials.yaml')))
    fs.mkdirSync(cwd, { recursive: true })
    fs.writeFileSync(file, 'first', { flag: 'wx' })
    assert.equal(cache.recordFor(slot, identity), undefined)
    await writeCache('initial')
    const workspace = await registry.create(cwd, 'Checkpoint example')
    const session = ctx.get('sessions').prepare(id, { meta: { cwd } })
    const handle = await store.create(session.header)
    try {
      await append(handle, 0)
      await append(handle, 1)
      await handle.flush()
    } finally { await handle.close() }
    await workspace.attachSession(id)
    await settings.update('ui-theme', { fontSize: 17 })
    assert.equal(theme().fontSize, 17)
    await credentials.modifyRecord(key, async current => {
      assert.equal(current, undefined)
      return { kind: 'grant', payload: { version: 1, token, issuer: account.origin } }
    })
    assert.equal((await account.getState()).status, 'credential-stored')
  } else {
    assert.equal((await account.getState()).status, phase === 1 ? 'credential-stored' : 'signed-out')
    assert.equal(theme().fontSize, phase === 1 ? 17 : 16)
    assert.equal(cache.recordFor(slot, identity)?.rows.example.val, phase === 1 ? 'initial' : 'updated')
    assert.equal(cache.recordFor(slot, { ...identity, createdAt: 2 }), undefined)
    const workspace = registry.list().find(item => item.path === fs.realpathSync(cwd))
    assert.ok(workspace && workspace.sessionIds.includes(id))
    assert.equal(fs.readFileSync(file, 'utf8'), phase === 1 ? 'first' : 'updated')
    const handle = await store.open(id, phase === 1 ? 'write' : 'read')
    try {
      const events = (await handle.read()).events.filter(e => e.type.endsWith('/message'))
      assert.equal(events.length, phase === 1 ? 2 : 3)
      for (const [i, event] of events.entries()) {
        assert.equal(event.type, i === 1 ? 'assistant/message' : 'user/message')
        assert.equal((i === 1 ? event.data.message : event.data).content[0].text, 'sample ' + i)
      }
      if (phase === 1) {
        await append(handle, 2)
        await handle.flush()
      }
    } finally { await handle.close() }
    if (phase === 1) {
      assert.ok((await credentials.readRecord(key))?.payload?.token === token)
      await writeCache('updated')
      await credentials.deleteRecord(key)
      assert.equal((await account.getState()).status, 'signed-out')
      await settings.update('ui-theme', { fontSize: 16 })
      fs.writeFileSync(file, 'updated')
    }
  }
  fs.writeFileSync(marker + '.tmp', String(phase + 1), { mode: 0o600, flag: 'wx' })
  fs.renameSync(marker + '.tmp', marker)
  return phase + 1
}
