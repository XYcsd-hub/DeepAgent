"""
数据访问封装。

导出通用仓库基类：
1. BaseRepository：提供查询、分页列表、统计与增删改等通用 CRUD 能力，
   所有业务 Repository 继承它，避免在 API 层直接拼 SQL。

核心流程：
1. 仓库基类导入（BaseRepository）
加载通用仓储实现
从 base 模块导入 BaseRepository，作为本包唯一对外能力。

2. 模块导出配置（__all__）
限定公开接口
通过 __all__ 仅暴露 BaseRepository，避免外部依赖内部实现细节。

3. 业务仓库继承（BaseRepository 子类）
复用通用 CRUD
业务 Repository 继承 BaseRepository 获得查询、分页、统计与增删改能力。
"""

from app.database.postgres.repositories.base import BaseRepository

__all__ = ["BaseRepository"]
