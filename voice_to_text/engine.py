"""呼叫 Whisper.dll。日後更換引擎時，只需改寫這個檔案。

結構定義來自 https://github.com/Const-me/Whisper 的 Whisper/API，
原專案採 MPL-2.0 授權（見 licenses/Whisper-MPL-2.0.txt）。
同一個 Engine 物件的所有方法都必須在同一個執行緒呼叫。
"""
import ctypes as C
from dataclasses import dataclass
from pathlib import Path

from .com import HRESULT, PTR, S_FALSE, S_OK, method, release

TICKS_PER_SECOND = 10_000_000

# sModelSetup.flags
WAVE32, WAVE64, NO_RESHAPED, USE_RESHAPED = 1, 2, 4, 8

_FLAG_TRANSLATE = 1
_FLAG_PRINT_REALTIME = 0x20
_RESULT_TIMESTAMPS = 2

_ERRORS = {
	0x80070002: "找不到檔案",
	0x80070003: "找不到檔案所在的資料夾",
	0x80070005: "沒有權限讀取檔案",
	0x80070020: "檔案正被其他程式使用",
	0x8007000E: "記憶體不足",
	0x887A0005: "顯示卡停止回應或被移除，請重新開啟程式",
	0x887A0006: "顯示卡停止回應，請重新開啟程式",
	0x887A0007: "顯示卡被重設，請重新開啟程式",
	0xC0350038: "處理器太舊，缺少必要的 F16C 指令集",
	0xC00D36B3: "檔案裡沒有聲音",
	0xC00D36B4: "無法解讀檔案的聲音格式",
	0xC00D36C4: "不支援這種檔案格式，或檔案已損壞",
	0xC00D36D5: "檔案裡沒有聲音",
	0xC00D5212: "Windows 缺少這種格式的解碼器",
}


class EngineError(Exception):
	"""引擎錯誤；訊息可直接顯示給使用者，detail 是給除錯用的原始訊息。"""

	def __init__(self, message, code=None, detail=""):
		super().__init__(message)
		self.code = code
		self.detail = detail


@dataclass(frozen=True)
class Segment:
	begin: int  # 單位為 100 奈秒
	end: int
	text: str


@dataclass(frozen=True)
class Transcript:
	segments: list
	duration: float  # 秒
	stopped: bool


class _ModelSetup(C.Structure):
	_fields_ = [("impl", C.c_uint32), ("flags", C.c_uint32), ("adapter", C.c_wchar_p)]


class _LoadCallbacks(C.Structure):
	_fields_ = [("progress", PTR), ("cancel", PTR), ("pv", PTR)]


class _LoggerSetup(C.Structure):
	_fields_ = [("sink", PTR), ("context", PTR), ("level", C.c_uint8), ("flags", C.c_uint8)]


class _LanguageEntry(C.Structure):
	_fields_ = [("key", C.c_uint32), ("id", C.c_int), ("name", C.c_char_p)]


class _LanguageList(C.Structure):
	_fields_ = [("length", C.c_uint32), ("pointer", C.POINTER(_LanguageEntry))]


class _FullParams(C.Structure):
	_fields_ = [
		("strategy", C.c_int),
		("cpuThreads", C.c_int),
		("n_max_text_ctx", C.c_int),
		("offset_ms", C.c_int),
		("duration_ms", C.c_int),
		("flags", C.c_uint32),
		("language", C.c_uint32),
		("thold_pt", C.c_float),
		("thold_ptsum", C.c_float),
		("max_len", C.c_int),
		("max_tokens", C.c_int),
		("greedy_n_past", C.c_int),
		("beam_n_past", C.c_int),
		("beam_width", C.c_int),
		("beam_n_best", C.c_int),
		("audio_ctx", C.c_int),
		("prompt_tokens", PTR),
		("prompt_n_tokens", C.c_int),
		("new_segment_callback", PTR),
		("new_segment_user_data", PTR),
		("encoder_begin_callback", PTR),
		("encoder_begin_user_data", PTR),
	]


class _ProgressSink(C.Structure):
	_fields_ = [("pfn", PTR), ("pv", PTR)]


class _TranscribeLength(C.Structure):
	_fields_ = [("countSegments", C.c_uint32), ("countTokens", C.c_uint32)]


