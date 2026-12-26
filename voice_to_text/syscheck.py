"""檢查這台電腦能不能使用本程式。不載入模型，所以很快。"""
import ctypes as C
import platform
import struct
from dataclasses import dataclass, field
from pathlib import Path

from . import graphics

OK, WARNING, BLOCKED = "ok", "warning", "blocked"
TITLES = {OK: "可以使用", WARNING: "可能不順", BLOCKED: "無法使用"}

GB = 1024 ** 3
# 模型載入後的顯示卡用量約為模型檔案大小再加上運算空間，見 SPEC.md 的量測結果
WORKING_MEMORY = GB
MIN_SYSTEM_MEMORY = 7.5 * GB  # 標示 8 GB 的電腦實際可用會略少

_AVX, _AVX2 = 39, 40


@dataclass
class Report:
	problems: list = field(default_factory=list)  # [(等級, 訊息)]
	gpus: list = field(default_factory=list)
	gpu: object = None

	@property
	def level(self):
		levels = [level for level, _ in self.problems]
		return BLOCKED if BLOCKED in levels else WARNING if WARNING in levels else OK

	@property
	def summary(self):
		device = f"，使用 {self.gpu.name}" if self.gpu else ""
		return f"{TITLES[self.level]}{device}"

	def add(self, level, message):
		self.problems.append((level, message))


def _processor_feature(number):
	return bool(C.windll.kernel32.IsProcessorFeaturePresent(number))


def _system_memory():
	class Status(C.Structure):
		_fields_ = [("length", C.c_uint32), ("load", C.c_uint32)] + [(f"v{i}", C.c_uint64) for i in range(7)]

	status = Status(length=C.sizeof(Status))
	if not C.windll.kernel32.GlobalMemoryStatusEx(C.byref(status)):
		raise OSError("無法讀取記憶體大小")
	return status.v0


def _can_load(name):
	try:
		C.WinDLL(str(name))
		return True
	except OSError:
		return False


def check_model(path):
	"""回傳問題說明；沒有問題則回傳 None。"""
	path = Path(path)
	if not path.is_file():
		return f"找不到模型檔 {path.name}，請把它放到程式資料夾，或重新選擇模型"
	with path.open("rb") as file:
		header = file.read(48)
	if len(header) < 48 or header[:4] != b"lmgg":
		return f"{path.name} 不是可用的模型檔，或檔案已損壞，請重新下載 GGML 格式的模型"
	return None


def run(dll_path, model_path, adapter=None):
	"""執行所有檢查。單項檢查本身出錯時只警告，避免誤擋可用的電腦。"""
	report = Report()

	def attempt(name, action):
		try:
			action()
		except Exception as error:
			report.add(WARNING, f"無法判斷{name}，仍可嘗試使用（{error}）")

	def processor():
		if platform.machine().upper() == "ARM64":
			report.add(WARNING, "這台電腦使用 ARM 處理器，沒有測試過，可能無法使用")
		elif not _processor_feature(_AVX):
			report.add(BLOCKED, "處理器太舊，不支援必要的 AVX 指令集，需更換電腦才能使用")
		elif not _processor_feature(_AVX2):
			report.add(WARNING, "處理器較舊，可能缺少必要的 F16C 指令集；若載入模型失敗，就是無法使用")

	def media():
		if not all(_can_load(name) for name in ("mfplat.dll", "mfreadwrite.dll", "mf.dll")):
			report.add(BLOCKED, "Windows 缺少影音元件，請到「設定 → 選用功能」安裝「媒體功能套件」後重新開機")

	def library():
		if not Path(dll_path).is_file():
			report.add(BLOCKED, "找不到 Whisper.dll，請把它放到程式資料夾")
		elif report.level != BLOCKED and not _can_load(dll_path):
			report.add(BLOCKED, "無法載入 Whisper.dll，檔案可能已損壞或被防毒軟體封鎖，請重新複製一份")

	def model():
		problem = check_model(model_path)
		if problem:
			report.add(BLOCKED, problem)

	def gpu():
		report.gpus = graphics.list_gpus()
		chosen = next((item for item in report.gpus if item.name == adapter and item.supported), None)
		report.gpu = chosen or graphics.best_gpu(report.gpus)
		if not report.gpu:
			report.add(BLOCKED, "找不到支援 Direct3D 11 的顯示卡，請先更新顯示卡驅動程式；若仍無法使用，需更換設備")
		elif report.gpu.integrated:
			report.add(WARNING, "使用的是內建顯示卡，辨識可能很慢，建議先執行「效能測試」")
		elif Path(model_path).is_file():
			needed = Path(model_path).stat().st_size + WORKING_MEMORY
			if report.gpu.memory < needed:
				report.add(
					WARNING,
					f"顯示卡記憶體只有 {report.gpu.memory / GB:.1f} GB，建議至少 {needed / GB:.1f} GB，"
					"可能很慢或無法載入模型，可改用較小的模型",
				)

	def memory():
		total = _system_memory()
		if total < MIN_SYSTEM_MEMORY:
			report.add(WARNING, f"系統記憶體只有 {total / GB:.1f} GB，建議至少 8 GB，使用時請關閉其他程式")

	attempt("處理器", processor)
	attempt("Windows 影音元件", media)
	attempt("Whisper.dll", library)
	attempt("模型檔", model)
	attempt("顯示卡", gpu)
	attempt("系統記憶體", memory)
	return report


def benchmark_key(gpu, model_path):
	"""顯示卡或模型改變時，這個值會不同，用來提醒重測。"""
	path = Path(model_path)
	size = path.stat().st_size if path.is_file() else 0
	return f"{gpu.name if gpu else ''}|{path.name}|{size}"


def describe_speed(ratio):
	"""ratio 為每秒音檔所需的辨識秒數。"""
	minutes = ratio * 60
	amount = "不到 1 分鐘" if minutes < 1 else f"約 {minutes:.0f} 分鐘"
	advice = "" if ratio < 1 else "；比播放還慢，建議改用較小的模型或較好的顯示卡"
	return f"1 小時的音檔{amount}可辨識完成（估計值）{advice}"
