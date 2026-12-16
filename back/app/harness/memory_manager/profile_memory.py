"""
用户画像记忆：以 JSON 形式保存客户偏好 / 会员等级 / 标签 / 备注，缓存优先、本地兜底。

读取顺序为 Redis 缓存 -> 进程内缓存 -> 数据库占位方法；写入时同步进程内缓存、
Redis 缓存与数据库占位方法。24 表规范中没有 memories 表，实际仅保存在 Redis / 进程内。

核心功能：
1. get()：读取画像并与默认结构合并，缺失时返回默认画像。
2. update()：按字段合并更新画像（列表字段追加去重），并持久化。
3. save()：整体保存画像到进程内缓存与 Redis。
4. notes() / count() / stats()：读取备注、统计进程内缓存画像数量。
5. _merge()：合并画像字段（列表去重、字典浅合并、忽略 None）。

核心流程：
1. 画像读取（ProfileMemory.get）
按缓存顺序加载并合并
以 _default 生成默认画像，依次尝试读取 Redis 缓存、进程内 _local 缓存与数据库占位方法 _load_db，命中后用 _merge 与默认结构合并返回。

2. 画像更新（ProfileMemory.update）
按字段增量合并
读取现有画像后逐字段应用变更，preferences / tags / notes 列表追加去重，其余非 None 字段直接覆盖，更新 owner_id 与 updated_at 后调用 save 持久化。

3. 画像保存（ProfileMemory.save）
写入进程内与 Redis 缓存
用 _merge 合并默认结构并补全 owner_id 与 updated_at，写入 _local 字典后尝试通过 cache_repository.set_json 写入 Redis（带 7 天 TTL），失败仅告警，并调用 _save_db 占位方法。

4. 字段合并（ProfileMemory._merge）
规范化字段合并规则
两边均为列表时去重追加，均为字典时浅合并，其余情况仅覆盖非 None 值。

5. 统计与备注（notes / count / stats）
查看画像附加信息
notes 返回画像备注列表，count 统计进程内缓存的画像数量，stats 返回画像数量与作用域标识。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.database.redis.cache_repository import cache_repository

logger = logging.getLogger(__name__)

# 画像缓存键前缀
_PROFILE_PREFIX = "cs:memory:profile:"
# 画像作用域标识
_SCOPE_PROFILE = "profile"
# 画像缓存过期时间：7 天（秒）
_PROFILE_TTL = 7 * 24 * 3600


# 当前 UTC ISO 时间
def _utcnow_iso() -> str:
    """当前 UTC ISO 时间。"""
    return datetime.now(timezone.utc).isoformat()


# 用户画像记忆（JSON 字典）
class ProfileMemory:
    """用户画像记忆（JSON 字典）。"""

    # 初始化线程锁、进程内缓存、键前缀与数据库告警标记
    def __init__(self, prefix: str = _PROFILE_PREFIX) -> None:
        self._lock = threading.RLock()
        self._local: dict[str, dict[str, Any]] = {}
        self.prefix = prefix
        self._db_warned = False

    # 生成画像缓存键
    def _key(self, owner_id: str) -> str:
        """缓存键。"""
        return f"{self.prefix}{owner_id}"

    # 默认画像结构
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
    # 获取用户画像（不存在时返回默认结构）
    def get(self, owner_id: str) -> dict[str, Any]:
        """获取用户画像（不存在时返回默认结构）。"""
        owner_id = str(owner_id or "")
        profile = self._default(owner_id)
        # 属主 ID 为空直接返回默认画像
        if not owner_id:
            return profile

        # 优先读取 Redis 缓存，并与默认结构合并
        try:
            cached = cache_repository.get_json(self._key(owner_id))
            if isinstance(cached, dict) and cached:
                return self._merge(profile, cached)
        except Exception as exc:  # pragma: no cover
            logger.warning("读取画像缓存失败(%s): %s", owner_id, exc)

        # 其次读取进程内缓存
        with self._lock:
            local = self._local.get(owner_id)
        if local:
            return self._merge(profile, local)

        # 最后尝试数据库（当前为占位实现，通常返回 None）
        db_profile = self._load_db(owner_id)
        if db_profile:
            return self._merge(profile, db_profile)
        return profile

    # 合并更新用户画像并持久化
    def update(self, owner_id: str, fields: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        """合并更新用户画像并持久化。"""
        owner_id = str(owner_id or "")
        profile = self.get(owner_id)
        changes = dict(fields or {})
        changes.update(kwargs)
        # 逐字段合并：列表字段追加去重，其余非 None 字段直接覆盖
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

    # 整体保存画像到进程内缓存与 Redis
    def save(self, owner_id: str, profile: dict[str, Any]) -> dict[str, Any]:
        """整体保存画像。"""
        owner_id = str(owner_id or "")
        value = self._merge(self._default(owner_id), profile)
        value["owner_id"] = owner_id
        # 保留调用方提供的时间戳，否则生成当前时间
        value["updated_at"] = value.get("updated_at") or _utcnow_iso()
        with self._lock:
            self._local[owner_id] = value
        # 尝试写入 Redis 缓存，失败仅告警
        try:
            cache_repository.set_json(self._key(owner_id), value, ttl=_PROFILE_TTL)
        except Exception as exc:  # pragma: no cover
            logger.warning("写入画像缓存失败(%s): %s", owner_id, exc)
        self._save_db(owner_id, value)
        return dict(value)

    # 读取画像中的备注列表
    def notes(self, owner_id: str) -> list[str]:
        """读取画像中的备注列表。"""
        return list(self.get(owner_id).get("notes") or [])

    # 统计进程内已缓存的画像数量
    def count(self) -> int:
        """进程内已缓存的画像数量。"""
        with self._lock:
            return len(self._local)

    # 画像统计信息
    def stats(self) -> dict[str, Any]:
        """画像统计。"""
        return {"profiles": self.count(), "scope": _SCOPE_PROFILE}

    # ------------------------------------------------------------------ 内部
    # 合并画像字段（列表去重、字典浅合并、忽略 None）
    @staticmethod
    def _merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
        """合并画像字段（列表去重、字典浅合并）。"""
        merged = dict(base)
        for key, value in (extra or {}).items():
            # 两边都是列表时做去重追加
            if isinstance(value, list) and isinstance(merged.get(key), list):
                items = list(merged[key])
                for item in value:
                    if item not in items:
                        items.append(item)
                merged[key] = items
            # 两边都是字典时做浅合并
            elif isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            # 其余情况只覆盖非 None 值
            elif value is not None:
                merged[key] = value
        return merged

    # 保存画像到数据库（当前无 memories 表，占位实现）
    def _save_db(self, owner_id: str, profile: dict[str, Any]) -> None:
        """24 表规范中没有 memories 表，画像仅保存在 Redis/进程内。"""
        return None

    # 从数据库读取画像（当前无 memories 表，占位实现）
    def _load_db(self, owner_id: str) -> dict[str, Any] | None:
        """24 表规范中没有 memories 表，画像从 Redis/进程内读取。"""
        return None


# 全局单例
profile_memory = ProfileMemory()
