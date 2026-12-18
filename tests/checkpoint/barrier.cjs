// SPDX-License-Identifier: GPL-2.0-only
// Freeze the disposable offline fixture before accepting its first connection.
const net = require('node:net')
const fs = require('node:fs')
const crypto = require('node:crypto')
const listen = net.Server.prototype.listen
net.Server.prototype.listen = function (...args) {
  if (Number(args[0]?.port ?? args[0]) === 8080) {
    net.Server.prototype.listen = listen
    const key = crypto.randomBytes(32)
    const prove = file => fs.writeFileSync(file, crypto.createHash('sha256').update(key).digest('hex'))
    prove('before')
    const wait = new Int32Array(new SharedArrayBuffer(4))
    while (!fs.existsSync('/run/checkpoint-release')) Atomics.wait(wait, 0, 0, 100)
    prove('after')
    // Only create the handoff channel in the new host. No token in files,
    // command-line arguments or diagnostic messages.
    const log = console.log
    console.log = function (line, ...rest) {
      const match = /^dsh web: (http:\/\/127\.0\.0\.1:8080\/\?token=[\w-]+)$/.exec(line)
      if (!match) return log.call(console, line, ...rest)
      console.log = log
      const relay = net.createConnection('/run/checkpoint-web/broker')
      relay.on('connect', () => relay.write(match[1] + '\n'))
      relay.on('error', () => {})
      relay.on('close', () => process.kill(process.pid, 'SIGTERM'))
    }
  }
  return Reflect.apply(listen, this, args)
}
