// SPDX-License-Identifier: GPL-2.0-only
// The same file runs in the offline builder and the read-only Alpine image.
const fs = require('node:fs')
const { registerHooks } = require('node:module')
const { pathToFileURL } = require('node:url')
const { isMainThread } = require('node:worker_threads')

const prefix = pathToFileURL(__dirname + '/node_modules/').href
const index = __dirname + '/v8-cache/web-imports.json'

function key(spec, ctx) {
  if (!ctx.parentURL?.startsWith(prefix) || spec.includes(':') || spec.startsWith('/') ||
      !Array.isArray(ctx.conditions) || !ctx.conditions.includes('import') ||
      Object.keys(ctx.importAttributes || {}).length) return
  return JSON.stringify([ctx.parentURL.slice(prefix.length), spec, ctx.conditions])
}

function capture() {
  const entries = new Map()
  registerHooks({
    resolve(spec, ctx, next) {
      const id = key(spec, ctx)
      const result = next(spec, ctx)
      if (id && result.format === 'module' && result.url.startsWith(prefix) &&
          /\.m?js$/.test(result.url) && !result.url.includes('?') && !result.url.includes('#')) {
        const path = result.url.slice(prefix.length)
        entries.set(id, entries.has(id) && entries.get(id) !== path ? null : path)
      }
      return result
    }
  })
  let written = ''
  return () => {
    const data = JSON.stringify(Object.fromEntries(entries))
    if (data !== written) {
      fs.writeFileSync(index + '.tmp', data)
      fs.renameSync(index + '.tmp', index)
      written = data
    }
  }
}

function activate() {
  const entries = JSON.parse(fs.readFileSync(index, 'utf8'))
  registerHooks({
    resolve(spec, ctx, next) {
      const id = key(spec, ctx)
      const path = id && entries[id]
      if (!path) return next(spec, ctx)
      return { url: prefix + path, format: 'module', shortCircuit: true }
    }
  })
}

if (isMainThread) {
  module.exports = capture
  if (fs.existsSync(index)) activate()
}
