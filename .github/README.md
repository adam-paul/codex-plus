# Codex Plus for Linux

An unofficial fork of [OpenAI Codex](https://github.com/openai/codex) with local English dictation, live transcript previews, desktop document links for terminals such as Ghostty and Zellij, and automatic update checks.

## Install on x86-64 Linux

Use a Linux desktop with PipeWire, glibc 2.39 or newer and OpenSSL 3. Ubuntu 24.04 and 26.04 meet the library requirements. On Ubuntu, install any missing tools with `sudo apt install curl pipewire-bin libglib2.0-bin`.

Download the [latest installer](https://github.com/adam-paul/codex-plus/releases/latest/download/install.sh) or run these commands in Bash.

```bash
curl -fsSL https://github.com/adam-paul/codex-plus/releases/latest/download/install.sh -o codex-plus-install.sh &&
bash codex-plus-install.sh
~/.local/bin/codex-plus
```

The installer runs as your user. It downloads prebuilt binaries, matching OpenAI support files, a managed Python environment and the small.en speech model. Allow about 3 GB of disk space during installation. It checks the downloads and loads the speech model offline before switching the launcher. The installer leaves your shell configuration and existing `codex` command alone.

Sign in on the new device if prompted. The client uses the normal Codex profile on that machine. Your account credentials, settings and conversations are not part of the release.

## Upgrading from Codex Voice

Run the installer above once. Older launchers check the previous repository and tag format. The installer reuses your speech model and points an existing portable `codex-voice` command to `codex-plus`. Your Codex profile stays in place.

## Dictate a prompt

- Tap **F5** to start, then tap **F5** again or press **Enter** to finish.
- Hold **F6** while speaking and release to finish. Use F5 if your terminal intercepts function keys.
- Press **Esc** to cancel. Edit the transcript before pressing **Enter** to submit.

Speech recognition runs locally on the CPU. Sending a prompt has the usual Codex network behavior. Opening supported document links such as PDFs and HTML reports uses the default Linux viewer. Set `CODEX_DESKTOP_LINKS=0` to use the built-in preview.

## Update

```bash
~/.local/bin/codex-plus update --check
~/.local/bin/codex-plus update
```

On interactive startup the launcher checks GitHub at most once every six hours after a successful lookup. Press **y** to install or **Enter** to keep your current build. Offline checks time out after two seconds. Piped commands and utility calls skip the prompt. Set `CODEX_PLUS_UPDATE_CHECK=0` to disable startup checks.

The release launcher follows [this fork’s published releases](https://github.com/adam-paul/codex-plus/releases). It never triggers a local Rust build or a model-assisted merge. Re-running the installer also works. It will stop if another launcher or the source installation already occupies the target paths.

## Source

The default branch is `codex-plus`. See the [development guide](../codex-rs/codex-plus/README.md) for the source updater, integration points and checks. The [upstream README](../README.md) covers the original CLI. The upstream [license](../LICENSE) and [notices](../NOTICE) apply.


## Release automation

[Codex Plus](https://github.com/adam-paul/codex-plus/actions/workflows/codex-plus.yml) checks the stable npm channel every six hours. A maintainer can run it manually on `codex-plus` and select **rebuild** for a new revision of an existing stable version. Only the Codex Plus workflow runs on this fork. Upstream workflow definitions are preserved under `.github/upstream-workflows`.

The workflow stages a patch on a temporary branch, builds on Ubuntu 24.04 without write permissions, tests the TUI and launchers, then publishes the tested source, Linux archive, pinned installer and checksums. It never calls a model. When a conflict or failed build blocks an upgrade, review the draft pull request and run logs. Fix and test the candidate before merging. The next check can publish the merged source. To retry an unchanged candidate after a transient failure, rerun manually. See the [maintenance guide](../codex-rs/codex-plus/README.md#building-the-linux-release).
