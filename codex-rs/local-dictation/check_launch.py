"""Drive the real launch menu with disposable local packages and a fake compiler."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import pexpect


HERE = Path(__file__).resolve().parent


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    path.chmod(0o700)


def launch(*args, choice=None):
    with pexpect.spawn(str(HERE / "codex-voice"), list(args), env=env, cwd=str(home),
                       encoding="utf-8", timeout=5) as term:
        if choice is not None:
            term.expect_exact("Choose [1/2/3, Enter to skip]")
            assert "1.10.0" in term.before and "1.9.0" in term.before
            if (dest / "conflict").exists():
                assert "1. Merge automatically with Codex" in term.before
                assert "2. Merge with Codex" in term.before
            else:
                assert term.before.index("Preflight for 1.10.0") < term.before.index("1. Update now")
            term.sendline(choice)
        term.expect_exact("CLIENT ")
        if choice is None:
            assert not term.before.strip(), term.before
        return json.loads(term.readline())


with tempfile.TemporaryDirectory() as temp:
    home = Path(temp)
    env = dict(HOME=temp, PATH="/usr/bin:/bin", TERM="xterm")
    dest = home / ".local/share/codex-voice"
    rs = home / "projects/codex-voice/codex-rs"
    helper = rs / "local-dictation"
    write(rs / "Cargo.toml", '[workspace.package]\nversion = "1.9.0"')
    write(helper / "update", """#!/usr/bin/python3
import runpy, time
d = runpy.run_path(__file__ + '.py')['main'].__globals__
root = d['DEST']
def build(old, new, pkg, merge):
    assert merge == (root/'conflict').exists()
    (root/'started').touch()
    if (root/'fail').exists():
        raise RuntimeError("test failure")
    until = time.monotonic() + 5
    while (root/'block').exists():
        if time.monotonic() > until:
            raise RuntimeError("timed out")
        time.sleep(.02)
    d['switch'](root/new)
def preview(version):
    (root/'checked').touch()
    return d['Preview'](f"Preflight for {version}", (root/'conflict').exists())
d.update(publish=build, preflight=preview, latest=lambda: (_ for _ in ()).throw(AssertionError("network lookup")))
d['run_cli']()
""")
    shutil.copyfile(HERE / "update", helper / "update.py")
    for v in ("1.9.0", "1.10.0"):
        write(dest / v / "codex-package.json", json.dumps({"version": v}))
        write(dest / v / "bin/codex", f"""#!/usr/bin/python3
import json, sys
print("CLIENT " + json.dumps(["{v}", *sys.argv[1:]]))
""")
    (dest / "current").symlink_to(dest / "1.9.0")
    triple = "x86_64-unknown-linux-musl"
    npm = home / ".local/share/fnm/aliases/default/lib/node_modules/@openai/codex/node_modules/@openai/codex-linux-x64/vendor" / triple
    write(npm / "codex-package.json", json.dumps({"version": "1.9.0", "target": triple}))
    assert launch() == ["1.9.0"]
    server = home / ".codex/packages/app-server-daemon"
    pkg = server / "releases" / f"1.10.0-{triple}"
    write(pkg / "codex-package.json", json.dumps({"version": "1.10.0", "target": triple}))
    (server / "current").symlink_to(pkg)
    for args in (["--version"], ["resume", "--help"], ["exec", "hi"], ["-m", "model", "review"]):
        assert launch(*args) == ["1.9.0", *args]
    subprocess.run([HERE / "codex-voice"], env=env, cwd=home, input=b"1\n", check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert not (dest / "checked").exists()
    assert launch("resume", "--all", choice="3") == ["1.9.0", "resume", "--all"]
    assert launch(choice="") == ["1.9.0"]
    assert not (dest / "started").exists()
    (dest / "fail").touch()
    assert launch(choice="1") == ["1.9.0"]
    assert "test failure" in (dest / "update-failed").read_text()
    (dest / "fail").unlink()
    (dest / "conflict").touch()
    (dest / "started").unlink()
    assert launch(choice="3") == ["1.9.0"]
    assert not (dest / "started").exists()
    assert launch("resume", "abc", choice="1") == ["1.10.0", "resume", "abc"]
    assert not (dest / "update-failed").exists()
    assert launch() == ["1.10.0"]
    (dest / "current").unlink()
    (dest / "current").symlink_to(dest / "1.9.0")
    (dest / "started").unlink()
    (dest / "block").touch()
    assert launch("a prompt", choice="2") == ["1.9.0", "a prompt"]
    assert launch() == ["1.9.0"]  # Another launch while the build holds the lock.
    assert (dest / "started").exists()
    (dest / "block").unlink()
    for _ in range(100):
        if (dest / "current").resolve() == dest / "1.10.0":
            break
        time.sleep(.02)
    assert launch() == ["1.10.0"]
    assert "Building Codex 1.10.0" in (dest / "update.log").read_text()
    print("PASS: quiet launch, skip, foreground and background merge, failure recovery, locking, argument forwarding")
