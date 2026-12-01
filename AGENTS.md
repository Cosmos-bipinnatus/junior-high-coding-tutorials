# AGENTS.md — 專案開發唯一規範依據

## 1. 專案定位
- 供國二生於 1 小時內理解程式架構（**引用函式庫 → 設置參數 → 迴圈**）的互動教學視窗程式。
- **全繁體中文介面**，不顯示 Python 語法、不標示 Scratch 對照字樣。

## 2. 環境與指令
- **作業系統與環境**：Windows Native、Python 3.13、`uv` 管理環境。
- **常用指令**：
  - 新增套件：`uv add <package>`
  - 執行程式：`uv run app.py`
- **依賴限制**：MVP 階段不引入 `pytest` 或非必要第三方套件，核心 GUI 依賴為 `pyside6`。

## 3. 目錄結構
```text
├── app.py                  # 程式進入點
├── assets/                 # 預留老師自訂圖片
├── saves/                  # 學生存檔（JSON）
├── data/
│   ├── catalog/            # libraries.json、entities.json、backgrounds.json
│   └── presets/            # parkour.json（預設跑酷場景）
└── src/
    ├── models/             # 資料模型與 JSON 序列化
    ├── core/
    │   ├── validator.py    # 靜態檢查
    │   ├── engine.py       # 直譯引擎
    │   └── storage.py      # 存讀檔與還原
    └── ui/
        ├── lobby_window.py
        ├── create_dialog.py
        ├── main_window.py
        ├── editor_panel.py
        └── canvas_widget.py
```

## 4. 核心架構與邊界規則
- **資料驅動**：函式庫、動作、物件與背景皆由 `data/` JSON 定義；物件同時支援「預設幾何圖形」與「自訂圖片路徑」。
- **6 大函式庫**：
  1. 系統控制
  2. 數學函式庫（含 `如果／否則`、變數比較 `=, >, <`、變數設值／增減）
  3. 按鍵偵測
  4. 角色動作
  5. 障礙物系統
  6. 計分計時
- **編輯限制**：
  - 僅「迴圈區」支援新增（`+ 新增` 選單）、刪除與拖曳排序。
  - 條件判斷巢狀最多 **2 層**。
  - 按鍵採固定下拉選單。
- **靜態檢查（類 LSP）**：
  - 檢查項目：未引用函式庫、使用未勾選變數、輸入格式錯誤。
  - 錯誤呈現：問題方塊改為紅底，點擊顯示學生友善中文提示（**嚴禁顯示原生 Python Traceback**）。
  - 執行阻擋：有錯誤時阻擋執行。
- **直譯執行**：
  - 按下「執行」時讀取當前模型快照，左側修改須「停止 → 執行」才套用。
  - 碰撞扣血提供 **1 秒無敵時間**。
  - 暫停／繼續為程式動作。
  - 停止程式時顯示結算資訊（最終分數與存活時間）。

## 5. 開發紀律
- 嚴格依照每次指派的 Step 範圍實作，**不提前實作後續 Step**。
- **不自動執行 `git commit`**。

## 6. Debug 日誌
- **Step 3 左側迴圈區文字顯示不清與巢狀方塊裁切**：
  - **問題**：在 Windows 深色主題下，`EditorPanel` 僅設定卡片淺色背景，未強制指定內部控制項字色，導致 `QComboBox`、`QLineEdit` 繼承系統淺色文字而出現白底白字；另 `如果 / 否則` 內的子容器透過額外 `QWidget` 包裝且未設定最小垂直尺寸策略，導致在 `QScrollArea` 中被壓縮裁切並與下方標籤重疊。
  - **解決方法**：於 `EditorPanel` 統一樣式明確指定淺色背景與深色文字（`#0F172A`）；移除 `then_wrap`／`else_wrap` 中介 `QWidget`，改以縮排邊距直接加入 `BlockListContainer`，並為 `CollapsibleSection`、`BlockListContainer` 與 `BlockWidget` 設定垂直 `QSizePolicy.Policy.Minimum` 與 `QLayout.SizeConstraint.SetMinimumSize`。
  - **狀態**：已解決。
- **Step 4 錯誤提示對話框內文顯示不清（黑字配黑底）**：
  - **問題**：點擊 `BlockWidget` 或 `ParamItemRow` 的 `⚠` 提示按鈕時，以位於 `EditorPanel` 內的元件作為 `parent` 呼叫 `QMessageBox.warning`，導致 `QMessageBox` 繼承 `EditorPanel QLabel { color: #0F172A; }` 的深色字體樣式，但在 Windows 深色主題下對話框本身仍維持系統深色背景，造成錯誤說明與修正建議文字幾乎看不見。
  - **解決方法**：在 `show_item_errors_dialog` 中改為手動建立 `QMessageBox` 實例，並明確指定對話框淺色背景（`#FFFFFF`）、內文深色文字（`#0F172A`）與按鈕樣式，確保在 Windows 淺色／深色主題下皆可清晰顯示錯誤說明與修正建議。
  - **狀態**：已解決。
