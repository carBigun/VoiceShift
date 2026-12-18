# 声映 VoiceShift 0.2

供个人测试的离线音色转换工具。当前版本在 CPU 上运行，导入时只读原文件。模型约 195 MiB，本机已备齐。请选择本人或有授权的音视频与参考音。

## 启动

- 当前 Mac 双击「启动声映.command」。已有虚拟环境会直接复用。全新 macOS 开发环境需先有 uv，首次运行会安装 Python 3.11 和依赖，下载模型并校验。
- Windows x64 便携测试包完整解压至较短的可写路径，例如 D:\VoiceShift。可双击 CreateShortcut.bat 创建带图标的桌面快捷方式，也可直接双击 Start.bat，运行期间保留黑色控制台窗口。包内带 Python、FFmpeg、模型和依赖，无需联网。Check.bat 可运行功能自检。这是跨平台组装的未签名测试包，尚未经 Windows 真机验证。
- 源码环境使用 Python 3.11，执行 `uv venv --python 3.11`、`uv pip install -r requirements.txt`，激活环境后运行 `python fetch_models.py` 和 `python app.py`。模型下载仅在缺失或哈希不符时进行，从 Hugging Face 下载，失败后尝试 hf-mirror.com。不会上传用户素材。

## 使用

1. 拖入音频或视频。剪辑前的单独口播直接转换，成片可勾选「分离人声，保留背景音乐」并调整背景音量。分离会增加处理时间，可能残留原声、改变音效或误处理歌曲中的演唱。
2. 从 12 种音色中选择，默认「解说男声」。也可以导入清晰、无配乐的单人参考音，取开头最多 20 秒，至少 2 秒。
3. 按 ← / → 后退或前进 10 秒。悬停查看时间，点击刻度、进度条任意位置或拖动都能定位。点「生成 10 秒试听」，结尾不足 10 秒时取剩余部分。点「原声」「变声」从同一时间点对比。变声试听期间跳转会切回原片，在变声试听中换音色则回到该段起点。试听和完整导出的分段上下文不同，音色可能有轻微差异。
4. 点「导出文件」处理完整素材。剪映配音优先选 WAV（48 kHz、24 位、立体声）。MP4 复制首条非封面视频流并写入 AAC 音轨，保留画面编码，不带额外字幕和其他音轨。画面编码不兼容 MP4 时请导出 WAV。只处理第一条音轨，不区分不同说话人。
5. 处理时可取消，当前分段或封装结束后生效。临时文件保存在目标目录，处理长片建议留出每分钟约 100 MB 空间，另加成品大小。试听临时文件在退出时清理。

## 音色怎么选

| 男声 | 女声 |
| --- | --- |
| 解说男声 | 解说女声 |
| 新闻男声 | 新闻女声 |
| 纪录片男声 | 电台女声 |
| 温暖男声 | 温柔女声 |
| 活力男声 | 元气女声 |
| 低沉男声 | 清亮女声 |

每种预设使用不同的参考音色。旧版的「中文」「英语」等名称来自基础说话人的语言标签。转换保留原话、节奏和大部分语气，任何语种都可以试用这些音色。「新闻」等名称是选声建议，无法把随意聊天自动变成播音员的重音和断句。实际相似度和男女声跨度因录音而异。命令行仍支持旧版音色 ID。

## 处理原理与范围

OpenVoice 的编码器提取每段输入的音色向量，转换器使用目标向量生成 22.05 kHz 单声道人声。内部按 10 秒分段并交叉淡化 0.5 秒，逐块读写。分离模式先用 Kim Vocal 2 估计人声，再将其从原始立体声中扣除，转换人声并混回。输出采样率不代表模型能恢复原始高频细节。界面的条纹图为音频占位图。

这是原型版本，暂不包含 RVC 模型导入、GPU 加速、批处理、多人识别、模型训练或专业时间线。未做长片、真实口播盲听和 Windows 性能验收。

## 依赖来源与复验

- 音色库 `assets/voices.npz` 由 [Kokoro 合成音色](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)的两段合成口播经 OpenVoice 编码得到。仅保存 12 组 256 维向量，使用时无需 Kokoro 或联网。开发者重建时，另装 `misaki[zh]==0.9.4`，从 [固定版本的 Kokoro ONNX](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/tree/1939ad2a8e416c0acfeecc08a694d14ef25f2231) 按原目录准备 `tokenizer.json`、`onnx/model_quantized.onnx` 和 `voices/` 下与 `engine.PRESETS` 对应的 .bin 文件，再运行源码仓库中的 `python build_voices.py 模型目录 assets/voices.npz`。
- [OpenVoice V2 基础音色向量](https://huggingface.co/myshell-ai/OpenVoiceV2) 和 [OpenVoice ONNX 转换模型](https://huggingface.co/seasonstudio/openvoice_tone_clone_onnx)，接口参考 [MeloTTS-ONNX](https://github.com/season-studio/MeloTTS-ONNX)。仅从固定哈希的向量文件读取数值，不执行反序列化代码。
- [Kim Vocal 2](https://huggingface.co/seanghay/uvr_models)，模型参数参考 [UVR](https://github.com/TRvlvr/application_data/tree/main/mdx_model_data)。实际版本与 SHA-256 见 weights.json。
- [FFmpeg](https://ffmpeg.org/) 由 imageio-ffmpeg 提供，界面使用 Qt / PySide6，推理由 ONNX Runtime 执行。第三方组件、模型和预设各自适用其原始条款。部分转换权重未明确标注再分发许可，此包仅作本地测试，未完成公开分发或商用许可审核。

运行 `python -m unittest -v test_engine test_ui` 检查音色库、分段、文件保护、选段、视频包一致性、键盘和鼠标定位、桌面交互与取消。运行 `python build_windows.py` 使用 uv、Python 嵌入式运行时与 Windows wheel 组装便携测试包。
