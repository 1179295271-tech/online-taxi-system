import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from app.db.base import Base
from app.db.timestamp import CreatedAt


class OrderMessage(Base):
    __tablename__ = "order_message"
    __table_args__ = (
        sa.Index("uq_order_message_request", "order_id", "sender_id", "request_key", unique=True),
        sa.Index("ix_order_message_page", "order_id", "id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )
    id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    order_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("ride_order.id", ondelete="CASCADE"),
        nullable=False,
    )
    sender_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    request_key = sa.Column(
        sa.String(100).with_variant(mysql.VARCHAR(100, collation="utf8mb4_bin"), "mysql"), nullable=False
    )
    content = sa.Column(sa.String(500), nullable=False)
    created_at = sa.Column(sa.DateTime(), nullable=False)


class RideOrder(Base):
    """统一保存即时及预约订单的事实。"""

    __tablename__ = "ride_order"
    __table_args__ = (
        sa.Index("uq_order_no", *["order_no"], unique=True),
        sa.Index("uq_order_active_passenger", "active_passenger_id", unique=True),
        sa.Index("uq_order_active_driver", "active_driver_id", unique=True),
        sa.Index("idx_order_passenger", *["passenger_id", "created_at"], unique=False),
        sa.Index("idx_order_driver", *["driver_id", "created_at"], unique=False),
        sa.Index("idx_order_schedule", *["status", "dispatch_at"], unique=False),
        sa.Index("idx_order_timeout", *["status", "accept_deadline"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "行程订单表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    order_no = sa.Column("order_no", sa.VARCHAR(32), nullable=False, comment="业务单号")
    passenger_id = sa.Column(
        "passenger_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_ride_order_passenger_id", use_alter=False),
        nullable=False,
        comment="乘客",
    )
    driver_id = sa.Column(
        "driver_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("driver_profile.id", name="fk_ride_order_driver_id", use_alter=False),
        nullable=True,
        comment="司机",
    )
    vehicle_id = sa.Column(
        "vehicle_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("vehicle.id", name="fk_ride_order_vehicle_id", use_alter=False),
        nullable=True,
        comment="车辆",
    )
    vehicle_type_id = sa.Column(
        "vehicle_type_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("vehicle_type.id", name="fk_ride_order_vehicle_type_id", use_alter=False),
        nullable=False,
        comment="车型",
    )
    quote_id = sa.Column(
        "quote_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("route_quote.id", name="fk_ride_order_quote_id", use_alter=False),
        nullable=False,
        comment="下单报价",
    )
    pricing_rule_id = sa.Column(
        "pricing_rule_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("pricing_rule_version.id", name="fk_ride_order_pricing_rule_id", use_alter=False),
        nullable=False,
        comment="锁定计价版本",
    )
    promotion_version_id = sa.Column(
        "promotion_version_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey(
            "promotion_version.id", name="fk_ride_order_promotion_version_id", use_alter=False
        ),
        nullable=True,
        comment="锁定优惠版本",
    )
    order_type = sa.Column("order_type", sa.VARCHAR(16), nullable=False, comment="用车类型")
    status = sa.Column("status", sa.VARCHAR(24), nullable=False, comment="内部状态")
    appointment_at = sa.Column(
        "appointment_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="预约出发",
    )
    dispatch_at = sa.Column(
        "dispatch_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="派单触发",
    )
    accept_deadline = sa.Column(
        "accept_deadline",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="最终接单期限",
    )
    accepted_at = sa.Column(
        "accepted_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="接单时间",
    )
    arrived_at = sa.Column(
        "arrived_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="到达上车点",
    )
    started_at = sa.Column(
        "started_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="载客开始",
    )
    ended_at = sa.Column(
        "ended_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="载客结束",
    )
    estimated_end_at = sa.Column(
        "estimated_end_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="预估结束",
    )
    actual_distance_m = sa.Column(
        "actual_distance_m", sa.DECIMAL(12, 3), nullable=True, comment="实际载客米数"
    )
    actual_duration_s = sa.Column(
        "actual_duration_s", sa.DECIMAL(12, 3), nullable=True, comment="实际载客秒数"
    )
    fare_detail_json = sa.Column("fare_detail_json", sa.JSON, nullable=True, comment="结算明细")
    billing_status = sa.Column(sa.VARCHAR(24), nullable=False, server_default="NOT_READY")
    billing_review_reason = sa.Column(sa.VARCHAR(500), nullable=True)
    boarding_code = sa.Column(sa.String(4), nullable=True)
    pickup_note = sa.Column(sa.String(120), nullable=True)
    destination_change_json = sa.Column(sa.JSON, nullable=True)
    service_eta_json = sa.Column(sa.JSON, nullable=True)
    actual_fare = sa.Column("actual_fare", sa.DECIMAL(10, 2), nullable=True, comment="最终应付")
    paid_at = sa.Column(
        "paid_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="成功支付时间",
    )
    cancel_reason = sa.Column("cancel_reason", sa.VARCHAR(200), nullable=True, comment="取消原因")
    version = sa.Column(
        "version",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="并发版本",
    )
    active_passenger_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.Computed(
            "CASE WHEN order_type = 'IMMEDIATE' AND status NOT IN ('COMPLETED','CANCELLED') "
            "THEN passenger_id ELSE NULL END",
            persisted=False,
        ),
        comment="即时未结束订单的乘客唯一占用",
    )
    active_driver_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.Computed(
            "CASE WHEN status IN ('ACCEPTED','ARRIVED','IN_TRIP') THEN driver_id ELSE NULL END",
            persisted=False,
        ),
        comment="已接未结束行程的司机唯一占用",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class DispatchOffer(Base):
    """保存每轮指派及司机应答。"""

    __tablename__ = "dispatch_offer"
    __table_args__ = (
        sa.Index("idx_offer_order", *["order_id", "round_no"], unique=False),
        sa.Index("idx_offer_expire", *["status", "deadline"], unique=False),
        sa.Index("uq_offer_pending_order", "pending_order_id", unique=True),
        sa.Index("uq_offer_pending_driver", "pending_driver_id", unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "指派记录表"},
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
        sa.ForeignKey("ride_order.id", name="fk_dispatch_offer_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    driver_id = sa.Column(
        "driver_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("driver_profile.id", name="fk_dispatch_offer_driver_id", use_alter=False),
        nullable=False,
        comment="被指派司机",
    )
    round_no = sa.Column(
        "round_no",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="轮次",
    )
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="PENDING", comment="应答状态"
    )
    deadline = sa.Column(
        "deadline",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="应答截止",
    )
    algorithm_version = sa.Column(
        "algorithm_version", sa.VARCHAR(64), nullable=False, comment="算法版本"
    )
    cost_json = sa.Column("cost_json", sa.JSON, nullable=False, comment="成本分量")
    responded_at = sa.Column(
        "responded_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="应答时间",
    )
    response_reason = sa.Column(sa.VARCHAR(200), nullable=True)
    pending_order_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.Computed("CASE WHEN status = 'PENDING' THEN order_id ELSE NULL END", persisted=False),
    )
    pending_driver_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.Computed("CASE WHEN status = 'PENDING' THEN driver_id ELSE NULL END", persisted=False),
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class OrderStatusLog(Base):
    """追加记录每次订单状态迁移。"""

    __tablename__ = "order_status_log"
    __table_args__ = (
        sa.Index("uq_status_event", *["event_key"], unique=True),
        sa.Index("idx_status_order", *["order_id", "id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "订单状态日志表"},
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
        sa.ForeignKey("ride_order.id", name="fk_order_status_log_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    from_status = sa.Column("from_status", sa.VARCHAR(24), nullable=True, comment="原状态")
    to_status = sa.Column("to_status", sa.VARCHAR(24), nullable=False, comment="新状态")
    actor_id = sa.Column(
        "actor_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_order_status_log_actor_id", use_alter=False),
        nullable=True,
        comment="操作账户",
    )
    event_key = sa.Column("event_key", sa.VARCHAR(100), nullable=False, comment="事件幂等键")
    reason = sa.Column("reason", sa.VARCHAR(500), nullable=False, comment="原因")
    occurred_at = sa.Column(
        "occurred_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="业务时间",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class TripSample(Base):
    """保存实际里程和时长的观测依据。"""

    __tablename__ = "trip_sample"
    __table_args__ = (
        sa.Index("uq_trip_seq", *["order_id", "seq_no"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "载客轨迹采样表"},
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
        sa.ForeignKey("ride_order.id", name="fk_trip_sample_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    seq_no = sa.Column(
        "seq_no",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="订单内序号",
    )
    longitude = sa.Column("longitude", sa.DECIMAL(11, 7), nullable=False, comment="经度")
    latitude = sa.Column("latitude", sa.DECIMAL(10, 7), nullable=False, comment="纬度")
    sampled_at = sa.Column(
        "sampled_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="业务采样时间",
    )
    cumulative_m = sa.Column("cumulative_m", sa.DECIMAL(12, 3), nullable=False, comment="累计载客米数")
    source = sa.Column(
        "source", sa.VARCHAR(16), nullable=False, server_default="SIMULATED", comment="观测来源"
    )
    quality = sa.Column(
        "quality", sa.VARCHAR(16), nullable=False, server_default="VALID", comment="质量"
    )
    coord_system = sa.Column(sa.VARCHAR(16), nullable=False, server_default="GCJ02")
    received_at = sa.Column(sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=True)
    input_digest = sa.Column(sa.CHAR(64), nullable=True)


class PaymentRecord(Base):
    """保留支付尝试及可信结果。"""

    __tablename__ = "payment_record"
    __table_args__ = (
        sa.Index("uq_payment_request", *["request_key"], unique=True),
        sa.Index("uq_payment_trade", *["provider", "provider_trade_no"], unique=True),
        sa.Index("uq_payment_active", *["active_order_id"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "支付记录表"},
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
        sa.ForeignKey("ride_order.id", name="fk_payment_record_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    request_key = sa.Column("request_key", sa.VARCHAR(100), nullable=False, comment="请求幂等键")
    provider = sa.Column(
        "provider", sa.VARCHAR(24), nullable=False, server_default="TEST", comment="渠道"
    )
    provider_trade_no = sa.Column(
        "provider_trade_no", sa.VARCHAR(128), nullable=True, comment="渠道流水"
    )
    amount = sa.Column("amount", sa.DECIMAL(10, 2), nullable=False, comment="请求金额")
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="CREATED", comment="支付状态"
    )
    confirmed_at = sa.Column(
        "confirmed_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="确认成功时间",
    )
    updated_at = sa.Column(sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=True)
    payment_parameters_json = sa.Column(sa.JSON, nullable=True)
    last_error = sa.Column(sa.VARCHAR(64), nullable=True)
    active_order_id = sa.Column(
        "active_order_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.Computed(
            "CASE WHEN status IN ('CREATED','PROCESSING','UNKNOWN','SUCCEEDED') THEN order_id ELSE NULL END",
            persisted=True,
        ),
        nullable=True,
        comment="活动或成功订单",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class RefundRecord(Base):
    """保留经确认的退款事实。"""

    __tablename__ = "refund_record"
    __table_args__ = (
        sa.Index("uq_refund_request", *["request_key"], unique=True),
        sa.Index("uq_refund_ticket", "ticket_id", unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "退款处理表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    payment_id = sa.Column(
        "payment_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("payment_record.id", name="fk_refund_record_payment_id", use_alter=False),
        nullable=False,
        comment="原支付",
    )
    request_key = sa.Column("request_key", sa.VARCHAR(100), nullable=False, comment="退款幂等键")
    ticket_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("service_ticket.id", name="fk_refund_ticket"),
        nullable=True,
    )
    actor_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_refund_actor"),
        nullable=True,
    )
    reason = sa.Column(sa.VARCHAR(200), nullable=True)
    updated_at = sa.Column(sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=True)
    last_error = sa.Column(sa.VARCHAR(64), nullable=True)
    amount = sa.Column("amount", sa.DECIMAL(10, 2), nullable=False, comment="退款金额")
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="PENDING", comment="处理状态"
    )
    provider_ref = sa.Column("provider_ref", sa.VARCHAR(128), nullable=True, comment="渠道参考")
    confirmed_at = sa.Column(
        "confirmed_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="确认时间",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class SettlementEntry(Base):
    """保存司机正常入账及退款冲正。"""

    __tablename__ = "settlement_entry"
    __table_args__ = (
        sa.Index("uq_settlement_source", *["entry_type", "reference_id"], unique=True),
        sa.Index("idx_income_driver", *["driver_id", "occurred_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "结算流水表"},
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
        sa.ForeignKey("ride_order.id", name="fk_settlement_entry_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    driver_id = sa.Column(
        "driver_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("driver_profile.id", name="fk_settlement_entry_driver_id", use_alter=False),
        nullable=False,
        comment="司机",
    )
    entry_type = sa.Column("entry_type", sa.VARCHAR(16), nullable=False, comment="流水类型")
    reference_id = sa.Column(
        "reference_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="来源编号",
    )
    amount = sa.Column("amount", sa.DECIMAL(10, 2), nullable=False, comment="有符号金额")
    occurred_at = sa.Column(
        "occurred_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="确认时间",
    )


class PromotionHold(Base):
    """跟踪订单名额生命周期。"""

    __tablename__ = "promotion_hold"
    __table_args__ = (
        sa.Index("uq_hold_order", *["order_id"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "优惠占用表"},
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
        sa.ForeignKey("ride_order.id", name="fk_promotion_hold_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    promotion_version_id = sa.Column(
        "promotion_version_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey(
            "promotion_version.id", name="fk_promotion_hold_promotion_version_id", use_alter=False
        ),
        nullable=False,
        comment="优惠版本",
    )
    account_id = sa.Column(
        "account_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_promotion_hold_account_id", use_alter=False),
        nullable=False,
        comment="乘客",
    )
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="RESERVED", comment="占用状态"
    )
    released_reason = sa.Column("released_reason", sa.VARCHAR(100), nullable=True, comment="释放原因")
    changed_at = sa.Column(
        "changed_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="最后变化",
    )


class PromotionQuota(Base):
    """串行校验每人限次。"""

    __tablename__ = "promotion_quota"
    __table_args__ = (
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "用户优惠额度表"},
    )
    promotion_id = sa.Column(
        "promotion_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("promotion.id", name="fk_promotion_quota_promotion_id", use_alter=False),
        primary_key=True,
        autoincrement=False,
        comment="活动主键",
    )
    account_id = sa.Column(
        "account_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_promotion_quota_account_id", use_alter=False),
        primary_key=True,
        autoincrement=False,
        comment="账户主键",
    )
    reserved_count = sa.Column(
        "reserved_count",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="预留次数",
    )
    used_count = sa.Column(
        "used_count",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="核销次数",
    )


class OutboxEvent(Base):
    """提交业务后可靠重试通知。"""

    __tablename__ = "outbox_event"
    __table_args__ = (
        sa.Index("uq_outbox_key", *["event_key"], unique=True),
        sa.Index("idx_outbox_pending", *["published_at", "id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "待通知事件表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    event_key = sa.Column("event_key", sa.VARCHAR(100), nullable=False, comment="事件键")
    aggregate_id = sa.Column(
        "aggregate_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("ride_order.id", name="fk_outbox_event_aggregate_id", use_alter=False),
        nullable=False,
        comment="订单编号",
    )
    event_type = sa.Column("event_type", sa.VARCHAR(32), nullable=False, comment="事件类型")
    payload_json = sa.Column("payload_json", sa.JSON, nullable=False, comment="必要载荷")
    next_attempt_at = sa.Column(
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=True
    )
    published_at = sa.Column(
        "published_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="发送时间",
    )
    attempts = sa.Column(
        "attempts",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="尝试次数",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class RequestDedup(Base):
    """序列化重复请求并重放已完成结果。"""

    __tablename__ = "request_dedup"
    __table_args__ = (
        sa.Index("uq_dedup", *["account_scope", "action", "request_key"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "请求与限流记录表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    account_scope = sa.Column("account_scope", sa.VARCHAR(64), nullable=False, comment="调用者范围")
    action = sa.Column("action", sa.VARCHAR(32), nullable=False, comment="动作")
    request_key = sa.Column(
        "request_key",
        sa.VARCHAR(100).with_variant(mysql.VARCHAR(100, collation="utf8mb4_bin"), "mysql"),
        nullable=False,
        comment="请求标识",
    )
    payload_digest = sa.Column("payload_digest", sa.CHAR(64), nullable=False, comment="请求内容摘要")
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="PROCESSING", comment="处理状态"
    )
    result_json = sa.Column("result_json", sa.JSON, nullable=True, comment="可重放结果")
    expires_at = sa.Column(
        "expires_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="保留截止",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )
