"""語言的中文名稱；沒有列出的使用引擎提供的英文名稱。"""

NAMES = {
	"zh": "中文", "en": "英文", "ja": "日文", "ko": "韓文", "vi": "越南文", "th": "泰文",
	"id": "印尼文", "ms": "馬來文", "tl": "菲律賓文", "my": "緬甸文", "km": "高棉文", "lo": "寮文",
	"fr": "法文", "de": "德文", "es": "西班牙文", "pt": "葡萄牙文", "it": "義大利文", "nl": "荷蘭文",
	"ru": "俄文", "uk": "烏克蘭文", "pl": "波蘭文", "tr": "土耳其文", "ar": "阿拉伯文", "hi": "印地文",
	"sv": "瑞典文", "da": "丹麥文", "no": "挪威文", "fi": "芬蘭文", "cs": "捷克文", "el": "希臘文",
	"hu": "匈牙利文", "he": "希伯來文", "iw": "希伯來文", "la": "拉丁文", "mn": "蒙古文", "bo": "藏文",
}


def labels(entries):
	"""回傳 [(代碼, 顯示名稱)]，有中文名稱的依上表順序排在前面。"""
	order = {code: index for index, code in enumerate(NAMES)}
	ranked = sorted(entries, key=lambda entry: (order.get(entry[0], len(order)), entry[1]))
	return [(code, NAMES.get(code, name.title())) for code, name in ranked]
