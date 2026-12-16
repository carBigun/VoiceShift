"""Download the pinned public weights. Never unpickle model data."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
FILES = json.loads((ROOT / "weights.json").read_text())


def valid(path, digest):
    if not path.is_file():
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == digest


def fetch():
    MODELS.mkdir(exist_ok=True)
    for name, item in FILES.items():
        target = MODELS / name
        if valid(target, item["sha256"]):
            continue
        for host in ("huggingface.co", "hf-mirror.com"):
            print(f"{host}  /  {name}", flush=True)
            try:
                with tempfile.TemporaryDirectory(dir=MODELS) as folder:
                    tmp = Path(folder) / name
                    with urllib.request.urlopen(f"https://{host}/{item['path']}", timeout=35) as response:
                        with tmp.open("wb") as writer:
                            shutil.copyfileobj(response, writer)
                    if not valid(tmp, item["sha256"]):
                        raise ValueError("文件校验失败")
                    tmp.replace(target)
                break
            except (OSError, ValueError) as exc:
                print(exc)
        else:
            raise SystemExit(f"无法下载 {name}，请检查网络后重新运行。")
    print("模型校验完成")


if __name__ == "__main__":
    fetch()
