# VoiceInput v2.0

Windows 輕量級懸浮語音輸入工具（Python / Tkinter），結合 **Google Web STT 極速雲端辨識** 與 **本機 `faster-whisper` (int8) 自動備援**，提供 6 種膠囊配色主題、5 種即時發光音譜、Silero VAD 靜音自動停止、智慧標點潤飾、常用句與自訂字典。

---

## 截圖預覽

### 懸浮膠囊：6 種主題 (A–F) × 5 種發光音譜
![VoiceInput 膠囊主題與音譜預覽](docs/screenshots/capsule_themes.png)

### 設定中心：辨識引擎與 AI 潤飾
| 辨識引擎與備援鏈 | AI 潤飾與文字注入 |
| :---: | :---: |
| ![設定頁 - 辨識引擎](docs/screenshots/settings_engine.png) | ![設定頁 - AI 潤飾](docs/screenshots/settings_polish.png) |

---

## 功能特色

- **雙引擎自動備援**：預設使用 Google Web STT（3 秒嚴格超時），遇超時、斷線或未辨識到語音時自動切換至本機 `faster-whisper` (CPU `int8`) 離線推論。
- **Silero VAD 靜音偵測**：支援 `1.0s` / `1.5s` / `2.0s` 靜音自動停止錄音，亦可用於過濾 Whisper 靜音段落。
- **懸浮發光膠囊**：
  - **6 種配色主題（A–F）**：賽博深色玻璃、淺色簡約、深色專業儀表板、蘋果黑、蘋果白、奶茶色。
  - **5 種即時音譜**：01 Siri 光暈波、02 霓虹等化器、03 環形頻譜、04 粒子星塵、05 液態絲帶。
- **文字後處理與潤飾管線**：
  - **口語標點轉換**（句尾或獨立詞：「逗號」「句號」「問號」「驚嘆號」「冒號」「換行」）。
  - **自動標點升級**：依連接詞與疑問句型自動補逗號、句號、問號。
  - **句首贅字過濾**：僅移除句首「呃、那個、然後、就是」等贅字，保留句中語意。
  - **中英混用自動加半形空格**、清除中文單詞間多餘空白。
  - **輸出風格**：智慧潤飾、原始輸出、會議條列、商務信件格式。
  - **即時翻譯**（選用，預設翻成英文）。
- **字典、巨集與常用句**：
  - 自訂詞彙替換（如常見誤聽校正）。
  - 動態巨集（支援 `{{DATE}}`、`{{TIME}}`、`{{DATETIME}}`）。
  - 預設常用句快速輸入。
- **安全文字注入**：
  - 短句優先使用 Win32 `SendInput` UNICODE（不觸碰剪貼簿）。
  - 長句或多行文字使用剪貼簿貼上並自動還原原本剪貼簿內容。
- **單實例保護**：透過 Windows Mutex（`Local\VoiceInput_SingleInstance_Mutex`）防止重複開啟搶佔熱鍵與麥克風。

---

## 系統需求

- **作業系統**：Windows 10 / 11（64-bit）
- **麥克風**：任意系統可用輸入裝置
- **網路**：使用 Google Web STT 雲端辨識時需連網；純本機 Whisper 模式僅在首次下載模型與推論庫時需連網
- **原始碼執行額外需求**：Python 3.11（含 Tkinter、`pyaudio`、`numpy` 等；使用本機 Whisper 另需 `faster-whisper` / `onnxruntime` / `ctranslate2`）

---

## 安裝方式

