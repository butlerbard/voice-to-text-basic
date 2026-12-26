"""輸出格式；內容與原版 WhisperDesktop 相同（UTF-8 含 BOM、CRLF 換行）。"""

# 代碼：(中文名稱, 副檔名)
FORMATS = {
	"txt": ("純文字", ".txt"),
	"txt-time": ("含時間的文字", ".txt"),
	"srt": ("SRT 字幕", ".srt"),
	"vtt": ("WebVTT 字幕", ".vtt"),
}


def format_time(ticks, separator="."):
	milliseconds = ticks // 10_000
	seconds, milliseconds = divmod(milliseconds, 1000)
	minutes, seconds = divmod(seconds, 60)
	hours, minutes = divmod(minutes, 60)
	return f"{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{milliseconds:03d}"


def render(segments, kind):
	"""把分段轉成要寫入檔案的 bytes。"""
	if kind not in FORMATS:
		raise ValueError(f"未知的輸出格式：{kind}")
	parts = ["WEBVTT\r\n\r\n"] if kind == "vtt" else []
	for number, segment in enumerate(segments, 1):
		text = segment.text.lstrip(" \t")
		separator = "," if kind == "srt" else "."
		times = f"{format_time(segment.begin, separator)} --> {format_time(segment.end, separator)}"
		if kind == "txt":
			parts.append(f"{text}\r\n")
		elif kind == "txt-time":
			parts.append(f"[{times}]  {text}\r\n")
		elif kind == "srt":
			parts.append(f"{number}\r\n{times}\r\n{text}\r\n\r\n")
		else:
			parts.append(f"{times}\r\n{text}\r\n\r\n")
	return "".join(parts).encode("utf-8-sig")
