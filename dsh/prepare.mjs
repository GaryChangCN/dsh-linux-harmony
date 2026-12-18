// SPDX-License-Identifier: GPL-2.0-only
// Run only on the disposable, locked npm ci installation, before V8 warmup.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync, unlinkSync, realpathSync } from 'node:fs'
import { join, sep } from 'node:path'
import { pathToFileURL } from 'node:url'

const modules = realpathSync('node_modules')
const packages = join(modules, '@deepseek-ai')
const entry = name => join(packages, 'dsh-' + name, 'lib/index.js')
const anchor = join(packages, 'dsh/package.json')
const digests = {
  'app-boot': 'a8d2138bb274bd982079df14a615f6c0d5d7589c9faeae81973128a72293b6de',
  'mcp-client': '879b2364e28563626697dd5e3dcf64dcae61dd215dc8f21b283cb7616a672bde',
  'llm-pi-ai': 'e956da3d7300e1426e13e14f47e6f981dd1ca345633a406568ee5058ad93e9d8',
  otel: '0728ddddf76c16193fc92a76d67863d4c0879e1d369e4b6ec4ded78efde53c70',
  'plugin-manager': '33cbad2bdce9679a9f4fbebe072db87ecbb162e0ceb93237f6a627de07d3ab74',
  'tool-fs': 'f27783bf0d89391ed775b65df47acb6b52adf526f4b9d849a0eeb3937a80d6c1',
  'workspace-changes': 'd265a6eac8de3541db34f47796856a6bc3a3d515e159586dac45af63340408cc'
}
const sources = {}
for (const [name, digest] of Object.entries(digests)) {
  const file = entry(name)
  assert.equal(realpathSync(file), file)
  const source = readFileSync(file, 'utf8')
  assert.equal(createHash('sha256').update(source).digest('hex'), digest, 'Review DSH update: ' + name)
  sources[name] = source
}

// Use the installed DSH resolver itself. Keep this build-only export out of the image.
let checkId = 0
async function inspect(name, source, exports, run) {
  const file = entry(name) + '.' + (++checkId) + '.check.mjs'
  writeFileSync(file, source + '\n' + exports, { flag: 'wx' })
  try { await run(await import(pathToFileURL(file))) } finally { unlinkSync(file) }
}

const original = sources['app-boot']
const expose = 'export { collectInstallationScopePackages as collect }'
const graphFile = join(packages, 'dsh-app-boot/lib/install-graph.json')
const graphPatch = readFileSync(new URL('./graph.inc', import.meta.url), 'utf8')
const signature = 'function collectInstallationScopePackages(installAnchor, skippedBundles) {'
assert(original.includes(signature))
const optimized = original.replace(signature, signature + '\n' + graphPatch)

await inspect('app-boot', original, expose, async ({ collect }) => {
  const graph = collect(anchor, new Set())
  const rows = []
  for (const [name, directory] of graph.packageDirs) {
    const from = graph.declarers.get(name)
    for (const file of [directory, from]) assert(realpathSync(file).startsWith(modules + sep))
    rows.push([name, directory, from, graph.versions.get(name)])
  }
  assert(rows.length > 100)
  writeFileSync(graphFile, JSON.stringify({ anchor, rows }), { flag: 'wx' })
  console.log('Precomputed DSH installation packages', rows.length)
  writeFileSync(entry('app-boot'), optimized)
  process.argv[2] = 'web'
  await inspect('app-boot', optimized, expose, async patched => {
    assert.deepEqual(patched.collect(anchor, new Set()), graph)
    assert.deepEqual(patched.collect(anchor, new Set(['missing'])), collect(anchor, new Set(['missing'])))
  })
})

// Keep synchronous APIs synchronous. Resolve the original ESM export condition,
// even for packages whose require entry would load a different implementation.
const helper = `
import { createRequire as hsRequire } from 'node:module'
import { fileURLToPath as hsPath } from 'node:url'
function hsLazy(name) {
  let value
  return () => value ??= hsRequire(import.meta.url)(hsPath(import.meta.resolve(name)))
}
`
function defer(name, changes) {
  let source = sources[name]
  for (const [before, after] of changes) {
    assert(source.includes(before), name + ': missing ' + before)
    source = source.replaceAll(before, () => after)
  }
  writeFileSync(entry(name), helper + source)
}

