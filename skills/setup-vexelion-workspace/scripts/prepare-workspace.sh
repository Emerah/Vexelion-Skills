#!/usr/bin/env bash
set -euo pipefail
set -C

missing() {
    [[ ! -e $1 && ! -L $1 ]]
}

if [[ ${1:-} == license ]]; then
    draft=.vexelion-license.tmp
    [[ -f $draft && ! -L $draft ]] && grep -q '[^[:space:]]' "$draft" || exit 1
    placeholder=${2:-}
    case "$placeholder" in
        "") missing LICENSE && missing LICENSE.md || exit 1 ;;
        LICENSE|LICENSE.md)
            [[ -f $placeholder && ! -L $placeholder && ! -s $placeholder ]] || exit 1
            ;;
        *) exit 1 ;;
    esac
    if [[ $placeholder == LICENSE ]]; then
        missing LICENSE.md || exit 1
        mv -f "$draft" LICENSE
    else
        missing LICENSE || exit 1
        mv -n "$draft" LICENSE
        missing "$draft" || exit 1
        if [[ $placeholder == LICENSE.md ]]; then rm LICENSE.md; fi
    fi
    exit
fi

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
