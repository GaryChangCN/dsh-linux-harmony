#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
printf '%s' "$RECIPIENT" | base64 -d | openssl x509 -inform DER -out "$RUNNER_TEMP/recipient.pem"
name=$1
shift
tar -cf - "$@" | zstd -T0 -3 | openssl cms -encrypt -binary -stream -aes-256-cbc -outform DER \
    -out "$RUNNER_TEMP/$name.cms" "$RUNNER_TEMP/recipient.pem"
