---
license: apache-2.0
task_categories:
  - text-classification
language:
  - zh
tags:
  - intent-classification
  - customer-service
  - nlu
  - dialogue
pretty_name: 中文客服意图分类样例集
size_categories:
  - n<1K
---

# 中文客服意图分类样例集

面向电商客服场景的中文意图分类数据，共 10 个意图类别、41 条人工标注样例。

## 文件

| 文件 | 说明 |
| --- | --- |
| `intent_classification.csv` | 主数据，字段 `id` / `text` / `intent` |
| `labels.json` | 标签定义与说明 |

## 意图类别

查订单、退换货、改地址、查库存、问价格、投诉、产品咨询、催发货、账户问题、其他。

## 用途

- 客服工单自动分派
- 意图识别模型微调与评测
- 对话系统路由

## 使用示例

```python
import pandas as pd

df = pd.read_csv("intent_classification.csv")
print(df["intent"].value_counts())
```

## 说明

数据为人工编写，不包含真实用户信息。

## License

Apache License 2.0
