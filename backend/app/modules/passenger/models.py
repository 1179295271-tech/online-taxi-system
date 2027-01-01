import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from app.db.base import Base
from app.db.timestamp import CreatedAt


class EmergencyContact(Base):
    """保存乘客授权维护的联系人。"""

    __tablename__ = "emergency_contact"
    __table_args__ = (
        sa.Index("idx_contact_account", *["account_id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "紧急联系人表"},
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
        sa.ForeignKey("user_account.id", name="fk_emergency_contact_account_id", use_alter=False),
        nullable=False,
        comment="乘客",
    )
    name = sa.Column("name", sa.VARCHAR(64), nullable=False, comment="姓名")
    phone = sa.Column("phone", sa.VARCHAR(20), nullable=False, comment="联系方式")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class SavedPlace(Base):
    __tablename__ = "saved_place"
    __table_args__ = (
        sa.Index("uq_saved_place_label", "account_id", "label", unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )
    id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    account_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", ondelete="CASCADE"),
        nullable=False,
    )
    label = sa.Column(sa.String(32), nullable=False)
    name = sa.Column(sa.String(100), nullable=False)
    longitude = sa.Column(sa.DECIMAL(11, 7), nullable=False)
    latitude = sa.Column(sa.DECIMAL(10, 7), nullable=False)
    city = sa.Column(sa.String(40), nullable=False)
    created_at = sa.Column(sa.DateTime(), nullable=False)


class Review(Base):
    """保存已支付订单的一次评价。"""

    __tablename__ = "review"
    __table_args__ = (
        sa.Index("uq_review_order", *["order_id"], unique=True),
        sa.Index("idx_review_driver", *["driver_id", "created_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "行程评价表"},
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
        sa.ForeignKey("ride_order.id", name="fk_review_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    passenger_id = sa.Column(
        "passenger_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_review_passenger_id", use_alter=False),
        nullable=False,
        comment="评价人",
    )
    driver_id = sa.Column(
        "driver_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("driver_profile.id", name="fk_review_driver_id", use_alter=False),
        nullable=False,
        comment="被评价司机",
    )
    score = sa.Column(
        "score",
        mysql.TINYINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="分数",
    )
    content = sa.Column("content", sa.VARCHAR(1000), nullable=True, comment="文字")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class TripShare(Base):
    """管理受限链接、撤销及过期。"""

    __tablename__ = "trip_share"
    __table_args__ = (
        sa.Index("uq_share_digest", *["token_digest"], unique=True),
        sa.Index("idx_share_order", *["order_id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "行程分享表"},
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
        sa.ForeignKey("ride_order.id", name="fk_trip_share_order_id", use_alter=False),
        nullable=False,
        comment="订单",
    )
    token_digest = sa.Column("token_digest", sa.CHAR(64), nullable=False, comment="分享标识摘要")
    expires_at = sa.Column(
        "expires_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="过期时刻",
    )
    revoked_at = sa.Column(
        "revoked_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="撤销时间",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )
