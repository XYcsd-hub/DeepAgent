"""
通用数据访问封装。

所有业务 Repository 继承 ``BaseRepository``，避免在 API 层直接拼 SQL。

实现了四个核心功能：
1. 单条查询：按主键或条件查询单条记录，找不到时可抛出 NotFoundError。
2. 列表分页：按条件分页查询并统计总数，支持排序。
3. 写入操作：创建、更新、删除记录并提交事务。
4. 条件清洗：自动忽略值为 None 的查询/更新条件。

核心流程：
1. 查询接口（get / get_or_404 / get_by）
按主键或条件查询单条记录
get 调用 Session.get 按主键查找；get_or_404 不存在时抛出 NotFoundError；get_by 使用 _clean 清洗条件后查询首条匹配记录。

2. 列表与统计（list / count）
分页返回记录与总数
list 限制页码与每页条数（最大 500），按条件统计总数并按指定字段排序返回；count 返回符合条件的记录数量。

3. 写入接口（create / update / delete）
维护记录并提交事务
create 构造模型、添加并提交后刷新；update 忽略 None 值更新字段后提交刷新；delete 删除对象并提交。

4. 条件清洗（_clean）
过滤无效查询条件
移除字典中值为 None 的条目，避免把 None 当作过滤条件传入查询或更新。
"""

from __future__ import annotations

from typing import Any, Generic, Sequence, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database.postgres.base import Base

ModelT = TypeVar("ModelT", bound=Base)


# 通用仓库基类
class BaseRepository(Generic[ModelT]):
    model: type[ModelT]

    # ---- 绑定数据库会话
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------ 查询
    # ---- 按主键查询（不存在返回 None）
    def get(self, obj_id: int) -> ModelT | None:
        return self.db.get(self.model, obj_id)

    # ---- 按主键查询（不存在抛出 NotFoundError）
    def get_or_404(self, obj_id: int, message: str | None = None) -> ModelT:
        obj = self.get(obj_id)
        if obj is None:
            raise NotFoundError(message or f"{self.model.__name__} 不存在: {obj_id}")
        return obj

    # ---- 按条件查询单条记录
    def get_by(self, **filters: Any) -> ModelT | None:
        stmt = select(self.model).filter_by(**self._clean(filters)).limit(1)
        return self.db.execute(stmt).scalar_one_or_none()

    # ---- 分页查询列表与总数
    def list(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        order_by: str | None = None,
        **filters: Any,
    ) -> tuple[Sequence[ModelT], int]:
        page = max(page, 1)
        # 限制单页最大条数，防止一次查询过多数据
        page_size = min(max(page_size, 1), 500)
        conditions = self._clean(filters)
        stmt = select(self.model).filter_by(**conditions)
        count_stmt = select(func.count()).select_from(self.model).filter_by(**conditions)
        total = self.db.execute(count_stmt).scalar_one()
        # 未指定排序字段时默认按 id 倒序
        column = getattr(self.model, order_by or "id")
        stmt = stmt.order_by(column.desc() if order_by is None else column)
        stmt = stmt.offset((page - 1) * page_size).limit(page_size)
        return self.db.execute(stmt).scalars().all(), total

    # ---- 按条件统计记录数
    def count(self, **filters: Any) -> int:
        stmt = (
            select(func.count())
            .select_from(self.model)
            .filter_by(**self._clean(filters))
        )
        return self.db.execute(stmt).scalar_one()

    # ------------------------------------------------------------------ 写入
    # ---- 创建记录并刷新
    def create(self, **data: Any) -> ModelT:
        obj = self.model(**data)
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    # ---- 更新记录（忽略 None 值）
    def update(self, obj: ModelT, **data: Any) -> ModelT:
        for key, value in data.items():
            if value is not None and hasattr(obj, key):
                setattr(obj, key, value)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    # ---- 删除记录
    def delete(self, obj: ModelT) -> None:
        self.db.delete(obj)
        self.db.commit()

    # ---- 清洗过滤条件（去掉 None）
    @staticmethod
    def _clean(filters: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in filters.items() if value is not None}
