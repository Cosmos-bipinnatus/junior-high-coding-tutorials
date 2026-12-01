from __future__ import annotations

import copy
import math
import random
import time
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from src.models import Background, Block, Condition, Entity, Project, Variable

STAGE_WIDTH = 800.0
STAGE_HEIGHT = 450.0
GROUND_Y = 364.0
GRAVITY = 1500.0
JUMP_VELOCITY_SCALE = 38.0
INVINCIBLE_DURATION = 1.0
SCORE_PER_SECOND = 10.0


@dataclass
class RuntimeEntity:
    """執行期舞台上的動態物件狀態。"""

    id: str
    name: str
    role: str
    shape: str
    color: str
    width: float
    height: float
    x: float
    y: float
    image_path: str = ""
    vy: float = 0.0
    on_ground: bool = True


@dataclass
class EngineState:
    """提供給右側畫布繪製的唯讀執行期狀態視圖。"""

    status: str  # "idle" | "running" | "paused" | "stopped"
    background: Background | None
    player: RuntimeEntity | None
    obstacles: list[RuntimeEntity] = field(default_factory=list)
    hp: float = 3.0
    score: int = 0
    survival_time: float = 0.0
    invincible_remaining: float = 0.0
    stage_width: float = STAGE_WIDTH
    stage_height: float = STAGE_HEIGHT
    ground_y: float = GROUND_Y


