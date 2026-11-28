"""Check the six required element groups and turn the absences into questions.

The rubric names six groups a Methods/Experiments section must cover: steps, setup,
parameters, data, baselines, and reproducibility/limitations. Each group has
sub-elements that a reader needs in order to redo the work.

An element is "present" only when a harvested fact supports it. When it is absent
the output is not a blank: it is a specific question for the author, phrased so it
can be answered from the materials. That is the difference between a template with
holes and a section that knows what it is missing.
"""
from __future__ import annotations

ELEMENT_SPEC = [
    {
        "group": "steps", "label": "方法步骤",
        "items": [
            ("data_preparation", "数据准备步骤", "数据如何预处理、过滤或构造？",
             ["dataset_name", "dataset_size", "split_ratio"]),
            ("training_procedure", "训练流程", "训练是单阶段还是多阶段，每阶段的输入输出是什么？",
             ["epochs", "optimizer", "learning_rate"]),
            ("evaluation_procedure", "评测流程", "评测在哪个子集上、用什么指标、如何聚合？",
             ["metric", "subset_use"]),
        ],
    },
    {
        "group": "setup", "label": "实验设置",
        "items": [
            ("hardware", "硬件", "训练/评测使用的具体硬件型号与数量？", ["hardware"]),
            ("software_version", "软件版本", "框架与运行时的具体版本？", ["version"]),
            ("random_seed", "随机种子", "使用的随机种子取值，或说明为何不需要？", ["random_seed"]),
            ("repeats", "重复次数", "每个设置重复运行了几次，如何统计？", ["repeats"]),
        ],
    },
    {
        "group": "parameters", "label": "参数",
        "items": [
            ("learning_rate", "学习率", "学习率取值与调度方式？", ["learning_rate"]),
            ("batch_size", "批大小", "批大小及其与显存/梯度累积的关系？", ["batch_size"]),
            ("epochs", "训练轮数", "训练轮数或总步数？", ["epochs"]),
            ("optimizer", "优化器", "优化器种类及其关键超参？", ["optimizer"]),
        ],
    },
    {
        "group": "data", "label": "数据集与划分",
        "items": [
            ("dataset_name", "数据集名称", "使用的是哪个数据集/基准？", ["dataset_name"]),
            ("dataset_version", "数据集版本", "数据集的版本或发布批次？", ["dataset_version"]),
            ("dataset_size", "数据规模", "样本总数是多少？", ["dataset_size"]),
            ("split_ratio", "划分比例", "训练/验证/测试如何划分，是否固定？", ["split_ratio"]),
        ],
    },
    {
        "group": "baselines", "label": "对照实验",
        "items": [
            ("baseline_name", "基线对象", "与哪个基线比较？", ["baseline_name"]),
            ("baseline_budget", "基线条件", "基线是否在同等预算/同等调参下运行？", ["budget_condition"]),
            ("metric", "评价指标", "比较所用的指标与统计方式？", ["metric"]),
        ],
    },
    {
        "group": "reproducibility", "label": "可复现性与限制",
        "items": [
            ("run_command", "复现命令", "复现所需的入口命令是什么？", ["run_command"]),
            ("environment", "运行环境", "依赖安装方式与锁定文件？", ["version"]),
            ("limitations", "限制条件", "方法在什么条件下失效，适用范围到哪里？", ["limitation"]),
        ],
    },
]


def _present(keys: list[str], by_key: dict) -> list[str]:
    """Which of the candidate keys are backed by a harvested parameter row."""
    found = []
    for key in keys:
        if key == "version":
            hits = [k for k in by_key if k.startswith("version")]
            found.extend(hits)
            continue
        if key == "metric":
            hits = [k for k in by_key if k.startswith("metric")]
            found.extend(hits)
            continue
        if key in by_key:
            found.append(key)
            continue
        hits = [k for k in by_key if k == key or k.endswith("." + key)]
        found.extend(hits)
    return sorted(set(found))


def analyse(table: dict) -> dict:
    """Coverage per group plus the questions the absences imply."""
    by_key = table["by_key"]
    groups = []
    gaps = []
    total_items = 0
    present_items = 0

    for spec in ELEMENT_SPEC:
        items = []
        for item_id, label, question, keys in spec["items"]:
            total_items += 1
            backing = _present(keys, by_key)
            present = bool(backing)
            if present:
                present_items += 1
            items.append({
                "id": item_id,
                "label": label,
                "present": present,
                "backed_by": backing,
                "question": None if present else question,
            })
            if not present:
                gaps.append({
                    "group": spec["group"],
                    "group_label": spec["label"],
                    "element": item_id,
                    "element_label": label,
                    "question": question,
                    "why": "材料中没有任何配置、日志、代码或数据说明提供该要素；"
                           "正文不会代为编造，需作者补充或确认",
                })
        present_count = sum(1 for it in items if it["present"])
        groups.append({
            "group": spec["group"],
            "label": spec["label"],
            "items": items,
            "present": present_count,
            "total": len(items),
            "coverage": round(present_count / len(items), 3),
        })

    for conflict in table["conflicts"]:
        gaps.append({
            "group": "conflict",
            "group_label": "材料冲突",
            "element": conflict["parameter"],
            "element_label": conflict["parameter"],
            "question": f"{conflict['parameter']} 在不同材料中取值不同，"
                        f"应以哪一个为准？（{' / '.join(conflict['values'])}）",
            "why": "同一参数在配置/日志/代码中出现不一致取值；正文同时报出两处，需作者定夺",
        })

    return {
        "groups": groups,
        "coverage": round(present_items / total_items, 3) if total_items else 0.0,
        "present": present_items,
        "total": total_items,
        "gaps": gaps,
    }
