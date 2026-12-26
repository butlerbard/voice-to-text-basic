"""分享用的 zip 不能含有個人檔案。"""
import tempfile
import unittest
import zipfile
from pathlib import Path

import build


class ShareTest(unittest.TestCase):
	def test_share_excludes_personal_files(self):
		with tempfile.TemporaryDirectory() as folder:
			target = Path(folder) / build.NAME
			personal = ("settings.json", "主題圖片/角色.png", "ggml-medium.bin", "錄音.txt")
			for name in (*build.SHARED, *personal):
				path = target / name
				if name in ("_internal", "licenses"):
					path = path / "a.txt"
				path.parent.mkdir(parents=True, exist_ok=True)
				path.write_bytes(b"x")
			output = Path(folder) / "share.zip"
			build.share(target, output)
			with zipfile.ZipFile(output) as archive:
				names = archive.namelist()
		self.assertEqual(len(names), len(build.SHARED))
		for name in personal:
			self.assertNotIn(f"{build.NAME}/{name}", names)


if __name__ == "__main__":
	unittest.main()
