import hashlib
from pathlib import Path
import tempfile
import unittest

from engine import av, blocks, decode, ff, info, np, PRESETS, preset_tone, process, RATE, rms, sf


class TestVoice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / "中文 sample.wav"
        t = np.arange(RATE*3)/RATE
        voice = (.25*np.sin(t*220*2*np.pi)+.05*np.sin(t*440*2*np.pi))*(.6+.4*np.cos(t*18))
        sf.write(self.src, np.column_stack([voice,voice]), RATE)

    def test_blocks(self):
        for n in (1, 999, 1000, 1001, 1801, 2800):
            x = np.random.default_rng(9).normal(size=(n,2)).astype('f')
            sf.write(self.src, x, RATE, subtype="FLOAT")
            out = self.root / "identity.wav"
            blocks(self.src, out, lambda a:a, 1000, 200, "test")
            np.testing.assert_allclose(sf.read(out)[0], x, atol=1e-6)

    def test_voice_bank(self):
        self.assertEqual(len(PRESETS), 12)
        self.assertIn("新闻男声", [p.title for p in PRESETS.values()])
        tones = [preset_tone(k) for k in PRESETS]
        self.assertEqual(len({tone.tobytes() for tone in tones}), len(PRESETS))
        for tone in tones:
            self.assertEqual(tone.shape, (1, 256, 1))
            self.assertGreater(rms(tone), 0)

    def test_short_last_block(self):
        sizes = []
        blocks(self.src, self.root/"trim.wav", lambda x: sizes.append(len(x)) or x,
               2*RATE, RATE//2, "test", pad_to=RATE//2)
        self.assertEqual(sizes, [2*RATE, 3*RATE//2])

    def test_guard(self):
        before = self.src.read_bytes()
        with self.assertRaises(ValueError):
            process(self.src, self.src)
        self.assertEqual(before, self.src.read_bytes())

    def test_preview(self):
        out = self.root / "preview.wav"
        process(self.src, out, start=0.5, preview=True, reference=self.src)
        x, rate = sf.read(out)
        self.assertEqual(rate,48000)
        self.assertAlmostEqual(len(x)/rate, 2.5, places=3)
        self.assertGreater(rms(x), .0001)
        self.assertLess(np.max(np.abs(x)), 1)

    def test_video(self):
        def packets(path):
            with av.open(str(path)) as f:
                return [(p.pts*p.time_base, hashlib.sha256(bytes(p)).digest())
                        for p in f.demux(video=0) if p.size]
        src, dst = self.root/"视频.mp4", self.root/"export.mp4"
        ff("-f","lavfi","-i","testsrc2=s=160x90:r=25:d=3","-i",self.src,
           "-c:v","libx264","-c:a","aac", src)
        process(src, dst, separate=True)
        self.assertEqual(packets(src), packets(dst))
        self.assertLess(abs(info(src)[1]-info(dst)[1]), .04)
        decode(dst,self.root/"verify.wav")
        self.assertGreater(rms(sf.read(self.root/"verify.wav")[0]), .001)


if __name__ == "__main__":
    unittest.main()
