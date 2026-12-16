"""Exercise UI and subprocess using a synthetic fixture and muted playback."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import unittest
import tempfile
from pathlib import Path
import time
from app import QApplication, Studio, STYLE, QMessageBox
from engine import np, sf, info


class TestStudio(unittest.TestCase):
    def test_flow(self):
        app = QApplication.instance() or QApplication([])
        app.setStyleSheet(STYLE)
        errors = []
        QMessageBox.warning = lambda *args: errors.append(args[-1])
        w = Studio()
        self.assertFalse(w.windowIcon().pixmap(32, 32).isNull())
        w.audio.setMuted(True)
        w.show()

        def wait():
            deadline = time.monotonic()+60
            while w.busy and time.monotonic()<deadline:
                app.processEvents()
                time.sleep(.02)
            self.assertFalse(w.busy)
            self.assertFalse(errors, errors)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"声音 测试.wav"
            sf.write(path, .15*np.sin(np.arange(44100*4)*.035), 44100)
            w.load(path)
            w.presets[1].click()
            w.timeline.setValue(1000)
            w.preview_btn.click()
            wait()
            self.assertTrue(w.changed.isEnabled())
            self.assertAlmostEqual(info(w.sample)[1], 3, places=2)
            w.original.click()
            w.split.click()
            self.assertFalse(w.changed.isEnabled())
            target = Path(folder)/"导出.wav"
            w.run(False, target)
            w.cancel_btn.click()
            wait()
            self.assertFalse(target.exists())
            w.split.click()
            w.run(False, target)
            wait()
            self.assertAlmostEqual(info(target)[1], 4, places=2)
            w.close()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
