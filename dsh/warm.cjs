// SPDX-License-Identifier: GPL-2.0-only
// Only loaded in the isolated image builder. Also flush modules imported by workers.
const { flushCompileCache } = require('node:module')
const { isMainThread } = require('node:worker_threads')
const save = isMainThread && process.argv[1] === '/opt/dsh/node_modules/@deepseek-ai/dsh/lib/bin.js'
  ? require('/opt/dsh/web-cache.cjs')() : null
setInterval(() => {
  flushCompileCache()
  save?.()
}, 500).unref()
