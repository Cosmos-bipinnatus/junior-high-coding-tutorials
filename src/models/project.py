from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_CONDITION_NESTING = 2


@dataclass
class Variable:
    """代表專案或角色擁有的參數變數。"""

    name: str
    type: str  # "number" | "boolean" | "string"
    value: Any
    checked: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Variable:
        return cls(
            name=str(data["name"]),
            type=str(data.get("type", "number")),
            value=data.get("value"),
            checked=bool(data.get("checked", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "value": self.value,
            "checked": self.checked,
        }


@dataclass
class Condition:
    """代表條件判斷方塊的條件設定。"""

    library_id: str
    action_id: str
    params: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Condition:
        return cls(
            library_id=str(data["library_id"]),
            action_id=str(data["action_id"]),
            params=dict(data.get("params", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "library_id": self.library_id,
            "action_id": self.action_id,
            "params": dict(self.params),
        }


@dataclass
class Block:
    """代表迴圈區中的單一程式方塊，支援最多 2 層條件判斷巢狀。"""

    id: str
    library_id: str
    action_id: str
    kind: str = "action"  # "action" | "control"
    enabled: bool = True
    params: dict[str, Any] = field(default_factory=dict)
    condition: Condition | None = None
    then_blocks: list[Block] = field(default_factory=list)
    else_blocks: list[Block] = field(default_factory=list)

    def max_condition_depth(self, current_depth: int = 0) -> int:
        """計算此方塊及其子方塊的最大條件巢狀深度。"""
        if self.kind != "control":
            return current_depth

        next_depth = current_depth + 1
        child_depths = [
            child.max_condition_depth(next_depth)
            for child in (*self.then_blocks, *self.else_blocks)
        ]
        return max([next_depth, *child_depths])

    def validate_nesting(self, current_depth: int = 0) -> None:
        """檢查條件判斷巢狀是否超過上限（最多 2 層）。"""
        if self.kind == "control":
            next_depth = current_depth + 1
            if next_depth > MAX_CONDITION_NESTING:
                raise ValueError(
                    f"條件判斷巢狀最多只能有 {MAX_CONDITION_NESTING} 層（方塊 '{self.id}' 超過上限）。"
                )
            for child in (*self.then_blocks, *self.else_blocks):
                child.validate_nesting(next_depth)

    @classmethod
    def from_dict(cls, data: dict[str, Any], current_depth: int = 0) -> Block:
        kind = str(data.get("kind", "action"))
        next_depth = current_depth + 1 if kind == "control" else current_depth
        if kind == "control" and next_depth > MAX_CONDITION_NESTING:
            block_id = data.get("id", "<unknown>")
            raise ValueError(
                f"條件判斷巢狀最多只能有 {MAX_CONDITION_NESTING} 層（方塊 '{block_id}' 超過上限）。"
            )

        raw_condition = data.get("condition")
        condition = Condition.from_dict(raw_condition) if raw_condition else None

        then_blocks = [
            cls.from_dict(item, next_depth) for item in data.get("then_blocks", [])
        ]
        else_blocks = [
            cls.from_dict(item, next_depth) for item in data.get("else_blocks", [])
        ]

        return cls(
            id=str(data["id"]),
            library_id=str(data["library_id"]),
            action_id=str(data["action_id"]),
            kind=kind,
            enabled=bool(data.get("enabled", True)),
            params=dict(data.get("params", {})),
            condition=condition,
            then_blocks=then_blocks,
            else_blocks=else_blocks,
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id,
            "library_id": self.library_id,
            "action_id": self.action_id,
            "kind": self.kind,
            "enabled": self.enabled,
        }
        if self.kind == "control":
            result["condition"] = self.condition.to_dict() if self.condition else None
            result["then_blocks"] = [b.to_dict() for b in self.then_blocks]
            result["else_blocks"] = [b.to_dict() for b in self.else_blocks]
        else:
            result["params"] = dict(self.params)
        return result


@dataclass
class Entity:
    """代表舞台上的角色或障礙物物件。"""

    id: str
    name: str
    role: str  # "player" | "obstacle"
    shape: str  # "circle" | "triangle" | "rectangle"
    color: str
    width: int
    height: int
    x: float
    y: float
    image_path: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Entity:
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            role=str(data.get("role", "player")),
            shape=str(data.get("shape", "circle")),
            color=str(data.get("color", "#3B82F6")),
            width=int(data.get("width", 40)),
            height=int(data.get("height", 40)),
            x=float(data.get("x", 0)),
            y=float(data.get("y", 0)),
            image_path=str(data.get("image_path", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "role": self.role,
            "shape": self.shape,
            "color": self.color,
            "width": self.width,
            "height": self.height,
            "x": self.x,
            "y": self.y,
            "image_path": self.image_path,
        }


@dataclass
class Background:
    """代表舞台背景與時間流速設定。"""

    id: str
    name: str
    color: str
    ground_color: str = "#64748B"
    time_scale: float = 1.0
    image_path: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Background:
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            color=str(data.get("color", "#E0F2FE")),
            ground_color=str(data.get("ground_color", "#64748B")),
            time_scale=float(data.get("time_scale", 1.0)),
            image_path=str(data.get("image_path", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "color": self.color,
            "ground_color": self.ground_color,
            "time_scale": self.time_scale,
            "image_path": self.image_path,
        }


@dataclass
class Project:
    """代表完整的教學專案設定（函式庫、背景、物件、變數與迴圈方塊）。"""

    id: str
    name: str
    description: str = ""
    libraries: list[str] = field(default_factory=list)
    background: Background | None = None
    entities: list[Entity] = field(default_factory=list)
    variables: list[Variable] = field(default_factory=list)
    loop_blocks: list[Block] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Project:
        raw_bg = data.get("background")
        background = Background.from_dict(raw_bg) if raw_bg else None

        entities = [Entity.from_dict(e) for e in data.get("entities", [])]
        variables = [Variable.from_dict(v) for v in data.get("variables", [])]
        loop_blocks = [Block.from_dict(b, current_depth=0) for b in data.get("loop_blocks", [])]

        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            description=str(data.get("description", "")),
            libraries=[str(lib) for lib in data.get("libraries", [])],
            background=background,
            entities=entities,
            variables=variables,
            loop_blocks=loop_blocks,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "libraries": list(self.libraries),
            "background": self.background.to_dict() if self.background else None,
            "entities": [e.to_dict() for e in self.entities],
            "variables": [v.to_dict() for v in self.variables],
            "loop_blocks": [b.to_dict() for b in self.loop_blocks],
        }


def load_json(path: str | Path) -> dict[str, Any]:
    """讀取 UTF-8 JSON 檔案並回傳字典。"""
    file_path = Path(path)
    with file_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_project(path: str | Path) -> Project:
    """從 JSON 檔案讀取並轉換為 Project 資料物件。"""
    data = load_json(path)
    return Project.from_dict(data)


def save_project(project: Project, path: str | Path) -> None:
    """將 Project 資料物件序列化並儲存為 UTF-8 JSON 檔案。"""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("w", encoding="utf-8") as f:
        json.dump(project.to_dict(), f, ensure_ascii=False, indent=2)
