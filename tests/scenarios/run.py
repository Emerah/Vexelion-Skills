import signal

import to_pr
from runner import main


# Scenario function, needs GitHub, additional skills.
CASES = {
    "to-pr/fresh": (to_pr.fresh, True, ("pr",)),
    "to-pr/existing": (to_pr.existing, True, ("pr",)),
    "to-pr/dirty": (to_pr.dirty, False, ("pr",)),
}

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    raise SystemExit(main(CASES))
