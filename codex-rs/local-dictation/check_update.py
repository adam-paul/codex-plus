"""Exercise the updater against tiny local Git tags without installing anything."""
from pathlib import Path
from unittest.mock import patch
import runpy
import shutil
import subprocess
import tempfile

DRAFT = "codex-rs/tui/src/draft.rs"
SIDEBAR = "codex-rs/tui/src/sidebar_document.rs"
LINKS = '#[cfg(target_os = "linux")]\nmod desktop_links;\n'
REQUEST = "mod desktop_request;\n"


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def fake_build(tree, stock, version, bundle):
    assert (tree / SIDEBAR).read_text() == LINKS + REQUEST + "mod diff;\n"
    expected = "upstream\ndictation\n" if version == "1.0.3" else "dictation\n"
    assert (tree / DRAFT).read_text() == expected + "original\n"
    assert (tree / "upstream").read_text() == version
    assert f'version = "{version}"' in (tree / "codex-rs/Cargo.lock").read_text()
    (bundle / "bin").mkdir(parents=True)
    (bundle / "bin/codex").write_text(version)


def broken_build(*args):
    raise RuntimeError("simulated test failure")


def check_module_merges(home, updater):
    tree = home / "mixed"
    file = tree / SIDEBAR
    file.parent.mkdir(parents=True)

    def conflict(upstream, local, base=""):
        return f"<<<<<<< ours\n{upstream}||||||| base\n{base}=======\n{local}>>>>>>> theirs\n"

    clean = conflict(REQUEST, LINKS)
    for unsafe in (conflict(REQUEST, "pub mod desktop_request;\n"),
                   conflict(REQUEST, LINKS, "mod old;\n"),
                   conflict(REQUEST, "#[macro_use]\nmod other;\n"),
                   conflict(REQUEST, "mod extra;\nfn helper() {}\n"),
                   "#[cfg(test)]\n" + clean):
        file.write_text(unsafe)
        assert updater["resolve_modules"](tree, [SIDEBAR]) == [SIDEBAR]
        assert file.read_text() == unsafe
    # Only the second region should need a model, even within the same file.
    code = conflict("upstream();\n", "local();\n")
    file.write_text(clean + "mod diff;\n" + code)
    assert updater["resolve_modules"](tree, [SIDEBAR]) == [SIDEBAR]
    assert file.read_text() == LINKS + REQUEST + "mod diff;\n" + code


