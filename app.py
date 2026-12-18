"""VoiceShift desktop UI. Inference always runs in a child process."""
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QProcess, QUrl, QProcessEnvironment
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QSlider,
    QStackedWidget, QStyle, QStyleOptionSlider, QToolTip, QVBoxLayout, QWidget,
)
from engine import DEFAULT_VOICE, PRESETS, info

MEDIA = "音视频 (*.mp4 *.mov *.mkv *.m4v *.webm *.avi *.mp3 *.m4a *.wav *.aac *.flac *.ogg *.aiff);;所有文件 (*)"
STYLE = """
QWidget { background:#111319; color:#e9ecf6; font-size:14px; }
QFrame#panel {background:#1b1e27; border:1px solid #2a2e3b; border-radius:16px;}
QLabel, QCheckBox {background:transparent;}
QLabel#title {font-weight:700; font-size:22px;}
QLabel#section {font-size:16px; font-weight:600;}
QLabel#muted {color:#a5acbe;font-size:13px;}
QLabel#logo {color:#99ebd9;font-weight:700; font-size:22px;}
QPushButton {background:#2a2f3d; border-radius:9px; padding:10px 14px; color:#eef1fa;}
QPushButton#preset {padding:7px 10px;}
QPushButton:hover {background:#393f51;}
QPushButton:checked {border:1px solid #8ce4cf; background:#203d3d;color:#9ef6e2;}
QPushButton#primary {background:#94ead5;color:#122923;font-weight:700;}
QPushButton#primary:hover {background:#b5fbea;}
QPushButton:disabled, QPushButton#primary:disabled {color:#727988;background:#242832;}
QSlider::groove:horizontal {height:5px; background:#383e50;border-radius:2px;}
QSlider::sub-page:horizontal {background:#91e5d1;border-radius:2px;}
QSlider::handle:horizontal {width:14px;margin:-5px 0;background:#d2fff4;border-radius:7px;}
QProgressBar {background:#292e3b;border:none;border-radius:3px;max-height:6px;}
QProgressBar::chunk {background:#95ecda; border-radius:3px;}
QCheckBox::indicator {width:18px;height:18px;}
"""


def stamp(ms):
    sec = max(0, int(ms/1000))
    return f"{sec//60:02}:{sec%60:02}"


def label(text, role="muted"):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(role)
    return w


def button(text, slot, primary=False):
    w = QPushButton(text)
    w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(slot)
    if primary:
        w.setObjectName("primary")
    return w


def row(layout, *widgets):
    line = QHBoxLayout()
    for w in widgets:
        if w is None:
            line.addStretch()
        else:
            line.addWidget(w)
    layout.addLayout(line)


def panel(layout, stretch):
    frame = QFrame()
    frame.setObjectName("panel")
    layout.addWidget(frame, stretch)
    inside = QVBoxLayout(frame)
    inside.setContentsMargins(22, 22, 22, 22)
    inside.setSpacing(15)
    return inside


class Cover(QWidget):
    def paintEvent(self, event):
        import math
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#151820"))
        for i in range(-30, 31):
            h = (11+36*math.cos(i*.29)**2+12*math.sin(i*.9))*(1-abs(i)/33)
            p.setPen(QPen(QColor("#8de9d1" if i<0 else "#a69af1"), 3, Qt.SolidLine, Qt.RoundCap))
            x = self.width()//2 + i*6
            y = self.height()//2-24
            p.drawLine(x, int(y-h), x, int(y+h))
        p.setPen(QColor("#c5ccdc"))
        p.drawText(self.rect().translated(0, 58), Qt.AlignCenter, self.toolTip())


