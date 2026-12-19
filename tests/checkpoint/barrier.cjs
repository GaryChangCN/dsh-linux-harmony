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
    delete pendingAuth.authenticatedUrl
    Object.setPrototypeOf(pendingAuth, auth)
    return auth.authenticatedUrl(base)
  }
  const pendingAuth = {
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
async function applyTheme(profile) {
  const { loadOptionalPatches } = require('node:module').createRequire(process.argv[1])('@deepseek-ai/dsh-app-boot')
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

function storageEntry(loader) {
  return [...loader.entries()].find(e => e.id === 'include:storage-domain')
}

async function parkStorage() {
  const loader = context.get('loader')
  const entry = storageEntry(loader)
  if (entry?.fiber?.state !== 2 || entry.options.disabled !== undefined) throw Error('unexpected storage state')
  // Finish disposals and any deferred writes on the throwaway home. Do not
  // let a blank-profile disposer flush over the mounted user's records.
  await entry.update({ disabled: true })
  await loader.await()
  if (context.get('workspaceRegistry') || context.get('storageDomain') ||
      !context.get('connection')) throw Error('storage still active')
}

async function reload(files) {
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
    const recompose = changed || (patchChanged && !await applyTheme(profile))
    if (recompose) {
      const result = await hmr.reconcileProfile()
      if (result.restartReason !== undefined || result.pending.length) throw Error('cold start required')
    }
    mark('configured')
    // Full recomposition already applies the on-disk activation state.
    // Never override an explicit disable.
    if (!recompose) await storageEntry(loader).update({ disabled: undefined })
    await loader.await()
    if (!context.get('workspaceRegistry') || !context.get('sessionPersistence') ||
        !context.get('deepseekAccount') || !context.get('connection')) throw Error('profile unavailable')
  })
}

async function resume(server, host) {
  if (!activate || server.listening || server.address() !== null) process.exit(1)
  hook.deregister()
  delete globalThis[defer]
  const files = defaults()
  await parkStorage()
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
  await reload(files)
  mark('reloaded')
  let phase = 0
  if (fs.existsSync(__dirname + '/profile-check.cjs') &&
      !fs.existsSync(process.env.DSH_HOME + '/.checkpoint-timing')) {
    phase = await require('./profile-check.cjs')(context, '/home/dsh/Documents')
  }
  const address = activate()
  fs.writeFileSync(route + 'profile', String(phase), { flag: 'wx' })
  if (!/^http:\/\/127\.0\.0\.1:8080\/\?token=[\w-]{43}$/.test(address)) process.exit(1)
  listen.call(server, 8080, host, () => {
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
    this.close(error => {
      if (error) process.exit(1)
      setImmediate(() => setImmediate(() => resume(this, host).catch(() => process.exit(1))))
    })
  }
  return listen.call(this, 0, '127.0.0.1', args[2])
}
