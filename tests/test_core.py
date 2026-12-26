"""不需要顯示卡和模型的快速測試。"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from voice_to_text import batch, chinese, formats, graphics, settings, syscheck
from voice_to_text.engine import EngineError, Segment, Transcript

SEGMENTS = [Segment(0, 30_000_000, " 你好"), Segment(36_610_000_000, 36_621_239_999, "再見")]


class FakeEngine:
	"""依檔名決定結果的假引擎。"""

	def __init__(self):
		self.calls = []

	def transcribe(self, path, language, translate, on_progress, on_segments, should_stop):
		self.calls.append(path.name)
		if "bad" in path.name:
			raise EngineError("檔案已損壞")
		if "crash" in path.name:
			raise ValueError("意外")
		on_progress(0.5)
		on_segments(SEGMENTS[:1])
		return Transcript([Segment(0, 1, "这个软件")] if "simp" in path.name else SEGMENTS, 5.0, should_stop())


class TemporaryFolder(unittest.TestCase):
	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)

	def touch(self, *names):
		paths = [self.folder / name for name in names]
		for path in paths:
			path.write_bytes(b"x")
		return paths


class FormatTest(unittest.TestCase):
	def text(self, kind):
		data = formats.render(SEGMENTS, kind)
		self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
		return data.decode("utf-8-sig")

	def test_txt(self):
		self.assertEqual(self.text("txt"), "你好\r\n再見\r\n")

	def test_txt_time(self):
		self.assertEqual(
			self.text("txt-time"),
			"[00:00:00.000 --> 00:00:03.000]  你好\r\n[01:01:01.000 --> 01:01:02.123]  再見\r\n",
		)

	def test_srt(self):
		self.assertEqual(
			self.text("srt"),
			"1\r\n00:00:00,000 --> 00:00:03,000\r\n你好\r\n\r\n2\r\n01:01:01,000 --> 01:01:02,123\r\n再見\r\n\r\n",
		)

	def test_vtt(self):
		self.assertEqual(
			self.text("vtt"),
			"WEBVTT\r\n\r\n00:00:00.000 --> 00:00:03.000\r\n你好\r\n\r\n01:01:01.000 --> 01:01:02.123\r\n再見\r\n\r\n",
		)


class ChineseTest(unittest.TestCase):
	def convert(self, *texts):
		return [s.text for s in chinese.convert_segments([Segment(1, 2, text) for text in texts])]

	def test_simplified_uses_taiwan_terms(self):
		self.assertEqual(self.convert("这个软件的鼠标和视频信息"), ["這個軟體的滑鼠和影片資訊"])
		self.assertEqual(self.convert("我们在台湾"), ["我們在台灣"])

	def test_traditional_is_untouched(self):
		texts = ["里長說皇后只剩一隻台灣黑熊", "你聽,山峰上的床壞了", "乾杯,幹部,發現頭髮"]
		self.assertEqual(self.convert(*texts), texts)

	def test_only_simplified_segment_changes(self):
		self.assertEqual(self.convert("里長好", "皇后好", "这样"), ["里長好", "皇后好", "這樣"])

	def test_mostly_simplified_converts_all(self):
		self.assertEqual(self.convert("这样", "说话", "房间里面", "里面"), ["這樣", "說話", "房間裡面", "裡面"])

	def test_times_are_kept(self):
		self.assertEqual(chinese.convert_segments([Segment(5, 9, "说")]), [Segment(5, 9, "說")])


class PlanTest(TemporaryFolder):
	def names(self, *sources, kind="txt", folder=None):
		return [job.output.name for job in batch.plan([self.folder / s for s in sources], kind, folder)]

	def test_simple(self):
		self.assertEqual(self.names("a.mp3", "b.c.mov", kind="srt"), ["a.srt", "b.c.srt"])

	def test_collision_ignores_case(self):
		self.assertEqual(self.names("a.mp3", "A.mov", "b.wav"), ["a.mp3.txt", "A.mov.txt", "b.txt"])

	def test_collision_across_folders(self):
		self.assertEqual(self.names("x/a.mp3", "y/a.mp3", folder=self.folder), ["a.mp3.txt", "a.mp3 (2).txt"])

	def test_collision_with_plain_name(self):
		outputs = self.names("a.mp3", "a.mov", "a.mp3.wav")
		self.assertEqual(len({name.lower() for name in outputs}), 3)

	def test_duplicate_source(self):
		self.assertEqual(self.names("a.mp3", "A.MP3"), ["A.txt"])

	def test_never_overwrites_a_source(self):
		self.assertEqual(self.names("a.txt"), ["a.txt.txt"])


class BatchTest(TemporaryFolder):
	def run_batch(self, *names, **options):
		self.engine = FakeEngine()
		self.events = []
		jobs = batch.plan(self.touch(*names), "txt")
		return batch.run(self.engine, jobs, "txt", on_event=lambda *event: self.events.append(event), **options)

	def test_failure_does_not_stop_others(self):
		outcomes = self.run_batch("1.wav", "bad.wav", "crash.wav", "4.wav")
		self.assertEqual([o.status for o in outcomes], [batch.DONE, batch.FAILED, batch.FAILED, batch.DONE])
		self.assertEqual(outcomes[1].message, "檔案已損壞")
		self.assertTrue((self.folder / "4.txt").exists())
		self.assertFalse((self.folder / "bad.txt").exists())

	def test_existing_file_is_skipped(self):
		(self.folder / "1.txt").write_text("old")
		self.assertEqual(self.run_batch("1.wav")[0].status, batch.SKIPPED)
		self.assertEqual((self.folder / "1.txt").read_text(), "old")
		self.assertEqual(self.engine.calls, [])

	def test_existing_file_is_overwritten(self):
		(self.folder / "1.txt").write_text("old")
		self.assertEqual(self.run_batch("1.wav", overwrite=True)[0].status, batch.DONE)
		self.assertEqual((self.folder / "1.txt").read_text("utf-8-sig"), "你好\n再見\n")

	def test_stop_keeps_partial_result_without_touching_old_file(self):
		(self.folder / "1.txt").write_text("old")
		answers = iter([False, True, True])
		outcomes = self.run_batch("1.wav", "2.wav", overwrite=True, should_stop=lambda: next(answers))
		self.assertEqual([o.status for o in outcomes], [batch.PARTIAL, batch.CANCELLED])
		self.assertEqual((self.folder / "1.txt").read_text(), "old")
		self.assertTrue((self.folder / "1（未完成）.txt").exists())

	def test_traditional_option(self):
		self.run_batch("simp.wav")
		self.assertEqual((self.folder / "simp.txt").read_text("utf-8-sig"), "這個軟體\n")
		self.run_batch("simp.wav", overwrite=True, traditional=False)
		self.assertEqual((self.folder / "simp.txt").read_text("utf-8-sig"), "这个软件\n")
		self.run_batch("simp.wav", overwrite=True, language="ja")
		self.assertEqual((self.folder / "simp.txt").read_text("utf-8-sig"), "这个软件\n")

	def test_failed_write_keeps_old_file_and_no_leftovers(self):
		target = self.folder / "old.txt"
		target.write_text("old")
		with mock.patch("os.replace", side_effect=PermissionError(13, "拒絕存取")):
			with self.assertRaises(PermissionError):
				batch.write_file(target, b"new")
		self.assertEqual([p.name for p in self.folder.iterdir()], ["old.txt"])
		self.assertEqual(target.read_text(), "old")


class SettingsTest(TemporaryFolder):
	def test_round_trip(self):
		path = self.folder / "settings.json"
		self.assertTrue(settings.save(path, {**settings.DEFAULTS, "format": "srt"}))
		self.assertEqual(settings.load(path)["format"], "srt")

	def test_bad_content_uses_defaults(self):
		path = self.folder / "settings.json"
		for content in ("{", "[]", '{"format": "exe", "translate": "yes", "gpu_flags": true}'):
			path.write_text(content)
			self.assertEqual(settings.load(path), settings.DEFAULTS)


GOOD_GPU = graphics.Gpu("好卡", 8 * syscheck.GB, True, False)


class SystemCheckTest(TemporaryFolder):
	def check(self, gpus=(GOOD_GPU,), features=(39, 40), memory=16 * syscheck.GB, broken=(), model=b"lmgg" + bytes(60), dll=True):
		dll_path, model_path = self.folder / "Whisper.dll", self.folder / "model.bin"
		if dll:
			dll_path.write_bytes(b"")
		if model is not None:
			model_path.write_bytes(model)
		gpu_source = {"side_effect": gpus} if isinstance(gpus, Exception) else {"return_value": list(gpus)}
		with (
			mock.patch.object(graphics, "list_gpus", **gpu_source),
			mock.patch.object(syscheck, "_processor_feature", lambda number: number in features),
			mock.patch.object(syscheck, "_system_memory", return_value=memory),
			mock.patch.object(syscheck, "_can_load", lambda name: Path(name).name not in broken),
		):
			return syscheck.run(dll_path, model_path)

	def assert_problem(self, report, level, text):
		self.assertEqual(report.level, level)
		self.assertIn(text, " ".join(message for _, message in report.problems))

	def test_good(self):
		report = self.check()
		self.assertEqual((report.level, report.problems), (syscheck.OK, []))
		self.assertIn("好卡", report.summary)

	def test_blocked(self):
		old_gpu = graphics.Gpu("舊卡", syscheck.GB, False, False)
		cases = [
			({"dll": False}, "找不到 Whisper.dll"),
			({"broken": ("Whisper.dll",)}, "無法載入 Whisper.dll"),
			({"model": None}, "找不到模型檔"),
			({"model": b"<html>" + bytes(60)}, "不是可用的模型檔"),
			({"model": b""}, "不是可用的模型檔"),
			({"features": ()}, "AVX"),
			({"gpus": ()}, "Direct3D 11"),
			({"gpus": (old_gpu,)}, "Direct3D 11"),
			({"broken": ("mfplat.dll",)}, "媒體功能套件"),
		]
		for options, text in cases:
			with self.subTest(text):
				for name in ("Whisper.dll", "model.bin"):
					(self.folder / name).unlink(missing_ok=True)
				self.assert_problem(self.check(**options), syscheck.BLOCKED, text)

	def test_warning(self):
		cases = [
			({"gpus": (graphics.Gpu("內建", 0, True, True),)}, "內建顯示卡"),
			({"gpus": (graphics.Gpu("小卡", syscheck.GB // 2, True, False),)}, "顯示卡記憶體只有 0.5 GB"),
			({"memory": 4 * syscheck.GB}, "系統記憶體只有 4.0 GB"),
			({"features": (39,)}, "F16C"),
		]
		for options, text in cases:
			with self.subTest(text):
				self.assert_problem(self.check(**options), syscheck.WARNING, text)

	def test_failed_check_does_not_block(self):
		self.assert_problem(self.check(gpus=OSError("壞了")), syscheck.WARNING, "無法判斷顯示卡")

	def test_prefers_discrete_gpu(self):
		shared = graphics.Gpu("內建", 16 * syscheck.GB, True, True)
		self.assertEqual(graphics.best_gpu([shared, GOOD_GPU]), GOOD_GPU)

	def test_speed_text(self):
		self.assertIn("約 8 分鐘", syscheck.describe_speed(0.135))
		self.assertIn("比播放還慢", syscheck.describe_speed(1.08))


if __name__ == "__main__":
	unittest.main()
