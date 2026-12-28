#!/bin/bash
# Install a verified Codex Plus GitHub release for the current Linux user.
set -euo pipefail
umask 077
version=GENERATED_AT_RELEASE
tag=GENERATED_AT_RELEASE
archive=codex-plus-linux-x86_64.tar.gz
archive_sha=GENERATED_AT_RELEASE
stock_sha=GENERATED_AT_RELEASE
uv_sha=7102a7a85acbd33cd847451ead0b1e955ce28029e17ddb6bcc2bbc35f8fa2595
revision=d1d751a5f8271d482d14ca55d9e2deeebbae577f
root="$HOME/.local/share/codex-plus"
speech="$HOME/.local/share/codex-dictation"
launcher="$HOME/.local/bin/codex-plus"
release="$root/releases/$tag"

fail() { echo "Codex Plus: $*" >&2; exit 1; }

fetch() {
    curl -fsSL --proto '=https' --retry 3 --connect-timeout 30 "$1" -o "$2"
    printf '%s  %s\n' "$3" "$2" | sha256sum --check --status || fail "Invalid checksum for $1"
}

install_speech() {
    if [[ ! -e "$speech/venv" ]]; then
        echo 'Setting up Python and faster-whisper…'
        fetch https://github.com/astral-sh/uv/releases/download/0.13.14/uv-x86_64-unknown-linux-gnu.tar.gz \
            "$temp/uv.tgz" "$uv_sha"
        tar -xzf "$temp/uv.tgz" -C "$temp" --strip-components=1 uv-x86_64-unknown-linux-gnu/uv
        export UV_NO_CONFIG=1
        "$temp/uv" venv --managed-python --python 3.12 --relocatable "$temp/venv"
        "$temp/uv" pip install --only-binary :all: --python "$temp/venv/bin/python" -r "$bundle/requirements.txt"
        mv -T "$temp/venv" "$speech/venv"
    fi
    local cache="$speech/models/models--Systran--faster-whisper-small.en"
    if [[ ! -e "$cache" ]]; then
        echo 'Downloading the English small.en model…'
        local snapshot="$temp/model/snapshots/$revision"
        mkdir -p "$snapshot" "$temp/model/refs"
        while read -r digest name; do
            fetch "https://huggingface.co/Systran/faster-whisper-small.en/resolve/$revision/$name" \
                "$snapshot/$name" "$digest"
        done <<'FILES'
666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae config.json
929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df tokenizer.json
ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf vocabulary.txt
62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a model.bin
FILES
        printf %s "$revision" > "$temp/model/refs/main"
        mv -T "$temp/model" "$cache"
    fi
    echo 'Testing offline speech recognition…'
    "$speech/venv/bin/python" -I -B - "$speech/models" <<'PY'
import sys
from faster_whisper import WhisperModel
WhisperModel("small.en", device="cpu", compute_type="int8",
             download_root=sys.argv[1], local_files_only=True)
PY
}

main() {
    [[ $tag != GENERATED_AT_RELEASE ]] || fail 'Download install.sh from the latest Codex Plus GitHub release.'
    [[ $(uname -sm) == 'Linux x86_64' ]] || fail 'This release requires x86-64 Linux.'
    for tool in curl tar sha256sum flock getconf; do
        command -v "$tool" >/dev/null || fail "Missing $tool"
    done
    command -v pw-record >/dev/null || fail 'Install PipeWire tools first (sudo apt install pipewire-bin).'
    libc=$(getconf GNU_LIBC_VERSION) || fail 'glibc 2.39 or newer required.'
    [[ $(printf '%s\n' 2.39 "${libc##* }" | sort -V | head -1) == 2.39 ]] || fail 'glibc 2.39 or newer required.'
    mkdir -p "$root/releases" "$HOME/.local/bin" "$speech/models"
    exec 9>>"$root/update.lock"
    flock -n 9 || fail 'Another installation is running.'
    if [[ -L "$launcher" ]] || { [[ -e "$launcher" ]] && ! grep -qxF '# codex-plus github release launcher' "$launcher"; }; then
        fail "Keeping existing $launcher. Use its own updater."
    fi
    if [[ -e "$root/current" || -L "$root/current" ]]; then
        [[ -L "$root/current" && -f "$root/current/VERSION" ]] || fail 'Found an existing source installation. Keeping it unchanged.'
    fi
    temp=$(mktemp -d "$root/.install.XXXXXXXX")
    trap 'rm -rf -- "$temp"' EXIT
    bundle="$temp/bundle"
    if [[ -d "$release" ]]; then
        bundle="$release"
    else
        echo "Downloading Codex Plus $tag…"
        mkdir "$bundle"
        fetch "https://github.com/adam-paul/codex-plus/releases/download/$tag/$archive" "$temp/plus.tgz" "$archive_sha"
        tar -xzf "$temp/plus.tgz" -C "$bundle"
        echo 'Downloading matching OpenAI support files…'
        fetch "https://registry.npmjs.org/@openai/codex/-/codex-$version-linux-x64.tgz" "$temp/stock.tgz" "$stock_sha"
        local vendor=package/vendor/x86_64-unknown-linux-musl
        tar -xzf "$temp/stock.tgz" -C "$bundle" --strip-components=3 \
            "$vendor/bin/codex-code-mode-host" "$vendor/codex-resources" "$vendor/codex-path"
    fi
    [[ $(cat "$bundle/VERSION") == "$tag" ]] || fail 'Unexpected release version.'
    [[ $("$bundle/bin/codex" --version) == "codex-cli $version" ]] || fail 'Could not run the downloaded client.'
    install_speech
    if [[ $bundle != "$release" ]]; then mv -T "$bundle" "$release"; fi
    install -m 755 "$release/codex-plus" "$temp/launcher"
    ln -s "$release" "$temp/current"
    mv -Tf "$temp/current" "$root/current"
    mv -Tf "$temp/launcher" "$launcher"
    # Only migrate a recognized portable launcher. Keep its original release as a fallback.
    local legacy="$HOME/.local/bin/codex-voice"
    if [[ -f "$legacy" && ! -L "$legacy" && -f "$HOME/.local/share/codex-voice/current/VERSION" ]] &&
        grep -qxF '# codex-voice github release launcher' "$legacy"; then
        ln -s codex-plus "$temp/compat"
        mv -Tf "$temp/compat" "$legacy"
        echo 'Your existing codex-voice command now starts Codex Plus.'
    fi
    echo "Installed $tag. Start with $launcher"
    echo 'Tap F5 to start and stop dictation, or hold F6.'
}

main "$@"
