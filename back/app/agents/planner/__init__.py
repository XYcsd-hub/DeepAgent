"""
任务规划子包。

负责将客户的原始诉求拆解为可执行的任务计划，供主控 Agent 调度子 Agent 执行：
1. ``planner`` 模块：基于关键词规则与 LLM 兜底生成 2~4 步执行计划。
2. ``plan_schema`` 模块：定义计划与步骤的数据结构（Plan / PlanStep）。

核心流程：
1. 意图识别与规则规划（Planner.detect_intent / rule_plan）
确定业务场景与预设计划
Planner 通过关键词判断客户意图，并调用对应规则构造方法生成基础步骤。

2. 计划生成与校验（Planner.plan / _from_llm）
模型兜底与合法性检查
在工作流中优先调用 LLM 生成计划，校验 Agent 与工具合法性，失败时回退规则计划并匹配技能。

3. 计划数据结构（Plan / PlanStep）
统一计划表示
plan_schema 负责步骤标准化、依赖分层与序列化，供 Executor 调度执行。
"""
