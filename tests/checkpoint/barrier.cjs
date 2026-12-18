// SPDX-License-Identifier: GPL-2.0-only
// Freeze the disposable offline fixture before accepting its first connection.
const net = require('node:net')
const fs = require('node:fs')
const crypto = require('node:crypto')
const listen = net.Server.prototype.listen
// Best-effort, fixed names on the new boot's tmpfs. No server data.
function mark(stage) {
  try { fs.mkdirSync('/run/checkpoint-web/' + stage) } catch {}
}

net.Server.prototype.listen = function (...args) {
  if (Number(args[0]?.port ?? args[0]) === 8080) {
    net.Server.prototype.listen = listen
    const key = crypto.randomBytes(32)
    const prove = file => fs.writeFileSync(file, crypto.createHash('sha256').update(key).digest('hex'))
    prove('before')
    // The guest's monotonic clock starts over on boot. Avoid carrying
    // an absolute futex deadline across the checkpoint. The supervisor
    // freezes this disposable fixture as soon as it observes "before".
    let polls = 0
    while (!fs.existsSync('/run/checkpoint-release')) {
      if (++polls > 2000000) process.exit(1)
    }
    prove('after')
    this.once('listening', () => mark('listening'))
    // Only create the handoff channel in the new host. No token in files,
    // command-line arguments or diagnostic messages.
    const log = console.log
    console.log = function (line, ...rest) {
      const match = /^dsh web: (http:\/\/127\.0\.0\.1:8080\/\?token=[\w-]+)$/.exec(line)
      if (!match) return log.call(console, line, ...rest)
      console.log = log
      mark('announced')
      const relay = net.createConnection('/run/checkpoint-web/broker')
      relay.on('connect', () => {
        mark('connected')
        relay.write(match[1] + '\n')
      })
      relay.on('error', () => {})
      relay.on('close', () => process.kill(process.pid, 'SIGTERM'))
    }
    const result = Reflect.apply(listen, this, args)
    mark('returned')
    return result
  }
  return Reflect.apply(listen, this, args)
}
