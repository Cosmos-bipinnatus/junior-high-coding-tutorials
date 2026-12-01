from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QToolBar,
    QWidget,
)

from src.core import (
    SAVES_DIR,
    GameEngine,
    StorageError,
    clone_project,
    is_preset_project,
    load_parkour_preset,
    load_project_from_file,
    save_project_to_file,
    suggest_save_filename,
    validate_project,
)
from src.models import Project
from src.ui.canvas_widget import CanvasWidget
from src.ui.editor_panel import EditorPanel


class MainWindow(QMainWindow):
    """主編輯與執行視窗，包含頂部工具列與左右分割版面。"""

    return_to_lobby_requested = Signal()

    def __init__(self, project: Project, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self._initial_project = clone_project(project)
        self._returning_to_lobby = False
        self.engine = GameEngine(self)

        self.setWindowTitle(f"程式架構教學平台 — {self.project.name}")
        self.resize(1200, 760)
        self.setMinimumSize(960, 600)

        self._setup_toolbar()
        self._setup_central_layout()
        self.engine.status_changed.connect(self._on_engine_status_changed)
        self.engine.program_finished.connect(self._on_program_finished)
        self.engine.load_preview(self.project)
        self._sync_toolbar_state(self.engine.status)
        self.statusBar().showMessage(f"已載入專案：{self.project.name}")

    def _setup_toolbar(self) -> None:
        toolbar = QToolBar("主要工具列", self)
        toolbar.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)

        actions_spec = [
            ("執行", self._on_run_clicked, "#16A34A"),
            ("停止", self._on_stop_clicked, "#DC2626"),
            ("存檔", self._on_save_clicked, "#2563EB"),
            ("讀檔", self._on_load_clicked, "#2563EB"),
            ("還原預設", self._on_reset_clicked, "#D97706"),
            ("返回大廳", self._on_return_lobby_clicked, "#475569"),
        ]

        container = QWidget(self)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        self.toolbar_buttons: dict[str, QPushButton] = {}
        for label, handler, color in actions_spec:
            btn = QPushButton(label, container)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {color};
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 6px 14px;
                    font-size: 13px;
                    font-weight: bold;
                }}
                QPushButton:hover {{
                    opacity: 0.9;
                }}
                QPushButton:disabled {{
                    background-color: #94A3B8;
                    color: #E2E8F0;
                }}
                """
            )
            btn.clicked.connect(handler)
            layout.addWidget(btn)
            self.toolbar_buttons[label] = btn

        layout.addStretch()
        toolbar.addWidget(container)

    def _setup_central_layout(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)

        self.editor_panel = EditorPanel(self.project, self)
        self.canvas_widget = CanvasWidget(self.engine, self)

        splitter.addWidget(self.editor_panel)
        splitter.addWidget(self.canvas_widget)
        splitter.setSizes([520, 680])

        self.setCentralWidget(splitter)

    _DIALOG_STYLE = """
        QMessageBox {
            background-color: #FFFFFF;
        }
        QMessageBox QLabel {
            color: #0F172A;
            font-size: 13px;
        }
        QMessageBox QPushButton {
            background-color: #2563EB;
            color: #FFFFFF;
            border: none;
            border-radius: 6px;
            padding: 6px 16px;
            font-size: 13px;
            font-weight: bold;
            min-width: 72px;
        }
        QMessageBox QPushButton:hover {
            background-color: #1D4ED8;
        }
    """

    def _show_message(
        self,
        title: str,
        message: str,
        icon: QMessageBox.Icon = QMessageBox.Icon.Information,
    ) -> None:
        box = QMessageBox(self)
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setText(message)
        box.addButton("我知道了", QMessageBox.ButtonRole.AcceptRole)
        box.setStyleSheet(self._DIALOG_STYLE)
        box.exec()

    def _ask_confirm(
        self,
        title: str,
        message: str,
        confirm_text: str = "確認",
        cancel_text: str = "取消",
    ) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(message)
        confirm_btn = box.addButton(confirm_text, QMessageBox.ButtonRole.AcceptRole)
        cancel_btn = box.addButton(cancel_text, QMessageBox.ButtonRole.RejectRole)
        confirm_btn.setStyleSheet(
            "background-color: #D97706; color: #FFFFFF; border: none; "
            "border-radius: 6px; padding: 6px 16px; font-weight: bold;"
        )
        cancel_btn.setStyleSheet(
            "background-color: #E2E8F0; color: #0F172A; border: none; "
            "border-radius: 6px; padding: 6px 16px; font-weight: bold;"
        )
        box.setDefaultButton(cancel_btn)
        box.setStyleSheet("QMessageBox { background-color: #FFFFFF; } QMessageBox QLabel { color: #0F172A; font-size: 13px; }")
        box.exec()
        return box.clickedButton() is confirm_btn

    def _apply_project(self, project: Project, status_message: str) -> None:
        self.project = project
        self.setWindowTitle(f"程式架構教學平台 — {self.project.name}")
        self.editor_panel.set_project(self.project)
        self.engine.load_preview(self.project)
        self._sync_toolbar_state(self.engine.status)
        self.statusBar().showMessage(status_message)

    def _on_run_clicked(self) -> None:
        errors = validate_project(self.project)
        self.editor_panel.revalidate()

        if errors:
            all_messages = [msg for msgs in errors.values() for msg in msgs]
            preview_lines = "\n".join(
                f"• {msg}" for msg in all_messages[:5]
            )
            extra = (
                f"\n\n（另外還有 {len(all_messages) - 5} 處問題，請查看左側紅色標記）"
                if len(all_messages) > 5
                else ""
            )
            self.statusBar().showMessage(
                f"無法執行：發現 {len(errors)} 個項目有錯誤，請檢查左側紅色方塊。"
            )
            self._show_message(
                "無法執行程式",
                "程式中還有地方需要修正，請檢查左側編輯區中「紅色底色」的方塊或參數列，"
                "點擊紅色項目即可查看修正建議：\n\n"
                f"{preview_lines}{extra}",
                icon=QMessageBox.Icon.Warning,
            )
            return

        self.engine.start(self.project)
        self.canvas_widget.setFocus(Qt.FocusReason.OtherFocusReason)
        self.statusBar().showMessage("程式執行中（空白鍵跳躍、P 鍵暫停／繼續；左側修改須先停止再執行才會套用）。")

    def _on_stop_clicked(self) -> None:
        self.engine.stop()

    def _sync_toolbar_state(self, status: str) -> None:
        is_active = status in ("running", "paused")
        if "執行" in self.toolbar_buttons:
            self.toolbar_buttons["執行"].setEnabled(not is_active)
        if "停止" in self.toolbar_buttons:
            self.toolbar_buttons["停止"].setEnabled(is_active)

    def _on_engine_status_changed(self, status: str) -> None:
        self._sync_toolbar_state(status)
        if status == "paused":
            self.statusBar().showMessage("遊戲已暫停（再按一次 P 鍵繼續）。")
        elif status == "running":
            self.statusBar().showMessage("程式執行中（空白鍵跳躍、P 鍵暫停／繼續）。")

    def _on_program_finished(self, final_score: int, survival_time: float) -> None:
        self.statusBar().showMessage(
            f"程式已停止 — 最終分數：{final_score}，存活時間：{survival_time:.1f} 秒"
        )

    def _on_save_clicked(self) -> None:
        SAVES_DIR.mkdir(parents=True, exist_ok=True)
        default_path = SAVES_DIR / suggest_save_filename(self.project)
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "儲存場景存檔",
            str(default_path),
            "場景存檔 (*.json)",
        )
        if not file_path:
            return

        try:
            saved_path = save_project_to_file(self.project, file_path)
        except StorageError as exc:
            self._show_message("存檔失敗", str(exc), icon=QMessageBox.Icon.Warning)
            return

        self.statusBar().showMessage(f"已儲存存檔：{saved_path.name}")
        self._show_message(
            "存檔成功",
            f"已將目前的場景儲存至：\n{saved_path.name}",
            icon=QMessageBox.Icon.Information,
        )

    def _on_load_clicked(self) -> None:
        SAVES_DIR.mkdir(parents=True, exist_ok=True)
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "選擇要讀取的存檔",
            str(SAVES_DIR),
            "場景存檔 (*.json)",
        )
        if not file_path:
            return

        try:
            loaded_project = load_project_from_file(file_path)
        except StorageError as exc:
            self._show_message("讀取存檔失敗", str(exc), icon=QMessageBox.Icon.Warning)
            return

        self.engine.stop()
        self._initial_project = clone_project(loaded_project)
        self._apply_project(loaded_project, f"已讀取存檔：{Path(file_path).name}")

    def _on_reset_clicked(self) -> None:
        if is_preset_project(self.project):
            prompt = (
                "確定要將目前的「跑酷閃避障礙物」還原為預設狀態嗎？\n\n"
                "目前在左側編輯區所做的修改將會遺失。"
            )
        else:
            prompt = (
                "確定要將目前的場景還原為剛進入編輯視窗時的初始空白狀態嗎？\n\n"
                "目前已勾選的變數與新增的程式方塊將會清除。"
            )

        if not self._ask_confirm("確認還原預設", prompt, confirm_text="確認還原", cancel_text="取消"):
            return

        self.engine.stop()
        if is_preset_project(self.project):
            try:
                reset_project = load_parkour_preset()
            except StorageError as exc:
                self._show_message("還原預設失敗", str(exc), icon=QMessageBox.Icon.Warning)
                return
            status_msg = "已還原為預設跑酷場景。"
        else:
            reset_project = clone_project(self._initial_project)
            status_msg = "已還原為初始空白狀態。"

        self._apply_project(reset_project, status_msg)

    def _on_return_lobby_clicked(self) -> None:
        self.engine.stop()
        self._returning_to_lobby = True
        self.return_to_lobby_requested.emit()
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.engine.stop()
        if not self._returning_to_lobby:
            self.return_to_lobby_requested.emit()
        super().closeEvent(event)
