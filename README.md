# 語音轉文字 基本版

把音檔或影片轉成文字的 Windows 工具，簡單的中文介面，適合直接使用，也適合當作客製化的起點。在自己的電腦上執行，不會上傳檔案。

語音辨識使用 [Const-me/Whisper](https://github.com/Const-me/Whisper) 的 `Whisper.dll`。本專案是非官方的中文介面，與原作者無關。

## 功能

- 一次處理多個音檔或影片
- 輸出純文字、含時間的文字、SRT 字幕或 WebVTT 字幕
- 中文自動轉成台灣繁體
- 可將其他語言的聲音翻譯成英文（只能翻成英文）
- 啟動時檢查電腦能否使用，並可測試速度

## 電腦需求

- 64 位元的 Windows 10 或 11（不支援 Mac）
- 支援 Direct3D 11 的顯示卡，建議使用獨立顯示卡
- 支援 AVX 和 F16C 的處理器
- 記憶體建議 8 GB 以上

程式啟動時會自動檢查，並說明無法使用或可能不順的原因。想知道這台電腦的速度，請按「效能測試」。

## 開始使用

一般使用者照以下步驟即可，不需要安裝 Python。

1. 在 GitHub 專案頁面的「Releases」下載 `voice-to-text-basic.zip`，解壓縮整個資料夾。
2. 開啟[模型下載頁](https://huggingface.co/ggerganov/whisper.cpp/tree/main)，下載 `ggml-medium.bin`（約 1.5 GB），這是建議使用的模型。
3. 把模型放到解壓縮後的資料夾，與 `Whisper.dll` 放在一起。
4. 雙擊「語音轉文字.exe」。

模型檔很大，所以沒有附在程式裡，**沒有模型就無法使用**。

- 模型放在其他位置，或使用其他模型時，請到「進階設定」選擇模型檔。
- 電腦較慢時，可改用較小的 `ggml-small.bin`，但準確度較低。

## 使用方式

1. 按「加入檔案…」，可一次選多個音檔或影片。
2. 在「音檔語言」選擇**音檔裡說的語言**，不是要翻譯成的語言。
3. 按「開始」。文字檔預設存在原檔的資料夾。

「自動轉成繁體」只在音檔語言是中文，而且沒有選「翻譯成英文」時可以使用。

## 常見問題

- **雙擊後完全沒有反應**：確認是 64 位元 Windows，且整個資料夾都有複製，不能只複製 exe。
- **Windows 顯示「已保護您的電腦」**：這是因為程式沒有數位簽章，按「其他資訊」→「仍要執行」。
- **提示缺少影音元件**：到 Windows「設定 → 選用功能」安裝「媒體功能套件」後重新開機。
- **檔案無法讀取**：先轉成 .mp3、.wav 或 .mp4 再試。
- **中途按「停止」**：已辨識的文字會另存成檔名含「（未完成）」的檔案。

## 引擎來源與授權

本專案的程式碼採 MIT 授權，見 `LICENSE`。以下元件屬於各自的作者，授權全文在 `licenses` 資料夾：

- `Whisper.dll` 1.12.0：Copyright © const.me, 2022-2023，採 MPL-2.0 授權，未經修改。原始碼可從 [Const-me/Whisper](https://github.com/Const-me/Whisper) 取得。
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp)：`Whisper.dll` 使用其程式碼，採 MIT 授權。
- [LZ4](https://github.com/lz4/lz4)：`Whisper.dll` 使用其程式碼，採 BSD 授權。
- [opencc-python](https://github.com/yichen0831/opencc-python)：簡體轉繁體，採 Apache 2.0 授權。
- [Python](https://www.python.org/) 和 [Tcl/Tk](https://www.tcl-lang.org/)：打包後的程式內含這兩者，分別採 PSF 和 BSD 類型的授權。

## 給開發者

這段給想修改程式的人看，只是要使用的話不需要。

從 GitHub 下載的原始碼沒有 exe，要用 Python 執行。先安裝 64 位元的 Python 3.14，把模型放到專案資料夾，再執行：

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install opencc-python-reimplemented pyinstaller
.venv\Scripts\python.exe main.py
```

前兩行準備環境和套件，只需執行一次；最後一行開啟程式。

執行測試：

```
.venv\Scripts\python.exe -m unittest
```

打包成可直接雙擊的程式，完成後在 `dist\語音轉文字`：

```
.venv\Scripts\python.exe build.py
```

加上 `--share` 會另外產生可以分享的 zip，不含模型和個人設定。

### 客製化時要改哪裡

- `voice_to_text/gui.py`：畫面和操作。只想換介面時，改這個檔案就好。
- `voice_to_text/formats.py`：輸出格式。
- `voice_to_text/chinese.py`：簡體轉繁體的規則。
- `voice_to_text/batch.py`：多檔處理、檔名和存檔。
- `voice_to_text/engine.py`：呼叫 `Whisper.dll`。要換辨識引擎時才需要改。
- `voice_to_text/settings.py`：設定項目和預設值。

本版本功能已固定，不再新增功能。
