"""命令列操作，也用來做自動測試。"""
import argparse
import sys
import time

from . import batch, formats, paths, settings, syscheck
from .engine import Engine, EngineError


def build_parser():
	parser = argparse.ArgumentParser(prog="main.py", description="語音轉文字")
	parser.add_argument("files", nargs="*", help="音檔或影片")
	parser.add_argument("--format", choices=formats.FORMATS, default="txt", help="輸出格式")
	parser.add_argument("--language", default="zh", help="語言代碼，預設 zh")
	parser.add_argument("--translate", action="store_true", help="翻譯成英文")
	parser.add_argument("--no-traditional", action="store_true", help="不自動轉成繁體")
	parser.add_argument("--output", help="輸出資料夾，預設與原檔相同")
	parser.add_argument("--exists", choices=("overwrite", "skip", "cancel"), default="cancel", help="輸出檔已存在時的處理方式")
	parser.add_argument("--model", default=str(paths.DEFAULT_MODEL), help="模型檔")
	parser.add_argument("--adapter", help="顯示卡名稱，預設自動選擇")
	parser.add_argument("--check", action="store_true", help="只檢查這台電腦")
	parser.add_argument("--benchmark", action="store_true", help="執行效能測試")
	parser.add_argument("--log", help="把畫面訊息寫到檔案")
	return parser


def measure_speed(engine, should_stop=None):
	"""回傳每秒音檔所需的辨識秒數，中途停止時為 None；模型必須先載入。"""
	started = time.perf_counter()
	transcript = engine.transcribe(paths.BENCHMARK_AUDIO, should_stop=should_stop)
	return None if transcript.stopped else (time.perf_counter() - started) / transcript.duration


def main(argv=None):
	options = build_parser().parse_args(argv)
	if options.log:
		sys.stdout = sys.stderr = open(options.log, "w", encoding="utf-8", buffering=1)
	elif sys.stdout:
		sys.stdout.reconfigure(encoding="utf-8")

	report = syscheck.run(paths.DLL_PATH, options.model, options.adapter)
	print(f"電腦檢查：{report.summary}")
	for level, message in report.problems:
		print(f"  [{syscheck.TITLES[level]}] {message}")
	if report.level == syscheck.BLOCKED:
		return 2
	if options.check:
		return 0
	if options.adapter and report.gpu.name != options.adapter:
		print(f"找不到顯示卡：{options.adapter}")
		return 2

	jobs = batch.plan(options.files, options.format, options.output)
	if not jobs and not options.benchmark:
		print("請指定要辨識的檔案")
		return 2
	existing = batch.conflicts(jobs)
	if existing and options.exists == "cancel":
		print("以下輸出檔已存在，請用 --exists 指定 overwrite 或 skip：")
		for job in existing:
			print(f"  {job.output}")
		return 2

	try:
		engine = Engine(paths.DLL_PATH)
	except EngineError as error:
		print(error)
		return 1
	try:
		engine.load_model(options.model, report.gpu.name if report.gpu else None)
		if options.benchmark:
			ratio = measure_speed(engine)
			print(f"效能測試：{syscheck.describe_speed(ratio)}")
			saved = settings.load(paths.SETTINGS_PATH)
			saved.update(benchmark_key=syscheck.benchmark_key(report.gpu, options.model), benchmark_ratio=ratio)
			settings.save(paths.SETTINGS_PATH, saved)

		def show(event, index, data):
			if event == "start":
				print(f"[{index + 1}/{len(jobs)}] {data.source.name}")
			elif event == "finish":
				detail = "：".join(str(part) for part in (data.status, data.message or data.output) if part)
				print(f"[{index + 1}/{len(jobs)}] {detail}")

		outcomes = batch.run(
			engine,
			jobs,
			options.format,
			options.language,
			options.translate,
			not options.no_traditional,
			options.exists == "overwrite",
			on_event=show,
		)
	except EngineError as error:
		print(error)
		return 1
	finally:
		engine.close()
	if outcomes:
		print(f"結果：{batch.summarize(outcomes)}")
	return 1 if any(outcome.status == batch.FAILED for outcome in outcomes) else 0
