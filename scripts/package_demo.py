"""Build a source bundle from a narrow allowlist. No provider or database secrets."""

import hashlib
import tarfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
output = root / "data/local/releases"
output.mkdir(exist_ok=True, parents=True)
bundle = output / "demo.tar.gz"
patterns = [
    "Dockerfile.api",
    "Dockerfile.web",
    ".dockerignore",
    "compose.release.yaml",
    "pyproject.toml",
    "uv.lock",
    "db/*.sql",
    "fixtures/*.json",
    "fixtures/*.jsonl",
    "service/**/*.py",
    "data/policy/refund.md",
    "fonts/*.woff2",
    "fonts/*LICENSE.txt",
    "web/package.json",
    "web/package-lock.json",
    "web/tsconfig.json",
    "web/next.config.mjs",
    "web/public/brand/tracedot-reveal.mp4",
    "web/app/**/*.tsx",
    "web/app/**/*.css",
]
with tarfile.open(bundle, "w:gz") as archive:
    for pattern in patterns:
        files = sorted(root.glob(pattern))
        if not files:
            raise FileNotFoundError(pattern)
        for file in files:
            if file.is_symlink() or not file.resolve().is_relative_to(root):
                raise ValueError(file)
            info = archive.gettarinfo(str(file), arcname=str(file.relative_to(root)))
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o644
            with file.open("rb") as source:
                archive.addfile(info, source)
digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
bundle.replace(output / (digest + ".tar.gz"))
print(f"data/local/releases/{digest}.tar.gz")
