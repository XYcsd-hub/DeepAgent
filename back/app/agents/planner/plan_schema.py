"""
任务计划结构模块：
定义 PlanStep（单个任务步骤）和 Plan（完整任务计划）数据类，
负责任务计划的创建、数据标准化、序列化、反序列化和依赖关系分层，
为 Planner 制定计划、Executor 调度子 Agent 提供统一的数据结构。

核心流程：
1. 步骤标准化（PlanStep.__post_init__）
清理并校验单步数据
把 step/depends_on 转整数，标题空白时用「步骤N」兜底，action 与 status 非法时回退为 read/pending，并过滤空工具名。

2. 步骤序列化与构造（to_dict / from_dict）
步骤数据双向转换
to_dict 输出契约字段；from_dict 兼容 title/name、agent/subagent 等别名，并根据外部 step 补全步骤编号。

3. 计划标准化（Plan.__post_init__）
规整整体计划
默认 intent 为 general，从 1 开始重新编号步骤，并把步骤数量截断为最多 4 个。

4. 依赖分层（levels）
划分可执行层级
以已完成步骤集合判断依赖是否满足，逐层筛选可执行步骤；无可用步骤时强制取首个步骤，避免死循环。

5. 计划反序列化与公开视图（Plan.from_dict / public_steps / agents）
构造计划与对外展示
from_dict 过滤非字典步骤并组装 Plan；public_steps 只暴露步骤编号、标题、Agent、动作与状态，agents 去重统计涉及的子 Agent。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# 允许的任务操作类型：
# read：读取或查询数据
# write：写入、创建或修改数据
# analyze：分析、处理或推理数据
VALID_ACTIONS = ("read", "write", "analyze")


@dataclass
class PlanStep:
    """计划中的单个任务步骤，描述该步骤由哪个 Agent 执行以及如何执行。"""

    # 步骤编号，用于标识计划中的执行顺序
    step: int

    # 步骤标题，描述当前步骤需要完成的任务
    title: str

    # 执行当前步骤的子 Agent 名称
    agent: str

    # 操作类型，默认为 read，必须属于 VALID_ACTIONS
    action: str = "read"

    # 当前步骤允许使用的工具名称列表
    tools: list[str] = field(default_factory=list)

    # 当前步骤依赖的其他步骤编号
    # 只有依赖步骤完成后，当前步骤才具备执行条件
    depends_on: list[int] = field(default_factory=list)

    # 步骤执行状态：
    # pending：等待执行
    # running：正在执行
    # success：执行成功
    # failed：执行失败
    # skipped：跳过执行
    status: str = "pending"

    def __post_init__(self) -> None:
        """
        数据初始化后的标准化处理：
        将字段转换为统一类型，清理无效内容，并修正不合法的默认值。
        """

        # 步骤编号统一转换为整数
        self.step = int(self.step)

        # 标题转换为字符串并去除首尾空格
        # 如果标题为空，则使用步骤编号生成默认标题
        self.title = str(self.title or "").strip() or f"步骤{self.step}"

        # Agent 名称转换为字符串并去除首尾空格
        self.agent = str(self.agent or "").strip()

        # 检查操作类型是否合法，不合法时默认使用 read
        self.action = self.action if self.action in VALID_ACTIONS else "read"

        # 清理工具列表：
        # 将工具名称转换为字符串，并过滤空字符串
        self.tools = [str(item) for item in (self.tools or []) if str(item).strip()]

        # 依赖步骤编号统一转换为整数
        self.depends_on = [int(item) for item in (self.depends_on or [])]

        # 检查步骤状态是否合法，不合法时重置为 pending
        if self.status not in {"pending", "running", "success", "failed", "skipped"}:
            self.status = "pending"

    def to_dict(self) -> dict[str, Any]:
        """
        将 PlanStep 对象序列化为字典：
        用于 API 响应、计划保存、事件传输以及前端展示。
        契约要求的计划步骤字段均包含在返回结果中。
        """
        return {
            "step": self.step,
            "title": self.title,
            "agent": self.agent,
            "action": self.action,
            "tools": list(self.tools),
            "depends_on": list(self.depends_on),
            "status": self.status,
        }

    @classmethod
    def from_dict(
        cls, payload: dict[str, Any], *, step: int | None = None
    ) -> "PlanStep":
        """
        从字典或 LLM 返回的 JSON 数据构造 PlanStep 对象。

        兼容部分字段的不同命名：
        title/name：步骤标题
        agent/subagent：执行步骤的 Agent

        如果原始数据没有提供步骤编号，则使用外部传入的 step。
        """
        return cls(
            step=int(payload.get("step") or step or 0),
            title=str(payload.get("title") or payload.get("name") or ""),
            agent=str(payload.get("agent") or payload.get("subagent") or ""),
            action=str(payload.get("action") or "read"),
            tools=list(payload.get("tools") or []),
            depends_on=list(payload.get("depends_on") or []),
            status=str(payload.get("status") or "pending"),
        )


@dataclass
class Plan:
    """完整任务计划，包含任务意图、任务摘要、执行步骤及规划信息。"""

    # 用户请求对应的任务意图，例如 travel_planning、general
    intent: str

    # 对整个任务执行目标的概括说明
    summary: str

    # 任务步骤列表，由多个 PlanStep 对象组成
    steps: list[PlanStep] = field(default_factory=list)

    # 规划理由，描述为什么采用当前任务拆解方式
    rationale: str = ""

    # 计划来源：
    # rule：规则生成的计划
    # llm：由大语言模型生成的计划
    source: str = "rule"

    def __post_init__(self) -> None:
        """
        完整计划初始化后的标准化处理：
        统一意图和摘要字段，并对步骤重新编号、限制步骤数量。
        """

        # 意图转换为字符串，缺省时使用 general
        self.intent = str(self.intent or "general")

        # 任务摘要转换为字符串
        self.summary = str(self.summary or "")

        # 重新编号，保证步骤编号连续且从 1 开始
        for index, step in enumerate(self.steps, start=1):
            step.step = index

        # 限制计划最多保留 4 个步骤
        self.steps = self.steps[:4]

    def to_dict(self) -> dict[str, Any]:
        """
        将完整 Plan 对象序列化为字典：
        包含任务意图、摘要、规划理由、计划来源和所有步骤信息。
        方便 API 返回、数据传输及计划持久化。
        """
        return {
            "intent": self.intent,
            "summary": self.summary,
            "rationale": self.rationale,
            "source": self.source,
            "steps": [step.to_dict() for step in self.steps],
        }

    def public_steps(self) -> list[dict[str, Any]]:
        """
        获取对外公开的计划步骤信息：
        只保留前端展示所需的字段，不暴露完整的工具配置和依赖信息。
        同时包含实时执行状态，供 Executor 更新后展示执行进度。
        """
        return [
            {
                "step": step.step,
                "title": step.title,
                "agent": step.agent,
                "action": step.action,
                "status": step.status,
            }
            for step in self.steps
        ]

    @property
    def agents(self) -> list[str]:
        """
        获取当前计划涉及的子 Agent 列表：
        遍历所有步骤，提取 Agent 名称并去重。
        便于统计当前计划需要调度哪些子 Agent。
        """
        seen: list[str] = []

        for step in self.steps:
            # 只保留非空且尚未出现过的 Agent 名称
            if step.agent and step.agent not in seen:
                seen.append(step.agent)

        return seen

    def levels(self) -> list[list[PlanStep]]:
        """
        根据步骤依赖关系进行分层：
        将当前可以执行的步骤划分到同一层，
        供 Executor 按层调度，并发执行同一层中符合条件的步骤。

        处理逻辑：
        1. remaining 保存尚未分配层级的步骤。
        2. completed 保存已经划入前面层级的步骤编号。
        3. 查找依赖步骤均已完成的步骤，组成当前层级。
        4. 将当前层级步骤编号加入 completed。
        5. 从 remaining 中移除当前层级步骤。
        6. 重复上述过程，直到所有步骤均被分层。
        """

        # 保存尚未完成分层的步骤
        remaining = list(self.steps)

        # 保存已经分配到前面层级的步骤编号
        completed: set[int] = set()

        # 保存最终分层结果，每个内部列表代表一个执行层级
        levels: list[list[PlanStep]] = []

        while remaining:

            # 筛选当前具备执行条件的步骤：
            # 当前步骤的所有依赖编号都必须存在于 completed 中
            ready = [
                step
                for step in remaining
                if all(dependency in completed for dependency in step.depends_on)
            ]

            # 如果没有找到可执行步骤，则将剩余的第一个步骤强制加入当前层
            # 用于避免依赖关系异常时出现无限循环
            if not ready:
                ready = [remaining[0]]

            # 将当前可执行步骤作为一个层级
            levels.append(ready)

            # 更新已完成分层的步骤编号，并从待处理列表中移除
            for step in ready:
                completed.add(step.step)
                remaining.remove(step)

        return levels

    @classmethod
    def from_dict(
        cls, payload: dict[str, Any], *, source: str = "llm"
    ) -> "Plan":
        """
        从字典或 LLM 返回的 JSON 数据构造完整 Plan 对象。

        处理逻辑：
        1. 获取原始 steps 列表。
        2. 过滤非字典类型的步骤数据。
        3. 使用 PlanStep.from_dict() 将每个步骤转换为 PlanStep 对象。
        4. 补充计划意图、摘要、规划理由和来源。
        5. 创建 Plan 对象，并执行初始化标准化处理。
        """

        # 将原始步骤数据转换为 PlanStep 对象
        steps = [
            PlanStep.from_dict(item, step=index)
            for index, item in enumerate(payload.get("steps") or [], start=1)
            if isinstance(item, dict)
        ]

        # 创建完整任务计划
        return cls(
            intent=str(payload.get("intent") or "general"),
            summary=str(payload.get("summary") or ""),
            steps=steps,
            rationale=str(payload.get("rationale") or ""),
            source=source,
        )


# 对外公开的模块成员，方便其他模块导入使用
__all__ = ["PlanStep", "Plan", "VALID_ACTIONS"]
