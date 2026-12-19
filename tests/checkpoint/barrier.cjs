// SPDX-License-Identifier: GPL-2.0-only
// Only the isolated Web experiment uses this preload.
process.env.CHOKIDAR_USEPOLLING = 'true'
process.env.CHOKIDAR_INTERVAL = '1000'
const net = require('node:net')
const fs = require('node:fs')
const crypto = require('node:crypto')
const { registerHooks } = require('node:module')
const listen = net.Server.prototype.listen
const route = '/run/checkpoint-web/'
const pending = 'checkpoint-pending'
let activate, context

// Do not snapshot the browser signing key, a launch token or an authenticated
// URL. Only defer this pinned DSH version's BrowserAuth factory. Its normal
// request checks, cookie format and token exchange still run after activation.
const defer = Symbol.for('dsh.checkpoint.defer')
globalThis[defer] = (create, ctx) => {
  context = ctx
  if (activate) process.exit(1)
  let base
  activate = () => {
    if (!base) process.exit(1)
    // Read directly from the new guest, never from a restored userspace pool.
    const entropy = Buffer.alloc(64)
    const fd = fs.openSync('/dev/urandom', 'r')
    try {
      if (fs.readSync(fd, entropy, 0, entropy.length, null) !== entropy.length) process.exit(1)
    } finally { fs.closeSync(fd) }
    const auth = create(entropy.subarray(0, 32), entropy.subarray(32))
    delete pendingAuth.authorizeIndex
    delete pendingAuth.authenticatedUrl
    Object.setPrototypeOf(pendingAuth, auth)
    return auth.authenticatedUrl(base)
  }
  const pendingAuth = {
    // The temporary loopback server has no secret, token or cookie.
    // There is no path from a warmup request to an authenticated page.
    authorizeIndex(req, res) {
      res.writeHead(401, { 'cache-control': 'no-store' })
      res.end()
      return false
    },
    authenticatedUrl(url) {
      if (String(url) !== 'http://127.0.0.1:8080/') process.exit(1)
      base = url
      return pending
    }
  }
  return pendingAuth
}
const hook = registerHooks({
  load(url, context, next) {
    if (!url.endsWith('/node_modules/@deepseek-ai/dsh-client-connection/lib/index.js')) return next(url, context)
    const source = fs.readFileSync(new URL(url), 'utf8')
    const original = 'return new BrowserAuth(processOwner, await initializeSecret(credentials), maxAgeDays);'
    if (crypto.createHash('sha256').update(source).digest('hex') !==
        '0ebcca7583e082716f79b0b55bc1749d48269cc8db2989b043b321b57abd3684' ||
        source.split(original).length !== 2) process.exit(1)
    const factory = `return globalThis[Symbol.for('dsh.checkpoint.defer')]((secret, token) => {
      PROCESS_LAUNCH_TOKENS.set(processOwner, encodeBase64Url(token));
      return new BrowserAuth(processOwner, secret, maxAgeDays);
    }, processOwner);`
    return { format: 'module', shortCircuit: true, source: source.replace(original, factory) }
  }
})

function mark(stage) {
  try { fs.mkdirSync(route + stage) } catch {}
}

// Only copy generated bootstrap files from the blank profile. Never write
// a template copy of a user-owned file over a newer version on disk.
function defaults() {
  const root = context.get('profileContext').dir
  return ['package.json', 'cordis.yml', 'cordis.patch.yml', 'pnpm-workspace.yaml']
    .map(name => [root + '/' + name, fs.readFileSync(root + '/' + name)])
}

// The built-in theme exposes live settings. Apply a lone theme override
// through the Loader without resolving every package again. For changes to
// the bundle, global patches, plugin selection or other rows, use full HMR.
async function applyTheme(profile, loadOptionalPatches) {
  const patches = loadOptionalPatches('dsh', profile.patchPath)
  if (patches?.length !== 1) return false
  const patch = patches[0]
  if (patch.id !== 'ui-theme' || !patch.config || typeof patch.config !== 'object' || Array.isArray(patch.config) ||
      Object.keys(patch).some(k => !['id', 'name', 'config'].includes(k))) return false
  const entry = context.get('configEditor').entries().find(e => e.id === 'include:ui-theme')
  if (entry?.fiber?.state !== 2 || entry.options.name !== patch.name ||
      Object.keys(entry.options.config ?? {}).length) return false
  entry.fiber.resolveConfig(patch.config)
  await entry.update({ config: patch.config })
  if (entry.fiber?.state !== 2) throw Error('theme unavailable')
  mark('theme')
  return true
}

