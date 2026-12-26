"""打包成不需安裝 Python 的資料夾：dist\\語音轉文字。

用法：.venv\\Scripts\\python.exe build.py [--share]
加上 --share 時，另外產生可以分享的 dist\\voice-to-text-basic.zip，不含模型和個人設定。
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "語音轉文字"
TARGET = ROOT / "dist" / NAME
SHARE = ROOT / "dist" / "voice-to-text-basic.zip"
KEEP = ("settings.json",)  # 使用者的設定，重新打包後要放回
# 只列出可以分享的項目，這樣新增的個人檔案不會不小心被放進去
SHARED = (f"{NAME}.exe", "_internal", "Whisper.dll", "README.md", "LICENSE", "licenses")


def copy(source, target):
	if source.is_dir():
		shutil.copytree(source, target, dirs_exist_ok=True)
	elif source.exists():
		shutil.copy2(source, target)


def main():
	parser = argparse.ArgumentParser(description="打包成不需安裝 Python 的資料夾")
	parser.add_argument("--share", action="store_true", help="另外產生可以分享的 zip")
	options = parser.parse_args()
	backup = Path(tempfile.mkdtemp(prefix="whisper-build-"))
	for name in KEEP:
		copy(TARGET / name, backup / name)
	try:
		package()
	finally:
		# 打包失敗時也要放回
		TARGET.mkdir(parents=True, exist_ok=True)
		for name in KEEP:
			copy(backup / name, TARGET / name)
	shutil.rmtree(backup)
	print(f"完成：{TARGET}")
	if options.share:
		share()
		print(f"可分享：{SHARE}")


def package():
	subprocess.run(
		[
			sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
			"--windowed", "--name", NAME,
			"--collect-data", "opencc",
			"--add-data", f"{ROOT / 'assets'}:assets",
			"--specpath", str(ROOT / "build"),
			str(ROOT / "main.py"),
		],
		cwd=ROOT,
		check=True,
	)
	for name in ("Whisper.dll", "README.md", "LICENSE"):
		shutil.copy2(ROOT / name, TARGET / name)
	for name in ("licenses", "ggml-medium.bin"):
		copy(ROOT / name, TARGET / name)


def share(target=TARGET, output=SHARE):
	with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
		for name in SHARED:
			source = target / name
			for path in sorted(source.rglob("*")) if source.is_dir() else [source]:
				if path.is_file():
					archive.write(path, Path(NAME) / path.relative_to(target))


if __name__ == "__main__":
	main()
