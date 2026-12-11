#!/usr/bin/env python
#MISE description="Git close pull request: recreate mirmat-wip from latest main after its PR merged"
"""Start a fresh work branch after its pull request was merged and the remote branch deleted.

Workflow: ongoing work lives on the 'mirmat-wip' branch. Pull requests are
opened, merged, and closed manually. Once the remote branch is gone, this task
switches to main, pulls it, deletes the local work branch, recreates it from
main, and pushes it to origin.
"""

import argparse
import subprocess

BRANCH = "mirmat-wip"
MAIN = "main"


def close_pull_request() -> None:
    """Recreate BRANCH from the latest MAIN; stop before any change if a precondition fails."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], check=True, stdout=subprocess.PIPE, text=True,
        ).stdout.strip()

    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != BRANCH:
        raise ValueError(f"must be on {BRANCH}, current branch is '{branch}'")
    status = git("status", "--porcelain")
    if status:
        raise ValueError(f"working tree has uncommitted changes:\n{status}")
    if git("ls-remote", "--heads", "origin", f"refs/heads/{BRANCH}"):
        raise ValueError(
            f"branch {BRANCH} still exists on origin; merge or close its pull request "
            f"and delete the remote branch first"
        )

    git("switch", MAIN)
    git("pull", "--ff-only")
    # -D: squash or rebase merges leave the branch unmerged by ancestry.
    # git prints the deleted tip so it can be restored if needed.
    print(git("branch", "-D", BRANCH))
    git("switch", "-c", BRANCH)
    git("push", "-u", "origin", BRANCH)
    print(f"recreated {BRANCH} from {MAIN} and pushed it to origin")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        close_pull_request()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"gcpr: {error}\n")
