#!/bin/sh
# From the fork root, stage an experimental session package in a new directory.
set -eu
out=${1:?usage: sh examples/vis/stage.sh NEW_DIRECTORY}
export CFLAGS_EXTRA="${CFLAGS_EXTRA:-} -DMICROPY_VIS_PROFILE=1"
export MICROPY_MPYCROSS="$PWD/mpy-cross/build-vis/mpy-cross"
make -C mpy-cross BUILD=build-vis
make -C ports/unix VARIANT=vis BUILD=build-vis-package MICROPY_PY_FFI=0 FROZEN_MANIFEST="$PWD/examples/vis/manifest.py" USER_C_MODULES="$PWD/examples/vis/peer"
mkdir "$out"
cp LICENSE "$out/"
mkdir "$out/licenses"
cp examples/vis/notices/common.txt examples/vis/notices/unix.txt "$out/licenses/"
cp lib/micropython-lib/LICENSE "$out/licenses/micropython-lib.txt"
cp lib/mbedtls/LICENSE "$out/licenses/mbedtls.txt"
cp ports/unix/build-vis-package/micropython examples/vis/vis-runtime.json examples/vis/vis-tests.json \
    examples/vis/peer/main.py "$out/"
mkdir "$out/portable"
for module in examples/vis/portable/*.py; do
    case "$module" in */test_*) continue ;; esac
    cp "$module" "$out/portable/"
done