class Timeline(QSlider):
    """Map the mouse to the full track, including the two end positions."""
    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(26)
        self.setAccessibleName("素材进度")

    def track(self):
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        handle = self.style().subControlRect(QStyle.CC_Slider, opt, QStyle.SC_SliderHandle, self)
        return handle.width()//2, max(1, self.width() - handle.width()), opt.upsideDown

    def ticks(self):
        start, width, reverse = self.track()
        spacing = self.maximum() * 32 / width
        step = next((s*1000 for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600)
                     if s*1000 >= spacing), max(1, int(spacing)))
        for ms in range(step, self.maximum(), step):
            yield start + QStyle.sliderPositionFromValue(0, self.maximum(), ms, width, reverse), ms

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(QColor("#78849d"))
        for x, _ in self.ticks():
            painter.drawLine(x, self.height()-6, x, self.height()-3)

    def time_at(self, x):
        start, width, reverse = self.track()
        if start < x < start + width:
            for tick, ms in self.ticks():
                if abs(tick - x) <= 2:
                    return ms
        return QStyle.sliderValueFromPosition(0, self.maximum(), round(x - start), width, reverse)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self.setSliderPosition(self.time_at(event.position().x()))
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        ms = self.time_at(event.position().x())
        QToolTip.showText(event.globalPosition().toPoint(), stamp(ms), self)
        if self.isSliderDown():
            self.setSliderPosition(ms)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderPosition(self.time_at(event.position().x()))
            self.setSliderDown(False)
        else:
            super().mouseReleaseEvent(event)


