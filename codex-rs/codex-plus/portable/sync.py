"""Stage a stable upstream snapshot, without executing anything from the new tree."""
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
REPO = "adam-paul/codex-plus"
env = os.environ.copy()
updater = runpy.run_path(str(HERE.parent / "update"))
os.environ.update(env)
version = updater["version"]
git = updater["git"]
run = updater["run"]


def plan(current, latest, published, rebuild):
    legacy = published.startswith("voice-v")
    match = re.fullmatch(r"(?:codex-plus|voice)-v([0-9]+\.[0-9]+\.[0-9]+)-([0-9]+)", published)
    if not match:
        raise ValueError(f"Unexpected published tag {published}")
    if version(current) > version(latest) or version(match[1]) > version(latest):
        raise ValueError("Refusing to downgrade to " + latest)
    if latest == match[1] and not rebuild and not legacy:
        return None
    revision = int(match[2]) + 1 if latest == match[1] and not legacy else 1
    return f"codex-plus-v{latest}-{revision}"


def replay(tree, old, new):
    # Keep GitHub's active workflows under fork control, even when upstream adds one.
    source, target = f"rust-v{old}", f"rust-v{new}"
    patch = subprocess.check_output([
        "git", "diff", "--binary", "--full-index", "--no-renames", source, "HEAD", "--", ".",
        ":(exclude)codex-rs/Cargo.lock", ":(exclude).github/workflows",
        ":(exclude).github/upstream-workflows",
    ], cwd=ROOT)
    run("git", "worktree", "add", "--detach", tree, target)
    if updater["workspace"](tree) != new:
        raise ValueError("Unexpected upstream package version")
    workflows = tree / ".github/workflows"
    archive = tree / ".github/upstream-workflows"
    archive.mkdir()
    for path in workflows.iterdir():
        if path.suffix in (".yml", ".yaml"):
            run("git", "mv", path, archive / path.name, cwd=tree)
    run("git", "restore", "--source", git("rev-parse", "HEAD"), "--staged", "--worktree",
        ".github/workflows/codex-plus.yml", cwd=tree)
    conflicts = updater["apply_patch"](tree, patch)
    updater["normalize_lock"](tree, new)
    if conflicts:
        # This commit is only for a draft PR. Never build it or advance the default branch.
        run("git", "add", "-A", "--", *conflicts, cwd=tree)
    else:
        run("git", "diff", "--cached", "--check", cwd=tree)
    return git("write-tree", cwd=tree), conflicts


def output(key, value):
    print(f"{key}={value}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
        print(f"{key}={value}", file=stream)


def main():
    current = updater["workspace"](ROOT)
    latest = run("npm", "view", "@openai/codex", "dist-tags.latest",
                 updater["REGISTRY"], capture=True, timeout=90)
    published = run("gh", "api", f"repos/{REPO}/releases/latest", "--jq", ".tag_name", capture=True)
    tag = plan(current, latest, published, os.environ.get("REBUILD") == "true")
    if not tag:
        print(f"{published} already covers stable Codex {latest}")
        return
    head = git("rev-parse", "HEAD")
    if head != os.environ["GITHUB_SHA"]:
        raise RuntimeError("Unexpected checkout")
    output("tag", tag)
    if current == latest:
        output("sha", head)
        return
    branch = f"codex-plus-sync/{tag}"
    existing = git("ls-remote", "--heads", "origin", f"refs/heads/{branch}")
    if existing and os.environ["GITHUB_EVENT_NAME"] == "schedule":
        print(f"Pending integration in {branch}. Resolve the PR or rerun manually.")
        return
    for v in (current, latest):
        updater["fetch_tag"](f"rust-v{v}")
    with tempfile.TemporaryDirectory() as temp:
        tree = Path(temp) / "source"
        try:
            candidate, conflicts = replay(tree, current, latest)
        finally:
            if (tree / ".git").exists():
                run("git", "worktree", "remove", "--force", tree)
    if existing:
        run("git", "fetch", "--depth=2", "origin", f"refs/heads/{branch}")
        sha = git("rev-parse", "FETCH_HEAD")
        if git("rev-parse", sha + "^{tree}") != candidate or git("rev-parse", sha + "^") != head:
            raise RuntimeError(f"Review existing changes in {branch} before retrying")
    else:
        upstream = git("rev-parse", f"rust-v{latest}^{{commit}}")
        sha = git("commit-tree", candidate, "-p", head, "-m",
                  f"Apply Codex Plus to rust-v{latest}\n\nUpstream: {upstream}")
        run("git", "push", "origin", f"{sha}:refs/heads/{branch}")
    output("branch", branch)
    output("sha", sha)
    if conflicts:
        print("Unresolved conflicts:", *conflicts)
        output("conflict", "true")


if __name__ == "__main__":
    main()
