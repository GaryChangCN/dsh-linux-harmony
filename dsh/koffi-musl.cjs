// SPDX-License-Identifier: GPL-2.0-only
// Alpine ARM64 only. gcompat can load the glibc build far enough to abort
// during C++ initialization, before the upstream JS fallback can run.
module.exports = require('./musl_arm64/koffi.node')
