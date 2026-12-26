"""基本操作畫面。"""
import ctypes
import os
import queue
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import batch, engine, formats, guide, languages, paths, settings, syscheck
from .worker import Worker

MEDIA_TYPES = [
	("音檔與影片", "*.wav *.wave *.mp3 *.m4a *.aac *.wma *.flac *.mp4 *.mpeg4 *.m4v *.mov *.mkv *.avi *.wmv"),
	("所有檔案", "*.*"),
]
LEVEL_COLORS = {syscheck.OK: "#1b7f3b", syscheck.WARNING: "#a65f00", syscheck.BLOCKED: "#b3261e"}
WAVE_OPTIONS = {"自動": 0, "Wave32": engine.WAVE32, "Wave64": engine.WAVE64}
RESHAPED_OPTIONS = {"自動": 0, "不使用": engine.NO_RESHAPED, "使用": engine.USE_RESHAPED}
AUTO_ADAPTER = "自動選擇"
POLL_MS = 80
FAMILY = "Microsoft JhengHei UI"


def center(window, parent=None, size=None):
	"""把視窗放在 parent 的正中央（沒有 parent 時為螢幕），但不超出螢幕。"""
	window.update_idletasks()
	width, height = size or (window.winfo_reqwidth(), window.winfo_reqheight())
	if parent:
		left, top = parent.winfo_x(), parent.winfo_y()  # 含標題列的位置，與 geometry 的基準相同
		wide, tall = parent.winfo_width(), parent.winfo_height()
	else:
		left, top, wide, tall = 0, 0, window.winfo_screenwidth(), window.winfo_screenheight() - 80  # 扣掉標題列和工作列
	# 使用多個螢幕時，範圍是所有螢幕
	low_x, low_y = window.winfo_vrootx(), window.winfo_vrooty()
	x = max(low_x, min(left + (wide - width) // 2, low_x + window.winfo_vrootwidth() - width))
	y = max(low_y, min(top + (tall - height) // 2, low_y + window.winfo_vrootheight() - height - 80))
	window.geometry(f"{width}x{height}+{x}+{y}" if size else f"+{x}+{y}")


class App:
	def __init__(self, root, settings_path=paths.SETTINGS_PATH):
		self.root = root
		self.settings_path = settings_path
		self.values = settings.load(settings_path)
		self.worker = Worker(paths.DLL_PATH)
		self.report = syscheck.Report()
		self.files = []
		self.jobs = []
		self.busy = False
		self.closing = False
		self.log_lines = []
		self.log_box = None
		# 取得完整清單前只有已儲存的語言，這樣中途存檔也不會改掉它
		saved = self.values["language"]
		self.language_codes = {languages.NAMES.get(saved, saved): saved}
		self.wants_traditional = self.values["traditional"]

		root.title("語音轉文字 基本版")
		root.minsize(760, 600)
		root.protocol("WM_DELETE_WINDOW", self.close)
		self._build()
		root.update_idletasks()
		center(root, size=(max(760, root.winfo_reqwidth()), max(600, root.winfo_reqheight())))
		self.check_computer(first=True)
		root.after(POLL_MS, self._poll)

	# ---- 畫面 ----

	def _build(self):
		main = ttk.Frame(self.root, padding=12)
		main.pack(fill="both", expand=True)
		main.columnconfigure(0, weight=1)
		main.rowconfigure(1, weight=3)
		main.rowconfigure(5, weight=2)

		top = ttk.Frame(main)
		top.grid(row=0, sticky="ew", pady=(0, 8))
		top.columnconfigure(0, weight=1)
		self.check_label = ttk.Label(top)
		self.check_label.grid(row=0, column=0, sticky="w")
		self.check_button = ttk.Button(top, text="電腦檢查", command=self.show_report)
		self.check_button.grid(row=0, column=1, padx=4)
		self.benchmark_button = ttk.Button(top, text="效能測試", command=self.start_benchmark)
		self.benchmark_button.grid(row=0, column=2, padx=4)
		self.advanced_button = ttk.Button(top, text="進階設定", command=self.show_advanced)
		self.advanced_button.grid(row=0, column=3, padx=4)
		self.guide_button = ttk.Button(top, text="使用說明", command=self.show_guide)
		self.guide_button.grid(row=0, column=4, padx=(4, 0))

		table = ttk.Frame(main)
		table.grid(row=1, sticky="nsew")
		table.columnconfigure(0, weight=1)
		table.rowconfigure(0, weight=1)
		self.table = ttk.Treeview(table, columns=("status", "detail"), height=8)
		self.table.heading("#0", text="檔案", anchor="w")
		self.table.heading("status", text="狀態", anchor="w")
		self.table.heading("detail", text="說明", anchor="w")
		self.table.column("#0", width=260)
		self.table.column("status", width=90, stretch=False)
		self.table.column("detail", width=320)
		self.table.grid(row=0, column=0, sticky="nsew")
		scroll = ttk.Scrollbar(table, command=self.table.yview)
		scroll.grid(row=0, column=1, sticky="ns")
		self.table.configure(yscrollcommand=scroll.set)

		buttons = ttk.Frame(main)
		buttons.grid(row=2, sticky="w", pady=8)
		self.file_buttons = [
			ttk.Button(buttons, text="加入檔案…", command=self.choose_files),
			ttk.Button(buttons, text="移除選取", command=self.remove_selected),
			ttk.Button(buttons, text="全部清除", command=self.clear_files),
		]
		for button in self.file_buttons:
			button.pack(side="left", padx=(0, 6))

		self._build_options(main).grid(row=3, sticky="ew")

		action = ttk.Frame(main)
		action.grid(row=4, sticky="ew", pady=8)
		action.columnconfigure(0, weight=1)
		self.status = ttk.Label(action, text="請加入檔案")
		self.status.grid(row=0, column=0, sticky="w")
		self.open_button = ttk.Button(action, text="開啟輸出資料夾", command=self.open_folder, state="disabled")
		self.open_button.grid(row=0, column=1, padx=6)
		self.start_button = ttk.Button(action, text="開始", command=self.start_or_stop)
		self.start_button.grid(row=0, column=2)
		self.progress = ttk.Progressbar(action, maximum=1.0)
		self.progress.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0))

		self.preview = self._text_box(main)
		self.preview.master.grid(row=5, sticky="nsew")

	def _build_options(self, parent):
		box = ttk.LabelFrame(parent, text="設定", padding=8)
		box.columnconfigure(5, weight=1)
		ttk.Label(box, text="音檔語言").grid(row=0, column=0, sticky="w")
		self.language = ttk.Combobox(box, state="readonly", width=14, values=list(self.language_codes))
		self.language.current(0)
		self.language.grid(row=0, column=1, padx=(6, 16))
		self.language.bind("<<ComboboxSelected>>", lambda _event: self._refresh())
		ttk.Label(box, text="輸出格式").grid(row=0, column=2, sticky="w")
		names = [name for name, _ in formats.FORMATS.values()]
		self.format = ttk.Combobox(box, state="readonly", width=14, values=names)
		self.format.set(formats.FORMATS[self.values["format"]][0])
		self.format.grid(row=0, column=3, padx=(6, 16))
		self.traditional = tk.BooleanVar(value=self.wants_traditional)
		self.traditional_box = ttk.Checkbutton(box, text="自動轉成繁體", variable=self.traditional, command=self._choose_traditional)
		self.traditional_box.grid(row=0, column=4, padx=(0, 12))
		self.translate = tk.BooleanVar(value=self.values["translate"])
		self.translate_box = ttk.Checkbutton(box, text="翻譯成英文", variable=self.translate, command=self._refresh)
		self.translate_box.grid(row=0, column=5, sticky="w")

		ttk.Label(box, text="輸出位置").grid(row=1, column=0, sticky="w", pady=(8, 0))
		row = ttk.Frame(box)
		row.grid(row=1, column=1, columnspan=5, sticky="ew", padx=(6, 0), pady=(8, 0))
		row.columnconfigure(1, weight=1)
		self.same_folder = tk.BooleanVar(value=not self.values["output_folder"])
		self.same_folder_box = ttk.Checkbutton(row, text="與原檔相同", variable=self.same_folder, command=self._refresh)
		self.same_folder_box.grid(row=0, column=0, padx=(0, 8))
		self.folder = tk.StringVar(value=self.values["output_folder"])
		self.folder_entry = ttk.Entry(row, textvariable=self.folder)
		self.folder_entry.grid(row=0, column=1, sticky="ew")
		self.folder_button = ttk.Button(row, text="選擇…", command=self.choose_folder)
		self.folder_button.grid(row=0, column=2, padx=(6, 0))
		return box

	def _text_box(self, parent, **options):
		frame = ttk.Frame(parent)
		frame.columnconfigure(0, weight=1)
		frame.rowconfigure(0, weight=1)
		text = tk.Text(frame, height=8, wrap="word", state="disabled", font=(FAMILY, 10), **options)
		text.grid(row=0, column=0, sticky="nsew")
		scroll = ttk.Scrollbar(frame, command=text.yview)
		scroll.grid(row=0, column=1, sticky="ns")
		text.configure(yscrollcommand=scroll.set)
		return text

	@staticmethod
	def _append(text, content):
		text.configure(state="normal")
		text.insert("end", content)
		text.configure(state="disabled")
		text.see("end")

	@staticmethod
	def _enable(widget, enabled, normal="normal"):
		widget.configure(state=normal if enabled else "disabled")

	def _choose_traditional(self):
		self.wants_traditional = self.traditional.get()

	def _refresh(self):
		"""依目前狀態啟用或停用按鈕。"""
		idle = not self.busy
		usable = self.report.level != syscheck.BLOCKED
		for widget in (*self.file_buttons, self.translate_box, self.same_folder_box, self.check_button, self.advanced_button):
			self._enable(widget, idle)
		for widget in (self.language, self.format):
			self._enable(widget, idle, "readonly")
		# 用不到時清掉勾選，避免誤會；可以使用時恢復使用者原本的選擇
		convertible = self.language_codes[self.language.get()] == "zh" and not self.translate.get()
		self.traditional.set(convertible and self.wants_traditional)
		self._enable(self.traditional_box, idle and convertible)
		self._enable(self.folder_entry, idle and not self.same_folder.get())
		self._enable(self.folder_button, idle and not self.same_folder.get())
		self._enable(self.benchmark_button, idle and usable)
		if idle:
			self.start_button.configure(text="開始")
			self._enable(self.start_button, usable and bool(self.files))

	# ---- 檔案 ----

	def choose_files(self):
		self.add_files(filedialog.askopenfilenames(parent=self.root, title="選擇音檔或影片", filetypes=MEDIA_TYPES))

	def add_files(self, names):
		known = {os.path.normcase(path) for path in self.files}
		for name in names:
			path = Path(os.path.abspath(name))
			if os.path.normcase(path) not in known:
				known.add(os.path.normcase(path))
				self.files.append(path)
				self.table.insert("", "end", iid=str(path), text=path.name, values=("等待中", str(path.parent)))
		if self.files:
			self.status.configure(text=f"共 {len(self.files)} 個檔案")
		self._refresh()

	def remove_selected(self):
		for item in self.table.selection():
			self.files.remove(Path(item))
			self.table.delete(item)
		self.status.configure(text=f"共 {len(self.files)} 個檔案" if self.files else "請加入檔案")
		self._refresh()

	def clear_files(self):
		self.table.selection_set(self.table.get_children())
		self.remove_selected()

	def choose_folder(self):
		folder = filedialog.askdirectory(parent=self.root, title="選擇輸出資料夾")
		if folder:
			self.folder.set(os.path.normpath(folder))

	def open_folder(self):
		os.startfile(self.last_folder)

	# ---- 電腦檢查與效能測試 ----

	@property
	def model(self):
		return Path(self.values["model"] or paths.DEFAULT_MODEL)

	@property
	def adapter(self):
		return self.report.gpu.name if self.report.gpu else None

	def check_computer(self, first=False):
		self.report = syscheck.run(paths.DLL_PATH, self.model, self.values["adapter"] or None)
		self.check_label.configure(text=f"電腦檢查：{self.report.summary}", foreground=LEVEL_COLORS[self.report.level])
		if self.report.level != syscheck.BLOCKED and len(self.language_codes) == 1:
			self.worker.list_languages()
		self._refresh()
		if first and self.report.level != syscheck.OK:
			self.root.after(200, self.show_report)

	def speed_text(self):
		if not self.values["benchmark_key"]:
			return "尚未執行效能測試。"
		if self.values["benchmark_key"] != syscheck.benchmark_key(self.report.gpu, self.model):
			return "顯示卡或模型已改變，請重新執行效能測試。"
		return syscheck.describe_speed(self.values["benchmark_ratio"])

	def show_report(self):
		lines = [self.report.summary, ""]
		lines += [f"• {message}" for _, message in self.report.problems] or ["所有項目都正常。"]
		lines += ["", self.speed_text()]
		show = {
			syscheck.OK: messagebox.showinfo,
			syscheck.WARNING: messagebox.showwarning,
			syscheck.BLOCKED: messagebox.showerror,
		}[self.report.level]
		show("電腦檢查", "\n".join(lines), parent=self.root)

	def start_benchmark(self):
		self._set_busy("準備效能測試…")
		self._enable(self.start_button, False)
		self.worker.benchmark(self.model, self.adapter, self.values["gpu_flags"])

	# ---- 進階設定 ----

	def show_advanced(self):
		window = tk.Toplevel(self.root)
		window.withdraw()  # 排好位置才顯示，避免閃動
		window.title("進階設定")
		window.transient(self.root)
		box = ttk.Frame(window, padding=12)
		box.pack(fill="both", expand=True)
		box.columnconfigure(1, weight=1)
		flags = self.values["gpu_flags"]

		def choice(row, label, options, current):
			ttk.Label(box, text=label).grid(row=row, column=0, sticky="w", pady=4)
			widget = ttk.Combobox(box, state="readonly", values=list(options), width=44)
			widget.set(current)
			widget.grid(row=row, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=4)
			return widget

		def current(options):
			return next((name for name, value in options.items() if value and flags & value), "自動")

		ttk.Label(box, text="模型檔").grid(row=0, column=0, sticky="w", pady=4)
		model = tk.StringVar(value=str(self.model))
		ttk.Entry(box, textvariable=model, width=48).grid(row=0, column=1, sticky="ew", padx=8)

		def browse():
			name = filedialog.askopenfilename(parent=window, title="選擇模型檔", filetypes=[("GGML 模型", "*.bin")])
			if name:
				model.set(os.path.normpath(name))

		ttk.Button(box, text="選擇…", command=browse).grid(row=0, column=2)
		names = [AUTO_ADAPTER] + [gpu.name for gpu in self.report.gpus if gpu.supported]
		saved = self.values["adapter"]
		adapter = choice(1, "顯示卡", names, saved if saved in names else AUTO_ADAPTER)
		wave = choice(2, "運算寬度", WAVE_OPTIONS, current(WAVE_OPTIONS))
		reshaped = choice(3, "矩陣重排", RESHAPED_OPTIONS, current(RESHAPED_OPTIONS))
		ttk.Label(box, text="運算寬度和矩陣重排一般使用「自動」即可。").grid(row=4, column=0, columnspan=3, sticky="w", pady=4)

		def apply():
			path = Path(model.get().strip() or paths.DEFAULT_MODEL)
			self.values["model"] = "" if path == paths.DEFAULT_MODEL else str(path)
			self.values["adapter"] = "" if adapter.get() == AUTO_ADAPTER else adapter.get()
			self.values["gpu_flags"] = WAVE_OPTIONS[wave.get()] | RESHAPED_OPTIONS[reshaped.get()]
			self.save_settings()
			window.destroy()
			self.check_computer(first=True)

		row = ttk.Frame(box)
		row.grid(row=5, column=0, columnspan=3, sticky="e", pady=(8, 0))
		ttk.Button(row, text="除錯訊息", command=lambda: (window.destroy(), self.show_log())).pack(side="left", padx=4)
		ttk.Button(row, text="確定", command=apply).pack(side="left", padx=4)
		ttk.Button(row, text="取消", command=window.destroy).pack(side="left")
		center(window, self.root)
		window.deiconify()
		window.grab_set()
		return window

	def show_log(self):
		window = tk.Toplevel(self.root)
		window.title("除錯訊息")
		center(window, self.root, (760, 360))
		self.log_box = self._text_box(window)
		self.log_box.master.pack(fill="both", expand=True)
		self._append(self.log_box, "".join(self.log_lines))

		def close():
			self.log_box = None
			window.destroy()

		window.protocol("WM_DELETE_WINDOW", close)

	# ---- 使用說明 ----

	def show_guide(self):
		try:
			pieces = guide.parse(paths.README_PATH.read_text(encoding="utf-8-sig"))
		except OSError as error:
			messagebox.showerror("使用說明", f"無法開啟 README.md：{error.strerror or error}", parent=self.root)
			return None
		window = tk.Toplevel(self.root)
		window.withdraw()
		window.title("使用說明")
		window.transient(self.root)
		row = ttk.Frame(window, padding=8)
		row.pack(side="bottom", fill="x")
		for text, command in (("關閉", window.destroy), ("開啟模型下載頁", lambda: webbrowser.open(guide.MODEL_PAGE))):
			ttk.Button(row, text=text, command=command).pack(side="right", padx=(8, 0))
		box = self._text_box(window, padx=10, pady=6, spacing1=3)
		box.master.pack(fill="both", expand=True)
		box.tag_configure("title", font=(FAMILY, 16, "bold"))
		box.tag_configure("heading", font=(FAMILY, 13, "bold"))
		box.tag_configure("bold", font=(FAMILY, 10, "bold"))
		box.tag_configure("code", background="#e9eef1")
		box.tag_configure("link", foreground="#1f78ae", underline=True)
		box.tag_bind("link", "<Enter>", lambda _event: box.configure(cursor="hand2"))
		box.tag_bind("link", "<Leave>", lambda _event: box.configure(cursor=""))
		box.configure(state="normal")
		for number, (text, style, url) in enumerate(pieces):
			tags = [style] if style else []
			if url.startswith("https://"):
				tags.append(f"link{number}")
				box.tag_bind(tags[-1], "<Button-1>", lambda _event, url=url: webbrowser.open(url))
			box.insert("end", text, tags)
		box.configure(state="disabled")
		window.bind("<Escape>", lambda _event: window.destroy())
		center(window, self.root, (760, 600))
		window.deiconify()
		return window

	# ---- 辨識 ----

	def read_options(self):
		"""把畫面上的選擇寫回設定。"""
		kinds = {name: kind for kind, (name, _) in formats.FORMATS.items()}
		self.values.update(
			language=self.language_codes[self.language.get()],
			format=kinds[self.format.get()],
			translate=self.translate.get(),
			traditional=self.wants_traditional,
			output_folder="" if self.same_folder.get() else self.folder.get().strip(),
		)

	def save_settings(self):
		self.read_options()
		settings.save(self.settings_path, self.values)

	def start_or_stop(self):
		if self.busy:
			self.worker.stop()
			self.start_button.configure(text="停止中…", state="disabled")
			self.status.configure(text="停止中，會先完成目前這一小段…")
			return
		if not self.same_folder.get() and not self.folder.get().strip():
			messagebox.showwarning("輸出位置", "請選擇輸出資料夾", parent=self.root)
			return
		self.save_settings()
		kind = self.values["format"]
		jobs = batch.plan(self.files, kind, self.values["output_folder"] or None)
		overwrite = False
		existing = batch.conflicts(jobs)
		if existing:
			names = "\n".join(job.output.name for job in existing[:10])
			more = f"\n…等共 {len(existing)} 個" if len(existing) > 10 else ""
			overwrite = messagebox.askyesnocancel(
				"輸出檔已存在",
				f"以下檔案已存在：\n\n{names}{more}\n\n「是」：全部覆寫\n「否」：略過這些檔案\n「取消」：先不開始",
				parent=self.root,
			)
			if overwrite is None:
				return
		self.jobs = jobs
		for job in jobs:
			self._set_row(job, "等待中", "")
		self.preview.configure(state="normal")
		self.preview.delete("1.0", "end")
		self.preview.configure(state="disabled")
		self._set_busy("準備中…")
		self.start_button.configure(text="停止")
		self.worker.transcribe(
			self.model,
			self.adapter,
			self.values["gpu_flags"],
			jobs,
			kind=kind,
			language=self.values["language"],
			translate=self.values["translate"],
			traditional=self.values["traditional"],
			overwrite=overwrite,
		)

	def _set_busy(self, text):
		self.busy = True
		self.progress.configure(value=0)
		self.status.configure(text=text)
		self._refresh()

	def _set_row(self, job, status, detail):
		self.table.item(str(job.source), values=(status, detail))

	# ---- 背景執行緒的訊息 ----

	def _poll(self):
		if self.closing:
			if self.worker.close(timeout=0):
				self.root.destroy()
				return
		else:
			while True:
				try:
					name, data = self.worker.events.get_nowait()
				except queue.Empty:
					break
				getattr(self, f"_on_{name}")(data)
		self.root.after(POLL_MS, self._poll)

	def _on_languages(self, entries):
		pairs = languages.labels(entries)
		self.language_codes = {label: code for code, label in pairs}
		self.language.configure(values=[label for _, label in pairs])
		self.language.set(next((label for code, label in pairs if code == self.values["language"]), "中文"))
		self._refresh()

	def _on_status(self, text):
		self.status.configure(text=text)

	def _on_loading(self, value):
		self.progress.configure(value=value)

	def _on_log(self, entry):
		level, text = entry
		line = f"[{ {0: '錯誤', 1: '警告', 2: '資訊'}.get(level, '除錯') }] {text}\n"
		self.log_lines = (self.log_lines + [line])[-1000:]
		if self.log_box:
			self._append(self.log_box, line)

	def _on_start(self, event):
		index, job = event
		self._set_row(job, "處理中", "")
		self.table.see(str(job.source))
		self.progress.configure(value=0)
		self.status.configure(text=f"第 {index + 1} / {len(self.jobs)} 個：{job.source.name}")
		self._append(self.preview, f"── {job.source.name} ──\n")

	def _on_progress(self, event):
		index, value = event
		self.progress.configure(value=value)
		self._set_row(self.jobs[index], f"{value:.0%}", "")

	def _on_segments(self, event):
		self._append(self.preview, "".join(f"{segment.text.strip()}\n" for segment in event[1]))

	def _on_finish(self, event):
		_, outcome = event
		self._set_row(outcome.job, outcome.status, outcome.message or outcome.output or "")

	def _on_finished(self, outcomes):
		self.status.configure(text=f"結束：{batch.summarize(outcomes)}")
		self.progress.configure(value=1.0 if any(o.status == batch.DONE for o in outcomes) else 0)
		saved = [outcome.output for outcome in outcomes if outcome.output]
		if saved:
			self.last_folder = saved[-1].parent
			self.open_button.configure(state="normal")

	def _on_benchmark(self, ratio):
		self.values["benchmark_ratio"] = ratio
		self.values["benchmark_key"] = syscheck.benchmark_key(self.report.gpu, self.model)
		self.save_settings()
		self.progress.configure(value=1.0)
		self.status.configure(text=syscheck.describe_speed(ratio))

	def _on_error(self, message):
		self.status.configure(text="發生錯誤")
		self.progress.configure(value=0)
		messagebox.showerror("發生錯誤", message, parent=self.root)

	def _on_idle(self, _data):
		self.busy = False
		self._refresh()

	def close(self):
		if self.closing:
			return
		if self.busy and not messagebox.askyesno("確認關閉", "正在處理中，確定要停止並關閉嗎？", parent=self.root):
			return
		self.save_settings()
		self.closing = True
		self.status.configure(text="正在關閉…")
		self.worker.close(timeout=0)


def main():
	ctypes.windll.shcore.SetProcessDpiAwareness(1)
	root = tk.Tk()
	App(root)
	root.mainloop()
	return 0
