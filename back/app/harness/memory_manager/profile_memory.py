"""用户画像记忆：以 JSON 形式保存客户偏好/会员等级，缓存优先、DB 兜底。"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.database.redis.cache_repository import cache_repository

logger = logging.getLogger(__name__)

_PROFILE_PREFIX = "cs:memory:profile:"
_SCOPE_PROFILE = "profile"
_PROFILE_TTL = 7 * 24 * 3600


def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


class ProfileMemory:
    """用户画像记忆（JSON 字典）。"""

    def __init__(self, prefix: str = _PROFILE_PREFIX) -> None:
        self._lock = threading.RLock()
        self._local: dict[str, dict[str, Any]] = {}
        self.prefix = prefix
        self._db_warned = False

    def _key(self, owner_id: str) -> str:
        """缓存键。"""
        return f"{self.prefix}{owner_id}"

    @staticmethod
    def _default(owner_id: str) -> dict[str, Any]:
        """默认画像结构。"""
        return {
            "owner_id": str(owner_id or ""),
            "name": None,
            "level": "普通会员",
            "preferences": [],
            "tags": [],
            "notes": [],
            "updated_at": None,
        }

    # ------------------------------------------------------------------ 读写
    def get(self, owner_id: str) -> dict[str, Any]:
        """获取用户画像（不存在时返回默认结构）。"""
        owner_id = str(owner_id or "")
        profile = self._default(owner_id)
        if not owner_id:
            return profile

        try:
            cached = cache_repository.get_json(self._key(owner_id))
            if isinstance(cached, dict) and cached:
                return self._merge(profile, cached)
        except Exception as exc:  # pragma: no cover
            logger.warning("读取画像缓存失败(%s): %s", owner_id, exc)

        with self._lock:
            local = self._local.get(owner_id)
        if local:
            return self._merge(profile, local)

        db_profile = self._load_db(owner_id)
        if db_profile:
            return self._merge(profile, db_profile)
        return profile

    def update(self, owner_id: str, fields: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        """合并更新用户画像并持久化。"""
        owner_id = str(owner_id or "")
        profile = self.get(owner_id)
        changes = dict(fields or {})
        changes.update(kwargs)
        for key, value in changes.items():
            if key in {"preferences", "tags", "notes"} and isinstance(value, (list, tuple)):
                existing = list(profile.get(key) or [])
                for item in value:
                    if item not in existing:
                        existing.append(item)
                profile[key] = existing
            elif value is not None:
                profile[key] = value
        profile["owner_id"] = owner_id
        profile["updated_at"] = _utcnow_iso()
        self.save(owner_id, profile)
        return dict(profile)

    def save(self, owner_id: str, profile: dict[str, Any]) -> dict[str, Any]:
        """整体保存画像。"""
        owner_id = str(owner_id or "")
        value = self._merge(self._default(owner_id), profile)
        value["owner_id"] = owner_id
        value["updated_at"] = value.get("updated_at") or _utcnow_iso()
        with self._lock:
            self._local[owner_id] = value
        try:
            cache_repository.set_json(self._key(owner_id), value, ttl=_PROFILE_TTL)
        except Exception as exc:  # pragma: no cover
            logger.warning("写入画像缓存失败(%s): %s", owner_id, exc)
        self._save_db(owner_id, value)
        return dict(value)

    def notes(self, owner_id: str) -> list[str]:
        """读取画像中的备注列表。"""
        return list(self.get(owner_id).get("notes") or [])

    def count(self) -> int:
        """进程内已缓存的画像数量。"""
        with self._lock:
            return len(self._local)

    def stats(self) -> dict[str, Any]:
        """画像统计。"""
        return {"profiles": self.count(), "scope": _SCOPE_PROFILE}

    # ------------------------------------------------------------------ 内部
    @staticmethod
    def _merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
        """合并画像字段（列表去重、字典浅合并）。"""
        merged = dict(base)
        for key, value in (extra or {}).items():
            if isinstance(value, list) and isinstance(merged.get(key), list):
                items = list(merged[key])
                for item in value:
                    if item not in items:
                        items.append(item)
                merged[key] = items
            elif isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            elif value is not None:
                merged[key] = value
        return merged

    def _save_db(self, owner_id: str, profile: dict[str, Any]) -> None:
        """24 表规范中没有 memories 表，画像仅保存在 Redis/进程内。"""
        return None

    def _load_db(self, owner_id: str) -> dict[str, Any] | None:
        """24 表规范中没有 memories 表，画像从 Redis/进程内读取。"""
        return None


# 全局单例
profile_memory = ProfileMemory()
