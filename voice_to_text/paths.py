"""程式會用到的檔案位置。"""
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

# 使用者看得到的程式資料夾：打包後是 exe 所在位置，開發時是專案根目錄
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent

# 打包在程式內部的資源
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))

DLL_PATH = APP_DIR / "Whisper.dll"
DEFAULT_MODEL = APP_DIR / "ggml-medium.bin"
SETTINGS_PATH = APP_DIR / "settings.json"
README_PATH = APP_DIR / "README.md"
BENCHMARK_AUDIO = RESOURCE_DIR / "assets" / "benchmark.wav"
