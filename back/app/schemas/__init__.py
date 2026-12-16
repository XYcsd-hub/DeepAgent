"""数据模型（Schemas）包入口。

统一存放各业务模块的 Pydantic 请求/响应模型与数据校验规则，
按业务领域拆分为 auth、user、customer、order、ticket、refund 等子模块。

核心流程：
1. 业务模型划分（子模块组织）
按领域组织数据模型
将认证、用户、客户、订单、工单、退款、物流、投诉等领域的模型拆分到独立子模块，供接口层与 Agent 层统一导入。

2. 请求模型定义（*Request / *Create / *Update）
约束接口输入
在子模块中定义注册、登录、订单创建、工单更新等请求模型，使用 Field 约束必填项、长度与数值范围。

3. 校验规则声明（field_validator / model_validator）
执行字段与模型校验
通过字段校验器规范化邮箱、校验订单/工单/退款状态枚举，通过模型校验器确保至少提供一个可更新字段或统一 text/content 字段。

4. 响应模型定义（*Out / *Response）
组织接口输出
以 from_attributes 配置支持从 ORM 对象读取属性，定义统一响应结构与业务详情模型，供路由序列化返回。

5. 公共字段约定（ConfigDict / __all__）
统一序列化行为
通过 ConfigDict 控制额外字段、别名填充与 ORM 读取，并通过 __all__ 明确各模块对外导出的模型名称。
"""
