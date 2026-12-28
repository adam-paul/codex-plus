# Codex Plus development guide

For the prebuilt GitHub release, follow the [Linux installer guide](../../.github/README.md). The release launcher uses published binaries. The remaining instructions describe the development machine and its local build workflow.

In interactive Bash with the development aliases, `codex` runs `codex-plus` and `codex-stock` runs the official client on PATH. Use `codex resume --all` to choose across directories. It uses your normal Codex profile and shares the usual Codex background server by default. This lets you resume a conversation that the server still has open. Passing `--no-daemon` explicitly starts a separate backend, which cannot write to those conversations until the server releases them. Scripts still resolve the official executable. The separate desktop shortcut is unchanged.

In the main prompt, tap **F5** to start and tap it again to finish. Or hold **F6** and release it to finish. **Enter** while recording also finishes dictation. **Esc** or **Ctrl+C** cancels and restores the original draft. Wait for the recording indicator to disappear before typing. Then edit normally and press Enter to send.

The composer shows elapsed time, the 15-minute limit, microphone levels and the full live transcript at the insertion point. Text wraps and scrolls like typed input. The last phrase can change during a brief final decode after stopping. Losing focus ends recording when the terminal reports it. Leaving the draft or opening a blocking prompt can discard a recording.

A key release stops F6 immediately when the terminal forwards it. Zellij 0.44.3 forwards repeated F6 presses without the release. Codex waits up to 800 ms for the first repeat, then stops after a 160 ms gap plus one display tick. A quick tap can therefore record briefly. If keyboard auto-repeat is disabled or very slow, use F5.

PipeWire sends 16 kHz mono audio over a pipe. A local Python worker uses the existing English faster-whisper small.en CPU model. It starts on demand and exits after each recording. There is no clipboard operation or recording file. Normal Codex draft storage, history and submission behavior apply to inserted text. The old Ctrl+Alt+Space helper still uses the clipboard and its own files.

## Desktop links

Click a PDF, HTML report, ZIP, modern Office document (DOCX, XLSX, PPTX) or OpenDocument file (ODT, ODS, ODP) to open it in the default Linux desktop app. This works with existing Markdown links in resumed conversations. To inspect HTML as source, link to a line such as `[source](./report.html#L1)`. Code, Markdown, images and line references keep their usual Codex previews.

Run `CODEX_DESKTOP_LINKS=0 codex` to use the original sidebar for one launch. Headless sessions, remote workspaces and automatic model previews keep normal Codex behavior. The fork only passes regular, non-executable files to `/usr/bin/gio open` as a single absolute path. Symlinks must preserve the file extension. If a registered app rejects a request, Codex reports the failure in the conversation.

## Local extension points

Keep app-level changes in `tui/src/app/local_extensions.rs` and its child modules. The app forwards terminal events to `handle_dictation` after key translation. The shared `ThreadViews` collection owns a single recording across all conversations. Each preview has a weak reference to the recording owner, so changing drafts cannot insert speech into another conversation. Preview sizing and rendering live beside the draft in `tui/src/bottom_pane/chat_composer/dictation_preview.rs`.

The sidebar calls `open_local_document` after resolving an explicit user link. Keep this call separate from model previews. The format list, launcher and tests live in `tui/src/app/local_extensions/desktop_links.rs`. The updater checks that the desktop link and dictation tests ran before activation.

## Updates for a source installation

Interactive launches compare the stable versions installed by the default fnm Node installation and the managed Codex daemon using local package manifests. Piped I/O, utility commands, help, version queries and launches during a build bypass the menu.

Only when a newer installed release triggers the menu, the updater tries the dictation and desktop link patches in a temporary Git index. It uses the cached release tag or gives Git up to six seconds to fetch it from GitHub. Even if you skip, the tag can stay cached. Conflicts list the affected files. A clean merge reports how many patched files upstream also edited. If the source is unavailable, compatibility is unknown. Choosing an update applies the patch in a separate checkout, then builds and tests before switching. A clean preview alone cannot verify runtime behavior.

When a newer installed release is available, choose **1** to build and test it before opening Codex or **2** to open the current build immediately while a lower-priority job prepares the next one. **3** or **Enter** skips for this launch. Choosing an update can download source and dependencies. The menu leaves the stock installation alone.

If both sides insert independent Rust module declarations at the same spot, the preview and installer combine them locally without calling a model. The rule accepts sorted, distinct declarations with simple visibility and optional test or Linux guards. Guards stay attached to their modules. Shared names, edits to existing code and unfamiliar attributes are left unresolved.

