"""Offline PTY regression test. Stub mic and decoder, no user profile or API calls."""
import os
from pathlib import Path
import tempfile
import time
import pexpect

cli = Path(__file__).resolve().parents[1] / "target/debug/codex"
if os.environ.get("TEST_CODEX"):
    cli = Path(os.environ["TEST_CODEX"]).resolve()


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o700)


with tempfile.TemporaryDirectory() as directory:
    home = Path(directory)
    # Exercise the launcher with an isolated home. Only the test opts out of daemon reuse.
    entry = Path(__file__).resolve().with_name("codex-plus")
    binary = home / ".local/share/codex-plus/current/bin/codex"
    binary.parent.mkdir(parents=True)
    binary.symlink_to(cli)
    config = home / ".codex"
    config.mkdir()
    (config / "config.toml").write_text(f"""
model_provider = "fixture"
model = "fixture"
check_for_update_on_startup = false
[model_providers.fixture]
name = "fixture"
base_url = "http://127.0.0.1:1"
wire_api = "responses"
[projects."{home}"]
trust_level = "trusted"
""")
    script(home / "bin/pw-record", "#!/bin/sh\nexec sleep 40\n")
    script(home / "bin/editor", '#!/bin/sh\ncp "$1" "$HOME/result"\n')
    script(home / ".local/share/codex-dictation/venv/bin/python", """#!/usr/bin/python3
import json,sys
from pathlib import Path
counter = Path.home() / "count"
n = int(counter.read_text()) + 1 if counter.exists() else 1
counter.write_text(str(n))
print(json.dumps({"level":5}), flush=True)
print(json.dumps({"partial":"Temporary preview " + "live "*50 + "tailword"}), flush=True)
sys.stdin.buffer.read()
(Path.home() / f"eof{n}").touch()
print(json.dumps({"commit":"Dictated "*(150 if n > 4 else 1) + f"complete{n}."}))
print(json.dumps({"done":True}))
""")
    env = dict(HOME=directory, CODEX_HOME=str(config), PATH=f"{home}/bin:/usr/bin:/bin",
               VISUAL=str(home/"bin/editor"), TERM="xterm-ghostty", TERM_PROGRAM="ghostty",
               LANG="C.UTF-8", NO_COLOR="1")
    terminal = pexpect.spawn(str(entry), ["--no-daemon","--no-alt-screen"], cwd=directory,
                             env=env, encoding="utf-8", dimensions=(44,100), timeout=12)
    def wait_for(text):
        while True:
            match = terminal.expect_exact([text, "\x1b[6n", "[Pasted Content"])
            if match == 0:
                return
            if match == 2:
                raise AssertionError("Draft collapsed into a paste placeholder")
            terminal.send("\x1b[1;1R")

    def verify(expected):
        target = home / "result"
        target.unlink(missing_ok=True)
        terminal.send("\x07")
        wait_for("external editor")
        wait_for("state=idle")
        assert target.read_text() == expected
        time.sleep(0.25)  # Let the terminal resume input after the editor exits.

    try:
        wait_for("Codex Plus")
        wait_for("Ask Codex")
        time.sleep(1)
        # The renderer can flush between keystrokes, splitting text across ANSI frames.
        for key in "seed":
            terminal.send(key)
            wait_for(key)
        f5, f6, release = "\x1b[15~", "\x1b[17~", "\x1b[17;1:3~"
        terminal.send(f5)
        wait_for("Temporary preview")
        terminal.send("\x1b")
        wait_for("Dictation cancelled")
        verify("seed")
        expected = "seed"
        # A tap with no release, a Zellij hold, Enter, F5 toggle and a native F6 release.
        for n, (start, stop) in enumerate([(f6,None),(f6,"repeat"),(f5,"\r"),(f5,f5),(f6,release)], 2):
            terminal.send(start)
            wait_for("tailword")
            if stop == "repeat":
                for _ in range(13):
                    terminal.send(f6)
                    time.sleep(0.04)
                assert not (home / f"eof{n}").exists(), "Hold stopped during key repeat"
            elif stop:
                terminal.send(stop)
            wait_for(f"complete{n}.")
            assert (home / f"eof{n}").exists()
            expected += " " + "Dictated "*(150 if n > 4 else 1) + f"complete{n}."
            terminal.send("z")
            wait_for("z")
            expected += "z"
            verify(expected)
        print("PASS: cancel, tap, Zellij repeat, Enter, toggle, native hold, long inline edits, exact draft contents")
    finally:
        terminal.close(force=True)
