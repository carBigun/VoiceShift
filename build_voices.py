"""Rebuild the optional developer asset from local Kokoro ONNX files. See README."""
import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from scipy import signal

from engine import PRESETS, session, spectrum


def build(root, output):
    from misaki.zh import ZHG2P

    zh = ZHG2P()
    mandarin = [
        zh("清晨的阳光穿过云层，照亮了远方的山谷。沿着这条小路，我们来到了河边。")[0],
        zh("今天上午，城市图书馆正式开放。这里不仅可以看书，还能欣赏精彩的展览。")[0],
    ]
    english = [
        "ɪn ðə ˈmɔɹnɪŋ, ðə sˈʌn ʃˈaɪnz θɹˈu ðə klˈaʊdz ænd lˈaɪts ʌp ðə vˈæli. wi tˈeɪk ðə pˈæθ tə ðə ɹˈɪvɚ.",
        "ðə sˈɪti lˈaɪbɹɛɹi ˈoʊpənd ɪts dˈɔɹz ðɪs mˈɔɹnɪŋ. ju kæn ɹˈid ə bˈʊk ɔɹ ɛksplˈɔɹ ði ɛksəbˈɪʃən.",
    ]
    vocab = json.loads((root / "tokenizer.json").read_text(encoding="utf8"))["model"]["vocab"]
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    synth = ort.InferenceSession(str(root / "onnx/model_quantized.onnx"), opts,
                                 providers=["CPUExecutionProvider"])
    encoder = session("tone_color_extract_model.onnx")
    tones = {}
    for preset in PRESETS.values():
        name = preset.speaker
        styles = np.fromfile(root / "voices" / (name + ".bin"), "<f4").reshape(-1, 256)
        clips = []
        for phones in (mandarin if name.startswith("z") else english):
            ids = [vocab[p] for p in phones if p in vocab]
            args = dict(input_ids=np.array([[0, *ids, 0]], np.int64),
                        style=styles[[len(ids)-1]], speed=np.array([1.], np.float32))
            clips.append(synth.run(None, args)[0].ravel())
        x = signal.resample_poly(np.concatenate(clips), 147, 160)  # 24 kHz to 22.05 kHz
        tone = encoder.run(None, {"input": spectrum(x)})[0].reshape(1, 256, 1)
        if not np.isfinite(tone).all():
            raise ValueError(name)
        tones[name] = tone
    np.savez(output, **tones)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.root, args.output)
