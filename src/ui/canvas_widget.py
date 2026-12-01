from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QWidget

from src.core.engine import EngineState, GameEngine, RuntimeEntity

BASE_DIR = Path(__file__).resolve().parents[2]

QT_KEY_MAP: dict[int, str] = {
    Qt.Key.Key_Space: "Space",
    Qt.Key.Key_P: "P",
    Qt.Key.Key_Left: "Left",
    Qt.Key.Key_Right: "Right",
    Qt.Key.Key_Up: "Up",
    Qt.Key.Key_Down: "Down",
}


class CanvasWidget(QWidget):
    """右側遊戲舞台畫布，負責以 QPainter 繪製背景、角色、障礙物、HUD 與結算面板。"""

    def __init__(self, engine: GameEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._engine = engine
        self._pixmap_cache: dict[str, QPixmap | None] = {}

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(400, 320)
        self._engine.frame_updated.connect(self.update)

    def _get_pixmap(self, raw_path: str) -> QPixmap | None:
        path_str = (raw_path or "").strip()
        if not path_str:
            return None
        if path_str in self._pixmap_cache:
            return self._pixmap_cache[path_str]

        candidate = Path(path_str)
        if not candidate.is_absolute():
            candidate = BASE_DIR / candidate

        pixmap = QPixmap(str(candidate)) if candidate.is_file() else QPixmap()
        cached = pixmap if not pixmap.isNull() else None
        self._pixmap_cache[path_str] = cached
        return cached

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.isAutoRepeat():
            event.accept()
            return
        key_name = QT_KEY_MAP.get(event.key())
        if key_name is not None:
            self._engine.handle_key_press(key_name)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.isAutoRepeat():
            event.accept()
            return
        key_name = QT_KEY_MAP.get(event.key())
        if key_name is not None:
            self._engine.handle_key_release(key_name)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self._engine.clear_keys()
        super().focusOutEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        state = self._engine.get_state()
        w = float(self.width())
        h = float(self.height())

        # 計算等比例縮放與置中位移，維持 800x450 舞台比例
        scale = min(w / state.stage_width, h / state.stage_height)
        stage_pixel_w = state.stage_width * scale
        stage_pixel_h = state.stage_height * scale
        offset_x = (w - stage_pixel_w) * 0.5
        offset_y = (h - stage_pixel_h) * 0.5

        self._draw_background(painter, state, w, h, offset_y, scale)

        painter.save()
        painter.translate(offset_x, offset_y)
        painter.scale(scale, scale)

        # 繪製障礙物與角色
        for obs in state.obstacles:
            self._draw_entity(painter, obs, opacity=1.0)

        if state.player is not None:
            opacity = self._compute_player_opacity(state)
            self._draw_entity(painter, state.player, opacity=opacity)

        painter.restore()

        self._draw_hud(painter, state)

        if state.status == "idle":
            self._draw_idle_hint(painter, w, h)
        elif state.status == "paused":
            self._draw_paused_overlay(painter, w, h)
        elif state.status == "stopped":
            self._draw_settlement_overlay(painter, state, w, h)

        # 外框邊界線
        painter.setPen(QPen(QColor("#CBD5E1"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0.5, 0.5, max(0.0, w - 1.0), max(0.0, h - 1.0)))

    def _draw_background(
        self,
        painter: QPainter,
        state: EngineState,
        w: float,
        h: float,
        offset_y: float,
        scale: float,
    ) -> None:
        bg_color = QColor(state.background.color if state.background else "#E0F2FE")
        ground_color = QColor(state.background.ground_color if state.background else "#64748B")

        painter.fillRect(QRectF(0.0, 0.0, w, h), bg_color)

        if state.background and state.background.image_path:
            bg_pix = self._get_pixmap(state.background.image_path)
            if bg_pix is not None:
                painter.drawPixmap(QRectF(0.0, 0.0, w, h), bg_pix, QRectF(bg_pix.rect()))

        ground_screen_y = offset_y + state.ground_y * scale
        if ground_screen_y < h:
            painter.fillRect(
                QRectF(0.0, ground_screen_y, w, h - ground_screen_y),
                ground_color,
            )
            painter.setPen(QPen(ground_color.darker(120), 2))
            painter.drawLine(QPointF(0.0, ground_screen_y), QPointF(w, ground_screen_y))

    def _draw_entity(self, painter: QPainter, entity: RuntimeEntity, opacity: float) -> None:
        painter.save()
        painter.setOpacity(opacity)
        rect = QRectF(entity.x, entity.y, entity.width, entity.height)

        pixmap = self._get_pixmap(entity.image_path)
        if pixmap is not None:
            painter.drawPixmap(rect, pixmap, QRectF(pixmap.rect()))
            painter.restore()
            return

        fill_color = QColor(entity.color)
        border_color = fill_color.darker(130)
        painter.setBrush(QBrush(fill_color))
        painter.setPen(QPen(border_color, 2))

        if entity.shape == "circle":
            painter.drawEllipse(rect)
        elif entity.shape == "triangle":
            top = QPointF(entity.x + entity.width * 0.5, entity.y)
            bottom_left = QPointF(entity.x, entity.y + entity.height)
            bottom_right = QPointF(entity.x + entity.width, entity.y + entity.height)
            painter.drawPolygon(QPolygonF([top, bottom_right, bottom_left]))
        else:
            painter.drawRoundedRect(rect, 6.0, 6.0)

        painter.restore()

    @staticmethod
    def _compute_player_opacity(state: EngineState) -> float:
        rem = state.invincible_remaining
        if rem <= 0.0 or state.status == "stopped":
            return 1.0
        # 無敵時間內以約 10 Hz 閃爍半透明提示
        phase = int(rem * 12) % 2
        return 0.35 if phase == 0 else 0.75

    def _draw_hud(self, painter: QPainter, state: EngineState) -> None:
        painter.save()
        hud_rect = QRectF(14.0, 14.0, 210.0, 86.0)
        painter.setBrush(QColor(15, 23, 42, 185))
        painter.setPen(QPen(QColor(255, 255, 255, 60), 1))
        painter.drawRoundedRect(hud_rect, 10.0, 10.0)

        font = QFont()
        font.setPointSize(11)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#F8FAFC"))

        hp_display = max(0, int(round(state.hp)))
        lines = [
            f"血量：{hp_display}",
            f"分數：{state.score}",
            f"存活時間：{state.survival_time:.1f} 秒",
        ]
        y = 36.0
        for line in lines:
            painter.drawText(QPointF(28.0, y), line)
            y += 24.0
        painter.restore()

    def _draw_idle_hint(self, painter: QPainter, w: float, h: float) -> None:
        painter.save()
        box = QRectF((w - 300.0) * 0.5, h - 54.0, 300.0, 34.0)
        painter.setBrush(QColor(15, 23, 42, 175))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(box, 8.0, 8.0)

        font = QFont()
        font.setPointSize(10)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "點擊上方「執行」開始遊戲")
        painter.restore()

    def _draw_paused_overlay(self, painter: QPainter, w: float, h: float) -> None:
        painter.save()
        painter.fillRect(QRectF(0.0, 0.0, w, h), QColor(15, 23, 42, 95))

        box = QRectF((w - 260.0) * 0.5, (h - 92.0) * 0.5, 260.0, 92.0)
        painter.setBrush(QColor(255, 255, 255, 240))
        painter.setPen(QPen(QColor("#CBD5E1"), 1.5))
        painter.drawRoundedRect(box, 12.0, 12.0)

        title_font = QFont()
        title_font.setPointSize(18)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor("#0F172A"))
        painter.drawText(
            QRectF(box.x(), box.y() + 14.0, box.width(), 36.0),
            Qt.AlignmentFlag.AlignCenter,
            "已暫停",
        )

        sub_font = QFont()
        sub_font.setPointSize(10)
        painter.setFont(sub_font)
        painter.setPen(QColor("#475569"))
        painter.drawText(
            QRectF(box.x(), box.y() + 52.0, box.width(), 26.0),
            Qt.AlignmentFlag.AlignCenter,
            "再按一次 P 鍵繼續遊戲",
        )
        painter.restore()

    def _draw_settlement_overlay(
        self, painter: QPainter, state: EngineState, w: float, h: float
    ) -> None:
        painter.save()
        painter.fillRect(QRectF(0.0, 0.0, w, h), QColor(15, 23, 42, 130))

        box_w, box_h = 320.0, 180.0
        box = QRectF((w - box_w) * 0.5, (h - box_h) * 0.5, box_w, box_h)
        painter.setBrush(QColor(255, 255, 255, 248))
        painter.setPen(QPen(QColor("#CBD5E1"), 1.5))
        painter.drawRoundedRect(box, 14.0, 14.0)

        title_font = QFont()
        title_font.setPointSize(17)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor("#0F172A"))
        painter.drawText(
            QRectF(box.x(), box.y() + 18.0, box_w, 34.0),
            Qt.AlignmentFlag.AlignCenter,
            "程式已停止 — 結算結果",
        )

        body_font = QFont()
        body_font.setPointSize(13)
        body_font.setBold(True)
        painter.setFont(body_font)
        painter.setPen(QColor("#1E293B"))
        painter.drawText(
            QRectF(box.x(), box.y() + 66.0, box_w, 28.0),
            Qt.AlignmentFlag.AlignCenter,
            f"最終分數：{state.score}",
        )
        painter.drawText(
            QRectF(box.x(), box.y() + 98.0, box_w, 28.0),
            Qt.AlignmentFlag.AlignCenter,
            f"存活時間：{state.survival_time:.1f} 秒",
        )

        hint_font = QFont()
        hint_font.setPointSize(10)
        painter.setFont(hint_font)
        painter.setPen(QColor("#64748B"))
        painter.drawText(
            QRectF(box.x(), box.y() + 138.0, box_w, 24.0),
            Qt.AlignmentFlag.AlignCenter,
            "可修改左側積木後再次點擊「執行」",
        )
        painter.restore()
