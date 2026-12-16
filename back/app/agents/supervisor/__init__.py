"""
主控 Agent 子包。

封装智能客服系统的主控调度能力：
1. ``supervisor_agent``：主控 Agent 的完整执行流程（识别意图、生成计划、调度子 Agent、反思校验、生成答复）。
2. ``supervisor_prompt``：主控 Agent 的系统提示词、思考阶段提示语与流式事件类型映射。

核心流程：
1. 执行主流程（SupervisorAgent.run / stream）
对外提供两种调用方式
run 消费事件流返回最终结果字典，stream 逐条产出 thinking、plan、tool_call、tool_result、message、done、error 事件。

2. 编排核心步骤（SupervisorAgent._execute_flow）
串联完整客服链路
依次完成上下文组装、意图识别、任务规划、子 Agent 调度、结果反思、有界重试、答复生成、转人工建单以及记忆与状态写入。

3. 提示词与事件映射（build_supervisor_system_prompt / EVENT_TYPE_MAP）
支撑提示与事件发布
supervisor_prompt 提供主控系统提示词、思考阶段文案以及流式事件到事件总线类型的映射。
"""
