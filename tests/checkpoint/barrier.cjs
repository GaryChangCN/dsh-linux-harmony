// SPDX-License-Identifier: GPL-2.0-only
// Only the disposable Web fixture loads this module. No user profile or clients.
// CRIU cannot resolve the overlay inode handles of inotify watches on UML.
// Keep Chokidar's change detection without persisting those handles.
process.env.CHOKIDAR_USEPOLLING = 'true'
process.env.CHOKIDAR_INTERVAL = '1000'
const net = require('node:net')
const fs = require('node:fs')
const crypto = require('node:crypto')
const listen = net.Server.prototype.listen

if (process.env.DSH_CHECKPOINT_PARK === '1') {
  // This wait ends before loading DSH. Never checkpoint the timed wait.
  const pause = new Int32Array(new SharedArrayBuffer(4))
  let attempts = 0
  while (!fs.existsSync('/run/checkpoint-warmup')) {
    if (++attempts > 2400) process.exit(1)
    Atomics.wait(pause, 0, 0, 100)
  }
  delete process.env.DSH_CHECKPOINT_PARK
}

function mark(stage) {
  try { fs.mkdirSync('/run/checkpoint-web/' + stage) } catch {}
}

function resume(server, host, address) {
  if (server.listening || server.address() !== null) process.exit(1)
  const key = crypto.randomBytes(32)
  function prove(file) {
    fs.writeFileSync(file + '.tmp', crypto.createHash('sha256').update(key).digest('hex'), { flag: 'wx' })
    fs.renameSync(file + '.tmp', file)
  }
  prove('before')
  // The guest clock starts over. Don't checkpoint a timed futex wait.
  let polls = 0
  while (!fs.existsSync('/run/checkpoint-release')) {
    if (++polls > 2000000) process.exit(1)
  }
  prove('after')
  // Never replay DSH's original listen callback or restore a broker connection.
  // The address has not been published. This image is consumed only once.
  listen.call(server, 8080, host, () => {
    mark('listening')
    const relay = net.createConnection('/run/checkpoint-web/broker')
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
    const match = /^dsh web: (http:\/\/127\.0\.0\.1:8080\/\?token=[\w-]+)$/.exec(line)
    if (!match) return log.call(console, line, ...rest)
    console.log = log
    if (!this.listening) process.exit(1)
    // DSH announces only after the loader settles and startup checks finish.
    // Let libuv drain the close before the supervisor captures the process.
    this.close(error => {
      if (error) process.exit(1)
      setImmediate(() => setImmediate(() => resume(this, host, match[1])))
    })
  }
  // Use an ephemeral loopback socket during initialization. This also lets a
  // clean standby warm up while a previously restored service owns port 8080.
  return listen.call(this, 0, '127.0.0.1', args[2])
}
