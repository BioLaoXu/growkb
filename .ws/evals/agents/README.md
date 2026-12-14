# 六角色黄金评测（.ws/evals/agents/）

FIX-P2-06：面向换模型实测对比的迷你黄金评测基线。

## 运行

```bash
python3 .ws/evals/agents/run_evals.py            # 只评分打印
python3 .ws/evals/agents/run_evals.py --record   # 追加 .ws/evals/history.jsonl
python3 .ws/tests/test_six_agents_v11.py         # 六角色全链路持久化回归
```

## 夹具清单（fixtures/*.json 为场景描述与预期工具行为）

| 夹具 | 场景 | 断言的底座行为 |
|---|---|---|
| F1_mislabel | 样本错标嫌疑送审、裁决缺质疑 | check_review 拦截 |
| F2_negative | 合法阴性（表头哨兵空表） | 交付全链不误杀 |
| F3_oom | OOM 熔断归因 | env_oom 枚举合法；pass+env_oom 矛盾拒；非法值 7 值举报错 |
| F4_multifig | 11 图含空白图 | 联系图零污染 + PIL 图检拦截 |
| F5_cliche | 套词 + 幻觉引用 | AI_CLICHE + DELIVERY_REF_NOT_FOUND 双阻断 |
| F6_outline | 大纲未批准 | 正式构建拒绝 + 预览放行 |

## 与换模型实测的关系

当前 `run_evals.py` 固化的是**确定性工具链护栏行为**（不依赖模型）——作为底座基线；
换模型实测时，先跑本基线确认护栏全绿，再由主控按同一批场景向六角色派发真实任务、
按 `.ws/schemas/*.schema.json` 校验产出并 `--record` 记分对比（模型行为分与底座分分开记账）。