class _Segment(C.Structure):
	_fields_ = [
		("text", C.c_char_p),
		("begin", C.c_uint64),
		("end", C.c_uint64),
		("firstToken", C.c_uint32),
		("countTokens", C.c_uint32),
	]


_LOG_SINK = C.WINFUNCTYPE(None, PTR, C.c_uint8, C.c_char_p)
_LOAD_PROGRESS = C.WINFUNCTYPE(HRESULT, C.c_double, PTR)
_RUN_PROGRESS = C.WINFUNCTYPE(HRESULT, C.c_double, PTR, PTR)
_LIST_ADAPTERS = C.WINFUNCTYPE(None, C.c_wchar_p, PTR)
_NEW_SEGMENT = C.CFUNCTYPE(HRESULT, PTR, C.c_uint32, PTR)
_ENCODER_BEGIN = C.CFUNCTYPE(HRESULT, PTR, PTR)


def language_code(key):
	"""把 DLL 的語言鍵值（例如 0x687A）還原成代碼（例如 zh）。"""
	return key.to_bytes(4, "little").rstrip(b"\0").decode("ascii")


class Engine:
	def __init__(self, dll_path, on_log=None):
		self._on_log = on_log
		self._last_error = ""
		self._model = PTR()
		self._media = PTR()
		self._setup = None
		self._loaded = None
		self._used = False
		try:
			self._dll = C.WinDLL(str(dll_path))
		except OSError as error:
			raise EngineError("無法載入 Whisper.dll", detail=str(error)) from error
		for name in ("setupLogger", "loadModel", "initMediaFoundation", "getSupportedLanguages", "listGPUs"):
			getattr(self._dll, name).restype = HRESULT
		# DLL 會一直保留這個函式指標，所以必須存成屬性，避免被回收
		self._log_sink = _LOG_SINK(self._receive_log)
		self._check(self._dll.setupLogger(C.byref(_LoggerSetup(C.cast(self._log_sink, PTR), None, 3, 0))), "設定記錄")

	def _receive_log(self, _context, level, message):
		text = (message or b"").decode("utf-8", "replace").strip()
		if level == 0:
			self._last_error = text
		if self._on_log:
			self._on_log(level, text)

	def _check(self, hr, action):
		if hr >= 0:
			return
		code = hr & 0xFFFFFFFF
		reason = _ERRORS.get(code) or C.FormatError(hr).strip() or "未知錯誤"
		detail, self._last_error = self._last_error, ""
		raise EngineError(f"{action}失敗：{reason}（0x{code:08X}）", code, detail)

	def languages(self):
		"""回傳 [(代碼, 英文名稱)]。"""
		found = _LanguageList()
		self._check(self._dll.getSupportedLanguages(C.byref(found)), "取得語言清單")
		return [
			(language_code(found.pointer[i].key), found.pointer[i].name.decode("utf-8"))
			for i in range(found.length)
		]

	def adapters(self):
		"""回傳引擎認得的顯示卡名稱。"""
		names = []
		callback = _LIST_ADAPTERS(lambda name, _pv: names.append(name))
		self._check(self._dll.listGPUs(callback, None), "取得顯示卡清單")
		return names

	def load_model(self, path, adapter=None, flags=0, on_progress=None):
		"""載入模型；設定沒變時沿用已載入的模型。"""
		wanted = (str(path), adapter, flags)
		if self._model and self._loaded == wanted:
			return
		self.unload_model()
		self._setup = wanted

		def progress(value, _pv):
			if on_progress:
				on_progress(min(max(value, 0.0), 1.0))
			return S_OK

		callback = _LOAD_PROGRESS(progress)
		callbacks = _LoadCallbacks(C.cast(callback, PTR), None, None)
		setup = _ModelSetup(1, flags, adapter)
		self._check(
			self._dll.loadModel(C.c_wchar_p(str(path)), C.byref(setup), C.byref(callbacks), C.byref(self._model)),
			"載入模型",
		)
		self._loaded = wanted
		self._used = False

	def unload_model(self):
		release(self._model)
		self._loaded = None

	def transcribe(self, path, language="zh", translate=False, on_progress=None, on_segments=None, should_stop=None):
		"""辨識一個檔案。should_stop 回傳 True 時停止，並保留已辨識的部分。"""
		if not self._setup:
			raise EngineError("尚未載入模型")
		if not Path(path).is_file():
			raise EngineError("找不到檔案")
		# DLL 的缺陷：模型用過一次後會留下上次的狀態，使後面檔案的辨識結果變差甚至錯亂，
		# 實測只有重新載入模型能避免（約 0.6 秒）
		# 上次重新載入失敗時也再試一次，這樣才會回報真正的原因
		if self._used or not self._model:
			self.unload_model()
			self.load_model(*self._setup)
		reader, context = PTR(), PTR()
		stopped = False
		callback_error = []

		def guarded(action):
			"""ctypes 會吞掉回呼函式裡的例外，所以先記下來，結束後再拋出。"""
			try:
				action()
			except Exception as error:
				callback_error.append(error)

		def progress(value, _context, _pv):
			if on_progress:
				guarded(lambda: on_progress(min(max(value, 0.0), 1.0)))
			return S_OK

		def new_segments(callback_context, count, _pv):
			if on_segments:
				guarded(lambda: on_segments(self._segments(PTR(callback_context))[-count:]))
			return S_OK

		def encoder_begin(_context, _pv):
			nonlocal stopped
			if callback_error:
				return S_FALSE
			if should_stop and should_stop():
				stopped = True
				return S_FALSE
			return S_OK

		progress_callback = _RUN_PROGRESS(progress)
		segment_callback = _NEW_SEGMENT(new_segments)
		encoder_callback = _ENCODER_BEGIN(encoder_begin)
		try:
			self._open(path, reader)
			self._check(method(self._model, 3, HRESULT, C.POINTER(PTR))(C.byref(context)), "準備辨識")
			params = _FullParams()
			get_defaults = method(context, 9, HRESULT, C.c_int, C.POINTER(_FullParams))
			self._check(get_defaults(0, C.byref(params)), "準備辨識")
			params.language = self._dll.findLanguageKeyA(language.encode("ascii")) & 0xFFFFFFFF
			if params.language == 0xFFFFFFFF:
				raise EngineError(f"不支援的語言：{language}")
			params.flags &= ~(_FLAG_PRINT_REALTIME | _FLAG_TRANSLATE)
			if translate:
				params.flags |= _FLAG_TRANSLATE
			params.new_segment_callback = C.cast(segment_callback, PTR)
			params.encoder_begin_callback = C.cast(encoder_callback, PTR)
			sink = _ProgressSink(C.cast(progress_callback, PTR), None)
			self._used = True
			run = method(context, 4, HRESULT, C.POINTER(_FullParams), C.POINTER(_ProgressSink), PTR)
			self._check(run(C.byref(params), C.byref(sink), reader), "辨識")
			if callback_error:
				raise callback_error[0]
			return Transcript(self._segments(context), self._duration(reader), stopped)
		finally:
			release(context)
			release(reader)

	def _open(self, path, reader):
		if not self._media:
			self._check(self._dll.initMediaFoundation(C.byref(self._media)), "啟動 Windows 影音元件")
		open_file = method(self._media, 4, HRESULT, C.c_wchar_p, C.c_bool, C.POINTER(PTR))
		self._check(open_file(str(path), False, C.byref(reader)), "開啟檔案")

	def _duration(self, reader):
		ticks = C.c_int64()
		self._check(method(reader, 3, HRESULT, C.POINTER(C.c_int64))(C.byref(ticks)), "讀取長度")
		return ticks.value / TICKS_PER_SECOND

	def _segments(self, context):
		result = PTR()
		get_results = method(context, 6, HRESULT, C.c_uint32, C.POINTER(PTR))
		self._check(get_results(_RESULT_TIMESTAMPS, C.byref(result)), "取得結果")
		try:
			length = _TranscribeLength()
			get_size = method(result, 3, HRESULT, C.POINTER(_TranscribeLength))
			self._check(get_size(C.byref(length)), "取得結果")
			items = method(result, 4, C.POINTER(_Segment))()
			return [
				Segment(items[i].begin, items[i].end, (items[i].text or b"").decode("utf-8", "replace"))
				for i in range(length.countSegments)
			]
		finally:
			release(result)

	def close(self):
		self.unload_model()
		self._setup = None
		release(self._media)
