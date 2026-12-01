from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QDrag, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.core import validate_project
from src.models import MAX_CONDITION_NESTING, Block, Condition, Project, Variable, load_json

BASE_DIR = Path(__file__).resolve().parents[2]
CATALOG_DIR = BASE_DIR / "data" / "catalog"

BLOCK_MIME_TYPE = "application/x-coding-block-id"

LIBRARY_ACCENT_COLORS: dict[str, str] = {
    "system_control": "#64748B",
    "math_library": "#7C3AED",
    "key_detection": "#D97706",
    "character_actions": "#2563EB",
    "obstacle_system": "#DC2626",
    "score_timer": "#059669",
}


def _parse_number_or_raw(text: str) -> int | float | str:
    """嘗試將文字轉為整數或浮點數，無法轉換時保留原字串以供後續靜態檢查。"""
    stripped = text.strip()
    if not stripped:
        return ""
    try:
        if "." in stripped:
            return float(stripped)
        return int(stripped)
    except ValueError:
        return text


def _contains_block(root: Block, target: Block) -> bool:
    """檢查 target 是否就是 root 或位於 root 的子樹中。"""
    if root is target:
        return True
    for child in (*root.then_blocks, *root.else_blocks):
        if _contains_block(child, target):
            return True
    return False


def show_item_errors_dialog(parent: QWidget, item_title: str, errors: list[str]) -> None:
    """顯示學生友善的中文錯誤說明與修正建議。"""
    if not errors:
        return
    if len(errors) == 1:
        body = errors[0]
    else:
        body = "\n".join(f"{idx}. {msg}" for idx, msg in enumerate(errors, start=1))

    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(f"程式檢查提醒 — {item_title}")
    box.setText(f"「{item_title}」目前有以下問題需要修正：\n\n{body}")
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


