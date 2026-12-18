# Codex Voice for Linux

An unofficial fork of [OpenAI Codex](https://github.com/openai/codex) with local English dictation, live transcript previews, and desktop document links.

## Install on x86-64 Linux

Use a Linux desktop with PipeWire, glibc 2.39 or newer and OpenSSL 3. Ubuntu 24.04 and 26.04 meet the library requirements. On Ubuntu, install any missing tools with `sudo apt install curl pipewire-bin libglib2.0-bin`.

Download the [latest installer](https://github.com/adam-paul/codex-voice/releases/latest/download/install.sh) or run these commands in Bash.

```bash
curl -fsSL https://github.com/adam-paul/codex-voice/releases/latest/download/install.sh -o codex-voice-install.sh &&
bash codex-voice-install.sh
~/.local/bin/codex-voice
```

The installer runs as your user. It downloads prebuilt binaries, matching OpenAI support files, a managed Python environment and the small.en speech model. Allow about 3 GB of disk space during installation. It checks the downloads and loads the speech model offline before switching the launcher. The installer leaves your shell configuration and existing `codex` command alone.

Sign in on the new device if prompted. The client uses the normal Codex profile on that machine. Your account credentials, settings and conversations are not part of the release.

## Dictate a prompt

- Tap **F5** to start, then tap **F5** again or press **Enter** to finish.
- Hold **F6** while speaking and release to finish. Use F5 if your terminal intercepts function keys.
- Press **Esc** to cancel. Edit the transcript before pressing **Enter** to submit.

Speech recognition runs locally on the CPU. Sending a prompt has the usual Codex network behavior. Opening supported document links such as PDFs and HTML reports uses the default Linux viewer. Set `CODEX_DESKTOP_LINKS=0` to use the built-in preview.

## Update

```bash
~/.local/bin/codex-voice update --check
~/.local/bin/codex-voice update
```

The release launcher follows [this fork’s published releases](https://github.com/adam-paul/codex-voice/releases). It never triggers a local Rust build or a model-assisted merge. Re-running the installer also works. It will stop if another launcher or the source installation already occupies the target paths.

## Source

The default branch is `local-dictation`. See the [development guide](../codex-rs/local-dictation/README.md) for the source updater, integration points and checks. The [upstream README](../README.md) covers the original CLI. The upstream [license](../LICENSE) and [notices](../NOTICE) apply.