class Studio(QWidget):
    def __init__(self):
        super().__init__()
        icon = QIcon(str(Path(__file__).with_name("assets") / "VoiceShift.png"))
        self.setWindowIcon(icon)
        self.setWindowTitle("声映  ·  VoiceShift")
        self.resize(1080, 720)
        self.setMinimumSize(940, 680)
        self.setAcceptDrops(True)
        self.tmp = tempfile.TemporaryDirectory(prefix="voiceshift-")
        self.src = self.ref = self.sample = self.latest = None
        self.voice = DEFAULT_VOICE
        self.busy = False
        self.video = None
        self.preview_id = 0
        self.pending_seek = None
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        self.cancel_file = Path(self.tmp.name) / "cancel"
        env.insert("VOICESHIFT_CANCEL", str(self.cancel_file))
        self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardOutput.connect(self.progress)
        self.proc.finished.connect(self.done)
        self.proc.errorOccurred.connect(self.process_error)
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 24)
        root.setSpacing(18)
        self.load_btn = button("＋  导入素材", self.choose)
        mark = QLabel()
        mark.setPixmap(icon.pixmap(36, 36))
        row(root, mark, label("声映   /   VoiceShift", "logo"), None, label("本地处理    ·    CPU"), self.load_btn)
        main = QHBoxLayout()
        main.setSpacing(18)
        root.addLayout(main, 1)
        left = panel(main, 6)
        self.name = label("素材预览", "section")
        left.addWidget(self.name)
        self.screen = QStackedWidget()
        self.cover = Cover()
        self.cover.setToolTip("拖入视频或音频，或点击右上角导入")
        self.viewer = QVideoWidget()
        self.screen.addWidget(self.cover)
        self.screen.addWidget(self.viewer)
        left.addWidget(self.screen, 1)
        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.viewer)
        self.player.positionChanged.connect(self.position)
        self.player.mediaStatusChanged.connect(self.media_status)
        self.player.playbackStateChanged.connect(self.play_state)
        self.player.errorOccurred.connect(lambda *args: self.status.setText("预览解码失败，可尝试导出 WAV"))
        self.timeline = Timeline()
        self.timeline.setRange(0, 0)
        self.timeline.sliderPressed.connect(self.begin_seek)
        self.timeline.sliderReleased.connect(self.end_seek)
        self.timeline.actionTriggered.connect(lambda _: self.seek(self.timeline.sliderPosition()))
        for key, delta in [(Qt.Key_Left, -10000), (Qt.Key_Right, 10000)]:
            shortcut = QShortcut(key, self)
            shortcut.activated.connect(lambda step=delta: self.seek(self.timeline.value() + step))
        left.addWidget(self.timeline)
        self.play = button("播放", self.toggle)
        self.clock = label("00:00   /   00:00")
        self.original = button("原声", lambda: self.listen(False))
        self.changed = button("变声", lambda: self.listen(True))
        row(left, self.play, self.clock, None, self.original, self.changed)
        left.addWidget(label("点击或拖动进度条定位    ·    ← 后退 10 秒    → 前进 10 秒"))
        self.span = label("试听从当前播放位置开始")
        left.addWidget(self.span)
        right = panel(main, 4)
        right.addWidget(label("选择音色", "title"))
        right.setSpacing(8)
        right.addWidget(label("保留原话和语气，选好音色后可试听"))
        self.group = QButtonGroup(self)
        grid = QGridLayout()
        grid.setSpacing(6)
        right.addLayout(grid)
        self.presets = []
        for i, (key, preset) in enumerate(PRESETS.items()):
            b = button(preset.title, lambda _, k=key: self.select(k))
            b.setObjectName("preset")
            b.setCheckable(True)
            b.setMinimumHeight(32)
            self.group.addButton(b)
            grid.addWidget(b, i//2, i%2)
            self.presets.append(b)
            b.setChecked(key == DEFAULT_VOICE)
        self.custom = button("＋  使用本人或已授权参考音", self.choose_ref)
        right.addWidget(self.custom)
        right.addWidget(label("取开头最多 20 秒，建议使用干净的单人录音"))
        self.split = QCheckBox("分离人声，保留背景音乐")
        self.split.toggled.connect(self.invalidate)
        right.addWidget(self.split)
        self.bg = QSlider(Qt.Horizontal)
        self.bg.setRange(0, 120)
        self.bg.setValue(100)
        self.bg_text = label("100%")
        self.bg.valueChanged.connect(self.invalidate)
        row(right, label("背景音量"), self.bg, self.bg_text)
        right.addStretch()
        self.preview_btn = button("生成 10 秒试听", lambda: self.run(True))
        self.export_btn = button("导出文件", self.export, True)
        row(right, self.preview_btn, self.export_btn)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setValue(0)
        root.addWidget(self.bar)
        self.status = label("就绪    ·    支持 MP4、MOV、WAV、MP3 等格式")
        self.reveal = button("打开输出目录", self.show_folder)
        self.reveal.hide()
        self.cancel_btn = button("取消处理", self.cancel)
        row(root, self.status, None, self.cancel_btn, self.reveal)
        self.refresh()

    def cancel(self):
        self.cancel_file.touch()
        self.cancel_btn.setEnabled(False)
        self.status.setText("正在取消，等待当前片段结束…")

    def refresh(self):
        self.cancel_btn.setVisible(self.busy)
        for w in [self.load_btn, self.custom, self.split, *self.presets]:
            w.setEnabled(not self.busy)
        self.bg.setEnabled(self.split.isChecked() and not self.busy)
        for w in [self.play, self.original, self.timeline, self.preview_btn, self.export_btn]:
            w.setEnabled(bool(self.src) and not self.busy)
        self.changed.setEnabled(bool(self.sample) and not self.busy)

    def invalidate(self, *_):
        if self.sample:
            if self.playing_sample():
                self.player.pause()
                self.seek(self.anchor)
            self.sample = None
        self.bg_text.setText(f"{self.bg.value()}%")
        self.preview_btn.setText("生成 10 秒试听")
        self.refresh()
        if self.src:
            self.span.setText("试听从当前播放位置开始")
            self.status.setText("参数已更新，可生成试听或直接导出")
            self.bar.setValue(0)

    def select(self, key):
        if not self.ref and self.voice == key:
            return
        self.voice, self.ref = key, None
        self.custom.setText("＋  使用本人或已授权参考音")
        self.invalidate()

    def choose_ref(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择本人或已授权的参考音", "", MEDIA)
        if path:
            self.ref = Path(path)
            self.custom.setText("已选参考音  ·  " + self.ref.name[:18])
            self.group.setExclusive(False)
            for b in self.presets:
                b.setChecked(False)
            self.group.setExclusive(True)
            self.invalidate()

    def dragEnterEvent(self, event):
        if not self.busy and event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if not self.busy:
            self.load(Path(event.mimeData().urls()[0].toLocalFile()))

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入素材", "", MEDIA)
        if path:
            self.load(Path(path))

    def load(self, path):
        try:
            video, seconds = info(path)
        except Exception as e:
            QMessageBox.warning(self, "无法导入", str(e))
            return
        self.pending_seek = None
        self.player.stop()
        self.src, self.video = path, video
        self.name.setText(self.fontMetrics().elidedText(path.name, Qt.ElideMiddle, 420))
        self.name.setToolTip(str(path))
        self.timeline.setRange(0, int(seconds*1000))
        self.timeline.setValue(0)
        self.sample = None
        self.use_original()
        self.seek(0)
        self.invalidate()
        self.status.setText("已导入    ·    有音乐的素材建议开启人声分离")
        self.reveal.hide()

    def use_original(self):
        self.screen.setCurrentIndex(int(self.video is not None))
        self.cover.setToolTip("原始音频")
        self.cover.update()
        self.player.setSource(QUrl.fromLocalFile(str(self.src)))

    def playing_sample(self):
        return self.sample is not None and self.player.source() == QUrl.fromLocalFile(str(self.sample))

    def begin_seek(self):
        self.resume_after_seek = self.pending_seek[1] if self.pending_seek else self.player.isPlaying()
        if self.pending_seek:
            self.pending_seek = (self.pending_seek[0], False)
        else:
            self.player.pause()

    def end_seek(self):
        if self.pending_seek:
            self.pending_seek = (self.pending_seek[0], self.resume_after_seek)
        elif self.resume_after_seek:
            self.player.play()

    def media_status(self, status):
        # Qt ignores setPosition until the newly selected media finishes loading.
        if status == QMediaPlayer.LoadedMedia and self.pending_seek:
            ms, resume = self.pending_seek
            self.pending_seek = None
            self.apply_seek(ms, resume)

    def apply_seek(self, ms, resume):
        if self.player.playbackState() == QMediaPlayer.StoppedState:
            self.player.pause()  # Initialize the decoder to show a frame before first playback.
        self.player.setPosition(ms)
        self.position(ms)
        if resume and not self.busy and not self.player.isPlaying():
            self.player.play()

    def seek(self, ms, *, play=False):
        if not self.src or self.busy:
            return
        ms = max(0, min(ms, self.timeline.maximum()))
        resume = play or self.player.isPlaying() or bool(self.pending_seek and self.pending_seek[1])
        if self.playing_sample():
            self.use_original()
            self.status.setText("已切回原声    ·    可在当前位置生成试听")
        if self.player.mediaStatus() == QMediaPlayer.LoadingMedia:
            self.pending_seek = (ms, resume)
            self.position(ms)
        else:
            self.apply_seek(ms, resume)

    def position(self, ms):
        if self.pending_seek:
            ms = self.pending_seek[0]
        elif self.playing_sample():
            ms += self.anchor
        if not self.timeline.isSliderDown():
            self.timeline.setValue(ms)
        self.clock.setText(f"{stamp(ms)}   /   {stamp(self.timeline.maximum())}")

    def play_state(self, state):
        self.play.setText("暂停" if state == QMediaPlayer.PlayingState else "播放")

    def toggle(self):
        if self.pending_seek:
            ms, resume = self.pending_seek
            self.pending_seek = (ms, not resume)
        elif self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def listen(self, changed):
        if changed:
            self.pending_seek = None
            self.player.stop()
            self.cover.setToolTip("变声试听")
            self.cover.update()
            self.screen.setCurrentIndex(0)
            self.player.setSource(QUrl.fromLocalFile(str(self.sample)))
            self.player.play()
        else:
            self.seek(self.anchor if self.sample else 0, play=True)

    def export(self):
        fmt = "WAV 音频 (*.wav)"
        if self.video is not None:
            fmt = "MP4 视频 (*.mp4);;" + fmt
        path, kind = QFileDialog.getSaveFileName(self, "导出完整素材", str(self.src.with_name(self.src.stem+"-声映")), fmt)
        if path:
            suffix = ".mp4" if "mp4" in kind else ".wav"
            if not path.lower().endswith(suffix):
                path += suffix
                if Path(path).exists() and QMessageBox.question(self,"覆盖文件",f"确定替换 {path}？") != QMessageBox.Yes:
                    return
            self.run(False, Path(path))

    def run(self, preview, target=None):
        if self.busy:
            return
        self.player.pause()
        self.is_preview = preview
        if preview:
            if self.playing_sample():
                self.seek(self.anchor)
            self.anchor = min(self.timeline.value(), max(0, self.timeline.maximum()-500))
            self.preview_id += 1
            target = Path(self.tmp.name) / f"sample-{self.preview_id}.wav"
            self.sample = None
        self.target = target
        args = [str(self.src), str(target), "--voice", self.voice, "--bg", str(self.bg.value()/100)]
        if preview:
            args += ["--preview", "--start", str(self.anchor/1000)]
        if self.ref:
            args += ["--reference", str(self.ref)]
        if self.split.isChecked():
            args += ["--separate"]
        self.cancel_file.unlink(missing_ok=True)
        self.cancel_btn.setEnabled(True)
        self.busy = True
        self.refresh()
        self.status.setText("正在加载本地模型…")
        self.bar.setValue(0)
        self.reveal.hide()
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe":
            exe = exe.with_name("python.exe")
        self.proc.start(str(exe), [str(Path(__file__).with_name("engine.py")), *args])

    def progress(self):
        while self.proc.canReadLine():
            msg = bytes(self.proc.readLine()).decode("utf8", "replace").strip()
            step, _, value = msg.rpartition(" ")
            if value.isdigit():
                scale = {"提取音频": (0, 4), "分离人声": (4, 42), "转换音色": (46, 50) if self.split.isChecked() else (4, 92)}
                base, width = scale.get(step, (0, 100))
                self.bar.setValue(base + int(value)*width//100)
                self.status.setText(f"{step}    ·    {value}%")

    def process_error(self, err):
        if err == QProcess.FailedToStart:
            self.busy = False
            self.refresh()
            QMessageBox.warning(self, "处理进程无法启动", self.proc.errorString())

    def done(self, code, exit_status):
        self.busy = False
        err = bytes(self.proc.readAllStandardError()).decode("utf8", "replace")
        self.refresh()
        if code == 3 and self.cancel_file.exists():
            self.status.setText("已取消处理，未写入输出文件")
            self.bar.setValue(0)
            return
        if code or exit_status != QProcess.NormalExit or not self.target.exists():
            self.status.setText("处理失败，原文件未改动")
            QMessageBox.warning(self, "处理失败", err[-700:] or "请检查可用内存与磁盘空间。")
            return
        if self.is_preview:
            self.sample = self.target
            self.span.setText(f"试听范围    {stamp(self.anchor)}  —  {stamp(min(self.anchor+10000,self.timeline.maximum()))}")
            self.status.setText("正在试听变声    ·    点击原声可从同一位置对比")
            self.preview_btn.setText("重新生成试听")
            self.refresh()
            self.listen(True)
        else:
            self.latest = self.target
            self.status.setText("已导出    ·    " + self.latest.name[:54])
            self.reveal.show()

    def show_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.latest.parent)))

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            self.status.setText("请等待当前任务完成后关闭")
            return
        self.pending_seek = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.tmp.cleanup()
        event.accept()


if __name__ == "__main__":
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VoiceShift.Studio")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Studio()
    app.setWindowIcon(window.windowIcon())
    window.show()
    sys.exit(app.exec())
