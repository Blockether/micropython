#!/bin/sh
# From the fork root, stage an experimental session package in a new directory.
set -eu
out=${1:?usage: sh examples/vis/stage.sh NEW_DIRECTORY}
make -C mpy-cross
make -C ports/unix BUILD=build-vis-session USER_C_MODULES="$PWD/examples/vis/peer"
mkdir "$out"
cp ports/unix/build-vis-session/micropython examples/vis/vis-runtime.json \
    examples/vis/session.py examples/vis/peer/main.py examples/vis/peer/adapter.py "$out/"
