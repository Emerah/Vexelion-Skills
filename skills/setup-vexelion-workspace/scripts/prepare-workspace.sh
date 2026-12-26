#!/usr/bin/env bash
set -euo pipefail
set -C

missing() {
    [[ ! -e $1 && ! -L $1 ]]
}

for guide in AGENTS.md CLAUDE.md; do
    if ! missing "$guide" && [[ ! -f $guide ]]; then
        echo "Cannot resolve $guide to a regular file. Repair it before setup." >&2
        exit 1
    fi
done

if missing CLAUDE.md; then
    if missing AGENTS.md; then
        cp -n "$(dirname "$0")/../templates/AGENTS.md" AGENTS.md
    fi
    ln -s AGENTS.md CLAUDE.md
elif missing AGENTS.md; then
    ln -s CLAUDE.md AGENTS.md
fi

if missing README.md; then printf '# %s\n' "${PWD##*/}" > README.md; fi
if missing .gitignore; then printf '.DS_Store\n' > .gitignore; fi
