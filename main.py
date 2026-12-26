"""程式進入點：不帶參數時開啟畫面，帶參數時使用命令列。"""
import sys


def main():
	if len(sys.argv) > 1:
		from voice_to_text.cli import main as run
	else:
		from voice_to_text.gui import main as run
	return run()


if __name__ == "__main__":
	sys.exit(main())
