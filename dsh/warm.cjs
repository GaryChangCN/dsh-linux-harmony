// SPDX-License-Identifier: GPL-2.0-only
// Only loaded in the isolated image builder. Also flush modules imported by workers.
const { flushCompileCache } = require('node:module')
setInterval(() => flushCompileCache(), 500).unref()
