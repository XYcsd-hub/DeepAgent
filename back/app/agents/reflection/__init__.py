"""结果反思子包。

对主控 Agent 的执行结果进行校验与反思，判断结果是否完整、是否需要重试或转人工：
1. ``reflection``：汇总校验结论，给出是否需要补充处理与转人工的建议。
2. ``result_validator``：检查工具结果完整性、业务字段与计划步骤覆盖率。

核心流程：
1. 执行结果校验（ResultValidator.validate）
量化检查任务执行
统计成功/失败步骤与工具调用并扣分，校验意图关键字段、成功标志位与计划步骤覆盖率，输出 valid 与 confidence。

2. 汇总反思结论（Reflection.reflect）
综合校验与回答检查
调用 ResultValidator 获取问题与建议，补充回答长度、标点与工具名泄露检查，给出 needs_retry 与 needs_human。

3. 转人工判定（Reflection.should_escalate）
决定是否升级人工
当反思结果为 needs_human 且置信度低于 0.5 时返回 True。
"""
