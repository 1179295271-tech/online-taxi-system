"""Render the task roadmap and API catalog from tracked JSON registries."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES = {
    0: ("共同契约", "A01、B01、C01、D01并行，确认schema、失败样例、字段和事务入口。"),
    1: (
        "账户审核与报价基础",
        "A02→A03，C02并行，A03后C03，C02后D02。B02独立完成联系人。",
    ),
    2: ("即时下单与接单", "D03→B04/C04；B03接D02；A04/A05、C05/C10并行。"),
    3: ("行程到支付闭环", "D04→D05→B05；C06先完成履约，D05/B07后补收入评价联调。"),
    4: ("预约评价优惠与工单", "D06→B06，B07/C07/C08并行，C08→D07。"),
    5: ("完整业务与智能服务", "D08→C09，C10→D11，D06/C10→D09，A06→D10→B09。B08并行。"),
    6: ("算法实验", "D09/D11→D12→C11，核对相同输入、种子、逐行结果和指标。"),
    7: ("全组验收发布", "A90/B90/C90/D90交叉验收，完成后从dev发发布PR到main。"),
}
STATUS = {
    "planned": "待开发",
    "partial": "部分实现",
    "implemented": "已有能力",
    "in_progress": "进行中",
    "done": "已验收",
}
SOURCE = {"design": "设计已有", "existing": "骨架扩展", "proposed": "建议补全"}


def code(value):
    return chr(96) + value + chr(96)


def render():
    tasks = json.loads((ROOT / "docs/development/tasks.json").read_text("utf8"))[
        "tasks"
    ]
    api = json.loads((ROOT / "docs/api/catalog.json").read_text("utf8"))["operations"]
    catalog = [
        "# 完整接口目录",
        "",
        (
            "由catalog.json生成。修改JSON后执行python scripts/render_team_plan.py。"
            "目录同时记录已有和规划操作，未完成项不表示当前可以调用。"
        ),
        "",
        (
            "除/internal/events外，路径均相对/api/v1。WS为WebSocket。"
            "建议补全项由对应负责人在第一轮契约确认。部分实现表示路径已有但完整规则或返回还需扩展。"
        ),
        "",
        f"共{len(api)}项操作。每项仅一名后端负责人，页面调用方单列。",
        "",
        "| 编号 | 操作 | 后端 | 调用方 | 交付任务 | 状态 | 来源 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for o in api:
        catalog.append(
            f"| {o['id']} | {code(o['method'] + ' ' + o['path'])} | {o['backend_owner']} | "
            f"{'、'.join(o['consumers'])} | [{o['task']}](../development/roadmap.md#{o['task'].lower()}) | "
            f"{STATUS[o['status']]} | {SOURCE[o['source']]} |"
        )
    catalog += ["", "## 操作明细", ""]
    for o in api:
        catalog += [
            f"### {o['id']} · {o['title']}",
            "",
            f"- 操作为{code(o['method'] + ' ' + o['path'])}，后端负责人{o['backend_owner']}，调用方{'、'.join(o['consumers'])}。",
            f"- 权限要求为{o['auth']}。",
            f"- 请求要点为{o['request']}。",
            f"- 返回要点为{o['response']}。",
            f"- 主要异常为{o['errors']}。",
            (
                f"- 幂等键{'需要' if o['idempotency'] else '按业务契约；只读不需要'}，"
                f"expected_version{'需要' if o['expected_version'] else '未统一要求，审核版本等以该操作契约为准'}。"
            ),
            (
                f"- 交付任务[{o['task']}](../development/roadmap.md#{o['task'].lower()})，"
                f"当前{STATUS[o['status']]}，来源为{SOURCE[o['source']]}。"
            ),
            "",
        ]
    (ROOT / "docs/api/catalog.md").write_text("\n".join(catalog), encoding="utf8")
    plan = [
        "# 四人分阶段开发与提交计划",
        "",
        (
            "由tasks.json和catalog.json生成，每项任务同时说明前后端职责、接口依赖和验收。"
            "首版任务状态为待开发，后续以任务记录为准。包含骨架需继续完善的能力，按依赖顺序排期。"
        ),
        "",
        (
            "一项任务通常一个功能PR。较大任务先合契约与fixture，再用同编号后缀PR合实现与页面。"
            "前置依赖表示真实联调时要有可用服务，消费者可以先用fixture并行开发。"
        ),
        "",
        "## 里程碑与合并顺序",
        "",
        "| 阶段 | 目标 | 合并和联调安排 |",
        "| --- | --- | --- |",
    ]
    for stage, (title, desc) in STAGES.items():
        plan.append(f"| {stage} | {title} | {desc} |")
    plan += [
        "",
        (
            "阶段2验收报价到司机接单，阶段3验收载客到可信测试支付，阶段4加入预约/评价/优惠，"
            "阶段5补分享/工单/退款/推送和智能服务，阶段6验收可复现实验，阶段7执行AC-01至AC-16与性能检查。"
        ),
        "",
        (
            "每轮提供方先提交契约，主要消费者检查。D03服务与B04/C04页面可分别PR；"
            "D05后B05接支付、C06接收入；B07后C06接司机评价，最终在C90验收全链路。"
        ),
        "",
        "## 每人任务顺序",
        "",
        "| 成员 | 建议顺序 |",
        "| --- | --- |",
    ]
    for owner in "ABCD":
        seq = sorted(
            (t for t in tasks if t["owner"] == owner),
            key=lambda t: (t["stage"], t["id"]),
        )
        plan.append(
            f"| {owner} | "
            + " → ".join(f"[{t['id']}](#{t['id'].lower()})" for t in seq)
            + " |"
        )
    plan += ["", "## 逐项交付", ""]
    for stage, (title, _) in STAGES.items():
        plan += [f"## 阶段{stage} · {title}", ""]
        for t in (t for t in tasks if t["stage"] == stage):
            owned = [o for o in api if o["task"] == t["id"]]
            ops = list(
                dict.fromkeys([f"{o['method']} {o['path']}" for o in owned] + t["uses"])
            )
            plan += [
                f'<a id="{t["id"].lower()}"></a>',
                "",
                f"### {t['id']} · {t['title']}",
                "",
                f"- 负责人为{t['owner']}，建议分支为{code('feature/' + t['id'] + '-功能英文名')}。",
                f"- 前置任务为{'、'.join(t['dependencies']) or '无，可立即开始契约工作'}。",
                f"- 实现内容为{t['work']}",
                "- 提供或消费的接口包括"
                + (
                    "、".join(code(o) for o in ops)
                    if ops
                    else "内部服务、schema fixture或算法/数据命令，详见本任务与services.md"
                )
                + "。",
                f"- 服务交接为{t['services']}",
                f"- 验收条件为{t['acceptance']}",
                f"- 对应需求为{'、'.join(t['requirements'])}。",
                f"- 当前{STATUS[t['status']]}，PR为{t['pr'] or '待创建'}。",
                "",
            ]
    plan += ["## 需求覆盖", "", "| 需求 | 相关交付任务 |", "| --- | --- |"]
    for n in range(1, 35):
        fr = f"FR-{n:02}"
        plan.append(
            f"| {fr} | "
            + "、".join(
                t["id"] for t in tasks if fr in t["requirements"] and t["stage"] != 7
            )
            + " |"
        )
    plan += [
        "",
        (
            "AC及业务规则见[共同业务规则](../requirements/business-rules.md)。"
            "所有任务还需满足角色归属、异常反馈、迁移与接口类型同步。"
        ),
        "",
        "## 计划调整",
        "",
        (
            "先在PR说明任务范围与依赖变化，再同时修改tasks.json/catalog.json并重生成文档。"
            "拆分任务保留追踪编号，PR增加后缀。完成态记录实际PR及验收证据。"
        ),
        "",
    ]
    (ROOT / "docs/development/roadmap.md").write_text("\n".join(plan), encoding="utf8")


if __name__ == "__main__":
    render()
