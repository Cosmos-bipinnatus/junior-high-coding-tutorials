from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.models import Project, save_project

BASE_DIR = Path(__file__).resolve().parents[2]
SAVES_DIR = BASE_DIR / "saves"
PRESET_PARKOUR_PATH = BASE_DIR / "data" / "presets" / "parkour.json"

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class StorageError(Exception):
    """存檔或讀檔失敗時拋出的學生友善中文錯誤。"""


def clone_project(project: Project) -> Project:
    """透過序列化與反序列化建立專案深拷貝。"""
    return Project.from_dict(project.to_dict())


def is_preset_project(project: Project) -> bool:
    """判斷目前專案是否為預設跑酷教學場景。"""
    return project.id == "parkour_preset"


def suggest_save_filename(project: Project) -> str:
    """依據專案名稱產生安全的預設存檔檔名。"""
    raw_name = (project.name or "").strip()
    cleaned = _INVALID_FILENAME_CHARS.sub("_", raw_name).strip(". ")
    if not cleaned:
        cleaned = "場景存檔"
    if not cleaned.lower().endswith(".json"):
        cleaned = f"{cleaned}.json"
    return cleaned


def _normalize_legacy_project_dict(raw: Any) -> dict[str, Any]:
    """檢查並相容處理舊版或不完整的存檔字典格式。"""
    if not isinstance(raw, dict):
        raise StorageError("這個存檔格式無法辨識，請選擇正確的場景存檔（.json）。")

    project_id = raw.get("id")
    project_name = raw.get("name")
    if not isinstance(project_id, str) or not project_id.strip():
        raise StorageError("這個存檔缺少專案識別資料，可能是舊版或不相容的檔案。")
    if not isinstance(project_name, str) or not project_name.strip():
        raise StorageError("這個存檔缺少場景名稱，可能是舊版或不相容的檔案。")

    normalized = dict(raw)
    for list_key in ("libraries", "entities", "variables", "loop_blocks"):
        val = normalized.get(list_key)
        if val is None:
            normalized[list_key] = []
        elif not isinstance(val, list):
            raise StorageError("這個存檔的內容結構異常，無法還原至編輯器。")

    if normalized.get("background") is not None and not isinstance(normalized["background"], dict):
        raise StorageError("這個存檔的背景設定格式異常，無法還原至編輯器。")

    return normalized


def save_project_to_file(project: Project, path: str | Path) -> Path:
    """將專案儲存為 UTF-8 JSON 檔案並回傳實際儲存路徑。"""
    target = Path(path)
    if target.suffix.lower() != ".json":
        target = target.with_suffix(".json")

    try:
        for block in project.loop_blocks:
            block.validate_nesting(0)
        save_project(project, target)
    except ValueError as exc:
        raise StorageError(str(exc)) from exc
    except (OSError, TypeError) as exc:
        raise StorageError("儲存檔案失敗，請確認檔案名稱合法且資料夾具有寫入權限。") from exc

    return target


def load_project_from_file(path: str | Path) -> Project:
    """從指定路徑讀取 JSON 存檔並轉換為 Project，失敗時拋出中文友善錯誤。"""
    file_path = Path(path)
    if not file_path.is_file():
        raise StorageError("找不到指定的存檔檔案，可能已被移動或刪除。")

    try:
        with file_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StorageError("這個存檔不是有效的場景檔案或內容已損壞，無法讀取。") from exc
    except OSError as exc:
        raise StorageError("讀取存檔時發生錯誤，請確認檔案是否可存取。") from exc

    normalized = _normalize_legacy_project_dict(raw)

    try:
        return Project.from_dict(normalized)
    except ValueError as exc:
        message = str(exc)
        if "條件判斷巢狀" in message:
            raise StorageError(message) from exc
        raise StorageError("這個存檔內容格式異常或與目前版本不相容，請選擇其他存檔。") from exc
    except (KeyError, TypeError, AttributeError) as exc:
        raise StorageError("這個存檔缺少必要欄位或與目前版本不相容，請選擇其他存檔。") from exc


def load_parkour_preset() -> Project:
    """載入預設的「跑酷閃避障礙物」場景。"""
    try:
        return load_project_from_file(PRESET_PARKOUR_PATH)
    except StorageError as exc:
        raise StorageError(
            "找不到或無法讀取「跑酷閃避障礙物」預設場景檔案，請確認資料夾內容是否完整。"
        ) from exc
