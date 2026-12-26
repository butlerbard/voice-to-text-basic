"""在背景執行緒操作引擎，讓畫面不會凍結。

引擎的所有呼叫都在同一個執行緒；結果放進 events，由畫面定時取出。
"""
import queue
import threading

from . import batch, cli
from .engine import Engine, EngineError


class Worker:
	def __init__(self, dll_path):
		self._dll_path = dll_path
		self._tasks = queue.Queue()
		self._stop = threading.Event()
		self._engine = None
		self.events = queue.Queue()  # (名稱, 資料)
		self._thread = threading.Thread(target=self._loop, daemon=True)
		self._thread.start()

	def _emit(self, name, data=None):
		self.events.put((name, data))

	def _loop(self):
		while True:
			task = self._tasks.get()
			if task is None:
				break
			try:
				task()
			except EngineError as error:
				self._emit("error", f"{error}\n{error.detail}".strip())
			except Exception as error:
				self._emit("error", f"程式錯誤：{error!r}")
			finally:
				self._emit("idle")
		if self._engine:
			self._engine.close()

	def _get_engine(self):
		if not self._engine:
			self._engine = Engine(self._dll_path, on_log=lambda level, text: self._emit("log", (level, text)))
		return self._engine

	def _load(self, model, adapter, flags):
		self._emit("status", "載入模型中…")
		self._get_engine().load_model(model, adapter, flags, lambda value: self._emit("loading", value))

	def list_languages(self):
		self._tasks.put(lambda: self._emit("languages", self._get_engine().languages()))

	def transcribe(self, model, adapter, flags, jobs, **options):
		self._stop.clear()

		def task():
			self._load(model, adapter, flags)
			outcomes = batch.run(
				self._engine,
				jobs,
				should_stop=self._stop.is_set,
				on_event=lambda name, index, data: self._emit(name, (index, data)),
				**options,
			)
			self._emit("finished", outcomes)

		self._tasks.put(task)

	def benchmark(self, model, adapter, flags):
		self._stop.clear()

		def task():
			self._load(model, adapter, flags)
			self._emit("status", "效能測試中，請稍候…")
			ratio = cli.measure_speed(self._engine, self._stop.is_set)
			if ratio is not None:
				self._emit("benchmark", ratio)

		self._tasks.put(task)

	def stop(self):
		self._stop.set()

	def close(self, timeout=None):
		"""要求停止並等待執行緒結束；回傳是否已結束。"""
		self._stop.set()
		self._tasks.put(None)
		self._thread.join(timeout)
		return not self._thread.is_alive()
