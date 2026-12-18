// SPDX-License-Identifier: GPL-2.0-only
// Run in a fresh process with the read-only installation as cwd. These
// in-memory exports expose private helpers only in this benchmark process.
import assert from 'node:assert/strict'
import { registerHooks } from 'node:module'
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'

const probes = [
  ['tool-fs', 'computeHunkDiffs', f => assert(f('a.txt', 'prev\n', 'next\n').length)],
  ['workspace-changes', 'compareText', f => assert(f('prev\n', 'next\n', 5000).hunks.length)],
  ['mcp-client', 'createTransport', f => assert(f({ transport: 'stdio', command: 'echo', args: [] }))],
  ['plugin-manager', 'typeof hsExec === "function" ? hsExec().execa : execa',
    async f => assert.equal((await f('true', [])).exitCode, 0)],
  ['otel', 'typeof hsHttp === "function" ? hsHttp().default : got', f => assert.equal(typeof f.post, 'function')],
  ['llm-pi-ai', 'catalogProviders', f => assert(f().size > 5)]
]
const urls = probes.map(([name]) => pathToFileURL(resolve('node_modules/@deepseek-ai/dsh-' + name + '/lib/index.js')).href)
const hooks = registerHooks({
  load(url, context, next) {
    const result = next(url, context)
    const i = urls.indexOf(url)
    if (i >= 0) result.source = result.source.toString() + '\nexport const hsTest=()=>(' + probes[i][1] + ');\n'
    return result
  }
})

const loaded = []
for (const [i, url] of urls.entries()) {
  const t = performance.now()
  const { hsTest } = await import(url)
  const [name, , test] = probes[i]
  loaded.push({ name, importMs: Math.round(performance.now() - t), run: () => test(hsTest()) })
}
hooks.deregister()

for (const { name, importMs, run } of loaded) {
  const start = performance.now()
  await run()
  const first = performance.now()
  await run()
  console.log(JSON.stringify({ name, importMs, firstMs: Math.round(first - start), secondMs: Math.round(performance.now() - first) }))
}
