"""一次處理多個檔案：決定輸出檔名、逐一辨識、存檔。"""
import os
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import chinese, formats
from .engine import EngineError

DONE, FAILED, SKIPPED, PARTIAL, CANCELLED = "完成", "失敗", "略過", "未完成", "未處理"


@dataclass(frozen=True)
class Job:
	source: Path
	output: Path


@dataclass
class Outcome:
	job: Job
	status: str
	message: str = ""
	output: Path = None
	duration: float = 0.0


def _key(path):
	"""Windows 檔名不分大小寫。"""
	return os.path.normcase(os.path.abspath(path))


def plan(sources, kind, folder=None):
	"""決定每個檔案的輸出位置；重複的來源只處理一次，會撞名的改用完整檔名。"""
	extension = formats.FORMATS[kind][1]
	unique = list({_key(source): Path(os.path.abspath(source)) for source in sources}.values())

	def target(source, name):
		return (Path(os.path.abspath(folder)) if folder else source.parent) / f"{name}{extension}"

	short = {source: target(source, source.stem) for source in unique}
	counts = Counter(_key(path) for path in short.values())
	inputs = {_key(source) for source in unique}
	jobs, used = [], set()
	# 先保留不會撞名的檔名，撞名的才加上原副檔名或編號
	for source in unique:
		key = _key(short[source])
		if counts[key] == 1 and key not in inputs:
			used.add(key)
	for source in unique:
		output = short[source]
		if counts[_key(output)] > 1 or _key(output) in inputs:
			output, number = target(source, source.name), 2
			while _key(output) in used or _key(output) in inputs:
				output = target(source, f"{source.name} ({number})")
				number += 1
			used.add(_key(output))
		jobs.append(Job(source, output))
	return jobs


def conflicts(jobs):
	"""已經存在的輸出檔。"""
	return [job for job in jobs if job.output.exists()]


def write_file(path, data):
	"""先寫到暫存檔再取代，失敗時不會毀掉舊檔。"""
	path.parent.mkdir(parents=True, exist_ok=True)
	handle, temporary = tempfile.mkstemp(prefix=".whisper-", suffix=".tmp", dir=path.parent)
	try:
		with os.fdopen(handle, "wb") as file:
			file.write(data)
		os.replace(temporary, path)
	except BaseException:
		Path(temporary).unlink(missing_ok=True)
		raise


def _partial_path(path):
	"""未完成的結果另存新檔，不覆蓋任何既有檔案。"""
	candidate, number = path.with_name(f"{path.stem}（未完成）{path.suffix}"), 2
	while candidate.exists():
		candidate = path.with_name(f"{path.stem}（未完成 {number}）{path.suffix}")
		number += 1
	return candidate


def run(engine, jobs, kind, language="zh", translate=False, traditional=True, overwrite=False, should_stop=None, on_event=None):
	"""依序處理，回傳每個檔案的結果。

	on_event(名稱, 第幾個, 資料)：start、progress（0～1）、segments（分段清單）、finish（Outcome）。
	"""
	should_stop = should_stop or (lambda: False)
	emit = on_event or (lambda *_: None)
	convert = traditional and language == "zh" and not translate
	outcomes = []

	def process(index, job):
		if should_stop():
			return Outcome(job, CANCELLED)
		if job.output.exists() and not overwrite:
			return Outcome(job, SKIPPED, "輸出檔已存在")
		emit("start", index, job)

		def show(segments):
			emit("segments", index, chinese.convert_segments(segments) if convert else segments)

		transcript = engine.transcribe(
			job.source,
			language,
			translate,
			on_progress=lambda value: emit("progress", index, value),
			on_segments=show,
			should_stop=should_stop,
		)
		segments = chinese.convert_segments(transcript.segments) if convert else transcript.segments
		if transcript.stopped and not segments:
			return Outcome(job, CANCELLED, "停止時還沒有辨識出文字")
		output = _partial_path(job.output) if transcript.stopped else job.output
		write_file(output, formats.render(segments, kind))
		status = PARTIAL if transcript.stopped else DONE
		message = "" if segments else "沒有辨識出任何文字"
		return Outcome(job, status, message, output, transcript.duration)

	for index, job in enumerate(jobs):
		try:
			outcome = process(index, job)
		except EngineError as error:
			outcome = Outcome(job, FAILED, str(error))
		except OSError as error:
			outcome = Outcome(job, FAILED, f"無法存檔：{error.strerror or error}")
		except Exception as error:
			outcome = Outcome(job, FAILED, f"程式錯誤：{error!r}")
		outcomes.append(outcome)
		emit("finish", index, outcome)
	return outcomes


def summarize(outcomes):
	counts = Counter(outcome.status for outcome in outcomes)
	return "、".join(f"{status} {counts[status]} 個" for status in (DONE, PARTIAL, FAILED, SKIPPED, CANCELLED) if counts[status])
