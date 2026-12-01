from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.models import Block, Project, Variable, load_json

BASE_DIR = Path(__file__).resolve().parents[2]
CATALOG_DIR = BASE_DIR / "data" / "catalog"

# 特定動作方塊隱含依賴的參數變數名稱
IMPLICIT_ACTION_VARIABLES: dict[str, tuple[str, ...]] = {
    "jump": ("跳躍高度",),
    "move_left": ("移動步距",),
    "move_right": ("移動步距",),
    "spawn_and_move_obstacles": ("障礙物速度",),
    "update_score_and_timer": ("分數", "存活時間"),
}


@lru_cache(maxsize=1)
def _load_library_catalog() -> tuple[dict[str, str], dict[tuple[str, str], dict[str, Any]]]:
    """讀取函式庫目錄，回傳 (函式庫名稱對照表, 項目規格對照表)。"""
    raw = load_json(CATALOG_DIR / "libraries.json")
    lib_names: dict[str, str] = {}
    item_specs: dict[tuple[str, str], dict[str, Any]] = {}

    for lib in raw.get("libraries", []):
        lib_id = str(lib["id"])
        lib_names[lib_id] = str(lib.get("name", lib_id))
        for item in lib.get("items", []):
            action_id = str(item["id"])
            item_specs[(lib_id, action_id)] = item

    return lib_names, item_specs


def _is_valid_number(value: Any) -> bool:
    """檢查值是否為合法的有限數字（排除布林值、空字串與非數字文字）。"""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(float(value))
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return False
        try:
            num = float(stripped)
            return math.isfinite(num)
        except ValueError:
            return False
    return False


def _format_raw_value(value: Any) -> str:
    if value is None:
        return "（空白）"
    text = str(value).strip()
    return f"「{text}」" if text else "（空白）"


def _add_error(errors: dict[str, list[str]], item_id: str, message: str) -> None:
    bucket = errors.setdefault(item_id, [])
    if message not in bucket:
        bucket.append(message)


def _validate_params(
    *,
    owner_id: str,
    owner_label: str,
    params_spec: list[dict[str, Any]],
    params_dict: dict[str, Any],
    var_map: dict[str, Variable],
    errors: dict[str, list[str]],
    is_condition: bool = False,
) -> None:
    """檢查動作或條件的參數（未勾選變數、數字格式錯誤、無效選項）。"""
    prefix = "條件" if is_condition else "方塊"
    selected_var_name = str(params_dict.get("variable", "") or "").strip()

    for spec in params_spec:
        p_name = str(spec["name"])
        p_label = str(spec.get("label", p_name))
        p_type = str(spec.get("type", "string"))
        val = params_dict.get(p_name, spec.get("default", ""))

        if p_type == "variable":
            var_name = str(val or "").strip()
            if not var_name:
                _add_error(
                    errors,
                    owner_id,
                    f"{prefix}「{owner_label}」尚未選擇變數：請從「{p_label}」下拉選單選擇一個變數。",
                )
            elif var_name not in var_map:
                _add_error(
                    errors,
                    owner_id,
                    f"{prefix}「{owner_label}」使用了不存在的變數「{var_name}」：請在「2. 設置參數」確認變數名稱，或改選其他變數。",
                )
            elif not var_map[var_name].checked:
                _add_error(
                    errors,
                    owner_id,
                    f"{prefix}「{owner_label}」使用了未勾選的變數「{var_name}」：請到上方「2. 設置參數」勾選啟用「{var_name}」，或改用其他已勾選的變數。",
                )

        elif p_type == "number":
            if not _is_valid_number(val):
                _add_error(
                    errors,
                    owner_id,
                    f"{prefix}「{owner_label}」的「{p_label}」格式錯誤（目前為{_format_raw_value(val)}）：請輸入合法的數字，例如 1 或 -1。",
                )

        elif p_type == "value":
            var_obj = var_map.get(selected_var_name)
            var_type = var_obj.type if var_obj else "number"
            if var_type == "number":
                if not _is_valid_number(val):
                    _add_error(
                        errors,
                        owner_id,
                        f"{prefix}「{owner_label}」的「{p_label}」格式錯誤（目前為{_format_raw_value(val)}）：請輸入合法的數字，例如 0 或 10。",
                    )
            elif var_type == "boolean":
                valid_bool = isinstance(val, bool) or (
                    isinstance(val, str) and val.strip().lower() in {"true", "false", "1", "0", "是", "否"}
                )
                if not valid_bool:
                    _add_error(
                        errors,
                        owner_id,
                        f"{prefix}「{owner_label}」的「{p_label}」請選擇「是」或「否」。",
                    )

        elif p_type == "select":
            options = [str(opt) for opt in spec.get("options", [])]
            str_val = "" if val is None else str(val)
            if options and str_val not in options:
                _add_error(
                    errors,
                    owner_id,
                    f"{prefix}「{owner_label}」的「{p_label}」選項無效：請從下拉選單重新選擇。",
                )