For remaining conflicts, **1** and **2** offer to merge them automatically with Codex before building. **3** or **Enter** skips without calling a model. The merge uses your signed-in Codex account and sends the conflicting source and nearby lines to Codex. The session runs in read-only mode and can inspect the temporary checkout. The updater inserts the proposed Rust lines only inside conflicts under `codex-rs/tui/src/`. It rejects missing answers, conflict markers and copies of either side. When both sides inserted code in the same place, it also checks that all added lines survive. The build and tests run without a separate review prompt. These checks cannot guarantee that a merge preserves every behavior.

- `codex update` checks npm and upgrades the official CLI in the default fnm installation if needed, then syncs Codex Plus.
- `codex update --check` previews newer installed and published versions and reports the last failure, if any. `codex update --sync` builds from the newest installed stable package without checking npm.
- `codex update --check-history` replays the committed fork patch against the two most recent older stable releases cached as Git tags. Run this offline after changing the hooks. It checks whether the patch applies without a model, skips builds and installation, and exits with an error if either replay fails or two tags are unavailable.
- `codex update --sync --merge` follows installed packages and authorizes an automatic merge if needed. `codex update --merge` also checks npm. Without `--merge`, a manual update asks before using Codex on an interactive terminal and stops on unresolved conflicts with piped input.
- `codex update --rollback` switches to the previous Codex Plus package. A newer installed release will be offered again on the next interactive launch.
- `codex update --rebuild` replays the committed fork against its base tag and rebuilds it. Commit local changes first on `codex-plus`. Manual builds require a matching installed stock bundle.

The latest Codex merge session is logged in `~/.local/share/codex-plus/merge.log`, including source snippets. Background output goes to `~/.local/share/codex-plus/update.log` and the latest Rust test output goes to `~/.local/share/codex-plus/tests.log`. A failed build keeps the active client available. The launcher in `~/.local/bin/codex-plus` calls `codex-plus/update` from this checkout. Refresh the launcher after editing it.

The updater looks up the matching OpenAI `rust-vX.Y.Z` tag, applies the committed changes in a temporary Git worktree and derives local workspace versions from the upstream lockfile. Rust builds stay locked. The shared target directory caches dependencies and the V8 archive by revision. It uses stock resources and builds the exec server if the npm bundle lacks it. Build, composer tests, a version check and an offline terminal dictation test must all succeed before switching the current package. Running clients keep their binary until relaunched. Successful upgrades advance the local branch with both the previous commit and the new upstream tag as parents. Nothing is pushed.

If a conflict falls outside the TUI Rust files, the automatic merge fails, or the checks fail, the active Codex Plus build stays in place. Inspect the conflicting files against the old and new release tags, adjust the local patch on `codex-plus`, commit the fix and retry. The Python worker in `codex-plus/listen.py` is embedded at build time. This installation relies on the existing Whisper environment in `~/.local/share/codex-dictation`.

## Building the Linux release

The public workflow starts from the default branch. `portable/sync.py` compares the stable npm version with the latest Codex Plus release. It replays the fork delta between the current OpenAI tag and the branch onto the new OpenAI tag. It uses the same Rust module resolver and lockfile normalization as the development updater. Public commits record the upstream SHA as a trailer and keep the fork's workflow separate. The developer checkout and its two-parent history stay independent.

The staging branch is `codex-plus-sync/codex-plus-vX.Y.Z-N`. Unresolved conflicts are committed for review only. Scheduled runs leave existing staging branches alone. If automatic PR creation is disabled, open a draft from the branch into this fork's `codex-plus` branch. Review the failing run, resolve markers, and verify with the commands below. To discard a stale attempt, close the PR and remove its staging branch after preserving any fixes. The next scheduled run will retry. If publication fails after the source advanced, rerun the publish job or dispatch again. A draft is reused only for the same commit.

On Ubuntu 24.04 with the Rust toolchain from `codex-rs/rust-toolchain.toml`, Node, Python 3.12, pexpect and the system dependencies listed in the workflow, run from a **disposable checkout** at the intended release version. Replace the sample tag as needed.

```bash
cd codex-rs/codex-plus
/usr/bin/python3 check_update.py
/usr/bin/python3 check_launch.py
/usr/bin/python3 portable/check_portable.py
TAG=codex-plus-v0.180.0-1 CARGO_INCREMENTAL=0 RUSTFLAGS="--remap-path-prefix=$(git rev-parse --show-toplevel)=/build" /usr/bin/python3 portable/package.py
cd ../../dist-codex-plus
sha256sum --check SHA256SUMS
```

The packaging step verifies the Linux npm archive against registry integrity metadata and runs Rust and offline terminal tests. It writes a release-specific installer with the version, tag and both SHA-256 pins under `dist-codex-plus/`. Distribute the generated installer with the archive and checksums. The checked-in installer is a template. Packaging fills in its release pins.
