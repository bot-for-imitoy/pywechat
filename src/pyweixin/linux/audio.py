'''
pyweixin.linux.audio
====================
Linux 版 `process_audios`（对应 Windows `utils.process_audios`，
`src/pyweixin/utils.py`）。Windows 版模块顶层 `import win32gui` —— Linux 上
导入即炸，故独立成模块（2026-12-07 follow-up 批 5/7）。

语义与 Windows 一致：soundfile 读音频文件 -> 按微信语音限制截取前
audio_length 秒 -> 返回 `[(samplerate, ndarray), ...]`。纯离线文件处理，
不碰设备（旧"无头环境没音频源"的判定对本函数不成立——它只需要文件）。
依赖：`soundfile`（pip 包；缺时报错清晰）。
'''
from __future__ import annotations

import os

#: 与 Windows 版同一张 soundfile 支持格式表
SUPPORTED_FORMATS = {'.WAV', '.AIFF', '.AU', '.RAW', '.PAF', '.SVX', '.NIST',
                     '.VOC', '.IRCAM', '.W64', '.MAT4', '.MAT5', '.PVF', '.XI',
                     '.HTK', '.SDS', '.AVR', '.WAVEX', '.SD2', '.FLAC', '.CAF',
                     '.WVE', '.OGG', '.MPC2K', '.RF64', '.MP3'}


def process_audios(audios: list[str], audio_length: int = 60):
    """读音频文件并按长度截断（对应 Windows `utils.process_audios`）。

    :param audios: 音频文件路径列表（wav/mp3/ogg/…，见 SUPPORTED_FORMATS）
    :param audio_length: 语音长度限制（秒），默认 60（微信语音上限）
    :return: `[(samplerate, samples), ...]`；路径不存在/后缀不支持的跳过
    """
    import soundfile as sf          # 依赖缺失时报错清晰（Windows 同用 soundfile）
    processed_audios = []
    for audio_file in audios or []:
        if os.path.exists(audio_file) and \
                os.path.splitext(audio_file)[1].upper() in SUPPORTED_FORMATS:
            audio, samplerate = sf.read(audio_file)
            duration = len(audio) // samplerate if samplerate else 0
            if duration > audio_length:
                samples_to_play = min(audio_length * samplerate, len(audio))
                audio = audio[:samples_to_play]
            processed_audios.append((samplerate, audio))
    return processed_audios
