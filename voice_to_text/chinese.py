"""簡體轉台灣繁體。

直接整篇轉換會改壞原本正確的繁體字（例如「里長」變成「裡長」），
所以只轉換確定含有簡體字的內容。
"""
from dataclasses import replace
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _load():
	import opencc

	dictionary = Path(opencc.__file__).parent / "dictionary" / "STCharacters.txt"
	simplified = set()
	for line in dictionary.read_text(encoding="utf-8").splitlines():
		source, _, targets = line.partition("\t")
		# 候選字包含自己的（后、里、台、几）在繁體也是正確的字，不能拿來判斷
		if len(source) == 1 and targets and source not in targets.split():
			simplified.add(source)
	# 「只」等字在繁體很常用，字典卻沒有把自己列為候選字時，用 Big5 常用字排除
	simplified = {c for c in simplified if not _is_common_traditional(c)}
	return opencc.OpenCC("s2twp"), frozenset(simplified)


def _is_common_traditional(char):
	"""Big5 的常用字區（0xA440～0xC67E）是教育部常用字，不能視為簡體字。"""
	try:
		code = char.encode("big5")
	except UnicodeEncodeError:
		return False
	return len(code) == 2 and 0xA440 <= int.from_bytes(code, "big") <= 0xC67E


def has_simplified(text):
	return any(char in _load()[1] for char in text)


def to_traditional(text):
	"""一律轉換；「臺」改用日常較通行的「台」。"""
	return _load()[0].convert(text).replace("臺", "台")


def convert_segments(segments):
	"""只轉換簡體的分段；若超過一半的分段是簡體，則視為整篇簡體，全部轉換。"""
	flags = [has_simplified(segment.text) for segment in segments]
	convert_all = sum(flags) * 2 > len(flags)
	return [
		replace(segment, text=to_traditional(segment.text)) if flag or convert_all else segment
		for segment, flag in zip(segments, flags)
	]
