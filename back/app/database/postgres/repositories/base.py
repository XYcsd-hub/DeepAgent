"""通用数据访问封装。

所有业务 Repository 继承 ``BaseRepository``，避免在 API 层直接拼 SQL。
"""

from __future__ import annotations

from typing import Any, Generic, Sequence, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database.postgres.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    model: type[ModelT]

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------ 查询
    def get(self, obj_id: int) -> ModelT | None:
        return self.db.get(self.model, obj_id)

    def get_or_404(self, obj_id: int, message: str | None = None) -> ModelT:
        obj = self.get(obj_id)
        if obj is None:
            raise NotFoundError(message or f"{self.model.__name__} 不存在: {obj_id}")
        return obj

    def get_by(self, **filters: Any) -> ModelT | None:
        stmt = select(self.model).filter_by(**self._clean(filters)).limit(1)
        return self.db.execute(stmt).scalar_one_or_none()

    def list(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        order_by: str | None = None,
        **filters: Any,
    ) -> tuple[Sequence[ModelT], int]:
        page = max(page, 1)
        page_size = min(max(page_size, 1), 500)
        conditions = self._clean(filters)
        stmt = select(self.model).filter_by(**conditions)
        count_stmt = select(func.count()).select_from(self.model).filter_by(**conditions)
        total = self.db.execute(count_stmt).scalar_one()
        column = getattr(self.model, order_by or "id")
        stmt = stmt.order_by(column.desc() if order_by is None else column)
        stmt = stmt.offset((page - 1) * page_size).limit(page_size)
        return self.db.execute(stmt).scalars().all(), total

    def count(self, **filters: Any) -> int:
        stmt = (
            select(func.count())
            .select_from(self.model)
            .filter_by(**self._clean(filters))
        )
        return self.db.execute(stmt).scalar_one()

    # ------------------------------------------------------------------ 写入
    def create(self, **data: Any) -> ModelT:
        obj = self.model(**data)
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def update(self, obj: ModelT, **data: Any) -> ModelT:
        for key, value in data.items():
            if value is not None and hasattr(obj, key):
                setattr(obj, key, value)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def delete(self, obj: ModelT) -> None:
        self.db.delete(obj)
        self.db.commit()

    @staticmethod
    def _clean(filters: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in filters.items() if value is not None}
