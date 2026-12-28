"""Test the public launcher in a temporary home. No network or real installs."""
import os
from pathlib import Path
import subprocess
import tempfile

import pexpect
from sync import plan

launcher = Path(__file__).resolve().with_name("codex-plus")
old = "codex-plus-v0.9.0-9"
new = "codex-plus-v0.10.0-1"
assert plan("0.10.0", "0.10.0", "voice-v0.10.0-1", False) == new
assert plan("0.9.0", "0.10.0", old, False) == new
assert plan("0.10.0", "0.10.0", old, False) == new
assert plan("0.10.0", "0.10.0", new, False) is None
assert plan("0.10.0", "0.10.0", new, True) == "codex-plus-v0.10.0-2"
for target in ("0.8.0", "0.10.0-alpha", "invalid"):
    try:
        plan("0.9.0", target, old, False)
        raise AssertionError("Accepted a downgrade or invalid version")
    except ValueError:
        pass


def script(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\nset -eu\n" + body)
    path.chmod(0o755)


with tempfile.TemporaryDirectory() as temp:
    home = Path(temp)
    root = home / ".local/share/codex-plus"
    env = dict(PATH=f"{home}/bin:/usr/bin:/bin", HOME=temp, TERM="xterm", LATEST=new)
    script(root / "current/bin/codex", 'echo "CLIENT $*"')
    (root / "current/VERSION").write_text(old)
    script(home / "bin/curl", r'''
echo "$*" >> "$HOME/requests"
[[ ! -e "$HOME/offline" ]] || exit 1
case "${!#}" in
    */latest) echo "https://github.com/adam-paul/codex-plus/releases/tag/$LATEST" ;;
    */download/"$LATEST"/install.sh)
        while [[ "$1" != -o ]]; do shift; done
        echo '[[ ! -e "$HOME/fail" ]] || exit 1; touch "$HOME/installed"' > "$2" ;;
    *) exit 2 ;;
esac
''')

    def launch(*args, answer=None):
        with pexpect.spawn(str(launcher), list(args), cwd=temp, env=env, encoding="utf-8", timeout=4) as term:
            if answer is not None:
                term.expect_exact("Update now?")
                term.sendline(answer)
            term.expect_exact("CLIENT " + " ".join(args))
            return term.before

    requests = home / "requests"
    installed = home / "installed"
    stamp = root / "last-release-check"
    for args in (["--version"], ["exec", "prompt"], ["resume", "--help"], ["review"]):
        launch(*args)
    subprocess.run([launcher], env=env, input=b"yes\n", check=True)
    assert not requests.exists()
    (home / "offline").touch()
    launch()
    (home / "offline").unlink()
    assert not stamp.exists()
    launch("resume", "private-id", answer="")
    before = requests.read_text()
    launch()
    assert requests.read_text() == before and "private-id" not in before and not installed.exists()
    stamp.unlink()
    (home / "fail").touch()
    assert "Update failed" in launch(answer="y")
    assert not installed.exists()
    (home / "fail").unlink()
    stamp.unlink()
    launch(answer="yes")
    assert installed.exists()
    installed.unlink()
    subprocess.run([launcher, "update", "--check"], env=env, check=True)
    assert not installed.exists()
    subprocess.run([launcher, "update"], env=env, check=True)
    assert installed.exists()
    installed.unlink()
    for tag in (old, "codex-plus-v0.8.0-10", "invalid"):
        env["LATEST"] = tag
        stamp.unlink(missing_ok=True)
        launch()
        assert not installed.exists()
    print("PASS: release planning, startup, skipping, offline, failure recovery, manual update and downgrade protection")