class GameEngine(QObject):
    """60 FPS 直譯式遊戲執行引擎，於啟動時建立專案深拷貝快照。"""

    frame_updated = Signal()
    status_changed = Signal(str)
    program_finished = Signal(int, float)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60 FPS
        self._timer.timeout.connect(self._on_tick)

        self._snapshot: Project | None = None
        self._var_map: dict[str, Variable] = {}
        self._status: str = "idle"  # "idle" | "running" | "paused" | "stopped"

        self._player: RuntimeEntity | None = None
        self._obstacle_template: Entity | None = None
        self._obstacles: list[RuntimeEntity] = []

        self._held_keys: set[str] = set()
        self._just_pressed_keys: set[str] = set()

        self._last_tick_time: float = 0.0
        self._spawn_timer: float = 0.0
        self._next_spawn_interval: float = 0.6
        self._invincible_timer: float = 0.0
        self._pending_invincibility: bool = False
        self._survival_time: float = 0.0
        self._score_acc: float = 0.0

    @property
    def status(self) -> str:
        return self._status

    def load_preview(self, project: Project) -> None:
        """在尚未執行時載入專案預覽畫面（不啟動計時器）。"""
        self._timer.stop()
        self._snapshot = copy.deepcopy(project)
        self._init_runtime_from_snapshot(self._snapshot)
        self._set_status("idle")
        self.frame_updated.emit()

    def start(self, project: Project) -> None:
        """建立專案深拷貝快照並開始 60 FPS 直譯執行。"""
        try:
            self._timer.stop()
            self._snapshot = copy.deepcopy(project)
            self._init_runtime_from_snapshot(self._snapshot)
            self._last_tick_time = time.perf_counter()
            self._set_status("running")
            self.frame_updated.emit()
            self._timer.start()
        except Exception:
            self._safe_stop_on_error()

    def stop(self) -> None:
        """停止執行並進入結算狀態（凍結畫面並顯示最終分數與存活時間）。"""
        if self._status == "idle":
            return
        self._timer.stop()
        self._held_keys.clear()
        self._just_pressed_keys.clear()
        if self._status != "stopped":
            self._set_status("stopped")
            self.program_finished.emit(self._get_score(), self._survival_time)
        self.frame_updated.emit()

    def reset_to_preview(self, project: Project) -> None:
        """停止執行並重設為專案初始預覽畫面。"""
        self.load_preview(project)

    def handle_key_press(self, key_name: str) -> None:
        """記錄畫布接收到的按鍵按下事件（應由呼叫端先排除 auto-repeat）。"""
        if not key_name:
            return
        if key_name not in self._held_keys:
            self._just_pressed_keys.add(key_name)
        self._held_keys.add(key_name)

    def handle_key_release(self, key_name: str) -> None:
        """記錄畫布接收到的按鍵放開事件。"""
        self._held_keys.discard(key_name)

    def clear_keys(self) -> None:
        """失去焦點或停止時清除所有按鍵狀態。"""
        self._held_keys.clear()
        self._just_pressed_keys.clear()

    def get_state(self) -> EngineState:
        """取得目前供畫布繪製的狀態物件。"""
        bg = self._snapshot.background if self._snapshot else None
        return EngineState(
            status=self._status,
            background=bg,
            player=self._player,
            obstacles=list(self._obstacles),
            hp=self._get_number_var("血量", 3.0),
            score=self._get_score(),
            survival_time=self._survival_time,
            invincible_remaining=self._invincible_timer,
        )

    def _set_status(self, new_status: str) -> None:
        if self._status != new_status:
            self._status = new_status
            self.status_changed.emit(new_status)

    def _init_runtime_from_snapshot(self, snapshot: Project) -> None:
        self._var_map = {v.name: v for v in snapshot.variables if v.checked}

        player_entity = next(
            (e for e in snapshot.entities if e.role == "player"),
            snapshot.entities[0] if snapshot.entities else None,
        )
        if player_entity is not None:
            self._player = RuntimeEntity(
                id=player_entity.id,
                name=player_entity.name,
                role="player",
                shape=player_entity.shape,
                color=player_entity.color,
                width=float(player_entity.width),
                height=float(player_entity.height),
                x=float(player_entity.x),
                y=float(player_entity.y),
                image_path=player_entity.image_path,
                vy=0.0,
                on_ground=(float(player_entity.y) >= GROUND_Y - float(player_entity.height) - 0.5),
            )
        else:
            self._player = None

        self._obstacle_template = next(
            (e for e in snapshot.entities if e.role == "obstacle"),
            None,
        )
        self._obstacles = []
        self._held_keys.clear()
        self._just_pressed_keys.clear()
        self._spawn_timer = 0.0
        self._next_spawn_interval = 0.6
        self._invincible_timer = 0.0
        self._pending_invincibility = False

        init_time = self._get_number_var("存活時間", 0.0)
        init_score = self._get_number_var("分數", 0.0)
        self._survival_time = max(0.0, init_time)
        self._score_acc = max(0.0, init_score)

    def _on_tick(self) -> None:
        try:
            if self._snapshot is None or self._status in ("idle", "stopped"):
                return

            now = time.perf_counter()
            raw_dt = now - self._last_tick_time
            self._last_tick_time = now
            raw_dt = max(0.001, min(raw_dt, 0.05))

            time_scale = 1.0
            if self._snapshot.background is not None:
                ts = float(self._snapshot.background.time_scale)
                if math.isfinite(ts) and ts > 0:
                    time_scale = ts
            dt = raw_dt * time_scale

            if self._status == "running" and self._invincible_timer > 0.0:
                self._invincible_timer = max(0.0, self._invincible_timer - dt)

            self._pending_invincibility = False
            self._execute_blocks(self._snapshot.loop_blocks, dt)

            if self._pending_invincibility and self._status == "running":
                self._invincible_timer = INVINCIBLE_DURATION

            self._just_pressed_keys.clear()
            self.frame_updated.emit()
        except Exception:
            self._safe_stop_on_error()

    def _safe_stop_on_error(self) -> None:
        self._timer.stop()
        self._held_keys.clear()
        self._just_pressed_keys.clear()
        self._set_status("stopped")
        self.frame_updated.emit()

    def _execute_blocks(self, blocks: list[Block], dt: float) -> None:
        for block in blocks:
            if self._status == "stopped":
                return
            if not block.enabled:
                continue

            if block.kind == "control" and block.action_id == "if_else":
                if self._evaluate_condition(block.condition):
                    self._execute_blocks(block.then_blocks, dt)
                else:
                    self._execute_blocks(block.else_blocks, dt)
            else:
                self._execute_action(block, dt)

    def _evaluate_condition(self, condition: Condition | None) -> bool:
        if condition is None:
            return False

        action_id = condition.action_id
        params = condition.params

        if action_id == "key_pressed":
            key_name = str(params.get("key", "")).strip()
            if not key_name:
                return False
            # 暫停切換等按鍵若為 "P"，採單次觸發避免長按連跳多次
            if key_name == "P":
                return key_name in self._just_pressed_keys
            return key_name in self._held_keys or key_name in self._just_pressed_keys

        if action_id == "compare_variable":
            var_name = str(params.get("variable", "")).strip()
            operator = str(params.get("operator", "=")).strip()
            target_raw = params.get("value")
            var = self._var_map.get(var_name)
            if var is None:
                return False
            return self._compare_values(var.value, operator, target_raw)

        if action_id == "hit_obstacle":
            if self._status != "running" or self._invincible_timer > 0.0:
                return False
            if self._check_player_obstacle_collision():
                self._pending_invincibility = True
                return True
            return False

        return False

    def _execute_action(self, block: Block, dt: float) -> None:
        action_id = block.action_id
        params = block.params

        # 系統控制（在暫停狀態下也允許執行）
        if action_id == "pause_game":
            if self._status == "running":
                self._set_status("paused")
            return

        if action_id == "resume_game":
            if self._status == "paused":
                self._set_status("running")
            return

        if action_id == "stop_program":
            self.stop()
            return

        # 變數操作（在暫停狀態下也允許，讓切換「是否執行中」等邏輯正常運作）
        if action_id == "set_variable":
            var_name = str(params.get("variable", "")).strip()
            var = self._var_map.get(var_name)
            if var is not None:
                var.value = self._coerce_for_variable(var, params.get("value"))
            return

        if action_id == "change_variable":
            var_name = str(params.get("variable", "")).strip()
            var = self._var_map.get(var_name)
            if var is not None:
                current = self._to_float(var.value, 0.0)
                delta = self._to_float(params.get("delta"), 0.0)
                new_val = current + delta
                var.value = int(new_val) if float(new_val).is_integer() else new_val
            return

        # 遊戲物理、移動、生成與計時：暫停時完全凍結
        if self._status != "running":
            return

        frame_scale = dt * 60.0

        if action_id == "jump":
            self._action_jump()
        elif action_id == "apply_gravity":
            self._action_apply_gravity(dt)
        elif action_id == "move_left":
            self._action_move_horizontal(-1.0, frame_scale)
        elif action_id == "move_right":
            self._action_move_horizontal(1.0, frame_scale)
        elif action_id == "spawn_and_move_obstacles":
            self._action_spawn_and_move_obstacles(dt, frame_scale)
        elif action_id == "update_score_and_timer":
            self._action_update_score_and_timer(dt)

    def _action_jump(self) -> None:
        if self._player is None or not self._player.on_ground:
            return
        jump_height = max(0.0, self._get_number_var("跳躍高度", 15.0))
        self._player.vy = -jump_height * JUMP_VELOCITY_SCALE
        self._player.on_ground = False

    def _action_apply_gravity(self, dt: float) -> None:
        if self._player is None:
            return
        self._player.vy += GRAVITY * dt
        self._player.y += self._player.vy * dt

        ground_top = GROUND_Y - self._player.height
        if self._player.y >= ground_top:
            self._player.y = ground_top
            self._player.vy = 0.0
            self._player.on_ground = True
        else:
            self._player.on_ground = False

    def _action_move_horizontal(self, direction: float, frame_scale: float) -> None:
        if self._player is None:
            return
        step = max(0.0, self._get_number_var("移動步距", 5.0))
        new_x = self._player.x + direction * step * frame_scale
        max_x = max(0.0, STAGE_WIDTH - self._player.width)
        self._player.x = max(0.0, min(max_x, new_x))

    def _action_spawn_and_move_obstacles(self, dt: float, frame_scale: float) -> None:
        speed = max(0.0, self._get_number_var("障礙物速度", 6.0))
        move_dx = speed * frame_scale

        remaining: list[RuntimeEntity] = []
        for obs in self._obstacles:
            obs.x -= move_dx
            if obs.x + obs.width >= 0.0:
                remaining.append(obs)
        self._obstacles = remaining

        self._spawn_timer += dt
        if self._spawn_timer >= self._next_spawn_interval:
            self._spawn_obstacle()
            self._spawn_timer = 0.0
            self._next_spawn_interval = random.uniform(1.1, 2.1)

    def _spawn_obstacle(self) -> None:
        tpl = self._obstacle_template
        width = float(tpl.width) if tpl else 36.0
        height = float(tpl.height) if tpl else 42.0
        shape = tpl.shape if tpl else "triangle"
        color = tpl.color if tpl else "#EF4444"
        name = tpl.name if tpl else "障礙物"
        image_path = tpl.image_path if tpl else ""

        spawn_x = STAGE_WIDTH + 10.0
        if self._obstacles:
            rightmost_x = max(o.x + o.width for o in self._obstacles)
            if rightmost_x > STAGE_WIDTH - 140.0:
                spawn_x = rightmost_x + 160.0

        self._obstacles.append(
            RuntimeEntity(
                id=f"obs_{int(time.perf_counter() * 1000)}",
                name=name,
                role="obstacle",
                shape=shape,
                color=color,
                width=width,
                height=height,
                x=spawn_x,
                y=GROUND_Y - height,
                image_path=image_path,
            )
        )

    def _action_update_score_and_timer(self, dt: float) -> None:
        self._survival_time += dt
        self._score_acc += SCORE_PER_SECOND * dt

        time_var = self._var_map.get("存活時間")
        if time_var is not None:
            time_var.value = round(self._survival_time, 1)

        score_var = self._var_map.get("分數")
        if score_var is not None:
            score_var.value = int(self._score_acc)

    def _check_player_obstacle_collision(self) -> bool:
        if self._player is None or not self._obstacles:
            return False

        # 略微內縮碰撞箱（各邊 4px），讓三角形／圓形體感更公平自然
        pad = 4.0
        px1 = self._player.x + pad
        py1 = self._player.y + pad
        px2 = self._player.x + self._player.width - pad
        py2 = self._player.y + self._player.height - pad

        for obs in self._obstacles:
            ox1 = obs.x + pad
            oy1 = obs.y + pad
            ox2 = obs.x + obs.width - pad
            oy2 = obs.y + obs.height - pad
            if px1 < ox2 and px2 > ox1 and py1 < oy2 and py2 > oy1:
                return True
        return False

    def _get_number_var(self, name: str, default: float) -> float:
        var = self._var_map.get(name)
        if var is None:
            return default
        return self._to_float(var.value, default)

    def _get_score(self) -> int:
        var = self._var_map.get("分數")
        if var is not None:
            return int(self._to_float(var.value, self._score_acc))
        return int(self._score_acc)

    @staticmethod
    def _to_float(value: Any, default: float = 0.0) -> float:
        if isinstance(value, bool) or value is None:
            return default
        try:
            num = float(value)
            return num if math.isfinite(num) else default
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _parse_bool(value: Any) -> bool | None:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("true", "是", "1"):
                return True
            if lowered in ("false", "否", "0"):
                return False
        return None

    @classmethod
    def _coerce_for_variable(cls, var: Variable, raw: Any) -> Any:
        if var.type == "boolean":
            parsed = cls._parse_bool(raw)
            return parsed if parsed is not None else bool(raw)
        if var.type == "number":
            num = cls._to_float(raw, 0.0)
            return int(num) if num.is_integer() else num
        return "" if raw is None else str(raw)

    @classmethod
    def _compare_values(cls, left: Any, operator: str, right: Any) -> bool:
        if isinstance(left, bool) or isinstance(right, bool):
            l_bool = cls._parse_bool(left)
            r_bool = cls._parse_bool(right)
            if l_bool is None:
                l_bool = bool(left)
            if r_bool is None:
                r_bool = bool(right)
            return l_bool == r_bool if operator == "=" else False

        l_num = cls._to_float(left, float("nan"))
        r_num = cls._to_float(right, float("nan"))
        if math.isfinite(l_num) and math.isfinite(r_num):
            if operator == "=":
                return math.isclose(l_num, r_num, rel_tol=1e-9, abs_tol=1e-9)
            if operator == ">":
                return l_num > r_num
            if operator == "<":
                return l_num < r_num
            return False

        l_str = "" if left is None else str(left).strip()
        r_str = "" if right is None else str(right).strip()
        if operator == "=":
            return l_str == r_str
        if operator == ">":
            return l_str > r_str
        if operator == "<":
            return l_str < r_str
        return False