with tempfile.TemporaryDirectory() as temp:
    home = Path(temp)
    stock, fork, dest = home / "stock", home / "fork", home / "installed"
    stock.mkdir()
    git(stock, "init", "-q")
    rs = stock / "codex-rs"
    (stock / DRAFT).parent.mkdir(parents=True)
    (stock / DRAFT).write_text("original\n")
    (rs / "reader").write_text("reader\nline 2\nline 3\nend\n")
    (rs / "Cargo.lock").write_text('[[package]]\nname = "fixture"\nversion = "0.0.0"\n')

    def tag(v):
        (rs / "Cargo.toml").write_text(f'[workspace.package]\nversion = "{v}"\n')
        (stock / "upstream").write_text(v)
        git(stock, "add", "-A")
        git(stock, "commit", "-qm", v)
        git(stock, "tag", f"rust-v{v}")

    (stock / SIDEBAR).write_text("mod diff;\n")
    tag("0.9.8")
    tag("0.9.9")
    tag("1.0.0")
    git(home, "clone", "-q", "--branch", "rust-v1.0.0", stock.as_uri(), "fork")
    git(fork, "switch", "-qc", "local-dictation")
    (fork / DRAFT).write_text("dictation\noriginal\n")
    (fork / SIDEBAR).write_text(LINKS + "mod diff;\n")
    (fork / "codex-rs/reader").write_text("desktop links\nline 2\nline 3\nend\n")
    script = fork / "codex-rs/local-dictation/update"
    script.parent.mkdir()
    shutil.copy2(Path(__file__).with_name("update"), script)
    updater = runpy.run_path(str(script))["main"].__globals__
    git(fork, "add", "-A")
    git(fork, "commit", "-qm", "Local edit")
    for part in ("original/bin", "original/codex-path", "original/codex-resources"):
        (dest / part).mkdir(parents=True)
    (dest / "original/bin/codex").write_text("1.0.0")
    (dest / "current").symlink_to(dest / "original")
    updater.update(ROOT=fork, UPSTREAM=stock.as_uri(), DEST=dest, build=fake_build)
    check_module_merges(home, updater)
    with (home / "tests.log").open("w") as output:
        updater["run"]("echo", "test results", stdout=output)
    assert (home / "tests.log").read_text().strip() == "test results"
    updater["check_history"]()
    (stock / SIDEBAR).write_text(REQUEST + "mod diff;\n")
    tag("1.0.1")
    before = git(fork, "rev-parse", "HEAD")
    preview = updater["preflight"]("1.0.1")
    assert not preview.conflicts and "merge locally" in preview.message
    assert (fork / SIDEBAR).read_text() == LINKS + "mod diff;\n"
    assert git(fork, "rev-parse", "HEAD") == before and not git(fork, "status", "--porcelain")
    assert (dest / "current/bin/codex").read_text() == "1.0.0"
    updater["publish"]("1.0.0", "1.0.1", stock)
    assert not (dest / "merge.log").exists()
    assert (fork / SIDEBAR).read_text() == LINKS + REQUEST + "mod diff;\n"
    # Replaying backwards removes the declaration adjacent to the fork insertion.
    # That is a delete/edit conflict, not a pair of independent additions.
    try:
        updater["check_history"]()
        raise AssertionError("missed historical conflict")
    except RuntimeError as e:
        assert "Patch replay failed on 1.0.0, 0.9.9" in str(e)
    working = git(fork, "rev-parse", "HEAD")

    def unchanged():
        assert git(fork, "rev-parse", "HEAD") == working
        assert not git(fork, "status", "--porcelain")
        assert (dest / "current/bin/codex").read_text() == "1.0.1"
        assert (dest / "previous/bin/codex").read_text() == "1.0.0"

    unchanged()
    (rs / "reader").write_text("reader\nline 2\nline 3\nnew end\n")
    tag("1.0.2")
    preview = updater["preflight"]("1.0.2")
    assert "patches apply" in preview.message and "1 patched file" in preview.message
    updater["build"] = broken_build
    try:
        updater["publish"]("1.0.1", "1.0.2", stock)
        raise AssertionError("expected failed build")
    except RuntimeError as e:
        assert str(e) == "simulated test failure"
    unchanged()
    (stock / DRAFT).write_text("upstream\noriginal\n")
    tag("1.0.3")
    conflict = updater["preflight"]("1.0.3")
    assert conflict.conflicts and DRAFT in conflict.message
    unchanged()
    updater["UPSTREAM"] = (home / "offline").as_uri()
    assert updater["preflight"]("1.0.3") == conflict  # cached
    assert "unknown" in updater["preflight"]("1.0.4").message
    updater["UPSTREAM"] = stock.as_uri()
    (fork / DRAFT).write_text("uncommitted edit\n")
    assert "blocked" in updater["preflight"]("1.0.3").message
    assert (fork / DRAFT).read_text() == "uncommitted edit\n"
    (fork / DRAFT).write_text("dictation\noriginal\n")
    unchanged()
    updater["build"] = fake_build
    with patch("sys.stdin.isatty", return_value=False):
        try:
            updater["publish"]("1.0.1", "1.0.3", stock)
            raise AssertionError("expected patch conflict")
        except RuntimeError as e:
            assert "--merge" in str(e) and DRAFT in str(e)
    unchanged()

    # Run the full merge command with a disposable CLI. Never contact a model in tests.
    client = dest / "current/bin/codex"
    client_path = client.resolve()
    client.write_text(r'''#!/usr/bin/python3
import json, sys
from pathlib import Path
args = sys.argv
assert "exec" in args and args[args.index("--sandbox") + 1] == "read-only"
assert "--ephemeral" in args
prompt = sys.stdin.read()
assert "dictation" in prompt and "upstream" in prompt and "original" in prompt
spec = json.loads(Path(args[args.index("--output-schema") + 1]).read_text())
assert spec["required"] == ["conflict_1"]
out = Path(args[args.index("--output-last-message") + 1])
out.write_text(Path(__file__).with_name("response").read_text())
''')
    client.chmod(0o700)

    def resolve(response):
        client.with_name("response").write_text(response)
        updater["publish"]("1.0.1", "1.0.3", stock, merge=True)

    with patch("sys.stdin.isatty", return_value=True), patch("sys.stderr.isatty", return_value=True), \
            patch("sys.stdin.readline", return_value="n\n"):
        try:
            updater["publish"]("1.0.1", "1.0.3", stock)
            raise AssertionError("expected skipped merge")
        except updater["UpdateSkipped"]:
            pass
    for invalid in ('{}', '{"conflict_1":"upstream"}', '{"conflict_1":"dictation"}',
                    '{"conflict_1":"upstream only"}', '{"conflict_1":"<<<<<<< ours"}', 'invalid JSON'):
        try:
            resolve(invalid)
            raise AssertionError("accepted an invalid resolution")
        except RuntimeError as e:
            assert "merge" in str(e).lower()
        assert git(fork, "rev-parse", "HEAD") == working
        assert (dest / "current").resolve() == client_path.parents[1]
    combined = r'{"conflict_1":"upstream\ndictation"}'
    updater["build"] = broken_build
    try:
        resolve(combined)
        raise AssertionError("activated a failed build")
    except RuntimeError as e:
        assert str(e) == "simulated test failure"
    assert git(fork, "rev-parse", "HEAD") == working
    updater["build"] = fake_build
    resolve(combined)
    assert (fork / DRAFT).read_text() == "upstream\ndictation\noriginal\n"
    assert (fork / "codex-rs/reader").read_text() == "desktop links\nline 2\nline 3\nnew end\n"
    assert (dest / "current/bin/codex").read_text() == "1.0.3"
    updater["switch"]((dest / "previous").resolve())
    assert (dest / "current/bin/codex").resolve() == client_path
    print("PASS: previews, local module merge, history, Codex merge, invalid results, failure isolation, rollback")
