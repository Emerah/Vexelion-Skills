#!/usr/bin/env bash
set -euo pipefail

preflight() {
    local failed=0 status scopes tool
    if ! command -v git >/dev/null; then
        echo "Missing git. Install Git from https://git-scm.com/downloads"
        failed=1
    fi
    for tool in node npx; do
        if ! command -v "$tool" >/dev/null; then
            echo "Missing $tool. Install Node.js LTS with npm from https://nodejs.org/"
            failed=1
        fi
    done
    if command -v node >/dev/null && ! node -e '
        const [major, minor] = process.versions.node.split(".").map(Number);
        process.exit(major < 22 || (major === 22 && minor < 20) ? 1 : 0);
    '; then
        echo "The skills CLI requires Node.js 22.20.0 or later. Install Node.js LTS from https://nodejs.org/"
        failed=1
    fi
    if ! command -v gh >/dev/null; then
        echo "Missing gh. Install https://cli.github.com/ and run gh auth login --hostname github.com --scopes repo"
        failed=1
    elif ! status=$(gh auth status --hostname github.com --active 2>&1); then
        echo "GitHub authentication failed. Run gh auth login --hostname github.com --scopes repo"
        failed=1
    else
        # Only the full repo scope covers private repository creation and labels.
        scopes=${status##*Token scopes:}
        scopes=${scopes%%$'\n'*}
        scopes=${scopes//\'/}
        if [[ $status != *"Token scopes:"* || ! $scopes =~ (^|[[:space:],])repo([[:space:],]|$) ]]; then
            echo "Cannot verify the repo scope. Run gh auth refresh --hostname github.com --scopes repo"
            failed=1
        fi
    fi
    return "$failed"
}

missing() {
    [[ ! -e $1 && ! -L $1 ]]
}

scaffold() {
    local file
    if missing .git; then
        git init -b main
    fi
    if missing .gitignore; then printf '.DS_Store\n' > .gitignore; fi
    if missing README.md; then printf '# %s\n' "${PWD##*/}" > README.md; fi
    for file in LICENSE.md ARCHITECTURE.md CODING_STANDARDS.md SELF_LEARNING.md; do
        if missing "$file"; then : > "$file"; fi
    done

    if missing CLAUDE.md; then
        if missing AGENTS.md; then : > AGENTS.md; fi
        ln -s AGENTS.md CLAUDE.md
    elif missing AGENTS.md; then
        ln -s CLAUDE.md AGENTS.md
    elif [[ ! -L AGENTS.md && ! -L CLAUDE.md ]]; then
        echo "Both AGENTS.md and CLAUDE.md exist. Leaving both files unchanged."
    fi
}

install_skills() (
    matt=(
        code-review codebase-design diagnosing-bugs domain-modeling grill-me
        grill-with-docs grilling handoff implement implement-spec
        improve-codebase-architecture pr prototype research retro
        setup-matt-pocock-skills tdd teach to-spec to-tickets triage
        wait-what wayfinder wizard writing-for-agents
    )
    flags=(--agent claude-code codex --project --symlink --yes --no-config)

    # skills add --yes replaces existing directories. Stage both packs first.
    stage=$(mktemp -d)
    trap 'rm -rf -- "$stage"' EXIT
    (
        cd "$stage"
        npx --yes skills add mattpocock/skills --skill "${matt[@]}" "${flags[@]}"
        npx --yes skills add Emerah/Vexelion-Skills --skill '*' "${flags[@]}"
    ) </dev/null

    if [[ ! -f "$stage/.agents/skills/setup-vexelion-workspace/SKILL.md" ]]; then
        echo "The Vexelion pack lacks setup-vexelion-workspace. Rerun once the skill is published." >&2
        exit 1
    fi

    node - "$stage" <<'JS'
const fs = require('node:fs');
const stage = process.argv[2];
const file = 'skills-lock.json';
const read = path => JSON.parse(fs.readFileSync(path, 'utf8'));
const stat = path => fs.lstatSync(path, {throwIfNoEntry: false});
const incoming = read(stage + '/' + file);
if (stat(file) && !stat(file).isFile()) throw new Error('Expected a regular ' + file);
const lock = stat(file) ? read(file) : {version: incoming.version, skills: {}};
let changed = false;

for (const dir of ['.agents', '.agents/skills', '.claude', '.claude/skills']) {
    if (!stat(dir)) fs.mkdirSync(dir);
    if (!stat(dir).isDirectory()) throw new Error('Expected a directory at ' + dir);
}
for (const name of fs.readdirSync(stage + '/.agents/skills')) {
    const skill = '.agents/skills/' + name;
    const link = '.claude/skills/' + name;
    if (!stat(skill)) {
        if (!incoming.skills[name]) throw new Error('Missing lock entry for ' + name);
        fs.cpSync(stage + '/' + skill, skill, {recursive: true, verbatimSymlinks: true});
        lock.skills[name] = incoming.skills[name];
        changed = true;
    }
    if (!stat(link)) fs.symlinkSync('../../' + skill, link);
}
if (changed) fs.writeFileSync(file, JSON.stringify(lock, null, 2) + '\n');
JS
)

main() {
    preflight >&2
    scaffold
    install_skills
    echo "Next step: /setup-vexelion-workspace"
}

main </dev/null
