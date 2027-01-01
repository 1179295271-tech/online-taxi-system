import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from app.db.base import Base
from app.db.timestamp import CreatedAt


class DriverProfile(Base):
    """维护资格、出车和当前占用。"""

    __tablename__ = "driver_profile"
    __table_args__ = (
        sa.Index("uq_driver_account", *["account_id"], unique=True),
        sa.Index("uq_driver_busy", *["busy_order_id"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "司机档案表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    account_id = sa.Column(
        "account_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_driver_profile_account_id", use_alter=False),
        nullable=False,
        comment="账户",
    )
    rating = sa.Column(
        "rating", sa.DECIMAL(3, 2), nullable=False, server_default="4.00", comment="服务评分"
    )
    qualification_status = sa.Column(
        "qualification_status",
        sa.VARCHAR(16),
        nullable=False,
        server_default="PENDING",
        comment="资质状态",
    )
    online = sa.Column("online", sa.BOOLEAN, nullable=False, server_default="0", comment="出车标记")
    dispatch_preference = sa.Column(sa.VARCHAR(16), nullable=False, server_default="BOTH")
    active_vehicle_id = sa.Column(
        "active_vehicle_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("vehicle.id", name="fk_driver_profile_active_vehicle_id", use_alter=True),
        nullable=True,
        comment="当班车辆",
    )
    busy_order_id = sa.Column(
        "busy_order_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("ride_order.id", name="fk_driver_profile_busy_order_id", use_alter=True),
        nullable=True,
        comment="在执行订单",
    )
    pending_offer_id = sa.Column(
        "pending_offer_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("dispatch_offer.id", name="fk_driver_profile_pending_offer_id", use_alter=True),
        nullable=True,
        comment="有效指派",
    )
    version = sa.Column(
        "version",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="并发版本",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class Vehicle(Base):
    """保存车辆和资质状态。"""

    __tablename__ = "vehicle"
    __table_args__ = (
        sa.Index("uq_vehicle_plate", *["plate_no"], unique=True),
        sa.Index("idx_vehicle_driver", *["driver_id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "车辆表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    driver_id = sa.Column(
        "driver_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("driver_profile.id", name="fk_vehicle_driver_id", use_alter=False),
        nullable=False,
        comment="车主司机",
    )
    vehicle_type_id = sa.Column(
        "vehicle_type_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("vehicle_type.id", name="fk_vehicle_vehicle_type_id", use_alter=False),
        nullable=False,
        comment="车型",
    )
    plate_no = sa.Column("plate_no", sa.VARCHAR(16), nullable=False, comment="车牌")
    approval_status = sa.Column(
        "approval_status", sa.VARCHAR(16), nullable=False, server_default="PENDING", comment="审核状态"
    )
    enabled = sa.Column("enabled", sa.BOOLEAN, nullable=False, server_default="1", comment="启用标记")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class QualificationSubmission(Base):
    """保留实名、驾驶证及行驶证的审核版本。"""

    __tablename__ = "qualification_submission"
    __table_args__ = (
        sa.Index("idx_qualification", *["account_id", "material_type", "version_no"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "资质提交表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    account_id = sa.Column(
        "account_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_qualification_submission_account_id", use_alter=False),
        nullable=False,
        comment="提交账户",
    )
    vehicle_id = sa.Column(
        "vehicle_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("vehicle.id", name="fk_qualification_submission_vehicle_id", use_alter=False),
        nullable=True,
        comment="关联车辆",
    )
    material_type = sa.Column("material_type", sa.VARCHAR(24), nullable=False, comment="材料类型")
    file_id = sa.Column(
        "file_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("private_file.id", name="fk_qualification_submission_file_id", use_alter=False),
        nullable=False,
        comment="材料文件",
    )
    version_no = sa.Column(
        "version_no",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="提交版本",
    )
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="PENDING", comment="审核状态"
    )
    reviewer_id = sa.Column(
        "reviewer_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey(
            "user_account.id", name="fk_qualification_submission_reviewer_id", use_alter=False
        ),
        nullable=True,
        comment="审核人",
    )
    reviewed_at = sa.Column(
        "reviewed_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="审核时间",
    )
    opinion = sa.Column("opinion", sa.VARCHAR(500), nullable=True, comment="审核意见")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class DriverLocation(Base):
    """提供最新位置和过期判定。"""

    __tablename__ = "driver_location"
    __table_args__ = (
        sa.Index("idx_location_time", *["collected_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "司机最新位置表"},
    )
    driver_id = sa.Column(
        "driver_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("driver_profile.id", name="fk_driver_location_driver_id", use_alter=False),
        primary_key=True,
        autoincrement=False,
        comment="司机主键",
    )
    longitude = sa.Column("longitude", sa.DECIMAL(11, 7), nullable=False, comment="经度")
    order_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("ride_order.id", name="fk_location_order", ondelete="SET NULL"),
        nullable=True,
    )
    latitude = sa.Column("latitude", sa.DECIMAL(10, 7), nullable=False, comment="纬度")
    coord_system = sa.Column(
        "coord_system", sa.VARCHAR(16), nullable=False, server_default="GCJ02", comment="坐标系"
    )
    collected_at = sa.Column(
        "collected_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="采集时间",
    )
    received_at = sa.Column(
        "received_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="接收时间",
    )
    source = sa.Column(
        "source", sa.VARCHAR(16), nullable=False, server_default="SIMULATED", comment="数据来源"
    )


class DriverShift(Base):
    """计算司机在线率和历史负载。"""

    __tablename__ = "driver_shift"
    __table_args__ = (
        sa.Index("idx_shift_driver", *["driver_id", "online_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "出车区间表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    driver_id = sa.Column(
        "driver_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("driver_profile.id", name="fk_driver_shift_driver_id", use_alter=False),
        nullable=False,
        comment="司机",
    )
    vehicle_id = sa.Column(
        "vehicle_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("vehicle.id", name="fk_driver_shift_vehicle_id", use_alter=False),
        nullable=False,
        comment="车辆",
    )
    online_at = sa.Column(
        "online_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="出车时间",
    )
    offline_at = sa.Column(
        "offline_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="收车时间",
    )
    eligible_until = sa.Column(
        "eligible_until",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="资格截止",
    )
