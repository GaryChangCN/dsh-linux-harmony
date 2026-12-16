#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
out=${1:?absolute output directory}
repo=$(pwd)
hs=$repo/third_party/HarmoSail
mkdir -p "$out/root"
cd "$out"
archive=alpine-minirootfs-3.24.2-aarch64.tar.gz
curl -fsSL --retry 4 "https://dl-cdn.alpinelinux.org/alpine/v3.24/releases/aarch64/$archive" -o "$archive"
echo "9bf70a7f18ea44094cbb5f70c58f9af129c8214745743db0e68e5502cc2ce773  $archive" | sha256sum -c -
docker import "$archive" dsh-base >/dev/null
docker run --name dsh-install -v "$hs/third_party/dsh:/input/lock:ro" -v "$repo/native/terminal:/input/broker:ro" \
    -v "$repo/rootfs:/input/rootfs:ro" -v "$repo/dsh:/input/dsh:ro" dsh-base /bin/sh /input/rootfs/install
docker commit dsh-install dsh-installed >/dev/null
docker run --network none --name dsh-warm --user dsh --tmpfs /tmp:mode=1777,exec -v "$repo/dsh:/input:ro" \
    -e HOME=/tmp/fresh -e DSH_HOME=/tmp/fresh/.dsh -e USER=dsh -e SHELL=/bin/bash -e PYTHONPATH=/opt/dsh -e NODE_OPTIONS=--require=/input/warm.cjs \
    dsh-installed /usr/bin/python3 -B /input/warm.py
docker export dsh-warm | sudo tar --numeric-owner -xf - -C root
sudo chown -R root:root root/opt/dsh/v8-cache
sudo chmod -R a+rX root/opt/dsh/v8-cache
sudo rm -rf root/input root/.dockerenv
sudo install -m644 "$hs/kernel/uml/rootfs/resolv.conf" root/etc/resolv.conf
echo '127.0.0.1 localhost' | sudo tee root/etc/hosts >/dev/null
echo 'dsh-linux' | sudo tee root/etc/hostname >/dev/null
sudo python3 "$hs/scripts/harness-notices.py" "$out/root/opt/dsh"
# UMLAOT16 names are limited to 95 bytes. Keep package paths intact and
# give long native module names an immutable short alias on the same inode.
sudo python3 "$repo/runtime/aliases.py" root
sudo mkfs.erofs --quiet -zlz4 alpine.erofs root
sudo fsck.erofs alpine.erofs
sudo chown "$(id -u):$(id -g)" alpine.erofs
