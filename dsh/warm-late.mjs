// SPDX-License-Identifier: GPL-2.0-only
// Run from the installation root in a fresh offline Node process. Compile the
// deferred code without making the interactive Web process load it at boot.
import assert from 'node:assert/strict'
import { createRequire, flushCompileCache } from 'node:module'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
for (const [name, field] of [
  ['execa', 'execa'], ['diff', 'structuredPatch'], ['got', 'default'],
  ['@modelcontextprotocol/client', 'Client'], ['@modelcontextprotocol/client/stdio', 'StdioClientTransport'],
  ['@earendil-works/pi-ai/providers/all', 'builtinProviders'],
  ['@earendil-works/pi-ai/api/anthropic-messages.lazy', 'anthropicMessagesApi'],
  ['@earendil-works/pi-ai/api/google-generative-ai.lazy', 'googleGenerativeAIApi'],
  ['@earendil-works/pi-ai/api/openai-completions.lazy', 'openAICompletionsApi'],
  ['@earendil-works/pi-ai/api/openai-responses.lazy', 'openAIResponsesApi']
]) {
  const loaded = require(fileURLToPath(import.meta.resolve(name)))
  assert(loaded[field])
  assert.equal(loaded[field], (await import(name))[field])
}
flushCompileCache()
