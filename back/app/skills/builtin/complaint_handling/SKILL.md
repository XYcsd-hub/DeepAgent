---
name: complaint_handling
description: 投诉处理标准流程，用于投诉分析、方案生成、工单创建与升级
keywords: [投诉, 差评, 不满, 生气, 态度, 赔偿, 工单, 12315]
---

# 投诉处理技能

## 适用场景
客户表达强烈不满、要求道歉/赔偿、投诉服务或商品问题，或威胁曝光/投诉监管。

## 处理原则
1. 先安抚情绪，再处理问题；不争辩、不推诿。
2. 所有承诺必须可执行，不承诺权限外的赔偿。
3. 严重投诉（涉及监管、媒体、人身安全）升级为紧急工单。

## 执行流程
1. **分析投诉**
   - 调用 `analyze_complaint(content=客户原话, order_no=..., customer_id=...)`。
   - 记录：category（logistics/refund/quality/service/invoice/price/account/other）、
     sentiment（angry/negative/neutral/positive）、severity（low/normal/high/urgent）、root_causes。
2. **生成处理方案**
   - 调用 `generate_solution(category=..., severity=..., customer_id=...)`。
   - 获取处理步骤、补偿选项与回复话术。
3. **创建工单**
   - 调用 `create_ticket(title=..., description=..., category=..., priority=..., customer_id=..., order_no=...)`。
   - 优先级映射：urgent→urgent（1 小时）、high→high（4 小时）、normal→normal（24 小时）。
   - 记录工单号与 SLA 承诺。
4. **政策依据**
   - 调用 `search_customer_policy` 核对赔付/补偿标准，避免超额承诺。
5. **输出结论**
   - 共情致歉 + 原因说明 + 处理方案 + 工单号与时效 + 补偿说明。

## 升级规则
- severity=urgent 或出现 12315/曝光/律师/起诉 等词：创建紧急工单并标记转主管。
- 同一客户 30 天内重复投诉：升级为高优先级并回顾历史工单。
- 涉及商品质量安全：同步品控并建议全额退款。

## 输出模板
```
非常抱歉给您带来不好的体验。我们已记录并核实您反馈的{category}问题：
{root_cause}。
处理方案：{steps}
已为您创建工单 {ticket_no}，将在 {sla} 内跟进并同步结果。
{补偿说明}
```
