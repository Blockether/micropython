#!/bin/sh
# From the fork root, stage an experimental session package in a new directory.
set -eu
out=${1:?usage: sh examples/vis/stage.sh NEW_DIRECTORY}
make -C mpy-cross
make -C ports/unix BUILD=build-vis-package MICROPY_PY_FFI=0 USER_C_MODULES="$PWD/examples/vis/peer"
mkdir "$out"
cp ports/unix/build-vis-package/micropython examples/vis/vis-runtime.json \
    examples/vis/session.py examples/vis/peer/main.py examples/vis/peer/adapter.py examples/vis/peer/declarations.py "$out/"
mkdir -p "$out/portable/blockether"
cp examples/vis/portable/adapter.py examples/vis/portable/native.py examples/vis/portable/package.py "$out/portable/"
cp examples/vis/portable/blockether/*.py "$out/portable/blockether/"
