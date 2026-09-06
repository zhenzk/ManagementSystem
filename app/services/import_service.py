# -*- coding: utf-8 -*-
"""Excel 批量导入需求：降低存量表格迁移成本。

列规范（首行为表头，顺序不敏感，按列名匹配）：
    标题* ｜ 描述 ｜ 优先级(高/中/低，默认中) ｜ 分类(默认通用) ｜ 截止日期(YYYY-MM-DD) ｜ 项目(名称，可选)

行为：
- 导入的需求一律进入 pending 待审流程（导入人=提交人，通常是经理自己代提）；
- 逐行校验，错误行跳过并汇总原因，正确的行正常入库；返回 (成功数, [错误行说明])；
- 模板下载：generate_template() 产出带示例与列说明的 xlsx。
"""
import io
from datetime import datetime

from openpyxl import Workbook, load_workbook

from app.models import Project
from app.services import requirement_service as rs

HEADER_ALIASES = {
    "标题": "title", "需求标题": "title", "名称": "title",
    "描述": "description", "背景描述": "description", "说明": "description",
    "优先级": "priority",
    "分类": "category", "需求分类": "category",
    "截止日期": "deadline", "期望完成": "deadline", "期望完成日期": "deadline",
    "项目": "project", "所属项目": "project", "项目名称": "project",
}
REQUIRED = "title"


def _cell(v):
    return str(v).strip() if v is not None else ""


def parse_workbook(file_storage):
    """解析上传的 xlsx → [{rowno, fields{}}]；表头不识别时抛 ValueError。"""
    wb = load_workbook(file_storage, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise ValueError("表格为空")
    header = [_cell(h) for h in rows[0]]
    colmap = {}
    for idx, h in enumerate(header):
        key = HEADER_ALIASES.get(h)
        if key and key not in colmap:
            colmap[key] = idx
    if REQUIRED not in colmap:
        raise ValueError("未找到「标题」列：首行需为列名（标题/描述/优先级/分类/截止日期/项目）")
    items = []
    for rowno, row in enumerate(rows[1:], start=2):
        if row is None or all(v is None or _cell(v) == "" for v in row):
            continue
        fields = {}
        for key, idx in colmap.items():
            fields[key] = _cell(row[idx]) if idx < len(row) else ""
        items.append({"rowno": rowno, "fields": fields})
    wb.close()
    return items


def import_requirements(actor, items):
    """逐行创建需求。返回 (created, errors, projects_touched)。"""
    project_cache = {}
    created, errors = 0, []

    def find_project(name):
        if not name:
            return None
        if name not in project_cache:
            project_cache[name] = Project.query.filter_by(name=name).first()
        return project_cache[name]

    for it in items:
        f = it["fields"]
        if not f.get("title"):
            errors.append(f"第 {it['rowno']} 行：标题为空，已跳过")
            continue
        priority = f.get("priority") or "中"
        if priority not in ("高", "中", "低"):
            errors.append(f"第 {it['rowno']} 行：优先级「{priority}」无效（应为 高/中/低），已跳过")
            continue
        deadline = f.get("deadline") or None
        if deadline:
            try:
                deadline = _normalize_date(deadline)
            except ValueError:
                errors.append(f"第 {it['rowno']} 行：截止日期「{f['deadline']}」格式应为 YYYY-MM-DD，已跳过")
                continue
        project = find_project(f.get("project"))
        if f.get("project") and project is None:
            errors.append(f"第 {it['rowno']} 行：项目「{f['project']}」不存在，该行按无项目导入")
        try:
            rs.create_requirement(actor, {
                "title": f["title"][:200],
                "description": f.get("description", ""),
                "priority": priority,
                "category": (f.get("category") or "通用")[:32],
                "deadline": deadline,
                "project_id": project.id if project else None,
            })
            created += 1
        except rs.RequirementError as e:
            errors.append(f"第 {it['rowno']} 行：{e.message}，已跳过")
    return created, errors, [p for p in project_cache.values() if p]


def _normalize_date(v):
    v = v.strip().replace("/", "-").replace(".", "-")
    if " " in v:
        v = v.split(" ")[0]
    datetime.strptime(v, "%Y-%m-%d")  # 合法性校验
    return v


def generate_template():
    """生成导入模板 xlsx（含列说明与两行示例）。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "需求导入"
    headers = ["标题", "描述", "优先级", "分类", "截止日期", "项目"]
    ws.append(headers)
    ws.append(["车间照明分区分时控制", "照明整夜常亮，希望分区分时自动控制", "中", "设备管理", "2026-12-31", "示例项目"])
    ws.append(["备件申领扫码出库", "备件领用纸质单改扫码出库自动扣库存", "高", "仓储物流", "", ""])
    # 列宽
    for col, w in zip("ABCDEF", (28, 46, 8, 14, 14, 18)):
        ws.column_dimensions[col].width = w
    # 说明 sheet
    info = wb.create_sheet("填写说明")
    info.append(["列名", "是否必填", "说明"])
    for row in (
            ("标题", "必填", "最长 200 字"),
            ("描述", "选填", "背景/现状说明"),
            ("优先级", "选填", "高 / 中 / 低，默认 中"),
            ("分类", "选填", "默认 通用"),
            ("截止日期", "选填", "格式 YYYY-MM-DD"),
            ("项目", "选填", "填系统中已存在的项目名称；不存在则该行按无项目导入"),
    ):
        info.append(list(row))
    info.column_dimensions["B"].width = 10
    info.column_dimensions["C"].width = 60
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
