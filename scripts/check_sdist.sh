#!/bin/sh
# Build the source package, unpack it in an empty directory, install it into a new environment
# and run its test suite there. Usage: scripts/check_sdist.sh [PYTHON]
set -eu
python=${1:-python3}
source=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$python" -m venv "$work/build"
"$work/build/bin/pip" install --quiet build
"$work/build/bin/python" -m build --sdist --outdir "$work/dist" "$source" > "$work/build.log" 2>&1 || { cat "$work/build.log"; exit 1; }
"$python" -m venv "$work/env"
"$work/env/bin/pip" install --quiet "$work"/dist/*.tar.gz
mkdir "$work/unpacked" "$work/empty"
tar xzf "$work"/dist/*.tar.gz -C "$work/unpacked" --strip-components 1
# The installed command, from a directory without the source.
(cd "$work/empty" && HOME="$work/empty" "$work/env/bin/h2609" --skills-list && "$work/env/bin/h2609" --help > /dev/null)
# The license text is in the source package and in the installed one.
cmp "$source/LICENSE" "$work/unpacked/LICENSE"
cmp "$source/LICENSE" "$work"/env/lib/python*/site-packages/harness_2609-*.dist-info/licenses/LICENSE
grep -qx "License-Expression: Apache-2.0" "$work"/env/lib/python*/site-packages/harness_2609-*.dist-info/METADATA
cd "$work/unpacked"
"$work/env/bin/python" -m unittest discover tests
