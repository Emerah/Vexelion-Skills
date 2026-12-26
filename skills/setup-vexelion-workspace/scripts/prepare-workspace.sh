#!/usr/bin/env bash
set -euo pipefail
set -C

missing() {
    [[ ! -e $1 && ! -L $1 ]]
}

if missing README.md; then printf '# %s\n' "${PWD##*/}" > README.md; fi
if missing .gitignore; then printf '.DS_Store\n' > .gitignore; fi
