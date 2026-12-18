"""Local voice conversion, stereo stem separation and timestamp-preserving mux."""
import argparse
import sys
import os
from pathlib import Path
import subprocess
import tempfile
from typing import NamedTuple
import zipfile

import av
import imageio_ffmpeg
import numpy as np
import onnxruntime as ort
import soundfile as sf
from scipy import signal, fft

from fetch_models import FILES, MODELS, valid

RATE = 44100
FF = imageio_ffmpeg.get_ffmpeg_exe()


class Preset(NamedTuple):
    title: str
    speaker: str


DEFAULT_VOICE = "narrator_m"
PRESETS = {
    "narrator_m": Preset("解说男声", "zm_yunjian"),
    "narrator_f": Preset("解说女声", "zf_xiaoxiao"),
    "news_m": Preset("新闻男声", "zm_yunyang"),
    "news_f": Preset("新闻女声", "bf_emma"),
    "documentary_m": Preset("纪录片男声", "am_michael"),
    "radio_f": Preset("电台女声", "af_heart"),
    "warm_m": Preset("温暖男声", "bm_george"),
    "gentle_f": Preset("温柔女声", "af_bella"),
    "lively_m": Preset("活力男声", "zm_yunxi"),
    "lively_f": Preset("元气女声", "zf_xiaoyi"),
    "deep_m": Preset("低沉男声", "am_onyx"),
    "bright_f": Preset("清亮女声", "zf_xiaoni"),
}


def preset_tone(voice):
    path = Path(__file__).with_name("assets") / "voices.npz"
    try:
        with np.load(path, allow_pickle=False) as data:
            tone = data[PRESETS[voice].speaker]
            if tone.shape == (1, 256, 1) and tone.dtype == np.float32 and np.isfinite(tone).all():
                return tone
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        pass
    raise ValueError("内置音色数据缺失或损坏，请恢复 assets/voices.npz。")


def ff(*args):
    cmd = [FF, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)]
    result = subprocess.run(cmd, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-900:] or "音视频处理失败")


def info(path):
    with av.open(str(path)) as src:
        if not src.streams.audio:
            raise ValueError("文件没有音轨，请选择包含声音的素材。")
        video = next((v for v in src.streams.video if not v.disposition & av.stream.Disposition.attached_pic), None)
        return video.index if video else None, (src.duration or 0) / av.time_base


def decode(path, out, start=0, seconds=None):
    seek = ["-ss", start] if start else []
    length = ["-t", seconds] if seconds else []
    ff(*seek, "-i", path, *length, "-map", "0:a:0", "-af",
       "aresample=44100:async=1:first_pts=0", "-ac", 2, "-c:a", "pcm_f32le", "-rf64", "auto", out)


def checked(name):
    path = MODELS / name
    if name not in FILES or not valid(path, FILES[name]["sha256"]):
        raise ValueError(f"缺少模型或校验失败 {name}，请运行 fetch_models.py")
    return path


def session(name):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = min(os.cpu_count() or 2, 4)
    return ort.InferenceSession(str(checked(name)), opts, providers=["CPUExecutionProvider"])


def rms(x):
    return float(np.sqrt(np.mean(x*x)))


