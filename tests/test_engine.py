"""使用真正的 Whisper.dll、模型和顯示卡。"""
import shutil
import tempfile
import unittest
from pathlib import Path

from voice_to_text import batch, cli, graphics, paths
from voice_to_text.engine import Engine, EngineError


@unittest.skipUnless(paths.DEFAULT_MODEL.exists() and paths.DLL_PATH.exists(), "沒有引擎或模型")
class EngineTest(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.engine = Engine(paths.DLL_PATH)
		cls.engine.load_model(paths.DEFAULT_MODEL, graphics.best_gpu(graphics.list_gpus()).name)

	@classmethod
	def tearDownClass(cls):
		cls.engine.close()

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name) / "中文 資料夾"
		self.folder.mkdir()

	def test_bad_file_between_good_files(self):
		good = self.folder / "第 1 個.wav"
		shutil.copy(paths.BENCHMARK_AUDIO, good)
		bad = self.folder / "壞掉.mp3"
		bad.write_bytes(b"not audio" * 100)
		last = self.folder / "第 3 個.wav"
		shutil.copy(paths.BENCHMARK_AUDIO, last)
		outcomes = batch.run(self.engine, batch.plan([good, bad, last], "srt"), "srt")
		self.assertEqual([o.status for o in outcomes], [batch.DONE, batch.FAILED, batch.DONE])
		self.assertIn("開啟檔案失敗", outcomes[1].message)
		self.assertIn("台北", outcomes[2].output.read_text("utf-8-sig"))

	def test_stop_then_run_again(self):
		seen = []
		partial = self.engine.transcribe(paths.BENCHMARK_AUDIO, on_segments=seen.extend, should_stop=lambda: bool(seen))
		self.assertTrue(partial.stopped)
		self.assertTrue(partial.segments)
		self.assertLess(partial.segments[-1].end / 1e7, partial.duration - 5)  # 後面還沒辨識
		self.assertFalse(self.engine.transcribe(paths.BENCHMARK_AUDIO).stopped)

	def test_reload_failure_reports_the_reason_every_time(self):
		self.engine.transcribe(paths.BENCHMARK_AUDIO, should_stop=lambda: True)
		setup = self.engine._setup
		self.engine._setup = (str(self.folder / "missing.bin"), *setup[1:])
		try:
			for _ in range(2):
				with self.assertRaisesRegex(EngineError, "載入模型失敗"):
					self.engine.transcribe(paths.BENCHMARK_AUDIO)
		finally:
			self.engine.load_model(*setup)

	def test_benchmark_can_be_stopped(self):
		self.assertIsNone(cli.measure_speed(self.engine, lambda: True))

	def test_translate_to_english(self):
		text = "".join(s.text for s in self.engine.transcribe(paths.BENCHMARK_AUDIO, translate=True).segments)
		self.assertTrue(text.isascii(), text)

	def test_errors(self):
		with self.assertRaisesRegex(EngineError, "找不到檔案"):
			self.engine.transcribe(self.folder / "沒有.wav")
		with self.assertRaisesRegex(EngineError, "不支援的語言"):
			self.engine.transcribe(paths.BENCHMARK_AUDIO, language="xx")

	def test_callback_error_is_reported(self):
		def fail(_value):
			raise RuntimeError("回呼錯誤")

		with self.assertRaisesRegex(RuntimeError, "回呼錯誤"):
			self.engine.transcribe(paths.BENCHMARK_AUDIO, on_progress=fail)


if __name__ == "__main__":
	unittest.main()
