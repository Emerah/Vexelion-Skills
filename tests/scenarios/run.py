import signal

import to_github
import to_pr
from runner import main


# Scenario function, fixture (see FIXTURES in runner.py), additional skills.
CASES = {
    "to-github/publish": (to_github.publish, "publication", ()),
    "to-github/sync": (to_github.sync, "workspace", ()),
    "to-github/dirty": (to_github.dirty, "workspace", ()),
    "to-github/secret": (to_github.secret, "workspace", ()),
    "to-github/diverged": (to_github.diverged, "workspace", ()),
    "to-pr/fresh": (to_pr.fresh, "workspace", ("pr",)),
    "to-pr/existing": (to_pr.existing, "workspace", ("pr",)),
    "to-pr/dirty": (to_pr.dirty, "local", ("pr",)),
}

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    raise SystemExit(main(CASES))
