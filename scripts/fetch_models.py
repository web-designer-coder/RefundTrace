"""Install pinned CPU models in the ignored local data directory."""

import hashlib
import shutil
from pathlib import Path
from urllib.request import Request, urlopen

models = {
    "encoder": (
        "Xenova/all-MiniLM-L6-v2",
        "751bff37182d3f1213fa05d7196b954e230abad9",
        "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
    ),
    "router": (
        "onnx-community/Qwen2.5-0.5B-Instruct",
        "22942cb7d7ba4cc81bb4673549ca4d4614469b5e",
        "41834041ab1b29eff9fc592f1a29a1844133aea35832ea9fa91682be13016100",
    ),
}


def main():
    root = Path(__file__).resolve().parents[1] / "data/local/models"
    for name, (repo, commit, sha) in models.items():
        folder = root / name
        folder.mkdir(exist_ok=True, parents=True)
        for path in ["tokenizer.json", "onnx/model_quantized.onnx"]:
            target = folder / Path(path).name
            if target.is_file() and (path.endswith(".json") or checksum(target) == sha):
                continue
            tmp = target.with_suffix(".partial")
            for attempt in range(5):
                offset = tmp.stat().st_size if tmp.exists() else 0
                req = Request(f"https://huggingface.co/{repo}/resolve/{commit}/{path}")
                if offset:
                    req.add_header("Range", f"bytes={offset}-")
                try:
                    with (
                        urlopen(req, timeout=120) as response,
                        tmp.open("ab" if response.status == 206 else "wb") as output,
                    ):
                        shutil.copyfileobj(response, output)
                    break
                except OSError:
                    if attempt == 4:
                        raise
            if path.endswith(".onnx") and checksum(tmp) != sha:
                raise RuntimeError("Model digest mismatch")
            tmp.replace(target)
            print(name, target.name, target.stat().st_size, flush=True)


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


if __name__ == "__main__":
    main()