def _validate_block(
    block: Block,
    enabled_libs: set[str],
    var_map: dict[str, Variable],
    lib_names: dict[str, str],
    item_specs: dict[tuple[str, str], dict[str, Any]],
    errors: dict[str, list[str]],
) -> None:
    """遞迴檢查單一方塊及其子方塊。"""
    if not block.enabled:
        return

    item_spec = item_specs.get((block.library_id, block.action_id))
    action_label = str(item_spec.get("name", block.action_id)) if item_spec else block.action_id
    lib_label = lib_names.get(block.library_id, block.library_id)

    # 1. 檢查方塊本身所屬函式庫是否已勾選
    if block.library_id not in enabled_libs:
        _add_error(
            errors,
            block.id,
            f"尚未引用「{lib_label}」：請到上方「1. 引用函式庫」勾選「{lib_label}」，才能使用「{action_label}」。",
        )

    # 2. 檢查條件判斷方塊的條件設定
    if block.kind == "control":
        if block.condition is None:
            _add_error(
                errors,
                block.id,
                "「如果 / 否則」尚未設定判斷條件：請在條件下拉選單中選擇一個條件。",
            )
        else:
            cond = block.condition
            cond_spec = item_specs.get((cond.library_id, cond.action_id))
            cond_label = str(cond_spec.get("name", cond.action_id)) if cond_spec else cond.action_id
            cond_lib_label = lib_names.get(cond.library_id, cond.library_id)

            if cond.library_id not in enabled_libs:
                _add_error(
                    errors,
                    block.id,
                    f"條件尚未引用「{cond_lib_label}」：請到上方「1. 引用函式庫」勾選「{cond_lib_label}」，才能使用條件「{cond_label}」。",
                )

            if cond_spec and cond_spec.get("params"):
                _validate_params(
                    owner_id=block.id,
                    owner_label=cond_label,
                    params_spec=cond_spec["params"],
                    params_dict=cond.params,
                    var_map=var_map,
                    errors=errors,
                    is_condition=True,
                )

        # 遞迴檢查「那麼」與「否則」子方塊
        for child in block.then_blocks:
            _validate_block(child, enabled_libs, var_map, lib_names, item_specs, errors)
        for child in block.else_blocks:
            _validate_block(child, enabled_libs, var_map, lib_names, item_specs, errors)
    else:
        # 3. 檢查一般動作方塊的參數
        if item_spec and item_spec.get("params"):
            _validate_params(
                owner_id=block.id,
                owner_label=action_label,
                params_spec=item_spec["params"],
                params_dict=block.params,
                var_map=var_map,
                errors=errors,
                is_condition=False,
            )

        # 4. 檢查特定動作方塊隱含使用的參數變數是否已勾選啟用
        for required_var in IMPLICIT_ACTION_VARIABLES.get(block.action_id, ()):
            var_obj = var_map.get(required_var)
            if var_obj is not None and not var_obj.checked:
                _add_error(
                    errors,
                    block.id,
                    f"「{action_label}」需要使用變數「{required_var}」：請到上方「2. 設置參數」勾選啟用「{required_var}」。",
                )


def validate_project(project: Project) -> dict[str, list[str]]:
    """對 Project 進行靜態檢查，回傳「項目 ID -> 學生友善中文錯誤訊息清單」。

    項目 ID 規則：
    - 背景時間流速：``"background:time_scale"``
    - 設置參數變數：``"var:<變數名稱>"``
    - 迴圈區方塊：``block.id``
    """
    errors: dict[str, list[str]] = {}
    lib_names, item_specs = _load_library_catalog()

    # 1. 檢查背景時間流速
    if project.background is not None:
        ts = project.background.time_scale
        if not _is_valid_number(ts):
            _add_error(
                errors,
                "background:time_scale",
                f"「時間流速」輸入格式錯誤（目前為{_format_raw_value(ts)}）：請輸入大於 0 的數字，例如 1.0 或 1.2。",
            )
        elif float(str(ts).strip()) <= 0:
            _add_error(
                errors,
                "background:time_scale",
                "「時間流速」必須大於 0：請輸入正數，例如 1.0。",
            )

    # 2. 檢查設置參數中的數值變數格式
    var_map: dict[str, Variable] = {}
    for var in project.variables:
        var_map[var.name] = var
        if var.checked and var.type == "number":
            if not _is_valid_number(var.value):
                _add_error(
                    errors,
                    f"var:{var.name}",
                    f"參數「{var.name}」的數值格式錯誤（目前為{_format_raw_value(var.value)}）：請輸入合法的數字，例如 0 或 5。",
                )

    # 3. 檢查迴圈區所有已啟用方塊
    enabled_libs = set(project.libraries)
    for block in project.loop_blocks:
        _validate_block(block, enabled_libs, var_map, lib_names, item_specs, errors)

    return errors