// Only park the consumers of mutable workspace and projection data.
// Keep the scheduler graph only for a proven empty, unchanged schedule.
function consumers(loader) {
  const entries = [...loader.entries()]
  return ['include:workspace', 'include:session-projection-cache'].map(id => {
    const entry = entries.find(e => e.id === id)
    if (!entry) throw Error('missing storage consumer')
    return entry
  })
}

async function parkStorage() {
  const loader = context.get('loader')
  const entries = consumers(loader)
  if (entries.some(e => e.fiber?.state !== 2 || e.options.disabled !== undefined)) {
    throw Error('unexpected storage state')
  }
  // Keep the blank services and their dependents alive. Close both data
  // handles *before* the checkpoint, while HOME is still the empty tmpfs.
  const fromDsh = require('node:module').createRequire(process.argv[1])
  const { Service } = fromDsh('@deepseek-ai/cordis')
  const { projectionCacheDomainSpec } = fromDsh('@deepseek-ai/dsh-session-projection-cache')
  const { loadOptionalPatches } = fromDsh('@deepseek-ai/dsh-app-boot')
  const domains = context.get('storageDomain')
  const workspace = context.get('workspaceRegistry')
  const cache = context.get('sessionProjectionCache')
  const blank = domains.get('workspace')
  const projections = domains.get('session_projcache')
  if (!workspace || !cache || typeof workspace[Service.init] !== 'function' ||
      blank.table('workspaces').size || projections.table('sessions').size ||
      [workspace.entities, workspace.headers, workspace.sessionPaths, workspace.missingSessionPaths,
        workspace.invalidSessionPaths, cache.dirty].some(index => index.size !== 0)) {
    throw Error('nonempty template')
  }
  await Promise.all([blank.close(), projections.close()])
  const schedule = domains.get('schedule')
  if (domains.domains.size !== 1 || !schedule || schedule.table('tasks').size !== 0 ||
      schedule.unit.path !== process.env.DSH_HOME + '/storages/schedule.json' ||
      schedule.unit.inFlight.size !== 0 ||
      !context.get('connection')) throw Error('unexpected template data')
  async function reopen() {
    if (workspace.entities !== context.get('workspaceRegistry').entities ||
        cache.dirty !== context.get('sessionProjectionCache').dirty ||
        domains.domains !== context.get('storageDomain').domains) throw Error('storage changed')
    // Run the original workspace loader, including recovery and validation.
    // Its old cleanup is idempotent. The cache already owns its event
    // listeners, so only rebind the table and register the new close effect.
    const domain = await domains.open(projectionCacheDomainSpec)
    cache.ctx.effect(() => () => domain.close(), 'sessionProjectionCache.domainClose')
    cache.table = domain.table('sessions')
    await workspace[Service.init]()
    if (!domains.get('workspace') || domains.get('session_projcache') !== domain) throw Error('storage missing')
    mark('reopened')
  }
  return { schedulePath: schedule.unit.path, reopen, loadOptionalPatches }
}

async function reload(files, { schedulePath, reopen, loadOptionalPatches }) {
  process.chdir(process.env.HOME)
  const profile = context.get('profileContext')
  fs.mkdirSync(profile.dir, { recursive: true, mode: 0o700 })
  let changed = fs.existsSync(profile.home + '/cordis.patch.yml')
  let patchChanged = false
  for (const [path, data] of files) {
    if (!fs.existsSync(path)) fs.writeFileSync(path, data, { mode: 0o600, flag: 'wx' })
    else if (!data.equals(fs.readFileSync(path))) {
      if (path === profile.patchPath) patchChanged = true
      else changed = true
    }
  }
  const loader = context.get('loader')
  const hmr = context.get('hmr')
  await hmr.runExclusive(async () => {
    const credentials = context.get('credentials')
    await credentials.enqueue(() => credentials.reconcileFromDisk())
    const recompose = changed || (patchChanged && !await applyTheme(profile, loadOptionalPatches))
    // Only ENOENT permits reuse. Permission and format errors must never
    // masquerade as an empty task list and later overwrite the user's file.
    const scheduleFile = fs.lstatSync(schedulePath, { throwIfNoEntry: false })
    if (scheduleFile && !scheduleFile.isFile()) throw Error('unexpected schedule file')
    const reloadSchedule = recompose || scheduleFile !== undefined
    const scheduler = [...loader.entries()].find(e => e.id === 'include:schedule')
    if (reloadSchedule) {
      await Promise.all(consumers(loader).map(e => e.update({ disabled: true })))
      await loader.await()
      await scheduler.update({ disabled: true })
      await loader.await()
      if (context.get('storageDomain').get('schedule')) throw Error('schedule still active')
    }
    if (recompose) {
      const result = await hmr.reconcileProfile()
      if (result.restartReason !== undefined || result.pending.length) throw Error('cold start required')
    }
    mark('configured')
    // Full recomposition already applies the on-disk activation state.
    // Never override an explicit disable.
    if (!reloadSchedule) await reopen()
    else if (!recompose) {
      const entries = [...consumers(loader), scheduler]
      await Promise.all(entries.map(e => e.update({ disabled: undefined })))
    }
    await loader.await()
    if (!recompose && (!context.get('schedule') || !context.get('sessionProjectionCache') ||
        !context.get('storageDomain').get('schedule'))) throw Error('storage unavailable')
    if (!context.get('workspaceRegistry') || !context.get('sessionPersistence') ||
        !context.get('deepseekAccount') || !context.get('connection')) throw Error('profile unavailable')
  })
}