def spectrum(x):
    x = np.pad(x, (384, 384 + (-len(x) % 256)), mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(x, 1024)[::256]
    mag = np.abs(fft.rfft(frames * signal.windows.hann(1024, sym=False).astype('f')))
    return np.sqrt(mag**2 + 1e-6)[None]


class Converter:
    def __init__(self, voice, reference=None):
        self.encoder = session("tone_color_extract_model.onnx")
        self.net = session("tone_clone_model.onnx")
        if reference:
            x, _ = sf.read(reference, dtype="float32")
            x = signal.resample_poly(x.mean(axis=1), 1, 2)
            if len(x) < 44100 or rms(x) < .001:
                raise ValueError("参考音太短或过于安静，请提供至少 2 秒清晰人声。")
            self.target = self.encode(spectrum(x))
        elif voice in PRESETS:
            self.target = preset_tone(voice)
        else:
            # Keep existing command-line calls using the original speaker IDs working.
            # Read only the fixed-size numeric storage. No pickle execution.
            with zipfile.ZipFile(checked(voice + ".pth")) as z:
                key = next(k for k in z.namelist() if k.endswith("/data/0"))
                self.target = np.frombuffer(z.read(key), "<f4").reshape(1, 256, 1)

    def encode(self, spec):
        return self.encoder.run(None, {"input": spec})[0].reshape(1, 256, 1)

    def __call__(self, mono):
        if rms(mono) < .00012:
            return np.zeros_like(mono)
        x = signal.resample_poly(mono, 1, 2)
        spec = spectrum(x)
        args = dict(audio=spec.transpose(0, 2, 1), audio_length=np.array([spec.shape[1]], np.int64),
                    src_tone=self.encode(spec), dest_tone=self.target, tau=np.array([.3], 'f'))
        y = self.net.run([self.net.get_outputs()[0].name], args)[0][0, 0]
        y = signal.resample_poly(y, 2, 1)[:len(mono)]
        if len(y) != len(mono) or not np.isfinite(y).all() or rms(y) < 1e-7:
            raise ValueError("模型输出异常，请换一段清晰的人声。")
        return y * min(5, rms(mono) / rms(y))


class Separator:
    """Kim Vocal 2 expects 256 frames of unscaled, interleaved stereo STFT."""
    size = 255 * 1024
    nfft = 7680

    def __init__(self):
        self.net = session("Kim_Vocal_2.onnx")
        self.window = signal.windows.hann(self.nfft, sym=False).astype('f')

    def __call__(self, x):
        n = self.nfft
        padded = np.pad(x.T, ((0, 0), (n//2, n//2)), mode='reflect')
        frames = np.lib.stride_tricks.sliding_window_view(padded, n, axis=1)[:, ::1024]
        stft = fft.rfft(frames * self.window).transpose(0, 2, 1)
        spec = np.stack((stft.real, stft.imag), axis=1).reshape(1, 4, n//2+1, 256)[:, :, :3072]
        spec[:, :, :3] = 0
        y = self.net.run(None, {self.net.get_inputs()[0].name: spec})[0][0]
        stft.fill(0)
        stft[:, :3072] = y[::2] + 1j*y[1::2]
        frames = fft.irfft(stft.transpose(0, 2, 1)) * self.window
        total = np.zeros_like(padded)
        weights = np.zeros(padded.shape[1], 'f')
        for i in range(256):
            area = slice(i*1024, i*1024+n)
            total[:, area] += frames[:, i]
            weights[area] += self.window**2
        return (total / np.maximum(weights, 1e-7))[:, n//2:-n//2].T * 1.009


def check_cancelled():
    marker = os.getenv("VOICESHIFT_CANCEL")
    if marker and Path(marker).exists():
        raise InterruptedError("已取消")


def blocks(src, dest, fn, size, overlap, label, *, pad_to=None):
    """Bound RAM by holding only a block and its crossfade tail."""
    prev = None
    with sf.SoundFile(src) as reader, sf.SoundFile(dest, "w", RATE, 2, subtype="FLOAT") as writer:
        if not len(reader):
            raise ValueError("选取范围内没有音频。")
        for pos in range(0, len(reader), size-overlap):
            check_cancelled()
            reader.seek(pos)
            chunk = reader.read(size, dtype="float32", always_2d=True)
            length = len(chunk)
            last = pos + length >= len(reader)
            if pad_to and length < pad_to:
                chunk = np.pad(chunk, ((0, pad_to-length), (0, 0)))
            out = fn(chunk)[:length]
            if prev is not None:
                fade = np.linspace(0, 1, overlap, dtype='f')[:, None]
                out[:overlap] = prev * (1-fade) + out[:overlap]*fade
            writer.write(out if last else out[:-overlap])
            print(label, int((pos+length)*100/len(reader)), flush=True)
            if last:
                break
            prev = out[-overlap:].copy()


def process(source, target, voice=DEFAULT_VOICE, reference=None, separate=False, bg=1.0, start=0, preview=False):
    src, dst = Path(source).resolve(), Path(target).resolve()
    video, _ = info(src)
    if dst == src or (reference and dst == Path(reference).resolve()):
        raise ValueError("不能覆盖原始素材或参考音。")
    if dst.suffix.lower() not in (".wav", ".mp4") or (dst.suffix.lower()==".mp4" and video is None):
        raise ValueError("请导出为 WAV，或为有画面的视频选择 MP4。")
    if preview and dst.suffix.lower() != ".wav":
        raise ValueError("试听仅支持 WAV。")
    with tempfile.TemporaryDirectory(dir=dst.parent, prefix=".voiceshift-") as folder:
        root = Path(folder)
        raw, vocals, mixed, ref = [root / (s+".wav") for s in ("raw","vocals","mixed","ref")]
        print("提取音频 0", flush=True)
        decode(src, raw, start if preview else 0, 10 if preview else None)
        if reference:
            decode(reference, ref, seconds=20)
        if separate:
            blocks(raw, vocals, Separator(), Separator.size, 32768, "分离人声", pad_to=Separator.size)
        check_cancelled()
        converter = Converter(voice, ref if reference else None)
        with sf.SoundFile(raw) as original:
            cursor = 0
            overlap = RATE//2
            size = RATE*10

            def convert(chunk):
                nonlocal cursor
                result = np.repeat(converter(chunk.mean(axis=1))[:, None], 2, axis=1)
                if separate:
                    original.seek(cursor)
                    bed = original.read(len(chunk), dtype="float32", fill_value=0)
                    result += (bed-chunk)*bg
                cursor += size-overlap
                peak = float(np.max(np.abs(result)))
                return result / max(1, peak/.975)

            # Avoid conditioning the source encoder on several seconds of artificial silence.
            blocks(vocals if separate else raw, mixed, convert, size, overlap, "转换音色", pad_to=overlap)
        print("封装输出 98", flush=True)
        temp = root / ("result"+dst.suffix)
        if dst.suffix.lower() == ".mp4":
            ff("-i", src, "-i", mixed, "-map", f"0:{video}", "-map", "1:a:0", "-c:v", "copy",
               "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", temp)
        else:
            ff("-i", mixed, "-ar", "48000", "-c:a", "pcm_s24le", "-rf64", "auto", temp)
        if info(temp)[1] <= 0:
            raise RuntimeError("导出文件校验失败。")
        check_cancelled()
        os.replace(temp, dst)
        print("完成 100", flush=True)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="内置音色 ID，例如 news_m、narrator_f")
    parser.add_argument("--reference")
    parser.add_argument("--separate", action="store_true")
    parser.add_argument("--bg", type=float, default=1)
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--preview", action="store_true")
    try:
        process(**vars(parser.parse_args()))
    except InterruptedError:
        sys.exit(3)
