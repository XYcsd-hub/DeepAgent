"""
Milvus 数据访问层。

导出向量库连接管理与集合管理器：
1. 连接管理：get_milvus / milvus_health / close_milvus。
2. 集合操作：CollectionManager 负责集合创建、写入、删除、检索与统计。

核心流程：
1. 连接管理导出（get_milvus / milvus_health / close_milvus）
统一暴露向量库连接入口
从 connection 模块导出客户端获取、健康检查与连接释放函数，供上层按需调用。

2. 集合管理导出（CollectionManager）
统一暴露集合操作入口
从 collection_manager 模块导出集合管理器，覆盖集合创建、写入、删除、检索与统计操作。

3. 公开接口清单（__all__）
限定模块导出范围
通过 __all__ 声明 CollectionManager、get_milvus、milvus_health、close_milvus 四个对外符号。
"""

from app.database.milvus.collection_manager import CollectionManager
from app.database.milvus.connection import close_milvus, get_milvus, milvus_health

__all__ = ["CollectionManager", "get_milvus", "milvus_health", "close_milvus"]
