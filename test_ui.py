"""Exercise UI and subprocess using a synthetic fixture and muted playback."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from contextlib import closing
import unittest
import tempfile
from pathlib import Path
import time
from app import QApplication, Studio, STYLE, QMessageBox, Qt
from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest
from engine import ff, np, sf, info


class TestStudio(unittest.TestCase):
    def test_video_navigation(self):
        app = QApplication.instance() or QApplication([])
        app.setStyle("Fusion")
        app.setStyleSheet(STYLE)
        w = Studio()
        w.audio.setMuted(True)
        w.show()
        w.activateWindow()
        t = w.timeline

        def wait_for(condition):
            deadline = time.monotonic() + 5
            while not condition() and time.monotonic() < deadline:
                QTest.qWait(20)
            self.assertTrue(condition())

        with tempfile.TemporaryDirectory() as folder, closing(w):
            src = Path(folder)/"预览.mp4"
            ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=25:d=36",
               "-f", "lavfi", "-i", "sine=d=36", "-c:v", "libx264", "-c:a", "aac", src)
            w.load(src)
            wait_for(lambda: w.isActiveWindow() and w.pending_seek is None)
            w.presets[2].click()
            self.assertEqual(w.voice, "news_m")
            QTest.keyClick(w, Qt.Key_Left)
            self.assertEqual(t.value(), 0)
            QTest.keyClick(w.presets[2], Qt.Key_Right)
            self.assertEqual(t.value(), 10000)
            QTest.keyClick(t, Qt.Key_Right)
            self.assertEqual(t.value(), 20000)
            QTest.keyClick(w, Qt.Key_Left)
            self.assertEqual(t.value(), 10000)
            QTest.mouseClick(t, Qt.LeftButton, pos=QPoint(t.width()-1, 10))
            self.assertEqual(t.value(), t.maximum())
            QTest.keyClick(w, Qt.Key_Right)
            self.assertEqual(t.value(), t.maximum())
            x, ms = list(t.ticks())[1]
            QTest.mouseClick(t, Qt.LeftButton, pos=QPoint(x, 10))
            self.assertEqual(w.player.position(), ms)
            self.assertFalse(w.player.isPlaying())
            wait_for(lambda: abs(w.viewer.videoSink().videoFrame().startTime()/1000 - ms) < 100)
            w.play.click()
            QTest.mousePress(t, Qt.LeftButton, pos=QPoint(x, 10))
            QTest.mouseMove(t, QPoint(t.width()//2, 10))
            QTest.mouseRelease(t, Qt.LeftButton, pos=QPoint(t.width()//2, 10))
            self.assertAlmostEqual(t.value(), 18000, delta=150)
            wait_for(w.player.isPlaying)
            w.anchor = 12000
            w.sample = Path(folder)/"试听.wav"
            sf.write(w.sample, np.zeros(44100*3), 44100)
            w.listen(True)
            wait_for(lambda: w.player.isPlaying() and t.value() >= w.anchor)
            w.player.pause()
            start = t.value()
            QTest.keyClick(w, Qt.Key_Right)
            wait_for(lambda: w.pending_seek is None)
            self.assertFalse(w.playing_sample())
            self.assertAlmostEqual(w.player.position(), start+10000, delta=100)
            w.listen(True)
            wait_for(w.player.isPlaying)
            w.presets[1].click()
            wait_for(lambda: w.pending_seek is None)
            self.assertEqual(w.player.position(), w.anchor)
            self.assertIsNone(w.sample)

    def test_flow(self):
        app = QApplication.instance() or QApplication([])
        app.setStyleSheet(STYLE)
        errors = []
        self.addCleanup(setattr, QMessageBox, "warning", QMessageBox.warning)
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
