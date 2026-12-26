"""用真正的視窗和引擎測試畫面操作；視窗不會顯示在螢幕上。"""
import gc
import shutil
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from voice_to_text import batch, gui, guide, paths, syscheck


@unittest.skipUnless(paths.DEFAULT_MODEL.exists() and paths.DLL_PATH.exists(), "沒有引擎或模型")
class GuiTest(unittest.TestCase):
	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)
		self.boxes = mock.patch.multiple(
			gui.messagebox,
			showinfo=mock.DEFAULT,
			showwarning=mock.DEFAULT,
			showerror=mock.DEFAULT,
			askyesno=mock.DEFAULT,
			askyesnocancel=mock.DEFAULT,
		)
		self.dialogs = self.boxes.start()
		self.addCleanup(self.boxes.stop)

	def open(self):
		self.root = tk.Tk()
		self.root.withdraw()
		self.app = gui.App(self.root, self.folder / "settings.json")
		self.addCleanup(self.shut)
		self.longest_pause = 0

	def shut(self):
		self.dialogs["askyesno"].return_value = True
		self.app.close()
		self.wait(lambda: not self.alive(), 60)
		# 視窗物件必須在主執行緒回收，否則下一個測試的背景執行緒可能觸發回收而使 Tcl 中止程式
		self.app = self.root = None
		gc.collect()

	def alive(self):
		try:
			return bool(self.root and self.root.winfo_exists())
		except tk.TclError:
			return False

	def wait(self, condition, seconds=90):
		limit = time.monotonic() + seconds
		while not condition():
			self.assertLess(time.monotonic(), limit, "等待逾時")
			started = time.monotonic()
			self.root.update()
			self.longest_pause = max(getattr(self, "longest_pause", 0), time.monotonic() - started)
			time.sleep(0.01)

	def add(self, *names):
		files = [self.folder / name for name in names]
		for path in files:
			if "壞" in path.name:
				path.write_bytes(b"bad" * 100)
			else:
				shutil.copy(paths.BENCHMARK_AUDIO, path)
		self.app.add_files(files)

	def status(self, name):
		return self.app.table.item(str(self.folder / name), "values")[0]

	def test_batch_then_conflict_then_stop(self):
		self.open()
		self.wait(lambda: len(self.app.language_codes) > 50)
		self.assertEqual(str(self.app.start_button["state"]), "disabled")
		self.add("一.wav", "壞.wav", "三.wav")
		self.longest_pause = 0
		self.app.start_or_stop()
		self.assertTrue(self.app.busy)
		self.assertEqual(str(self.app.file_buttons[0]["state"]), "disabled")
		self.wait(lambda: not self.app.busy)
		self.assertEqual([self.status(n) for n in ("一.wav", "壞.wav", "三.wav")], [batch.DONE, batch.FAILED, batch.DONE])
		self.assertIn("台北", (self.folder / "一.txt").read_text("utf-8-sig"))
		self.assertIn("台北", self.app.preview.get("1.0", "end"))
		self.assertLess(self.longest_pause, 0.5, "畫面凍結")

		self.dialogs["askyesnocancel"].return_value = None
		self.app.start_or_stop()
		self.assertFalse(self.app.busy)

		self.dialogs["askyesnocancel"].return_value = False
		self.app.start_or_stop()
		self.wait(lambda: not self.app.busy)
		self.assertEqual(self.status("一.wav"), batch.SKIPPED)

		self.dialogs["askyesnocancel"].return_value = True
		self.app.start_or_stop()
		self.app.start_or_stop()
		self.wait(lambda: not self.app.busy)
		self.assertEqual(self.status("三.wav"), batch.CANCELLED)
		self.assertEqual(str(self.app.start_button["text"]), "開始")

	def test_benchmark_is_remembered(self):
		self.open()
		self.app.start_benchmark()
		self.wait(lambda: not self.app.busy and self.app.values["benchmark_ratio"])
		self.assertIn("1 小時的音檔", self.app.speed_text())
		self.app.values["model"] = str(self.folder / "other.bin")
		self.assertIn("請重新執行", self.app.speed_text())

	def test_close_while_busy_asks_first(self):
		self.open()
		self.add("一.wav")
		self.app.start_or_stop()
		self.dialogs["askyesno"].return_value = False
		self.app.close()
		self.assertFalse(self.app.closing)
		self.dialogs["askyesno"].return_value = True
		self.app.close()
		self.wait(lambda: not self.alive())

	def test_blocked_computer_cannot_start(self):
		report = syscheck.Report([(syscheck.BLOCKED, "找不到模型檔")])
		with mock.patch.object(gui.syscheck, "run", return_value=report):
			self.open()
			self.add("一.wav")
			self.wait(lambda: self.dialogs["showerror"].called)
		self.assertIn("找不到模型檔", self.dialogs["showerror"].call_args.args[1])
		self.assertEqual(str(self.app.start_button["state"]), "disabled")

	def test_options_are_saved(self):
		self.open()
		self.wait(lambda: len(self.app.language_codes) > 50)
		self.app.language.set("日文")
		self.app.format.set("SRT 字幕")
		self.app.save_settings()
		window = self.app.show_advanced()
		window.destroy()
		values = gui.settings.load(self.folder / "settings.json")
		self.assertEqual((values["language"], values["format"]), ("ja", "srt"))

	def press(self, window, text, number=0):
		"""按下視窗中第幾個寫著 text 的按鈕。"""
		found, queue = [], [window]
		while queue:
			widget = queue.pop(0)
			queue += widget.winfo_children()
			if widget.winfo_class() == "TButton" and str(widget["text"]) == text:
				found.append(widget)
		found[number].invoke()

	def test_traditional_is_unchecked_while_locked(self):
		self.open()
		self.wait(lambda: len(self.app.language_codes) > 50)

		def shown():
			return self.app.traditional.get(), str(self.app.traditional_box["state"])

		def choose(language):
			self.app.language.set(language)
			self.app.language.event_generate("<<ComboboxSelected>>")
			self.root.update()

		self.assertEqual(shown(), (True, "normal"))
		choose("英文")
		self.assertEqual(shown(), (False, "disabled"))
		self.app.save_settings()
		self.assertTrue(gui.settings.load(self.folder / "settings.json")["traditional"])  # 保留使用者的選擇
		choose("中文")
		self.assertEqual(shown(), (True, "normal"))
		self.app.translate_box.invoke()
		self.assertEqual(shown(), (False, "disabled"))
		self.app.translate_box.invoke()
		self.assertEqual(shown(), (True, "normal"))
		self.app.traditional_box.invoke()
		choose("英文")
		choose("中文")
		self.assertEqual(shown(), (False, "normal"))  # 自己取消勾選的，不會被改回來

	def test_language_survives_missing_model(self):
		path = self.folder / "settings.json"
		gui.settings.save(path, {**gui.settings.DEFAULTS, "language": "en", "model": str(self.folder / "missing.bin")})
		self.open()
		self.assertEqual(self.app.report.level, syscheck.BLOCKED)
		self.assertEqual(self.app.language.get(), "英文")
		self.app.save_settings()
		self.assertEqual(gui.settings.load(path)["language"], "en")

		window = self.app.show_advanced()
		model = next(w for w in window.winfo_children()[0].winfo_children() if w.winfo_class() == "TEntry")
		model.delete(0, "end")
		model.insert(0, str(paths.DEFAULT_MODEL))
		self.press(window, "確定")
		self.wait(lambda: len(self.app.language_codes) > 50, 20)
		self.assertEqual(self.app.language.get(), "英文")

	def test_guide_shows_readme(self):
		self.open()
		window = self.app.show_guide()
		box = next(w for frame in window.winfo_children() for w in frame.winfo_children() if w.winfo_class() == "Text")
		text = box.get("1.0", "end")
		self.assertIn("ggml-medium.bin", text)
		for mark in ("**", "`", "](", "\n#"):
			self.assertNotIn(mark, text)
		with mock.patch.object(gui.webbrowser, "open") as browse:
			self.press(window, "開啟模型下載頁")
		browse.assert_called_once_with(guide.MODEL_PAGE)
		self.assertIn(guide.MODEL_PAGE, paths.README_PATH.read_text("utf-8"))
		self.press(window, "關閉")
		with mock.patch.object(gui.paths, "README_PATH", self.folder / "missing.md"):
			self.assertIsNone(self.app.show_guide())
		self.assertIn("無法開啟", self.dialogs["showerror"].call_args.args[1])

	def test_windows_open_in_the_center(self):
		self.open()
		self.root.attributes("-alpha", 0)
		self.root.deiconify()
		self.root.geometry("+300+60")
		self.root.update()

		def middle(window):
			window.update()
			return window.winfo_rootx() + window.winfo_width() / 2, window.winfo_rooty() + window.winfo_height() / 2

		settings_window = self.app.show_advanced()
		self.app.show_log()
		log_window = self.root.winfo_children()[-1]
		for window in (settings_window, log_window):
			for actual, wanted in zip(middle(window), middle(self.root)):
				self.assertAlmostEqual(actual, wanted, delta=3)
		log_window.destroy()
		settings_window.destroy()


if __name__ == "__main__":
	unittest.main()