### 方式一：下載已打包安裝檔（推薦）
前往 [GitHub Releases v2.0.0](https://github.com/he46571-pixel/VoiceInput/releases/tag/v2.0.0) 下載：

- **[`VoiceInputLite-Setup.exe`](https://github.com/he46571-pixel/VoiceInput/releases/download/v2.0.0/VoiceInputLite-Setup.exe)**（約 31.3 MB，輕量版免管理員安裝精靈）：
  - 解壓至 `%LOCALAPPDATA%\VoiceInputLite\`，冷啟動約 0.5 秒。
  - 不包含龐大的 ML 推論庫，體積輕量；首次需要離線或備援推論時，會自動從 PyPI 下載鎖定版本的 `faster-whisper` / `onnxruntime` / `ctranslate2` 等套件至 `%USERPROFILE%\Documents\VoiceTyper\runtime\`，並以 **SHA-256 雜湊驗證**與 Zip-Slip 路徑穿越防護。
- **[`VoiceInput-v2.0.0-full-win64.zip`](https://github.com/he46571-pixel/VoiceInput/releases/download/v2.0.0/VoiceInput-v2.0.0-full-win64.zip)**（約 106.4 MB，完整內建版免安裝壓縮包）：已內建 `faster-whisper` / `onnxruntime` / `ctranslate2` 推論庫。

> [!IMPORTANT]
> **`VoiceInput-v2.0.0-full-win64.zip` 使用重點（必看）**
> 1. **請務必「完整解壓縮」**：解壓後會得到 `VoiceInput\` 資料夾（內含 `VoiceInput.exe` 與 `_internal\`），**請勿直接在壓縮軟體內雙擊執行**。
> 2. **保留資料夾結構**：`VoiceInput.exe` 與 `_internal\` **必須放在同一層**，切勿單獨拖曳或搬移 `VoiceInput.exe`。
> 3. **建議存放位置**：解壓至一般可寫入目錄（例如 `D:\Tools\VoiceInput\`），對 `VoiceInput.exe` 右鍵建立桌面捷徑（不要只複製 exe）。
> 4. **啟動與熱鍵**：雙擊 `VoiceInput\VoiceInput.exe` 啟動後，按 **`F9`** 即可開始／停止錄音。
> 5. **首次離線使用**：完整版免下載 runtime，但首次啟用本機 Whisper 時會自動下載模型權重至 `%USERPROFILE%\Documents\VoiceTyper\models\`。
> 6. **與 Lite 版互斥**：兩者共用單實例保護，請擇一開啟即可。

可自行使用 PyInstaller 搭配專案內 `.spec` 檔打包：
- `VoiceInput.spec`：完整內建版
- `VoiceInputLite.spec`：輕量版主程式（`--onedir`）
- `VoiceInputLiteSetup.spec`：輕量版安裝精靈

### 方式二：從原始碼執行
```powershell
# 1. 取得原始碼
git clone https://github.com/he46571-pixel/VoiceInput.git
cd VoiceInput

# 2. 建立並啟用虛擬環境（建議 Python 3.11）
python -m venv .venv
.\.venv\Scripts\activate

# 3. 安裝依賴（核心 GUI 與音訊）
pip install pyaudio numpy Pillow

# 若需本機離線辨識與 Silero VAD，請再安裝：
pip install faster-whisper onnxruntime

# 4. 啟動程式
python voice_typer.py
```

---

## 使用說明

### 預設快捷鍵
| 快捷鍵 | 功能 |
| :---: | :--- |
| `F9` | 開始／停止錄音並自動輸入文字（支援切換模式 / 按住說話模式） |
| `F10` | 重新輸入上一句辨識結果 |
| `F11` | 開啟歷史紀錄 |

> 所有快捷鍵皆可在設定中心「快捷鍵」分頁自訂，並支援 `Enter`、`Shift+Enter`、`Ctrl+Enter` 自動送出。

### 主題與音譜切換
- 透過懸浮膠囊右鍵選單或設定中心即可即時切換 **6 種主題（A–F）** 與 **5 種音譜（01–05）**。
- 所有設定會自動儲存於 `%USERPROFILE%\Documents\VoiceTyper\config.json`（並支援自動遷移舊版設定）。

### 常用句與巨集
- 在「詞彙字典」分頁可維護自訂替換詞、動態巨集（如「今日日期」→ `{{DATE}}`）與常用句清單，方便一鍵輸出常見回覆。

### 自動標點與語音指令
- 啟用「自動標點升級」後，系統會依連接詞與疑問句型自動補上逗號、句號與問號。
- 亦可口語說出「句號」「逗號」「問號」「驚嘆號」「冒號」「換行」轉換為對應符號。
- 若開啟「語音指令」（預設關閉），可直接口說「清除文字」「全選」「貼上」「送出」。

---

## 引擎與備援說明

在設定中心「辨識引擎」可選擇以下模式：

1. **自動（預設）**：優先呼叫 Google Web STT（預設 3 秒超時）；若發生超時、斷線、HTTP 錯誤或未辨識到語音，且已開啟備援，則自動降級為本機 `faster-whisper`。
2. **Google 極速雲端**：僅使用 Google Web STT（可選擇是否啟用失敗降級本機）。
3. **本機 `faster-whisper`（離線）**：直接以 CPU `int8` 推論，支援 `small`、`base`、`large-v3-turbo` 模型，並可自訂 CPU 執行緒數與繁中提示詞（`initial_prompt`）。
4. **Windows 內建語音（`Win+H`）**：呼叫系統原生語音聽寫功能。

> **關於內建 Chromium 公開 API Key 的說明**：  
> `voiceinput/engines.py` 呼叫 Google Speech API v2 時使用開源套件 `SpeechRecognition` 採用的公開 Chromium key。**此 key 非 Google 官方核發給本專案之商業／正式金鑰**，僅供個人與測試用途；未來 Google 可能隨時限流、變更端點或停用該 key，届時建議改用本機 `faster-whisper` 模式或自行替換為官方 API。

---

## 隱私說明

- **Google STT 雲端辨識**：當引擎為「自動」或「Google 極速雲端」時，錄下的語音音訊會傳送至 Google 伺服器進行辨識（`https://www.google.com/speech-api/v2/recognize`）。
- **串流 Partial 即時預覽（實驗功能，預設關閉）**：若手動開啟「啟用串流 partial 即時預覽」，且尚未載入本機 Whisper 模型時，錄音期間會**每秒將目前音訊片段送至 Google 雲端**進行即時預覽。
- **即時翻譯（預設關閉）**：啟用後會將辨識文字送往 Google 翻譯端點（`translate.googleapis.com`）進行翻譯。
- **本機儲存資料**：所有設定檔（`config.json`）、辨識歷史紀錄（`transcription_log.txt`，超過 1 MB 自動輪替保留 1 份）與下載之模型（`models/`）**皆僅儲存於使用者本機** `%USERPROFILE%\Documents\VoiceTyper\`，不會上傳至任何第三方伺服器。若不希望保留歷史紀錄，可在設定中關閉紀錄功能。

---

## 授權

本專案原始碼目前尚未附加獨立 `LICENSE` 檔（保留著作權，預設 All Rights Reserved）；若需對外散布或二次開發，請先聯繫作者或待作者補上開源授權條款。
