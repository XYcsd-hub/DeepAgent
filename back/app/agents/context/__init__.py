"""
上下文管理子包。

负责会话上下文与记忆的构建和管理，包括上下文压缩、历史摘要与回答消息组装，
为主控 Agent 的规划、执行与回答阶段提供统一的上下文支持。

核心流程：
1. 上下文收集（ContextManager.build_context）
汇总会话信息
从记忆管理器读取历史与长期记忆，调用 ContextCompressor 压缩历史并生成记忆文本，返回共享上下文字典。

2. 历史压缩（ContextCompressor.compress）
控制历史长度
保留最近 window_size 条消息原文并截断超长内容，将更早的消息经 summarize 折叠为摘要。

3. 消息组装（ContextManager.build_messages）
生成 LLM 输入
拼接系统提示词、客服提示词、技能指令、会话记忆与早期摘要，再追加最近消息、工具结果和当前问题。
"""
