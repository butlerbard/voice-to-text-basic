"""把 README.md 整理成容易閱讀的文字。只支援 README 用到的語法：標題、清單、粗體、程式碼和連結。"""
import re

MODEL_PAGE = "https://huggingface.co/ggerganov/whisper.cpp/tree/main"

_INLINE = re.compile(r"\*\*(?P<bold>.+?)\*\*|`(?P<code>[^`]+)`|\[(?P<label>[^\]]+)\]\((?P<url>[^)]+)\)")


def _inline(text):
	pieces, position = [], 0
	for match in _INLINE.finditer(text):
		pieces.append((text[position:match.start()], "", ""))
		if match["bold"]:
			pieces.append((match["bold"], "bold", ""))
		elif match["code"]:
			pieces.append((match["code"], "code", ""))
		else:
			pieces.append((match["label"], "link", match["url"]))
		position = match.end()
	pieces.append((text[position:], "", ""))
	return [piece for piece in pieces if piece[0]]


def parse(markdown):
	"""回傳 [(文字, 樣式, 網址)]；樣式為空白、title、heading、bold、code 或 link。"""
	pieces, in_code = [], False
	for line in markdown.splitlines():
		if line.startswith("```"):
			in_code = not in_code
			continue
		if in_code:
			pieces.append((f"{line}\n", "code", ""))
			continue
		heading = re.match(r"(#+) +(.+)", line)
		if heading:
			pieces.append((f"{heading[2]}\n", "title" if len(heading[1]) == 1 else "heading", ""))
			continue
		pieces += _inline(re.sub(r"^(\s*)- ", r"\1• ", line))
		pieces.append(("\n", "", ""))
	return pieces
