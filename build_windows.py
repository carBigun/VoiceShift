"""Assemble a local Windows x64 test build, including pinned models, via uv."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

from fetch_models import ROOT, MODELS, FILES, fetch

DIST = ROOT/"dist"
EMBED = ROOT/"scratch"/"python-win.zip"
URL = "https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip"
DIGEST = "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b"


def build():
    fetch()
    DIST.mkdir(exist_ok=True)
    EMBED.parent.mkdir(exist_ok=True)
    if not EMBED.exists():
        urllib.request.urlretrieve(URL, EMBED)
    if hashlib.sha256(EMBED.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Python runtime digest mismatch")
    with tempfile.TemporaryDirectory(dir=DIST) as scratch:
        app = Path(scratch)/"VoiceShift"
        lib = app/"Lib"/"site-packages"
        with zipfile.ZipFile(EMBED) as archive:
            archive.extractall(app)
        (app/"python311._pth").write_bytes(b"python311.zip\r\n.\r\nLib/site-packages\r\nimport site\r\n")
        subprocess.run(["uv","pip","install","--target",str(lib),"--python-platform",
                        "x86_64-pc-windows-msvc","--python-version","3.11","--only-binary",":all:",
                        "-r",str(ROOT/"requirements.txt")], check=True)
        qt = lib/"PySide6"
        for dll in [*qt.glob("msvcp140*.dll"), *qt.glob("vcruntime140*.dll")]:
            shutil.copy2(dll, app)
        for path in (qt/"plugins/platforms/qwindows.dll", qt/"plugins/multimedia/ffmpegmediaplugin.dll",
                     lib/"onnxruntime/capi/onnxruntime_pybind11_state.pyd",app/"msvcp140.dll",
                     next((lib/"imageio_ffmpeg/binaries").glob("*.exe"))):
            if path.read_bytes()[:2] != b"MZ":
                raise ValueError(path)
        for filename in ("app.py","engine.py","fetch_models.py","weights.json","test_engine.py",
                         "test_ui.py","README.md","requirements.txt"):
            shutil.copy2(ROOT/filename, app)
        shutil.copytree(ROOT/"assets", app/"assets")
        shutil.copy2(ROOT/"CreateShortcut.bat", app)
        (app/"models").mkdir()
        for name in FILES:
            shutil.copy2(MODELS/name, app/"models")
        for name, body in {
            "Start.bat": "python.exe -X utf8 app.py\nif errorlevel 1 pause",
            "Check.bat": "python.exe -X utf8 -m unittest -v test_engine test_ui\npause",
        }.items():
            (app/name).write_text('@echo off\ncd /d "%~dp0"\n'+body+'\n', encoding="ascii", newline="\r\n")
        tmp = Path(scratch)/"build.zip"
        with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            for f in app.rglob("*"):
                if f.is_file() and f.name != ".lock":
                    z.write(f,f.relative_to(scratch))
        with zipfile.ZipFile(tmp) as z:
            bad = z.testzip()
            if bad:
                raise ValueError(bad)
        tmp.replace(DIST/"VoiceShift-0.1-Windows-x64.zip")


if __name__=="__main__":
    build()
