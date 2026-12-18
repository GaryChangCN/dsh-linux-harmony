#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Disposable ARM64 guest only. Use the signed Debian archive for CRIU and its
# private runtime. No setuid tools, capabilities or root command interface.
set -euo pipefail
root=$1
testroot=$root/opt/checkpoint
mkdir -p "$testroot"
docker run --rm -v "$testroot:/target" -v "$PWD/tests/checkpoint:/fixture:ro" debian:trixie-slim sh -ec '
  sed -i "s/^Types: deb$/Types: deb deb-src/" /etc/apt/sources.list.d/debian.sources
  apt-get update -qq
  apt-get install -yqq --no-install-recommends criu patchelf build-essential pkg-config patch
  apt-get build-dep -yqq --no-install-recommends criu
  cd /tmp
  apt-get source --download-only criu
  echo "f80a66cb3726bb2116266d4759ce3bcbfab7abdb6b6d430bf20dd41911717afe  criu_4.1.1.orig.tar.xz" | sha256sum -c -
  mkdir src && cd src
  tar -xf ../criu_4.1.1.orig.tar.xz --strip-components=1
  patch --fuzz=0 -p1 </fixture/uml-sigpage.patch
  make -j2 criu
  exe=$PWD/criu/criu
  cd /target
  cp "$exe" criu
  ldd "$exe" | awk "{for(i=1;i<=NF;i++) if (\$i ~ /^\\//) print \$i}" | xargs -n1 cp -L -t .
  patchelf --set-interpreter /opt/checkpoint/ld-linux-aarch64.so.1 --force-rpath --set-rpath /opt/checkpoint criu
  test -x ld-linux-aarch64.so.1
  ln -s /target /opt/checkpoint
  dpkg-query -W -f="\${Version}\\n" criu | grep -E "^4\.1\.1-"
  ./criu --version
  mkdir notices
  for f in /usr/share/doc/*/copyright; do cp -L "$f" "notices/$(basename "$(dirname "$f")")"; done
'
install -m644 tests/checkpoint/{boot.py,barrier.cjs,roundtrip.py} "$testroot"
install -m755 tests/checkpoint/bridge.py "$testroot"
# Expose only the successfully restored test process to the regular broker.
sed -i 's!^    export HS_DSH_LAUNCHER=.*!    export HS_DSH_LAUNCHER=/opt/checkpoint/bridge.py!' "$root/usr/local/bin/dsh-console"
sed -i '/^exec .*busybox init/i /usr/bin/python3 -I -S -B /opt/checkpoint/boot.py </dev/null >/dev/null 2>\&1 \&' "$root/sbin/init"
grep -q 'checkpoint/boot.py' "$root/sbin/init"
