#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -x ./bin/afterwork ]; then
    exec ./bin/afterwork menu
fi
exec ./aw menu
