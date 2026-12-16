# 声映 VoiceShift 0.1

供个人测试的离线音色转换工具。当前版本在 CPU 上运行，导入时只读原文件。模型约 195 MiB，本机已备齐。请选择本人或有授权的音视频与参考音。

## 启动

- 当前 Mac 双击「启动声映.command」。已有虚拟环境会直接复用。全新 macOS 开发环境需先有 uv，首次运行会安装 Python 3.11 和依赖，下载模型并校验。
- Windows x64 便携测试包完整解压至较短的可写路径，例如 D:\VoiceShift。可双击 CreateShortcut.bat 创建带图标的桌面快捷方式，也可直接双击 Start.bat，运行期间保留黑色控制台窗口。包内带 Python、FFmpeg、模型和依赖，无需联网。Check.bat 可运行功能自检。这是跨平台组装的未签名测试包，尚未经 Windows 真机验证。
- 源码环境使用 Python 3.11，执行 `uv venv --python 3.11`、`uv pip install -r requirements.txt`，激活环境后运行 `python fetch_models.py` 和 `python app.py`。模型下载仅在缺失或哈希不符时进行，从 Hugging Face 下载，失败后尝试 hf-mirror.com。不会上传用户素材。

## 使用

1. 拖入音频或视频。剪辑前的单独口播直接转换，成片可勾选「分离人声，保留背景音乐」并调整背景音量。分离会增加处理时间，可能残留原声、改变音效或误处理歌曲中的演唱。
2. 选一种预设，或导入清晰、无配乐、单人参考音。参考音取开头最多 20 秒，至少 2 秒。六个预设名称对应向量来源，语言标签不表示翻译，音色相似度和男女声跨度因录音而异。
3. 拖动时间滑块到有说话声的位置，点「生成 10 秒试听」。结尾不足 10 秒时取剩余部分。点「原声」「变声」从同一时间点对比。试听片段与完整导出的分段上下文不同，音色可能有轻微差异。
4. 点「导出文件」处理完整素材。剪映配音优先选 WAV（48 kHz、24 位、立体声）。MP4 复制首条非封面视频流并写入 AAC 音轨，保留画面编码，不带额外字幕和其他音轨。画面编码不兼容 MP4 时请导出 WAV。只处理第一条音轨，不区分不同说话人。
5. 处理时可取消，当前分段或封装结束后生效。临时文件保存在目标目录，处理长片建议留出每分钟约 100 MB 空间，另加成品大小。试听临时文件在退出时清理。

## 处理原理与范围

OpenVoice 的编码器提取每段输入的音色向量，转换器使用目标向量生成 22.05 kHz 单声道人声。内部按 10 秒分段并交叉淡化 0.5 秒，逐块读写。分离模式先用 Kim Vocal 2 估计人声，再将其从原始立体声中扣除，转换人声并混回。输出采样率不代表模型能恢复原始高频细节。界面的条纹图为音频占位图。

这是原型版本，暂不包含 RVC 模型导入、GPU 加速、批处理、多人识别、模型训练或专业时间线。未做长片、真实口播盲听和 Windows 性能验收。

## 依赖来源与复验

- [OpenVoice V2 基础音色向量](https://huggingface.co/myshell-ai/OpenVoiceV2) 和 [OpenVoice ONNX 转换模型](https://huggingface.co/seasonstudio/openvoice_tone_clone_onnx)，接口参考 [MeloTTS-ONNX](https://github.com/season-studio/MeloTTS-ONNX)。仅从固定哈希的向量文件读取数值，不执行反序列化代码。
- [Kim Vocal 2](https://huggingface.co/seanghay/uvr_models)，模型参数参考 [UVR](https://github.com/TRvlvr/application_data/tree/main/mdx_model_data)。实际版本与 SHA-256 见 weights.json。
- [FFmpeg](https://ffmpeg.org/) 由 imageio-ffmpeg 提供，界面使用 Qt / PySide6，推理由 ONNX Runtime 执行。第三方组件、模型和预设各自适用其原始条款。部分转换权重未明确标注再分发许可，此包仅作本地测试，未完成公开分发或商用许可审核。

运行 `python -m unittest -v test_engine test_ui` 检查分段、文件保护、选段、视频包一致性、桌面交互与取消。运行 `python build_windows.py` 使用 uv、Python 嵌入式运行时与 Windows wheel 组装便携测试包。