defer('plugin-manager', [
  ['import { execa } from "execa";', 'const hsExec = hsLazy("execa");'],
  ['execa(', 'hsExec().execa(']
])
defer('otel', [
  ['import got from "got";', 'const hsHttp = hsLazy("got");'],
  ['got.post(', 'hsHttp().default.post(']
])
for (const name of ['workspace-changes', 'tool-fs']) {
  defer(name, [
    ['import { structuredPatch } from "diff";', 'const hsDiff = hsLazy("diff");'],
    ['structuredPatch(', 'hsDiff().structuredPatch(']
  ])
}
defer('mcp-client', [
  ['import { Client, StreamableHTTPClientTransport, specTypeSchemas } from "@modelcontextprotocol/client";',
    'const hsMcp = hsLazy("@modelcontextprotocol/client");'],
  ['import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";',
    'const hsStdio = hsLazy("@modelcontextprotocol/client/stdio");'],
  ['new Client(', 'new (hsMcp().Client)('],
  ['new StreamableHTTPClientTransport(', 'new (hsMcp().StreamableHTTPClientTransport)('],
  ['new StdioClientTransport(', 'new (hsStdio().StdioClientTransport)('],
  ['specTypeSchemas.CallToolResult', 'hsMcp().specTypeSchemas.CallToolResult']
])
// Materialize only the public catalog and method descriptions. Never serialize
// provider instances, credentials, session objects, or environment values.
const catalogExports = 'export { catalogProviders, directoryEntries, loginMethods, providerDefaultsOf, registerPiAiFlows, PROTOCOLS }'
const facts = []
await inspect('llm-pi-ai', sources['llm-pi-ai'], catalogExports, async api => {
  for (const [id, provider] of api.catalogProviders()) {
    facts.push([id, { name: provider.name, defaults: api.providerDefaultsOf(provider),
      methods: api.loginMethods(provider) }])
  }
})
assert(facts.length > 0)
const pi = [
  ['let providerIndex;', 'let providerIndex;\nconst hsDirectory = new Map(' + JSON.stringify(facts) + ');'],
  ['return [...catalogProviders().keys()];', 'return [...hsDirectory.keys()];'],
  ['const installed = catalogProvider(provider);', 'const installed = hsDirectory.get(provider);'],
  ['...installed === void 0 ? {} : providerDefaultsOf(installed)', '...installed === void 0 ? {} : structuredClone(installed.defaults)'],
  ['const provider = catalogProvider(providerId);', 'const provider = hsDirectory.get(providerId);'],
  ['const [first, ...rest] = loginMethods(provider);', 'const [first, ...rest] = structuredClone(provider.methods);'],
  ['models.setProvider(provider);', 'models.setProvider(catalogProvider(providerId));'],
  ['import { builtinModels, builtinProviders, getAllBuiltinModels, getBuiltinModels } from "@earendil-works/pi-ai/providers/all";',
    'const hsModels = hsLazy("@earendil-works/pi-ai/providers/all");'],
  ...['builtinModels', 'builtinProviders', 'getAllBuiltinModels', 'getBuiltinModels'].map(fn =>
    [fn + '(', 'hsModels().' + fn + '('])
]
for (const [protocol, field] of Object.entries({
  'openai-completions': 'openAICompletionsApi', 'openai-responses': 'openAIResponsesApi',
  'google-generative-ai': 'googleGenerativeAIApi', 'anthropic-messages': 'anthropicMessagesApi'
})) {
  const path = '"@earendil-works/pi-ai/api/' + protocol + '.lazy"'
  pi.push(['import { ' + field + ' } from ' + path + ';', 'const hs' + field + ' = hsLazy(' + path + ');'])
  pi.push(['"' + protocol + '": ' + field, 'get "' + protocol + '"() { return hs' + field + '().' + field + ' }'])
}
defer('llm-pi-ai', pi)

// Check the patched plugin entry points before publishing an image. No network,
// credential store, MCP subprocess or external model is used in these checks.
const rebuilt = name => readFileSync(entry(name), 'utf8')
const flows = api => {
  const descriptions = []
  api.registerPiAiFlows({ authorization: { registerFlow({ key, label, methods }) {
    descriptions.push({ key, label, methods })
  } } }, {})
  return descriptions
}
await inspect('llm-pi-ai', sources['llm-pi-ai'], catalogExports, async original => {
  await inspect('llm-pi-ai', rebuilt('llm-pi-ai'), catalogExports, async patched => {
    const profiles = new Map([['test-custom', { displayName: 'Custom' }]])
    assert.deepEqual(patched.directoryEntries(profiles, 'test'), original.directoryEntries(profiles, 'test'))
    assert.deepEqual(flows(patched), flows(original))
    assert.deepEqual(patched.supportedProtocols(), original.supportedProtocols())
    for (const key of original.supportedProtocols()) assert.equal(patched.PROTOCOLS[key], original.PROTOCOLS[key])
    assert.deepEqual([...patched.catalogProviders().keys()], [...original.catalogProviders().keys()])
  })
})
for (const [name, fn, args] of [
  ['tool-fs', 'computeHunkDiffs', ['test.txt', 'before\n', 'after\n']],
  ['workspace-changes', 'compareText', ['before\n', 'after\n', 5000]]
]) {
  const expose = 'export { ' + fn + ' as compare }'
  await inspect(name, sources[name], expose, async before => {
    await inspect(name, rebuilt(name), expose, async after => {
      assert.deepEqual(after.compare(...args), before.compare(...args))
    })
  })
}
await inspect('mcp-client', rebuilt('mcp-client'), 'export { createTransport, hsMcp }', async api => {
  assert.equal(typeof api.hsMcp().Client, 'function')
  assert(api.hsMcp().specTypeSchemas.CallToolResult)
  assert(api.createTransport({ transport: 'stdio', command: 'echo', args: [] }))
  assert(api.createTransport({ transport: 'streamable-http', url: 'http://127.0.0.1/' }))
})
await inspect('otel', rebuilt('otel'), 'export { hsHttp }', async api => {
  assert.equal(typeof api.hsHttp().default.post, 'function')
})
await inspect('plugin-manager', rebuilt('plugin-manager'), 'export { hsExec }', async api => {
  const child = api.hsExec().execa(process.execPath, ['--version'])
  assert.equal(typeof child.kill, 'function')
  assert.equal((await child).stdout, process.version)
})
