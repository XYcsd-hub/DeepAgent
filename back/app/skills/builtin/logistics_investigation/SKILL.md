---
name: logistics_investigation
description: 物流调查标准流程，用于物流轨迹查询、异常识别与异常上报
keywords: [物流, 快递, 运单, 派送, 签收, 滞留, 丢件, 破损, 催件]
---

# 物流调查技能

## 适用场景
客户询问包裹位置、派送进度，或反馈物流长时间不更新、包裹破损/丢失。

## 前置信息
- 运单号（SF/YT/JD/ZTO 等开头）或订单号。
- 下单时间与承诺时效（用于判断是否超时）。

## 执行流程
1. **查询轨迹**
   - 调用 `get_tracking_info(tracking_no=..., order_no=..., customer_id=...)`。
   - 记录：carrier、status、current_location、最新事件时间、estimated_delivery_at。
2. **异常判断**
   - 读取 `abnormal_analysis.is_abnormal` 与 `stale_hours`。
   - 规则：超过 48 小时无新轨迹、状态 delayed/exception/lost、客户明确反馈异常，均判定异常。
3. **上报异常（异常且客户同意/要求时）**
   - 调用 `report_logistics_issue(order_no=... | tracking_no=..., issue_type=..., description=...)`。
   - issue_type：delay 延迟 / damaged 破损 / lost 丢件 / wrong_address 地址异常 / rejected 拒收。
4. **创建工单（客户投诉或需持续跟进时）**
   - 调用 `create_ticket(category="logistics", priority="high")` 并写明运单号与异常情况。
5. **赔付政策**
   - 调用 `search_customer_policy(query="物流异常赔付标准")`。
   - 超 48 小时可按实付 5%-10%（最高 50 元）补偿或等值优惠券。
6. **输出结论**
   - 包裹现状 + 异常判断 + 已上报动作 + 预计送达/补偿方案。

## 异常与升级
- 丢件：上报 `lost`，核实后补发或全额退款，创建高优先级工单。
- 破损：引导客户拍照留证，提供补发或退款。
- 地址异常：确认新地址后联系快递改派，已签收则走退货流程。

## 输出模板
```
包裹 {tracking_no}（{carrier}）当前状态为 {status}，最新位置 {location}。
最新轨迹：{description}（{time}）。
{异常时} 系统判断存在物流异常，已为您登记（异常单号 {issue_no}），4 小时内同步进展。
{补偿时} 按平台标准可申请 {amount} 元补偿或等值优惠券。
```
