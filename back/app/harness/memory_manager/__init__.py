"""记忆管理子包：短期 / 摘要 / 长期 / 画像记忆与检索、上下文组装。

职责说明：
为 Agent 提供多层次的记忆存储与读取能力，并统一组装为大模型可用的上下文提示。
包含以下核心模块：
1. short_term_memory：基于 Redis 的会话窗口短期记忆，不可用时降级进程内存储。
2. summary_memory：会话摘要记忆，把长会话压缩成确定性中文摘要。
3. long_term_memory：长期向量记忆，基于 Milvus 并支持内存向量兜底。
4. profile_memory：用户画像记忆，保存客户偏好、会员等级与标签。
5. memory_retriever：融合向量检索与关键词检索的记忆检索器。
6. memory_context：把四类记忆整理为结构化上下文与中文提示文本。
7. memory_manager：记忆统一管理入口，对上层提供一致的读写与快照接口。

核心流程：
1. 存储组件导入（short_term / summary / long_term / profile）
提供四类记忆存储
从对应模块导入 ShortTermMemory、SummaryMemory、LongTermMemory、ProfileMemory 及其全局单例与 embed_text 工具函数。

2. 检索与上下文导入（memory_retriever / memory_context）
提供检索与上下文组装
从 memory_retriever 导入 MemoryRetriever 与单例 memory_retriever，从 memory_context 导入 MemoryContextBuilder 与单例 memory_context_builder。

3. 统一管理导入（memory_manager）
提供统一记忆入口
从 memory_manager 导入 MemoryManager 与全局单例 memory_manager。

4. 接口导出（__all__）
对外暴露记忆管理接口
通过 __all__ 声明对外导出的类、单例与工具函数，供 Agent 与 API 层统一引用。
"""

from app.harness.memory_manager.long_term_memory import (
    LongTermMemory,
    embed_text,
    long_term_memory,
)
from app.harness.memory_manager.memory_context import (
    MemoryContextBuilder,
    memory_context_builder,
)
from app.harness.memory_manager.memory_manager import MemoryManager, memory_manager
from app.harness.memory_manager.memory_retriever import (
    MemoryRetriever,
    memory_retriever,
)
from app.harness.memory_manager.profile_memory import ProfileMemory, profile_memory
from app.harness.memory_manager.short_term_memory import (
    ShortTermMemory,
    short_term_memory,
)
from app.harness.memory_manager.summary_memory import SummaryMemory, summary_memory

__all__ = [
    "ShortTermMemory",
    "short_term_memory",
    "SummaryMemory",
    "summary_memory",
    "LongTermMemory",
    "long_term_memory",
    "embed_text",
    "ProfileMemory",
    "profile_memory",
    "MemoryRetriever",
    "memory_retriever",
    "MemoryContextBuilder",
    "memory_context_builder",
    "MemoryManager",
    "memory_manager",
]
