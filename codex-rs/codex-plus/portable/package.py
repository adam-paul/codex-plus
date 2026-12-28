"""Build and test the Linux release, then pin both archives in its installer."""
import base64
import hashlib
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ARCHIVE = "codex-plus-linux-x86_64.tar.gz"


def digest(path, kind="sha256"):
    with path.open("rb") as file:
        return hashlib.file_digest(file, kind)


def package(bundle, stock, out, version, tag):
    out.mkdir()
    for name in ("codex-plus", "requirements.txt"):
        shutil.copy2(HERE / name, bundle / name)
    for name in ("LICENSE", "NOTICE"):
        shutil.copy2(ROOT / name, bundle / name)
    (bundle / "VERSION").write_text(tag + "\n")
    archive = out / ARCHIVE
    subprocess.run(["tar", "-czf", archive, "-C", bundle, "bin/codex", "bin/codex-exec-server",
                    "codex-package.json", "LICENSE", "NOTICE", "VERSION", "codex-plus",
                    "requirements.txt"], check=True)
    installer = (HERE / "install.sh").read_text()
    for key, value in dict(version=version, tag=tag, archive_sha=digest(archive).hexdigest(),
                           stock_sha=digest(stock).hexdigest()).items():
        installer, count = re.subn(f"^{key}=.*$", f"{key}={value}", installer, flags=re.M)
        if count != 1:
            raise ValueError("Missing or duplicate installer pin: " + key)
    (out / "install.sh").write_text(installer)
    subprocess.run(["bash", "-n", out / "install.sh"], check=True)
    with (out / "SHA256SUMS").open("w") as sums:
        for file in (archive, out / "install.sh"):
            print(digest(file).hexdigest(), file.name, sep="  ", file=sums)


def main():
    path = os.environ["PATH"]
    api = runpy.run_path(str(HERE.parent / "update"))
    os.environ["PATH"] = path
    version = api["workspace"](ROOT)
    api["version"](version)
    tag = os.environ["TAG"]
    if not re.fullmatch(rf"codex-plus-v{re.escape(version)}-[0-9]+", tag):
        raise ValueError("Unexpected Codex Plus tag")
    api["DEST"].mkdir(parents=True, exist_ok=True)
    run = api["run"]
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        stock = temp / "stock.tgz"
        dist = f"{version}-linux-x64"
        expected = run("npm", "view", f"@openai/codex@{dist}",
                       "dist.integrity", api["REGISTRY"], capture=True)
        run("curl", "-fsSL", "--retry", "3", "--proto", "=https", "-o", stock,
            f"https://registry.npmjs.org/@openai/codex/-/codex-{dist}.tgz")
        if "sha512-" + base64.b64encode(digest(stock, "sha512").digest()).decode() != expected:
            raise RuntimeError("Stock package integrity mismatch")
        run("tar", "-xzf", stock, "-C", temp, f"package/vendor/{api['TRIPLE']}")
        pkg = temp / "package/vendor" / api["TRIPLE"]
        if api["manifest"](pkg)["target"] != api["TRIPLE"]:
            raise ValueError("Unexpected stock platform")
        bundle = temp / "bundle"
        bundle.mkdir()
        api["build"](ROOT, pkg, version, bundle, build_exec_server=True)
        package(bundle, stock, ROOT / "dist-codex-plus", version, tag)


if __name__ == "__main__":
    main()
