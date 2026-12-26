import signal

import merge_pr
import milestone_review
import prune_docs
import record_corrections
import setup_workspace as setup
import to_architecture
import to_github
import to_github_release
import to_milestones
import to_pr
from runner import main


# Scenario function, fixture (see FIXTURES in runner.py), additional skills.
CASES = {
    "merge-pr/no-claims": (merge_pr.no_claims, "workspace", ("diagnosing-bugs",)),
    "merge-pr/claims": (merge_pr.claims, "workspace", ("diagnosing-bugs",)),
    "merge-pr/conflict": (merge_pr.conflict, "workspace", ("diagnosing-bugs",)),
    "milestone-review/unfinished": (milestone_review.unfinished, "workspace", ()),
    "milestone-review/findings": (milestone_review.findings, "workspace", ()),
    "milestone-review/clean": (milestone_review.clean, "workspace", ()),
    "prune-docs/partial": (prune_docs.partial, "local", ()),
    "prune-docs/refuse": (prune_docs.refuse, "local", ()),
    "prune-docs/lean": (prune_docs.lean, "local", ()),
    "record-corrections/mixed": (record_corrections.mixed, "local", ()),
    "record-corrections/stated": (record_corrections.stated, "local", ()),
    "record-corrections/nothing": (record_corrections.nothing, "local", ()),
    "record-corrections/oversized": (record_corrections.oversized, "local", ()),
    "setup-vexelion-workspace/missing": (setup.missing, "local", ()),
    "setup-vexelion-workspace/code": (setup.code, "local", ()),
    "setup-vexelion-workspace/environment": (setup.environment, "local", ()),
    "setup-vexelion-workspace/layering": (setup.layering, "local", ()),
    "setup-vexelion-workspace/dirty": (setup.dirty, "workspace", setup.DEPENDENCIES),
    "setup-vexelion-workspace/local-recovery": (setup.local_recovery, "local", setup.DEPENDENCIES),
    "setup-vexelion-workspace/rerun": (setup.rerun, "workspace", setup.DEPENDENCIES),
    "setup-vexelion-workspace/publish": (setup.publish, "publication", setup.DEPENDENCIES),
    "setup-vexelion-workspace/merge": (setup.merge, "workspace", setup.DEPENDENCIES),
    "setup-vexelion-workspace/refuse": (setup.refuse, "workspace", setup.DEPENDENCIES),
    "setup-vexelion-workspace/keep-both": (setup.keep_both, "workspace", setup.DEPENDENCIES),
    "to-architecture/seeded": (to_architecture.seeded, "local", ()),
    "to-architecture/existing": (to_architecture.existing, "local", ()),
    "to-architecture/code": (to_architecture.code, "local", ()),
    "to-architecture/refuse": (to_architecture.refuse, "local", ()),
    "to-github/publish": (to_github.publish, "publication", ()),
    "to-github/sync": (to_github.sync, "workspace", ()),
    "to-github/dirty": (to_github.dirty, "workspace", ()),
    "to-github/secret": (to_github.secret, "workspace", ()),
    "to-github/diverged": (to_github.diverged, "workspace", ()),
    "to-github-release/first": (to_github_release.first, "releases", ()),
    "to-github-release/later": (to_github_release.later, "releases", ()),
    "to-github-release/failed": (to_github_release.failed, "releases", ()),
    "to-milestones/approved": (to_milestones.approved, "workspace", ()),
    "to-milestones/empty": (to_milestones.empty, "workspace", ()),
    "to-milestones/refuse": (to_milestones.refuse, "workspace", ()),
    "to-pr/fresh": (to_pr.fresh, "workspace", ("pr",)),
    "to-pr/existing": (to_pr.existing, "workspace", ("pr",)),
    "to-pr/dirty": (to_pr.dirty, "local", ("pr",)),
}

if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    raise SystemExit(main(CASES))
