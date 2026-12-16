"""提示词子包。

集中管理智能客服系统使用的各类提示词模板：
1. ``system_prompt``：主控 Agent 的角色、能力边界与输出规范。
2. ``customer_service_prompt``：客服话术规范、意图标签与兜底回复模板。
3. ``task_prompt``：计划生成、子 Agent 任务、最终回答与反思提示词构造。

核心流程：
1. 系统提示词拼装（build_system_prompt）
提供角色与工具规范
主控 Agent 从 system_prompt 获取角色设定、工具使用说明和回答质量要求。

2. 客服话术与意图映射（build_customer_service_prompt / fallback_answer）
补充业务规范与兜底
customer_service_prompt 按意图追加客服规范说明、意图标签，并在 LLM 不可用时返回兜底话术。

3. 任务类提示词构造（task_prompt）
驱动规划与反思
task_prompt 按环节生成计划、子 Agent 推理、最终回答和反思校验提示词。
"""
