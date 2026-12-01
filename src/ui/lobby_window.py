from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.core import SAVES_DIR, StorageError, load_parkour_preset, load_project_from_file
from src.models import Project
from src.ui.create_dialog import CreateProjectDialog
from src.ui.main_window import MainWindow


class LobbyWindow(QMainWindow):
    """大廳視窗：提供預設場景入口、建立新場景精靈與讀取存檔功能。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("程式架構互動教學平台 — 大廳")
        self.resize(780, 520)
        self.setMinimumSize(680, 460)

        self._main_window: MainWindow | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(36, 32, 36, 32)
        root.setSpacing(22)

        header = QVBoxLayout()
        header.setSpacing(6)

        title = QLabel("程式架構互動教學平台", central)
        title.setStyleSheet("font-size: 26px; font-weight: bold; color: #0F172A;")
        header.addWidget(title)

        subtitle = QLabel(
            "認識程式的三大步驟：引用函式庫 → 設置參數 → 迴圈控制",
            central,
        )
        subtitle.setStyleSheet("font-size: 14px; color: #475569;")
        header.addWidget(subtitle)
        root.addLayout(header)

        preset_section_title = QLabel("預設教學場景", central)
        preset_section_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #1E293B;")
        root.addWidget(preset_section_title)

        preset_card = QFrame(central)
        preset_card.setStyleSheet(
            """
            QFrame {
                background-color: #EFF6FF;
                border: 2px solid #93C5FD;
                border-radius: 12px;
            }
            """
        )
        preset_layout = QHBoxLayout(preset_card)
        preset_layout.setContentsMargins(20, 18, 20, 18)
        preset_layout.setSpacing(16)

        preset_info = QVBoxLayout()
        preset_info.setSpacing(6)

        preset_title = QLabel("跑酷閃避障礙物", preset_card)
        preset_title.setStyleSheet("font-size: 18px; font-weight: bold; color: #1D4ED8; border: none;")
        preset_info.addWidget(preset_title)

        preset_desc = QLabel(
            "完整示範場景：按下空白鍵讓角色跳躍閃避障礙物，按下 P 鍵可暫停或繼續遊戲，血量歸零時自動停止。",
            preset_card,
        )
        preset_desc.setWordWrap(True)
        preset_desc.setStyleSheet("font-size: 13px; color: #334155; border: none;")
        preset_info.addWidget(preset_desc)

        preset_layout.addLayout(preset_info, stretch=1)

        self.preset_btn = QPushButton("進入場景", preset_card)
        self.preset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preset_btn.setFixedSize(120, 44)
        self.preset_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #2563EB;
                color: white;
                border: none;
                border-radius: 8px;
                font-size: 15px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1D4ED8;
            }
            """
        )
        self.preset_btn.clicked.connect(self._open_parkour_preset)
        preset_layout.addWidget(self.preset_btn)

        root.addWidget(preset_card)

        other_title = QLabel("自訂與存檔", central)
        other_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #1E293B;")
        root.addWidget(other_title)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(16)

        self.create_btn = QPushButton("建立新場景", central)
        self.create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.create_btn.setMinimumHeight(54)
        self.create_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #16A34A;
                color: white;
                border: none;
                border-radius: 10px;
                font-size: 16px;
                font-weight: bold;
                padding: 10px 20px;
            }
            QPushButton:hover {
                background-color: #15803D;
            }
            """
        )
        self.create_btn.clicked.connect(self._open_create_wizard)
        actions_row.addWidget(self.create_btn, stretch=1)

        self.load_btn = QPushButton("讀取存檔", central)
        self.load_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.load_btn.setMinimumHeight(54)
        self.load_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #475569;
                color: white;
                border: none;
                border-radius: 10px;
                font-size: 16px;
                font-weight: bold;
                padding: 10px 20px;
            }
            QPushButton:hover {
                background-color: #334155;
            }
            """
        )
        self.load_btn.clicked.connect(self._open_save_file)
        actions_row.addWidget(self.load_btn, stretch=1)

        root.addLayout(actions_row)
        root.addStretch()

    def _show_warning(self, title: str, message: str) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(title)
        box.setText(message)
        box.addButton("我知道了", QMessageBox.ButtonRole.AcceptRole)
        box.setStyleSheet(
            """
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
        )
        box.exec()

    def _open_parkour_preset(self) -> None:
        try:
            project = load_parkour_preset()
        except StorageError as exc:
            self._show_warning("無法載入預設場景", str(exc))
            return

        self._launch_main_window(project)

    def _open_create_wizard(self) -> None:
        try:
            dialog = CreateProjectDialog(self)
        except Exception:
            self._show_warning(
                "無法開啟精靈",
                "讀取函式庫或場景素材資料失敗，請確認素材設定檔是否完整。",
            )
            return

        if dialog.exec() == CreateProjectDialog.DialogCode.Accepted and dialog.created_project:
            self._launch_main_window(dialog.created_project)

    def _open_save_file(self) -> None:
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
            project = load_project_from_file(file_path)
        except StorageError as exc:
            self._show_warning("讀取存檔失敗", str(exc))
            return

        self._launch_main_window(project)

    def _launch_main_window(self, project: Project) -> None:
        self._main_window = MainWindow(project)
        self._main_window.return_to_lobby_requested.connect(self._on_return_from_main)
        self.hide()
        self._main_window.show()

    def _on_return_from_main(self) -> None:
        self._main_window = None
        self.show()
        self.raise_()
        self.activateWindow()