async function resume(server, host) {
  if (!activate || server.listening || server.address() !== null) process.exit(1)
  hook.deregister()
  delete globalThis[defer]
  const files = defaults()
  const storage = await parkStorage()
  const key = crypto.randomBytes(32)
  function prove(file) {
    fs.writeFileSync(route + file + '.tmp', crypto.createHash('sha256').update(key).digest('hex'), { flag: 'wx' })
    fs.renameSync(route + file + '.tmp', route + file)
  }
  prove('before')
  // The guest clock starts over. Don't capture a timed futex wait.
  let polls = 0
  while (!fs.existsSync('/run/checkpoint-release')) {
    if (++polls > 2000000) process.exit(1)
  }
  prove('after')
  try {
    await reload(files, storage)
  } catch (error) {
    mark('profile-error')
    throw error
  }
  mark('reloaded')
  let phase = 0
  if (fs.existsSync(__dirname + '/profile-check.cjs') &&
      !fs.existsSync(process.env.DSH_HOME + '/.checkpoint-timing')) {
    phase = await require('./profile-check.cjs')(context, '/home/dsh/Documents')
  }
  const address = activate()
  // boot.py reads the first visible file immediately. Publish only a
  // complete phase, without replacing a marker from another attempt.
  fs.writeFileSync(route + 'profile.tmp', String(phase), { flag: 'wx' })
  fs.linkSync(route + 'profile.tmp', route + 'profile')
  fs.unlinkSync(route + 'profile.tmp')
  if (!/^http:\/\/127\.0\.0\.1:8080\/\?token=[\w-]{43}$/.test(address)) process.exit(1)
  // Return to libuv after profile reconciliation. Start the listener in
  // its own turn and distinguish bind errors from a missing callback.
  await new Promise(resolve => setImmediate(resolve))
  const failed = () => mark('listen-error')
  server.prependOnceListener('error', failed)
  listen.call(server, 8080, host, () => {
    server.removeListener('error', failed)
    mark('listening')
    const relay = net.createConnection(route + 'broker')
    relay.on('connect', () => {
      mark('connected')
      relay.write(address + '\n')
    })
    relay.on('error', () => {})
    relay.on('close', () => process.kill(process.pid, 'SIGTERM'))
  })
  mark('returned')
}

// Exercise Node's HTTP parser and the DSH index route on the blank home.
// Drain both ends and the temporary listener before taking the snapshot.
// A new 401 from the real authorizer is still required on every restore.
function warmIndex(server, host) {
  const options = {
    host: '127.0.0.1', port: server.address().port, path: '/', agent: false,
    headers: { Host: '127.0.0.1:8080', Connection: 'close' }
  }
  const request = require('node:http').get(options, response => {
    if (response.statusCode !== 401 || response.headers['set-cookie']) process.exit(1)
    response.resume()
    response.once('end', () => {
      if (!response.complete) process.exit(1)
      server.close(error => {
        if (error) process.exit(1)
        mark('warmed')
        setImmediate(() => setImmediate(() => resume(server, host).catch(() => process.exit(1))))
      })
    })
  })
  request.setTimeout(5000, () => process.exit(1))
  request.on('error', () => process.exit(1))
}

net.Server.prototype.listen = function (...args) {
  if (args[0] !== 8080) return Reflect.apply(listen, this, args)
  net.Server.prototype.listen = listen
  const host = args[1]
  if (!['10.0.2.15', '127.0.0.1'].includes(host) || typeof args[2] !== 'function') process.exit(1)
  const log = console.log
  console.log = (line, ...rest) => {
    if (line !== 'dsh web: ' + pending) return log.call(console, line, ...rest)
    console.log = log
    if (!this.listening) process.exit(1)
    setImmediate(() => warmIndex(this, host))
  }
  return listen.call(this, 0, '127.0.0.1', args[2])
}
