"""讀寫使用者設定（程式資料夾內的 settings.json）。"""
import json
from pathlib import Path

from . import batch, formats

DEFAULTS = {
	"model": "",  # 空白代表使用程式資料夾內的預設模型
	"adapter": "",  # 空白代表自動選擇
	"gpu_flags": 0,
	"language": "zh",
	"translate": False,
	"traditional": True,
	"format": "txt",
	"output_folder": "",  # 空白代表與原檔同資料夾
	"benchmark_key": "",
	"benchmark_ratio": 0.0,
}


def load(path):
	"""檔案不存在、損壞或型別不符時，使用預設值。"""
	values = dict(DEFAULTS)
	try:
		saved = json.loads(Path(path).read_text(encoding="utf-8"))
	except (OSError, ValueError):
		return values
	if isinstance(saved, dict):
		for key, default in DEFAULTS.items():
			if type(saved.get(key)) is type(default):
				values[key] = saved[key]
	if values["format"] not in formats.FORMATS:
		values["format"] = DEFAULTS["format"]
	return values


def save(path, values):
	"""儲存設定；回傳是否成功。設定存不了不應影響辨識。"""
	data = json.dumps({key: values[key] for key in DEFAULTS}, ensure_ascii=False, indent="\t")
	try:
		batch.write_file(Path(path), data.encode("utf-8"))
		return True
	except OSError:
		return False
