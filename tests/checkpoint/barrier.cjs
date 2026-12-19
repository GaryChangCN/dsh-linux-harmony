// SPDX-License-Identifier: GPL-2.0-only
// Only the isolated Web fixture uses this preload. No real user profile.
process.env.CHOKIDAR_USEPOLLING = 'true'
process.env.CHOKIDAR_INTERVAL = '1000'
const net = require('node:net')
const fs = require('node:fs')
const crypto = require('node:crypto')
const { registerHooks } = require('node:module')
const listen = net.Server.prototype.listen
const route = '/run/checkpoint-web/'
const pending = 'checkpoint-pending'
let activate

// Do not snapshot the browser signing key, a launch token or an authenticated
// URL. Only defer this pinned DSH version's BrowserAuth factory. Its normal
// request checks, cookie format and token exchange still run after activation.
const defer = Symbol.for('dsh.checkpoint.defer')
globalThis[defer] = create => {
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
    });`
    return { format: 'module', shortCircuit: true, source: source.replace(original, factory) }
  }
})

function mark(stage) {
  try { fs.mkdirSync(route + stage) } catch {}
}

function resume(server, host) {
  if (!activate || server.listening || server.address() !== null) process.exit(1)
  hook.deregister()
  delete globalThis[defer]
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
  const address = activate()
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
      setImmediate(() => setImmediate(() => resume(this, host)))
    })
  }
  return listen.call(this, 0, '127.0.0.1', args[2])
}
