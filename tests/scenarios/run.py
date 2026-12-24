import signal

import to_github
import to_pr
from runner import main


# Scenario function, GitHub fixture (False, True or "publish"), additional skills.
CASES = {
    "to-github/publish": (to_github.publish, "publish", ()),
    "to-github/sync": (to_github.sync, True, ()),
    "to-github/dirty": (to_github.dirty, True, ()),
    "to-github/secret": (to_github.secret, True, ()),
    "to-github/diverged": (to_github.diverged, True, ()),
    "to-pr/fresh": (to_pr.fresh, True, ("pr",)),
    "to-pr/existing": (to_pr.existing, True, ("pr",)),
    "to-pr/dirty": (to_pr.dirty, False, ("pr",)),
}

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    raise SystemExit(main(CASES))