class ParamItemRow(QFrame):
    """參數列容器，支援紅底紅框錯誤提示與點擊查看修正建議。"""

    def __init__(self, item_id: str, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item_id = item_id
        self.title = title
        self._errors: list[str] = []

        self.setObjectName("ParamRow")
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(6, 4, 6, 4)
        self._layout.setSpacing(8)

        self._error_badge = QPushButton("⚠", self)
        self._error_badge.setFixedSize(22, 22)
        self._error_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self._error_badge.setToolTip("點擊查看錯誤說明與修正建議")
        self._error_badge.setStyleSheet(
            """
            QPushButton {
                background-color: #FEE2E2;
                color: #DC2626;
                border: 1px solid #FCA5A5;
                border-radius: 11px;
                font-size: 12px;
                font-weight: bold;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #FECACA;
            }
            """
        )
        self._error_badge.clicked.connect(self._show_errors)
        self._error_badge.hide()

        self._apply_visual_state()

    @property
    def row_layout(self) -> QHBoxLayout:
        return self._layout

    def finalize_badge(self) -> None:
        """將錯誤提示按鈕放在參數列最右側。"""
        self._layout.addWidget(self._error_badge)

    def set_errors(self, errors: list[str]) -> None:
        self._errors = list(errors)
        self._apply_visual_state()

    def _apply_visual_state(self) -> None:
        if self._errors:
            self.setStyleSheet(
                """
                QFrame#ParamRow {
                    background-color: #FEF2F2;
                    border: 1.5px solid #EF4444;
                    border-radius: 6px;
                }
                """
            )
            self._error_badge.show()
            self.setToolTip("\n".join(self._errors))
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setStyleSheet(
                """
                QFrame#ParamRow {
                    background-color: transparent;
                    border: 1px solid transparent;
                    border-radius: 6px;
                }
                """
            )
            self._error_badge.hide()
            self.setToolTip("")
            self.unsetCursor()

    def _show_errors(self) -> None:
        show_item_errors_dialog(self, self.title, self._errors)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._errors:
            self._show_errors()
        super().mouseReleaseEvent(event)


class CatalogRegistry:
    """集中管理函式庫、背景與物件的 JSON 目錄資料。"""

    def __init__(self) -> None:
        self.libraries: list[dict[str, Any]] = load_json(
            CATALOG_DIR / "libraries.json"
        ).get("libraries", [])
        self.entities: list[dict[str, Any]] = load_json(
            CATALOG_DIR / "entities.json"
        ).get("entities", [])
        self.backgrounds: list[dict[str, Any]] = load_json(
            CATALOG_DIR / "backgrounds.json"
        ).get("backgrounds", [])

        self.library_map: dict[str, dict[str, Any]] = {}
        self.item_map: dict[tuple[str, str], dict[str, Any]] = {}
        self.condition_items: list[tuple[str, dict[str, Any]]] = []

        for lib in self.libraries:
            lib_id = str(lib["id"])
            self.library_map[lib_id] = lib
            for item in lib.get("items", []):
                action_id = str(item["id"])
                self.item_map[(lib_id, action_id)] = item
                if item.get("kind") == "condition":
                    self.condition_items.append((lib_id, item))

        self.entity_var_names: dict[str, set[str]] = {}
        for ent in self.entities:
            ent_id = str(ent["id"])
            self.entity_var_names[ent_id] = {
                str(v["name"]) for v in ent.get("default_variables", [])
            }

        self.background_var_names: dict[str, set[str]] = {}
        for bg in self.backgrounds:
            bg_id = str(bg["id"])
            self.background_var_names[bg_id] = {
                str(v["name"]) for v in bg.get("default_variables", [])
            }

    def get_library_name(self, library_id: str) -> str:
        lib = self.library_map.get(library_id)
        return str(lib.get("name", library_id)) if lib else library_id

    def get_item(self, library_id: str, action_id: str) -> dict[str, Any] | None:
        return self.item_map.get((library_id, action_id))


class CollapsibleSection(QFrame):
    """可展開／收合的區塊元件，標題左側附箭頭指示。"""

    def __init__(
        self,
        title: str,
        expanded: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._expanded = expanded

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            """
            CollapsibleSection {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 8px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._toggle_btn = QPushButton(self)
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.setStyleSheet(
            """
            QPushButton {
                text-align: left;
                padding: 10px 12px;
                font-size: 14px;
                font-weight: bold;
                color: #0F172A;
                background-color: #F1F5F9;
                border: none;
                border-top-left-radius: 7px;
                border-top-right-radius: 7px;
            }
            QPushButton:hover {
                background-color: #E2E8F0;
            }
            """
        )
        self._toggle_btn.clicked.connect(self.toggle)
        root.addWidget(self._toggle_btn)

        self._content = QWidget(self)
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(12, 10, 12, 12)
        self._content_layout.setSpacing(8)
        self._content_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        root.addWidget(self._content)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        self._apply_state()

    @property
    def content_layout(self) -> QVBoxLayout:
        return self._content_layout

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self._apply_state()

    def toggle(self) -> None:
        self._expanded = not self._expanded
        self._apply_state()

    def _apply_state(self) -> None:
        arrow = "▼" if self._expanded else "▶"
        self._toggle_btn.setText(f"{arrow}  {self._title}")
        self._content.setVisible(self._expanded)


class ParamRowHelper:
    """協助建立並同步方塊與條件參數的輸入控制項。"""

    @staticmethod
    def build_param_widgets(
        params_spec: list[dict[str, Any]],
        params_dict: dict[str, Any],
        project: Project,
        on_changed: Callable[[], None],
        parent: QWidget,
    ) -> list[QWidget]:
        widgets: list[QWidget] = []
        value_holders: list[tuple[dict[str, Any], QWidget, QHBoxLayout]] = []
        var_combo_ref: QComboBox | None = None

        for spec in params_spec:
            p_name = str(spec["name"])
            p_type = str(spec.get("type", "string"))
            current_val = params_dict.get(p_name, spec.get("default", ""))

            if p_type == "variable":
                combo = QComboBox(parent)
                combo.setMinimumWidth(96)
                combo.addItem("(選擇變數)", "")
                known_names: list[str] = []
                for var in project.variables:
                    combo.addItem(var.name, var.name)
                    known_names.append(var.name)
                str_val = str(current_val) if current_val is not None else ""
                if str_val and str_val not in known_names:
                    combo.addItem(str_val, str_val)
                idx = combo.findData(str_val)
                combo.setCurrentIndex(max(idx, 0))

                def _on_var_changed(
                    _index: int,
                    c: QComboBox = combo,
                    key: str = p_name,
                ) -> None:
                    params_dict[key] = c.currentData()
                    # 若同行有 value 欄位，依新變數型別重建控制項
                    for v_spec, v_wrap, v_layout in value_holders:
                        ParamRowHelper._rebuild_value_editor(
                            v_spec, params_dict, project, on_changed, v_wrap, v_layout
                        )
                    on_changed()

                combo.currentIndexChanged.connect(_on_var_changed)
                var_combo_ref = combo
                widgets.append(combo)

            elif p_type == "select":
                combo = QComboBox(parent)
                options = [str(opt) for opt in spec.get("options", [])]
                for opt in options:
                    combo.addItem(opt, opt)
                str_val = str(current_val) if current_val is not None else ""
                if str_val and str_val not in options:
                    combo.addItem(str_val, str_val)
                idx = combo.findData(str_val)
                combo.setCurrentIndex(max(idx, 0))

                def _on_select_changed(
                    _index: int,
                    c: QComboBox = combo,
                    key: str = p_name,
                ) -> None:
                    params_dict[key] = c.currentData()
                    on_changed()

                combo.currentIndexChanged.connect(_on_select_changed)
                widgets.append(combo)

            elif p_type == "number":
                edit = QLineEdit(parent)
                edit.setFixedWidth(56)
                edit.setText("" if current_val is None else str(current_val))

                def _on_num_edited(
                    text: str,
                    key: str = p_name,
                ) -> None:
                    params_dict[key] = _parse_number_or_raw(text)
                    on_changed()

                edit.textEdited.connect(_on_num_edited)
                widgets.append(edit)

            elif p_type == "value":
                wrap = QWidget(parent)
                wrap_layout = QHBoxLayout(wrap)
                wrap_layout.setContentsMargins(0, 0, 0, 0)
                wrap_layout.setSpacing(0)
                value_holders.append((spec, wrap, wrap_layout))
                ParamRowHelper._rebuild_value_editor(
                    spec, params_dict, project, on_changed, wrap, wrap_layout
                )
                widgets.append(wrap)

            else:
                edit = QLineEdit(parent)
                edit.setFixedWidth(72)
                edit.setText("" if current_val is None else str(current_val))

                def _on_str_edited(
                    text: str,
                    key: str = p_name,
                ) -> None:
                    params_dict[key] = text
                    on_changed()

                edit.textEdited.connect(_on_str_edited)
                widgets.append(edit)

        _ = var_combo_ref
        return widgets

    @staticmethod
    def _rebuild_value_editor(
        spec: dict[str, Any],
        params_dict: dict[str, Any],
        project: Project,
        on_changed: Callable[[], None],
        container: QWidget,
        layout: QHBoxLayout,
    ) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        p_name = str(spec["name"])
        var_name = str(params_dict.get("variable", ""))
        var_type = "number"
        for var in project.variables:
            if var.name == var_name:
                var_type = var.type
                break

        current_val = params_dict.get(p_name, spec.get("default", 0))

        if var_type == "boolean":
            combo = QComboBox(container)
            combo.addItem("是", True)
            combo.addItem("否", False)
            bool_val = bool(current_val) if isinstance(current_val, bool) else str(current_val).lower() in ("true", "1", "是")
            combo.setCurrentIndex(0 if bool_val else 1)
            params_dict[p_name] = bool_val

            def _on_bool_changed(_index: int, c: QComboBox = combo) -> None:
                params_dict[p_name] = bool(c.currentData())
                on_changed()

            combo.currentIndexChanged.connect(_on_bool_changed)
            layout.addWidget(combo)
        else:
            edit = QLineEdit(container)
            edit.setFixedWidth(60)
            if isinstance(current_val, bool):
                edit.setText("0")
                params_dict[p_name] = 0
            else:
                edit.setText("" if current_val is None else str(current_val))

            def _on_text_edited(text: str) -> None:
                params_dict[p_name] = _parse_number_or_raw(text)
                on_changed()

            edit.textEdited.connect(_on_text_edited)
            layout.addWidget(edit)


class BlockListContainer(QFrame):
    """存放同一層方塊清單的容器，支援拖曳排序、跨容器拖入與 '+ 新增' 選單。"""

    def __init__(
        self,
        loop_editor: LoopEditorWidget,
        blocks_list: list[Block],
        depth: int,
        owner_block: Block | None = None,
        empty_hint: str = "目前沒有方塊，可拖曳至此或點擊「+ 新增」",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.loop_editor = loop_editor
        self.blocks_list = blocks_list
        self.depth = depth
        self.owner_block = owner_block
        self._empty_hint = empty_hint

        self.setAcceptDrops(True)
        self.setMinimumHeight(42)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.setStyleSheet(
            """
            BlockListContainer {
                background-color: transparent;
                border: none;
            }
            """
        )

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 2, 0, 2)
        self._layout.setSpacing(6)
        self._layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        self._block_widgets: list[BlockWidget] = []

        self._drop_indicator = QFrame(self)
        self._drop_indicator.setFixedHeight(3)
        self._drop_indicator.setStyleSheet(
            "background-color: #2563EB; border-radius: 1px;"
        )
        self._drop_indicator.hide()
        self._pending_drop_index: int | None = None

        self._build_items()

    def _build_items(self) -> None:
        if not self.blocks_list:
            hint = QLabel(self._empty_hint, self)
            hint.setStyleSheet(
                "color: #94A3B8; font-size: 12px; padding: 6px 8px; "
                "border: 1px dashed #CBD5E1; border-radius: 6px; background-color: #F8FAFC;"
            )
            self._layout.addWidget(hint)
        else:
            for idx, blk in enumerate(self.blocks_list):
                bw = BlockWidget(
                    loop_editor=self.loop_editor,
                    block=blk,
                    parent_list=self.blocks_list,
                    index_in_parent=idx,
                    depth=self.depth,
                    parent=self,
                )
                self._block_widgets.append(bw)
                self._layout.addWidget(bw)

        add_row = QHBoxLayout()
        add_row.setContentsMargins(0, 2, 0, 0)
        add_btn = QPushButton("+ 新增", self)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #EFF6FF;
                color: #1D4ED8;
                border: 1px dashed #93C5FD;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #DBEAFE;
            }
            """
        )
        add_btn.clicked.connect(lambda: self._show_add_menu(add_btn))
        add_row.addWidget(add_btn)
        add_row.addStretch()
        self._layout.addLayout(add_row)

    def _show_add_menu(self, anchor: QPushButton) -> None:
        menu = QMenu(self)
        can_add_if_else = self.depth < MAX_CONDITION_NESTING

        for lib in self.loop_editor.catalog.libraries:
            lib_id = str(lib["id"])
            lib_name = str(lib.get("name", lib_id))
            sub_menu = menu.addMenu(lib_name)

            added_count = 0
            for item in lib.get("items", []):
                kind = str(item.get("kind", "action"))
                if kind == "condition":
                    continue

                action_id = str(item["id"])
                item_name = str(item.get("name", action_id))
                if kind == "control" and not can_add_if_else:
                    act = sub_menu.addAction(f"{item_name}（已達最多 {MAX_CONDITION_NESTING} 層限制）")
                    act.setEnabled(False)
                else:
                    act = sub_menu.addAction(item_name)
                    act.triggered.connect(
                        lambda _checked=False, lid=lib_id, aid=action_id: self.loop_editor.add_block_to_list(
                            self.blocks_list, lid, aid
                        )
                    )
                added_count += 1

            if added_count == 0:
                empty_act = sub_menu.addAction("（僅供條件判斷使用）")
                empty_act.setEnabled(False)

        global_pos = anchor.mapToGlobal(QPoint(0, anchor.height() + 2))
        menu.exec(global_pos)

    def _can_accept_drag(self) -> bool:
        dragging = self.loop_editor.dragging_block
        if dragging is None:
            return False
        if self.owner_block is not None and _contains_block(dragging, self.owner_block):
            return False
        subtree_depth = dragging.max_condition_depth(0)
        if self.depth + subtree_depth > MAX_CONDITION_NESTING:
            return False
        return True

    def _compute_drop_index(self, pos_y: float) -> tuple[int, int]:
        if not self._block_widgets:
            return 0, 6
        for idx, bw in enumerate(self._block_widgets):
            mid_y = bw.y() + bw.height() / 2.0
            if pos_y < mid_y:
                return idx, max(2, bw.y() - 3)
        last_bw = self._block_widgets[-1]
        return len(self._block_widgets), last_bw.y() + last_bw.height() + 2

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(BLOCK_MIME_TYPE) and self._can_accept_drag():
            event.acceptProposedAction()
            self._update_drop_indicator(event.position().y())
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(BLOCK_MIME_TYPE) and self._can_accept_drag():
            event.acceptProposedAction()
            self._update_drop_indicator(event.position().y())
        else:
            self._hide_drop_indicator()
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._hide_drop_indicator()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._hide_drop_indicator()
        if not (event.mimeData().hasFormat(BLOCK_MIME_TYPE) and self._can_accept_drag()):
            event.ignore()
            return

        drop_idx, _ = self._compute_drop_index(event.position().y())
        self.loop_editor.move_dragging_block(self.blocks_list, drop_idx)
        event.acceptProposedAction()

    def _update_drop_indicator(self, pos_y: float) -> None:
        drop_idx, line_y = self._compute_drop_index(pos_y)
        self._pending_drop_index = drop_idx
        self._drop_indicator.setGeometry(4, int(line_y), max(20, self.width() - 8), 3)
        self._drop_indicator.raise_()
        self._drop_indicator.show()

    def _hide_drop_indicator(self) -> None:
        self._pending_drop_index = None
        self._drop_indicator.hide()


class BlockWidget(QFrame):
    """單一迴圈方塊元件（支援一般動作方塊與 如果 / 否則 容器方塊）。"""

    def __init__(
        self,
        loop_editor: LoopEditorWidget,
        block: Block,
        parent_list: list[Block],
        index_in_parent: int,
        depth: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.loop_editor = loop_editor
        self.block = block
        self.parent_list = parent_list
        self.index_in_parent = index_in_parent
        self.depth = depth
        self._drag_start_pos: QPoint | None = None
        self._errors: list[str] = []

        accent = LIBRARY_ACCENT_COLORS.get(block.library_id, "#64748B")
        bg_color = "#F8FAFC" if block.kind == "control" else "#FFFFFF"
        self.setObjectName("BlockCard")
        self.setStyleSheet(
            f"""
            QFrame#BlockCard {{
                background-color: {bg_color};
                border: 1px solid #CBD5E1;
                border-left: 4px solid {accent};
                border-radius: 6px;
            }}
            """
        )

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(8, 6, 8, 6)
        self._root_layout.setSpacing(6)
        self._root_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        self._build_header()
        if self.block.kind == "control":
            self._build_control_body()
        self._apply_enabled_visual()

    def _build_header(self) -> None:
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        drag_handle = QLabel("⋮⋮", self)
        drag_handle.setToolTip("按住拖曳以調整順序或移入／移出條件容器")
        drag_handle.setCursor(Qt.CursorShape.OpenHandCursor)
        drag_handle.setStyleSheet("color: #94A3B8; font-weight: bold; font-size: 13px; border: none;")
        header.addWidget(drag_handle)

        enable_cb = QCheckBox(self)
        enable_cb.setChecked(self.block.enabled)
        enable_cb.setToolTip("勾選啟用此方塊")
        enable_cb.toggled.connect(self._on_enabled_toggled)
        header.addWidget(enable_cb)

        if self.block.kind == "control":
            if_label = QLabel("如果", self)
            if_label.setStyleSheet("font-weight: bold; color: #5B21B6; font-size: 13px; border: none;")
            header.addWidget(if_label)

            self._cond_combo = QComboBox(self)
            for lib_id, item in self.loop_editor.catalog.condition_items:
                self._cond_combo.addItem(
                    str(item.get("name", item["id"])),
                    (lib_id, str(item["id"])),
                )

            if self.block.condition is None and self.loop_editor.catalog.condition_items:
                first_lib, first_item = self.loop_editor.catalog.condition_items[0]
                self.block.condition = Condition(
                    library_id=first_lib,
                    action_id=str(first_item["id"]),
                    params=self.loop_editor.default_params_for_item(first_item),
                )

            if self.block.condition is not None:
                target_key = (self.block.condition.library_id, self.block.condition.action_id)
                idx = self._cond_combo.findData(target_key)
                if idx >= 0:
                    self._cond_combo.setCurrentIndex(idx)

            self._cond_combo.currentIndexChanged.connect(self._on_condition_type_changed)
            header.addWidget(self._cond_combo)

            self._cond_params_wrap = QWidget(self)
            self._cond_params_layout = QHBoxLayout(self._cond_params_wrap)
            self._cond_params_layout.setContentsMargins(0, 0, 0, 0)
            self._cond_params_layout.setSpacing(4)
            header.addWidget(self._cond_params_wrap)
            self._rebuild_condition_params()
        else:
            item = self.loop_editor.catalog.get_item(self.block.library_id, self.block.action_id)
            title_text = str(item.get("name", self.block.action_id)) if item else self.block.action_id
            title_label = QLabel(title_text, self)
            title_label.setStyleSheet("font-weight: bold; color: #0F172A; font-size: 13px; border: none;")
            header.addWidget(title_label)

            if item and item.get("params"):
                param_widgets = ParamRowHelper.build_param_widgets(
                    item["params"],
                    self.block.params,
                    self.loop_editor.project,
                    self.loop_editor.notify_changed,
                    self,
                )
                for w in param_widgets:
                    header.addWidget(w)

        header.addStretch()

        self._error_badge_btn = QPushButton("⚠", self)
        self._error_badge_btn.setFixedHeight(22)
        self._error_badge_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._error_badge_btn.setToolTip("點擊查看錯誤說明與修正建議")
        self._error_badge_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #FEE2E2;
                color: #DC2626;
                border: 1px solid #FCA5A5;
                border-radius: 11px;
                padding: 0px 7px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #FECACA;
            }
            """
        )
        self._error_badge_btn.clicked.connect(self._show_errors_dialog)
        self._error_badge_btn.hide()
        header.addWidget(self._error_badge_btn)

        del_btn = QPushButton("✕", self)
        del_btn.setFixedSize(22, 22)
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.setToolTip("刪除此方塊")
        del_btn.setStyleSheet(
            """
            QPushButton {
                background-color: transparent;
                color: #94A3B8;
                border: none;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #FEE2E2;
                color: #DC2626;
            }
            """
        )
        del_btn.clicked.connect(self._on_delete_clicked)
        header.addWidget(del_btn)

        self._root_layout.addLayout(header)

    def _rebuild_condition_params(self) -> None:
        while self._cond_params_layout.count():
            child = self._cond_params_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        cond = self.block.condition
        if cond is None:
            return
        item = self.loop_editor.catalog.get_item(cond.library_id, cond.action_id)
        if not item or not item.get("params"):
            return

        widgets = ParamRowHelper.build_param_widgets(
            item["params"],
            cond.params,
            self.loop_editor.project,
            self.loop_editor.notify_changed,
            self._cond_params_wrap,
        )
        for w in widgets:
            self._cond_params_layout.addWidget(w)

    def _build_control_body(self) -> None:
        then_label = QLabel("那麼：", self)
        then_label.setStyleSheet("font-size: 12px; font-weight: bold; color: #475569; border: none;")
        self._root_layout.addWidget(then_label)

        then_container = BlockListContainer(
            loop_editor=self.loop_editor,
            blocks_list=self.block.then_blocks,
            depth=self.depth + 1,
            owner_block=self.block,
            empty_hint="（條件成立時執行，可拖曳方塊至此或按 + 新增）",
            parent=self,
        )
        then_container.setContentsMargins(14, 0, 0, 0)
        self._root_layout.addWidget(then_container)

        else_label = QLabel("否則：", self)
        else_label.setStyleSheet("font-size: 12px; font-weight: bold; color: #475569; border: none;")
        self._root_layout.addWidget(else_label)

        else_container = BlockListContainer(
            loop_editor=self.loop_editor,
            blocks_list=self.block.else_blocks,
            depth=self.depth + 1,
            owner_block=self.block,
            empty_hint="（條件不成立時執行，可拖曳方塊至此或按 + 新增）",
            parent=self,
        )
        else_container.setContentsMargins(14, 0, 0, 0)
        self._root_layout.addWidget(else_container)

    def _on_enabled_toggled(self, checked: bool) -> None:
        self.block.enabled = checked
        self._apply_enabled_visual()
        self.loop_editor.notify_changed()

    def set_errors(self, errors: list[str]) -> None:
        self._errors = list(errors)
        self._apply_enabled_visual()

    def _get_display_title(self) -> str:
        if self.block.kind == "control":
            return "如果 / 否則"
        item = self.loop_editor.catalog.get_item(self.block.library_id, self.block.action_id)
        return str(item.get("name", self.block.action_id)) if item else self.block.action_id

    def _show_errors_dialog(self) -> None:
        show_item_errors_dialog(self, self._get_display_title(), self._errors)

    def _apply_enabled_visual(self) -> None:
        # 使用輕微透明效果提示停用狀態，不影響子元件互動
        self.setWindowOpacity(1.0)
        accent = LIBRARY_ACCENT_COLORS.get(self.block.library_id, "#64748B")
        has_errors = bool(self._errors) and self.block.enabled

        if has_errors:
            bg_color = "#FEF2F2"
            border_color = "#EF4444"
            border_width = "1.5px"
            left_color = "#DC2626"
            self._error_badge_btn.setText(f"⚠ {len(self._errors)}")
            self._error_badge_btn.show()
            self.setToolTip("\n".join(self._errors))
        else:
            border_width = "1px"
            left_color = accent
            if self.block.enabled:
                bg_color = "#F8FAFC" if self.block.kind == "control" else "#FFFFFF"
                border_color = "#CBD5E1"
            else:
                bg_color = "#F1F5F9"
                border_color = "#E2E8F0"
            self._error_badge_btn.hide()
            self.setToolTip("")

        self.setStyleSheet(
            f"""
            QFrame#BlockCard {{
                background-color: {bg_color};
                border: {border_width} solid {border_color};
                border-left: 4px solid {left_color};
                border-radius: 6px;
            }}
            """
        )

    def _on_condition_type_changed(self, _index: int) -> None:
        key = self._cond_combo.currentData()
        if not key:
            return
        lib_id, action_id = key
        item = self.loop_editor.catalog.get_item(lib_id, action_id)
        default_params = self.loop_editor.default_params_for_item(item) if item else {}
        self.block.condition = Condition(
            library_id=lib_id,
            action_id=action_id,
            params=default_params,
        )
        self._rebuild_condition_params()
        self.loop_editor.notify_changed()

    def _on_delete_clicked(self) -> None:
        self.loop_editor.delete_block(self.parent_list, self.index_in_parent)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if (
            self._drag_start_pos is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
            and (event.position().toPoint() - self._drag_start_pos).manhattanLength()
            >= QApplication.startDragDistance()
        ):
            self._drag_start_pos = None
            self.loop_editor.start_drag(self)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._drag_start_pos is not None
            and self._errors
            and self.block.enabled
        ):
            self._drag_start_pos = None
            self._show_errors_dialog()
            return
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)


class LoopEditorWidget(QWidget):
    """管理迴圈區方塊的渲染、增刪與拖曳排序。"""

    changed = Signal()

    def __init__(
        self,
        project: Project,
        catalog: CatalogRegistry,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.catalog = catalog

        self.dragging_block: Block | None = None
        self.dragging_source_list: list[Block] | None = None
        self.dragging_source_index: int = -1

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)

        self.rebuild()

    def rebuild(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        root_container = BlockListContainer(
            loop_editor=self,
            blocks_list=self.project.loop_blocks,
            depth=0,
            owner_block=None,
            empty_hint="迴圈區目前為空，請點擊下方「+ 新增」加入程式方塊",
            parent=self,
        )
        self._layout.addWidget(root_container)

    def notify_changed(self) -> None:
        self.changed.emit()

    def default_params_for_item(self, item: dict[str, Any] | None) -> dict[str, Any]:
        if not item:
            return {}
        params: dict[str, Any] = {}
        for spec in item.get("params", []):
            p_name = str(spec["name"])
            if spec.get("type") == "variable":
                default_var = str(spec.get("default", ""))
                if not default_var and self.project.variables:
                    default_var = self.project.variables[0].name
                params[p_name] = default_var
            else:
                params[p_name] = spec.get("default", "")
        return params

    def add_block_to_list(
        self,
        target_list: list[Block],
        library_id: str,
        action_id: str,
    ) -> None:
        item = self.catalog.get_item(library_id, action_id)
        kind = str(item.get("kind", "action")) if item else "action"

        if kind == "control":
            condition: Condition | None = None
            if self.catalog.condition_items:
                c_lib, c_item = self.catalog.condition_items[0]
                condition = Condition(
                    library_id=c_lib,
                    action_id=str(c_item["id"]),
                    params=self.default_params_for_item(c_item),
                )
            new_block = Block(
                id=f"blk_{uuid4().hex[:8]}",
                library_id=library_id,
                action_id=action_id,
                kind="control",
                enabled=True,
                condition=condition,
                then_blocks=[],
                else_blocks=[],
            )
        else:
            new_block = Block(
                id=f"blk_{uuid4().hex[:8]}",
                library_id=library_id,
                action_id=action_id,
                kind="action",
                enabled=True,
                params=self.default_params_for_item(item),
            )

        target_list.append(new_block)
        self.rebuild()
        self.notify_changed()

    def delete_block(self, parent_list: list[Block], index: int) -> None:
        if 0 <= index < len(parent_list):
            parent_list.pop(index)
            self.rebuild()
            self.notify_changed()

    def start_drag(self, block_widget: BlockWidget) -> None:
        self.dragging_block = block_widget.block
        self.dragging_source_list = block_widget.parent_list
        self.dragging_source_index = block_widget.index_in_parent

        drag = QDrag(block_widget)
        mime = QMimeData()
        mime.setData(BLOCK_MIME_TYPE, block_widget.block.id.encode("utf-8"))
        drag.setMimeData(mime)
        pixmap = block_widget.grab()
        drag.setPixmap(pixmap)
        drag.setHotSpot(QPoint(min(24, pixmap.width() // 2), 16))

        drag.exec(Qt.DropAction.MoveAction)

        self.dragging_block = None
        self.dragging_source_list = None
        self.dragging_source_index = -1

    def move_dragging_block(self, target_list: list[Block], target_index: int) -> None:
        if self.dragging_block is None or self.dragging_source_list is None:
            return
        src_list = self.dragging_source_list
        src_idx = self.dragging_source_index
        if not (0 <= src_idx < len(src_list)):
            return

        block = src_list.pop(src_idx)
        if src_list is target_list and src_idx < target_index:
            target_index -= 1
        target_index = max(0, min(target_index, len(target_list)))
        target_list.insert(target_index, block)

        self.rebuild()
        self.notify_changed()


class EditorPanel(QWidget):
    """左側三段式程式編輯器：引用函式庫 -> 設置參數 -> 迴圈。"""

    project_changed = Signal()

    def __init__(self, project: Project, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.catalog = CatalogRegistry()
        self._param_rows: dict[str, ParamItemRow] = {}
        self._last_errors: dict[str, list[str]] = {}

        self._setup_ui()
        self.revalidate()

    def set_project(self, project: Project) -> None:
        """替換目前編輯的專案模型並重新渲染編輯器。"""
        self.project = project
        self._rebuild_all()
        self.revalidate()

    def _setup_ui(self) -> None:
        self.setStyleSheet(
            """
            EditorPanel {
                background-color: #F8FAFC;
                color: #0F172A;
            }
            EditorPanel QLabel {
                color: #0F172A;
            }
            EditorPanel QCheckBox {
                color: #0F172A;
                spacing: 6px;
            }
            EditorPanel QComboBox, EditorPanel QLineEdit {
                background-color: #FFFFFF;
                color: #0F172A;
                border: 1px solid #CBD5E1;
                border-radius: 4px;
                padding: 2px 6px;
                min-height: 22px;
            }
            EditorPanel QComboBox QAbstractItemView {
                background-color: #FFFFFF;
                color: #0F172A;
                selection-background-color: #DBEAFE;
                selection-color: #0F172A;
            }
            EditorPanel QMenu {
                background-color: #FFFFFF;
                color: #0F172A;
                border: 1px solid #CBD5E1;
            }
            EditorPanel QMenu::item:selected {
                background-color: #DBEAFE;
                color: #0F172A;
            }
            EditorPanel QMenu::item:disabled {
                color: #94A3B8;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background-color: #F8FAFC; }")

        self._container = QWidget(self._scroll)
        self._container_layout = QVBoxLayout(self._container)
        self._container_layout.setContentsMargins(10, 10, 10, 10)
        self._container_layout.setSpacing(10)

        self._scroll.setWidget(self._container)
        root.addWidget(self._scroll)

        self._build_sections()

    def _rebuild_all(self) -> None:
        self._param_rows.clear()
        while self._container_layout.count():
            item = self._container_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._build_sections()

    def _build_sections(self) -> None:
        self._validation_banner = QLabel(self._container)
        self._validation_banner.setWordWrap(True)
        self._container_layout.addWidget(self._validation_banner)

        self._lib_section = CollapsibleSection("1. 引用函式庫", expanded=True, parent=self._container)
        self._populate_libraries_section(self._lib_section.content_layout)
        self._container_layout.addWidget(self._lib_section)

        self._params_section = CollapsibleSection("2. 設置參數", expanded=True, parent=self._container)
        self._populate_params_section(self._params_section.content_layout)
        self._container_layout.addWidget(self._params_section)

        self._loop_section = CollapsibleSection("3. 迴圈", expanded=True, parent=self._container)
        self._loop_editor = LoopEditorWidget(self.project, self.catalog, parent=self._loop_section)
        self._loop_editor.changed.connect(self._on_loop_changed)
        self._loop_section.content_layout.addWidget(self._loop_editor)
        self._container_layout.addWidget(self._loop_section)

        self._container_layout.addStretch()

    def revalidate(self) -> dict[str, list[str]]:
        """執行靜態檢查並更新左側所有方塊與參數列的紅底提示。"""
        errors = validate_project(self.project)
        self._last_errors = errors

        for item_id, row_widget in self._param_rows.items():
            row_widget.set_errors(errors.get(item_id, []))

        for block_widget in self._loop_editor.findChildren(BlockWidget):
            block_widget.set_errors(errors.get(block_widget.block.id, []))

        self._update_validation_banner(errors)
        return errors

    def _update_validation_banner(self, errors: dict[str, list[str]]) -> None:
        if errors:
            total_issues = sum(len(msgs) for msgs in errors.values())
            self._validation_banner.setText(
                f"⚠ 發現 {len(errors)} 個項目（共 {total_issues} 處）需要修正，點擊紅色方塊可查看說明。"
            )
            self._validation_banner.setStyleSheet(
                """
                QLabel {
                    background-color: #FEF2F2;
                    color: #B91C1C;
                    border: 1px solid #FCA5A5;
                    border-radius: 6px;
                    padding: 8px 10px;
                    font-size: 12px;
                    font-weight: bold;
                }
                """
            )
        else:
            self._validation_banner.setText("✓ 程式檢查通過，可以點擊上方「執行」。")
            self._validation_banner.setStyleSheet(
                """
                QLabel {
                    background-color: #F0FDF4;
                    color: #15803D;
                    border: 1px solid #86EFAC;
                    border-radius: 6px;
                    padding: 8px 10px;
                    font-size: 12px;
                    font-weight: bold;
                }
                """
            )

    def _on_loop_changed(self) -> None:
        self.revalidate()
        self.project_changed.emit()

    def _populate_libraries_section(self, layout: QVBoxLayout) -> None:
        grid_wrap = QWidget(self._lib_section)
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)

        self._lib_checkboxes: dict[str, QCheckBox] = {}
        for idx, lib in enumerate(self.catalog.libraries):
            lib_id = str(lib["id"])
            lib_name = str(lib.get("name", lib_id))
            cb = QCheckBox(lib_name, grid_wrap)
            cb.setChecked(lib_id in self.project.libraries)
            cb.setToolTip(str(lib.get("description", "")))
            cb.setStyleSheet("font-size: 13px; color: #0F172A;")
            cb.toggled.connect(lambda checked, lid=lib_id: self._on_library_toggled(lid, checked))
            grid.addWidget(cb, idx // 2, idx % 2)
            self._lib_checkboxes[lib_id] = cb

        layout.addWidget(grid_wrap)

    def _on_library_toggled(self, library_id: str, checked: bool) -> None:
        current = set(self.project.libraries)
        if checked:
            current.add(library_id)
        else:
            current.discard(library_id)
        # 依目錄順序保留已勾選函式庫
        ordered = [
            str(lib["id"])
            for lib in self.catalog.libraries
            if str(lib["id"]) in current
        ]
        self.project.libraries = ordered
        self.revalidate()
        self.project_changed.emit()

    def _populate_params_section(self, layout: QVBoxLayout) -> None:
        self._param_rows.clear()

        if not self.project.variables and self.project.background is None:
            empty = QLabel("此場景目前沒有參數變數。", self._params_section)
            empty.setStyleSheet("color: #64748B; font-size: 12px;")
            layout.addWidget(empty)
            return

        grouped: list[tuple[str, list[Variable], bool]] = []
        assigned_names: set[str] = set()

        for ent in self.project.entities:
            ent_var_names = self.catalog.entity_var_names.get(ent.id, set())
            ent_vars = [v for v in self.project.variables if v.name in ent_var_names]
            if ent_vars:
                grouped.append((f"物件：{ent.name}", ent_vars, False))
                assigned_names.update(v.name for v in ent_vars)

        bg_name = self.project.background.name if self.project.background else "舞台背景"
        bg_vars = [v for v in self.project.variables if v.name not in assigned_names]
        if bg_vars or self.project.background is not None:
            grouped.insert(0, (f"背景與場景：{bg_name}", bg_vars, True))

        for group_title, vars_list, include_time_scale in grouped:
            group_box = QFrame(self._params_section)
            group_box.setStyleSheet(
                """
                QFrame {
                    background-color: #F8FAFC;
                    border: 1px solid #E2E8F0;
                    border-radius: 6px;
                }
                """
            )
            group_layout = QVBoxLayout(group_box)
            group_layout.setContentsMargins(10, 8, 10, 8)
            group_layout.setSpacing(6)

            header = QLabel(group_title, group_box)
            header.setStyleSheet("font-size: 12px; font-weight: bold; color: #334155; border: none;")
            group_layout.addWidget(header)

            if include_time_scale and self.project.background is not None:
                ts_row = self._build_time_scale_row(group_box)
                group_layout.addWidget(ts_row)

            for var in vars_list:
                row = self._build_variable_row(var, group_box)
                group_layout.addWidget(row)

            layout.addWidget(group_box)

    def _build_time_scale_row(self, parent: QWidget) -> ParamItemRow:
        row_widget = ParamItemRow("background:time_scale", "時間流速", parent)
        row = row_widget.row_layout

        label = QLabel("時間流速", row_widget)
        label.setStyleSheet("font-size: 13px; color: #0F172A; border: none;")
        row.addWidget(label)
        row.addStretch()

        edit = QLineEdit(row_widget)
        edit.setFixedWidth(90)
        ts = self.project.background.time_scale if self.project.background else 1.0
        edit.setText("" if ts is None else str(ts))
        edit.textEdited.connect(self._on_time_scale_edited)
        row.addWidget(edit)

        row_widget.finalize_badge()
        self._param_rows[row_widget.item_id] = row_widget
        return row_widget

    def _build_variable_row(self, var: Variable, parent: QWidget) -> ParamItemRow:
        row_widget = ParamItemRow(f"var:{var.name}", f"參數「{var.name}」", parent)
        row = row_widget.row_layout

        cb = QCheckBox(var.name, row_widget)
        cb.setChecked(var.checked)
        cb.setStyleSheet("font-size: 13px; color: #0F172A; border: none;")
        cb.toggled.connect(lambda checked, v=var: self._on_var_checked(v, checked))
        row.addWidget(cb)
        row.addStretch()

        if var.type == "boolean":
            combo = QComboBox(row_widget)
            combo.setFixedWidth(90)
            combo.addItem("是", True)
            combo.addItem("否", False)
            combo.setCurrentIndex(0 if bool(var.value) else 1)
            combo.currentIndexChanged.connect(
                lambda _idx, c=combo, v=var: self._on_var_bool_changed(v, bool(c.currentData()))
            )
            row.addWidget(combo)
        else:
            edit = QLineEdit(row_widget)
            edit.setFixedWidth(90)
            edit.setText("" if var.value is None else str(var.value))
            edit.textEdited.connect(
                lambda text, v=var: self._on_var_value_edited(v, text)
            )
            row.addWidget(edit)

        row_widget.finalize_badge()
        self._param_rows[row_widget.item_id] = row_widget
        return row_widget

    def _on_time_scale_edited(self, text: str) -> None:
        if self.project.background is not None:
            self.project.background.time_scale = _parse_number_or_raw(text)  # type: ignore[assignment]
        self.revalidate()
        self.project_changed.emit()

    def _on_var_checked(self, var: Variable, checked: bool) -> None:
        var.checked = checked
        self.revalidate()
        self.project_changed.emit()

    def _on_var_bool_changed(self, var: Variable, value: bool) -> None:
        var.value = value
        self.revalidate()
        self.project_changed.emit()

    def _on_var_value_edited(self, var: Variable, text: str) -> None:
        if var.type == "number":
            var.value = _parse_number_or_raw(text)
        else:
            var.value = text
        self.revalidate()
        self.project_changed.emit()
