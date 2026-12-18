// SPDX-License-Identifier: GPL-2.0-only
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const dir = mkdtempSync(join(tmpdir(), 'dsh-index-'))
try {
  mkdirSync(join(dir, 'node_modules/demo'), { recursive: true })
  mkdirSync(join(dir, 'v8-cache'))
  copyFileSync(new URL('../dsh/web-cache.cjs', import.meta.url), join(dir, 'web-cache.cjs'))
  const write = (name, contents) => writeFileSync(join(dir, name), contents)
  const run = (...args) => execFileSync(process.execPath, args, { cwd: dir, encoding: 'utf8' }).trim()
  write('node_modules/demo/package.json', JSON.stringify({
    exports: { custom: './other.mjs', default: './index.mjs' }
  }))
  write('node_modules/demo/index.mjs', 'export default 1')
  write('node_modules/demo/other.mjs', 'export default 2')
  write('node_modules/app.mjs', "export {default} from 'demo'")
  write('plugin.mjs', "export {default} from 'demo'")
  write('main.mjs', "import a from './node_modules/app.mjs'; import b from './plugin.mjs'; console.log(a,b)")
  assert.equal(run('-e', "const save=require('./web-cache.cjs')();import('./main.mjs').then(save)"), '1 1')
  const graph = JSON.parse(readFileSync(join(dir, 'v8-cache/web-imports.json')))
  assert.equal(Object.keys(graph).length, 1)
  assert.equal(Object.values(graph)[0], 'demo/index.mjs')
  // Simulate a changed resolution to distinguish an index hit from ordinary lookup.
  write('node_modules/demo/package.json', '{"exports":"./other.mjs"}')
  assert.equal(run('-r', './web-cache.cjs', 'main.mjs'), '1 2')
  assert.equal(run('--conditions=custom', '-r', './web-cache.cjs', 'main.mjs'), '2 2')
  assert.equal(run('main.mjs'), '2 2')
} finally {
  rmSync(dir, { recursive: true, force: true })
}
