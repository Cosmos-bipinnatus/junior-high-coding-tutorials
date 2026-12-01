from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.models import Background, Entity, Project, Variable, load_json

BASE_DIR = Path(__file__).resolve().parents[2]
CATALOG_DIR = BASE_DIR / "data" / "catalog"

ROLE_LABELS = {
    "player": "主角",
    "obstacle": "障礙物",
}

SHAPE_LABELS = {
    "circle": "圓形",
    "triangle": "三角形",
    "rectangle": "矩形",
}


class CreateProjectDialog(QDialog):
    """兩步驟新建場景精靈：步驟 1 勾選函式庫，步驟 2 選擇背景與物件。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("建立新場景")
        self.resize(620, 560)
        self.setMinimumSize(540, 480)

        self._libraries_catalog = load_json(CATALOG_DIR / "libraries.json").get("libraries", [])
        self._backgrounds_catalog = load_json(CATALOG_DIR / "backgrounds.json").get("backgrounds", [])
        self._entities_catalog = load_json(CATALOG_DIR / "entities.json").get("entities", [])

        self._library_checkboxes: list[tuple[str, QCheckBox]] = []
        self._background_group = QButtonGroup(self)
        self._background_radios: list[tuple[dict[str, Any], QRadioButton]] = []
        self._entity_checkboxes: list[tuple[dict[str, Any], QCheckBox]] = []

        self.created_project: Project | None = None

        self._setup_ui()
        self._update_step_ui()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        self._step_title = QLabel(self)
        self._step_title.setStyleSheet("font-size: 18px; font-weight: bold; color: #0F172A;")
        root.addWidget(self._step_title)

        self._step_subtitle = QLabel(self)
        self._step_subtitle.setStyleSheet("font-size: 13px; color: #475569;")
        self._step_subtitle.setWordWrap(True)
        root.addWidget(self._step_subtitle)

        self._stack = QStackedWidget(self)
        self._stack.addWidget(self._build_step1_libraries())
        self._stack.addWidget(self._build_step2_scene())
        root.addWidget(self._stack, stretch=1)

        nav_layout = QHBoxLayout()
        nav_layout.setSpacing(10)

        self._cancel_btn = QPushButton("取消", self)
        self._cancel_btn.clicked.connect(self.reject)
        nav_layout.addWidget(self._cancel_btn)

        nav_layout.addStretch()

        self._prev_btn = QPushButton("上一步", self)
        self._prev_btn.clicked.connect(self._go_prev)
        nav_layout.addWidget(self._prev_btn)

        self._next_btn = QPushButton("下一步", self)
        self._next_btn.setStyleSheet(
            "background-color: #2563EB; color: white; font-weight: bold; padding: 6px 16px; border-radius: 6px;"
        )
        self._next_btn.clicked.connect(self._go_next)
        nav_layout.addWidget(self._next_btn)

        self._finish_btn = QPushButton("完成建立", self)
        self._finish_btn.setStyleSheet(
            "background-color: #16A34A; color: white; font-weight: bold; padding: 6px 16px; border-radius: 6px;"
        )
        self._finish_btn.clicked.connect(self._finish_wizard)
        nav_layout.addWidget(self._finish_btn)

        root.addLayout(nav_layout)

    def _build_step1_libraries(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        quick_bar = QHBoxLayout()
        select_all_btn = QPushButton("全選函式庫", page)
        select_all_btn.clicked.connect(lambda: self._set_all_libraries(True))
        clear_all_btn = QPushButton("全部取消", page)
        clear_all_btn.clicked.connect(lambda: self._set_all_libraries(False))
        quick_bar.addWidget(select_all_btn)
        quick_bar.addWidget(clear_all_btn)
        quick_bar.addStretch()
        layout.addLayout(quick_bar)

        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget(scroll)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 2, 2, 2)
        content_layout.setSpacing(8)

        for lib in self._libraries_catalog:
            lib_id = str(lib["id"])
            lib_name = str(lib.get("name", lib_id))
            lib_desc = str(lib.get("description", ""))

            card = QFrame(content)
            card.setStyleSheet(
                "QFrame { background-color: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 8px; }"
            )
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 10, 12, 10)
            card_layout.setSpacing(4)

            cb = QCheckBox(lib_name, card)
            cb.setStyleSheet("font-size: 14px; font-weight: bold; color: #0F172A;")
            card_layout.addWidget(cb)

            if lib_desc:
                desc_label = QLabel(lib_desc, card)
                desc_label.setWordWrap(True)
                desc_label.setStyleSheet("font-size: 12px; color: #475569; border: none; padding-left: 22px;")
                card_layout.addWidget(desc_label)

            content_layout.addWidget(card)
            self._library_checkboxes.append((lib_id, cb))

        content_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        return page

    def _build_step2_scene(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        name_row = QHBoxLayout()
        name_label = QLabel("場景名稱：", page)
        name_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #0F172A;")
        self._name_input = QLineEdit(page)
        self._name_input.setText("我的新場景")
        self._name_input.setPlaceholderText("請輸入場景名稱")
        name_row.addWidget(name_label)
        name_row.addWidget(self._name_input, stretch=1)
        layout.addLayout(name_row)

        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget(scroll)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 2, 2, 2)
        content_layout.setSpacing(12)

        bg_header = QLabel("1. 選擇背景", content)
        bg_header.setStyleSheet("font-size: 15px; font-weight: bold; color: #0F172A;")
        content_layout.addWidget(bg_header)

        for index, bg in enumerate(self._backgrounds_catalog):
            card = QFrame(content)
            card.setStyleSheet(
                "QFrame { background-color: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 8px; }"
            )
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(12, 8, 12, 8)
            card_layout.setSpacing(10)

            swatch = QLabel(card)
            swatch.setFixedSize(24, 24)
            swatch.setStyleSheet(
                f"background-color: {bg.get('color', '#E0F2FE')}; "
                f"border: 1px solid #94A3B8; border-radius: 4px;"
            )
            card_layout.addWidget(swatch)

            radio = QRadioButton(
                f"{bg.get('name', bg['id'])}（時間流速 {bg.get('time_scale', 1.0)}x）",
                card,
            )
            radio.setStyleSheet("font-size: 13px; color: #0F172A;")
            if index == 0:
                radio.setChecked(True)
            self._background_group.addButton(radio)
            card_layout.addWidget(radio, stretch=1)

            content_layout.addWidget(card)
            self._background_radios.append((bg, radio))

        ent_header = QLabel("2. 選擇舞台物件", content)
        ent_header.setStyleSheet("font-size: 15px; font-weight: bold; color: #0F172A; margin-top: 6px;")
        content_layout.addWidget(ent_header)

        for entity in self._entities_catalog:
            card = QFrame(content)
            card.setStyleSheet(
                "QFrame { background-color: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 8px; }"
            )
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(12, 8, 12, 8)
            card_layout.setSpacing(10)

            swatch = QLabel(card)
            swatch.setFixedSize(24, 24)
            swatch.setStyleSheet(
                f"background-color: {entity.get('color', '#3B82F6')}; "
                f"border: 1px solid #94A3B8; border-radius: 4px;"
            )
            card_layout.addWidget(swatch)

            role_text = ROLE_LABELS.get(str(entity.get("role", "")), "物件")
            shape_text = SHAPE_LABELS.get(str(entity.get("shape", "")), "圖形")
            cb = QCheckBox(
                f"{entity.get('name', entity['id'])}（{role_text}・{shape_text}）",
                card,
            )
            cb.setStyleSheet("font-size: 13px; color: #0F172A;")
            card_layout.addWidget(cb, stretch=1)

            content_layout.addWidget(card)
            self._entity_checkboxes.append((entity, cb))

        content_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        return page

    def _set_all_libraries(self, checked: bool) -> None:
        for _, cb in self._library_checkboxes:
            cb.setChecked(checked)

    def _update_step_ui(self) -> None:
        step = self._stack.currentIndex()
        if step == 0:
            self._step_title.setText("步驟 1 / 2：勾選要引入的函式庫")
            self._step_subtitle.setText("請先決定這個場景需要哪些功能模組，之後在程式編輯區就能使用對應的積木指令。")
            self._prev_btn.setVisible(False)
            self._next_btn.setVisible(True)
            self._finish_btn.setVisible(False)
        else:
            self._step_title.setText("步驟 2 / 2：選擇背景與舞台物件")
            self._step_subtitle.setText("選擇舞台背景與要加入的角色或障礙物；建立後所有參數變數預設皆為不勾選，迴圈區為空。")
            self._prev_btn.setVisible(True)
            self._next_btn.setVisible(False)
            self._finish_btn.setVisible(True)

    def _go_prev(self) -> None:
        self._stack.setCurrentIndex(0)
        self._update_step_ui()

    def _go_next(self) -> None:
        self._stack.setCurrentIndex(1)
        self._update_step_ui()

    def _finish_wizard(self) -> None:
        selected_libraries = [lib_id for lib_id, cb in self._library_checkboxes if cb.isChecked()]

        selected_bg_dict: dict[str, Any] | None = None
        for bg, radio in self._background_radios:
            if radio.isChecked():
                selected_bg_dict = bg
                break

        if selected_bg_dict is None:
            QMessageBox.warning(self, "提醒", "請選擇一個舞台背景。")
            return

        selected_entities_raw = [ent for ent, cb in self._entity_checkboxes if cb.isChecked()]
        entities = [Entity.from_dict(ent) for ent in selected_entities_raw]

        variables: list[Variable] = []
        seen_var_names: set[str] = set()

        for raw_var in selected_bg_dict.get("default_variables", []):
            var = Variable.from_dict({**raw_var, "checked": False})
            if var.name not in seen_var_names:
                seen_var_names.add(var.name)
                variables.append(var)

        for ent in selected_entities_raw:
            for raw_var in ent.get("default_variables", []):
                var = Variable.from_dict({**raw_var, "checked": False})
                if var.name not in seen_var_names:
                    seen_var_names.add(var.name)
                    variables.append(var)

        project_name = self._name_input.text().strip() or "我的新場景"

        self.created_project = Project(
            id=f"custom_{uuid4().hex[:8]}",
            name=project_name,
            description="由新建場景精靈建立的自訂場景。",
            libraries=selected_libraries,
            background=Background.from_dict(selected_bg_dict),
            entities=entities,
            variables=variables,
            loop_blocks=[],
        )
        self.accept()
