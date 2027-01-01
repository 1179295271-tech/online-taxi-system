"""B08 in-memory exports. The only identifier is the passenger's own booking reference."""

import csv
from datetime import timedelta, timezone
from io import BytesIO, StringIO
from pathlib import Path
from unicodedata import category

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.auth.schemas import Role
from app.modules.auth.service import IdentityService, Principal
from app.modules.order.models import RideOrder
from app.modules.order.read import DISPLAY, authorized_orders, aware
from app.modules.order.schemas import OrderType

from .schemas import ExportQuery

LIMIT = 1000
COLUMNS = ("订单号", "下单时间（北京时间）", "类型", "状态", "实际费用（元）")
ZONE = timezone(timedelta(hours=8))
FONT = "TripReport"
pdfmetrics.registerFont(TTFont(FONT, str(Path(__file__).parent / "fonts" / "TripReport.ttf")))


def csv_cell(value: str) -> str:
    # Excel may ignore leading whitespace and invisible format marks before a formula.
    first = next((c for c in value if not c.isspace() and category(c) not in ("Cf", "Cc")), "")
    if first in ("=", "+", "-", "@", "＝", "＋", "－", "＠") or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def _csv(rows: list[tuple[str, ...]]) -> bytes:
    output = StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([csv_cell(cell) for cell in row])
    return output.getvalue().encode("utf-8-sig")


def _pdf(rows: list[tuple[str, ...]]) -> bytes:
    output = BytesIO()
    doc = Canvas(output, pagesize=A4, pageCompression=1)
    doc.setTitle("同途出行 · 历史行程")
    doc.setAuthor("同途出行")
    width, height = A4
    per_page = 30
    pages = max(1, (len(rows) + per_page - 1) // per_page)
    for page in range(pages):
        doc.setFillColor(HexColor("#105a4e"))
        doc.setFont(FONT, 19)
        doc.drawString(32, height - 51, "历史行程")
        doc.setFont(FONT, 10)
        doc.drawRightString(width - 32, height - 49, f"同途出行   /   共 {len(rows)} 条")
        doc.setFillColor(HexColor("#e0efe9"))
        doc.roundRect(30, height - 103, width - 60, 30, 4, fill=1, stroke=0)

        def line(y, values):
            doc.setFillColor(HexColor("#183f38"))
            for x, value in zip((38, 218, 341, 393), values[:-1], strict=True):
                doc.drawString(x, y, value)
            doc.drawRightString(width - 38, y, values[-1])

        doc.setFont(FONT, 9)
        line(height - 92, COLUMNS)
        start = page * per_page
        for index, row in enumerate(rows[start : start + per_page]):
            y = height - 121 - index * 22
            if index % 2:
                doc.setFillColor(HexColor("#f3f7f6"))
                doc.rect(30, y - 7, width - 60, 22, fill=1, stroke=0)
            doc.setFont(FONT, 8)
            line(y, row)
        if not rows:
            doc.setFillColor(HexColor("#48655f"))
            doc.drawString(38, height - 130, "暂无符合条件的行程")
        doc.setFillColor(HexColor("#48655f"))
        doc.setFont(FONT, 9)
        doc.drawString(32, 36, "仅供本人核对   /   空白费用表示暂无实际账单")
        doc.drawRightString(width - 32, 36, f"第 {page + 1} 页   /   共 {pages} 页")
        doc.showPage()
    doc.save()
    return output.getvalue()


def export_orders(db: Session, user: Principal, filters: ExportQuery) -> bytes:
    account = IdentityService.require_active(db, user).account
    if account.role != Role.PASSENGER:
        raise BusinessError(403, "FORBIDDEN", "仅乘客可导出本人行程")
    query = authorized_orders(
        account,
        status=filters.status,
        order_type=filters.order_type,
        from_at=filters.from_at,
        to_at=filters.to_at,
    )
    from app.modules.intelligent.models import CityScenario, RouteQuote

    scene_quotes = select(RouteQuote.id).where(
        RouteQuote.network_id.in_(select(CityScenario.network_id))
    )
    if filters.mode != "ALL":
        query = query.where(
            RideOrder.quote_id.in_(scene_quotes)
            if filters.mode == "SIMULATION"
            else ~RideOrder.quote_id.in_(scene_quotes)
        )
    # Take one bounded snapshot instead of counting or loading full order details per row.
    result = db.execute(
        query.with_only_columns(
            RideOrder.order_no,
            RideOrder.created_at,
            RideOrder.order_type,
            RideOrder.status,
            RideOrder.actual_fare,
            RideOrder.quote_id.in_(scene_quotes).label("is_example"),
        )
        .order_by(RideOrder.id.desc())
        .limit(LIMIT + 1)
    ).all()
    if len(result) > LIMIT:
        raise BusinessError(422, "EXPORT_LIMIT_EXCEEDED", "每次最多导出 1000 条，请缩小筛选范围")
    rows = [
        (
            r.order_no,
            aware(r.created_at).astimezone(ZONE).strftime("%Y-%m-%d %H:%M:%S"),
            ("预约" if r.order_type == OrderType.RESERVATION else "即时")
            + (" · 示例" if r.is_example else ""),
            DISPLAY[r.status],
            format(r.actual_fare, ".2f") if r.actual_fare is not None else "",
        )
        for r in result
    ]
    return _csv(rows) if filters.format == "csv" else _pdf(rows)
