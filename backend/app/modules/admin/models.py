import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from app.db.base import Base
from app.db.timestamp import CreatedAt


class VehicleType(Base):
    """配置可选车型。"""

    __tablename__ = "vehicle_type"
    __table_args__ = (
        sa.Index("uq_vehicle_type_code", *["code"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "车型表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    code = sa.Column("code", sa.VARCHAR(32), nullable=False, comment="车型代码")
    name = sa.Column("name", sa.VARCHAR(32), nullable=False, comment="车型名")
    enabled = sa.Column("enabled", sa.BOOLEAN, nullable=False, server_default="1", comment="启用标记")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class PricingRuleVersion(Base):
    """保存按车型生效的不可变规则。"""

    __tablename__ = "pricing_rule_version"
    __table_args__ = (
        sa.Index("uq_pricing_version", *["vehicle_type_id", "version_no"], unique=True),
        sa.Index("idx_pricing_effective", *["vehicle_type_id", "effective_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "计价规则版本表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    vehicle_type_id = sa.Column(
        "vehicle_type_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey(
            "vehicle_type.id", name="fk_pricing_rule_version_vehicle_type_id", use_alter=False
        ),
        nullable=False,
        comment="车型",
    )
    version_no = sa.Column(
        "version_no",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="版本号",
    )
    base_fare = sa.Column("base_fare", sa.DECIMAL(10, 2), nullable=False, comment="起步费")
    base_distance_km = sa.Column("base_distance_km", sa.DECIMAL(8, 3), nullable=False, comment="含里程")
    base_duration_min = sa.Column(
        "base_duration_min", sa.DECIMAL(8, 3), nullable=False, comment="含时长"
    )
    price_per_km = sa.Column("price_per_km", sa.DECIMAL(10, 4), nullable=False, comment="里程单价")
    price_per_min = sa.Column("price_per_min", sa.DECIMAL(10, 4), nullable=False, comment="时长单价")
    effective_at = sa.Column(
        "effective_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="生效时间",
    )
    expires_at = sa.Column(
        "expires_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="失效时间",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class Promotion(Base):
    """承载跨版本名额和使用总量。"""

    __tablename__ = "promotion"
    __table_args__ = (
        sa.Index("uq_promotion_code", *["code"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "优惠活动表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    code = sa.Column("code", sa.VARCHAR(32), nullable=False, comment="活动代码")
    name = sa.Column("name", sa.VARCHAR(64), nullable=False, comment="活动名")
    total_quota = sa.Column(
        "total_quota",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="总名额",
    )
    reserved_count = sa.Column(
        "reserved_count",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="预留数",
    )
    used_count = sa.Column(
        "used_count",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="已用数",
    )
    enabled = sa.Column("enabled", sa.BOOLEAN, nullable=False, server_default="1", comment="启用标记")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class CouponIssue(Base):
    """Ownership of a single-use promotion issued to one passenger."""

    __tablename__ = "coupon_issue"
    promotion_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("promotion.id"),
        primary_key=True,
        autoincrement=False,
    )
    account_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id"),
        nullable=False,
        index=True,
    )
    admin_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id"),
        nullable=True,
    )
    issue_key = sa.Column(sa.String(100), nullable=False, unique=True)


class PromotionVersion(Base):
    """保存优惠门槛及适用条件。"""

    __tablename__ = "promotion_version"
    __table_args__ = (
        sa.Index("uq_promotion_version", *["promotion_id", "version_no"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "优惠版本表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    promotion_id = sa.Column(
        "promotion_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("promotion.id", name="fk_promotion_version_promotion_id", use_alter=False),
        nullable=False,
        comment="活动",
    )
    version_no = sa.Column(
        "version_no",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="版本号",
    )
    min_fare = sa.Column(
        "min_fare", sa.DECIMAL(10, 2), nullable=False, server_default="0.00", comment="最低原价"
    )
    discount_amount = sa.Column("discount_amount", sa.DECIMAL(10, 2), nullable=False, comment="优惠金额")
    per_user_limit = sa.Column(
        "per_user_limit",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="1",
        comment="每人限次",
    )
    vehicle_type_id = sa.Column(
        "vehicle_type_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("vehicle_type.id", name="fk_promotion_version_vehicle_type_id", use_alter=False),
        nullable=True,
        comment="适用车型",
    )
    valid_from = sa.Column(
        "valid_from",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="有效起点",
    )
    valid_until = sa.Column(
        "valid_until",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="有效终点",
    )


class ServiceTicket(Base):
    """统一处理投诉、爽约、申诉及异常终止。"""

    __tablename__ = "service_ticket"
    __table_args__ = (
        sa.Index("idx_ticket_order", *["order_id"], unique=False),
        sa.Index("idx_ticket_status", *["status", "created_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "服务工单表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    order_id = sa.Column(
        "order_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("ride_order.id", name="fk_service_ticket_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    creator_id = sa.Column(
        "creator_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_service_ticket_creator_id", use_alter=False),
        nullable=False,
        comment="提交人",
    )
    ticket_type = sa.Column("ticket_type", sa.VARCHAR(24), nullable=False, comment="类型")
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="OPEN", comment="工单状态"
    )
    valid_complaint = sa.Column("valid_complaint", sa.BOOLEAN, nullable=True, comment="有效投诉标记")
    content = sa.Column("content", sa.TEXT, nullable=False, comment="原始诉求")
    handler_id = sa.Column(
        "handler_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_service_ticket_handler_id", use_alter=False),
        nullable=True,
        comment="处理人",
    )
    result = sa.Column("result", sa.TEXT, nullable=True, comment="处置结果")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class TicketEvent(Base):
    """追加证据及处置过程。"""

    __tablename__ = "ticket_event"
    __table_args__ = (
        sa.Index("idx_ticket_event", *["ticket_id", "id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "工单事件表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    ticket_id = sa.Column(
        "ticket_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("service_ticket.id", name="fk_ticket_event_ticket_id", use_alter=False),
        nullable=False,
        comment="工单",
    )
    actor_id = sa.Column(
        "actor_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_ticket_event_actor_id", use_alter=False),
        nullable=False,
        comment="操作者",
    )
    file_id = sa.Column(
        "file_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("private_file.id", name="fk_ticket_event_file_id", use_alter=False),
        nullable=True,
        comment="证据文件",
    )
    event_type = sa.Column("event_type", sa.VARCHAR(24), nullable=False, comment="动作")
    content = sa.Column("content", sa.TEXT, nullable=False, comment="事件说明")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class AuditEvent(Base):
    """追加记录审核、配置及敏感管理动作。"""

    __tablename__ = "audit_event"
    __table_args__ = (
        sa.Index("idx_audit_object", *["object_type", "object_id", "created_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "管理审计表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    actor_id = sa.Column(
        "actor_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_audit_event_actor_id", use_alter=False),
        nullable=True,
        comment="操作者",
    )
    object_type = sa.Column("object_type", sa.VARCHAR(32), nullable=False, comment="对象类型")
    object_id = sa.Column("object_id", sa.VARCHAR(64), nullable=False, comment="对象编号")
    action = sa.Column("action", sa.VARCHAR(32), nullable=False, comment="动作")
    change_json = sa.Column("change_json", sa.JSON, nullable=False, comment="脱敏前后值")
    reason = sa.Column("reason", sa.VARCHAR(500), nullable=False, comment="原因")
    trace_id = sa.Column("trace_id", sa.VARCHAR(64), nullable=False, comment="追踪号")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )
