import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from app.db.base import Base
from app.db.timestamp import CreatedAt


class LoginWindow(Base):
    __tablename__ = "login_window"
    scope = sa.Column(sa.String(64), primary_key=True)
    failure_times = sa.Column(sa.JSON, nullable=True)
    blocked_until = sa.Column(sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"), nullable=True)
    attempts = sa.Column(sa.Integer, nullable=False)
    expires_at = sa.Column(
        sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"), nullable=False, index=True
    )


class UserAccount(Base):
    """统一保存账户、角色和启停状态。"""

    __tablename__ = "user_account"
    __table_args__ = (
        sa.Index("uq_account_phone", *["phone"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "用户账户表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    phone = sa.Column("phone", sa.VARCHAR(20), nullable=False, comment="手机号")
    password_hash = sa.Column("password_hash", sa.VARCHAR(255), nullable=False, comment="密码摘要")
    role = sa.Column("role", sa.VARCHAR(16), nullable=False, comment="角色")
    display_name = sa.Column("display_name", sa.VARCHAR(64), nullable=False, comment="显示名")
    real_name = sa.Column("real_name", sa.VARCHAR(64), nullable=True, comment="实名姓名")
    identity_status = sa.Column(
        "identity_status", sa.VARCHAR(16), nullable=False, server_default="PENDING", comment="实名状态"
    )
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="ACTIVE", comment="账户状态"
    )
    session_version = sa.Column(
        "session_version",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="会话版本",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class AuthSession(Base):
    """实现退出、过期及账户停用后的会话撤销。"""

    __tablename__ = "auth_session"
    __table_args__ = (
        sa.Index("uq_session_digest", *["token_digest"], unique=True),
        sa.Index("idx_session_account", *["account_id", "expires_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "会话表"},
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
        sa.ForeignKey("user_account.id", name="fk_auth_session_account_id", use_alter=False),
        nullable=False,
        comment="账户",
    )
    token_digest = sa.Column("token_digest", sa.CHAR(64), nullable=False, comment="会话标识摘要")
    session_version = sa.Column(
        "session_version",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="签发版本",
    )
    expires_at = sa.Column(
        "expires_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="失效时间",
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


class SmsChallenge(Base):
    """管理发送间隔、用途、有效期及一次使用。"""

    __tablename__ = "sms_challenge"
    __table_args__ = (
        sa.Index("idx_sms_phone", *["phone", "purpose", "sent_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "验证码挑战表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    phone = sa.Column("phone", sa.VARCHAR(20), nullable=False, comment="手机号")
    purpose = sa.Column(
        "purpose", sa.VARCHAR(16), nullable=False, server_default="REGISTER", comment="用途"
    )
    verifier = sa.Column("verifier", sa.VARCHAR(255), nullable=False, comment="验证码校验值")
    sent_at = sa.Column(
        "sent_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="发送时间",
    )
    expires_at = sa.Column(
        "expires_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="过期时间",
    )
    consumed_at = sa.Column(
        "consumed_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="使用时间",
    )
    account_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_sms_change_account", ondelete="CASCADE"),
        nullable=True,
    )
    provider_ref = sa.Column("provider_ref", sa.VARCHAR(128), nullable=True, comment="服务商流水")
    mode = sa.Column("mode", sa.VARCHAR(8), nullable=False, server_default="TEST", comment="服务模式")


class PrivateFile(Base):
    """保存证件或证据文件的位置及归属。"""

    __tablename__ = "private_file"
    __table_args__ = (
        sa.Index("uq_file_key", *["storage_key"], unique=True),
        sa.Index("idx_file_owner", *["owner_id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "私有文件表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    owner_id = sa.Column(
        "owner_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id", name="fk_private_file_owner_id", use_alter=False),
        nullable=False,
        comment="所有者",
    )
    storage_key = sa.Column("storage_key", sa.VARCHAR(255), nullable=False, comment="内部存储键")
    mime_type = sa.Column("mime_type", sa.VARCHAR(32), nullable=False, comment="实际类型")
    size_bytes = sa.Column(
        "size_bytes",
        mysql.INTEGER(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        comment="字节数",
    )
    sha256 = sa.Column("sha256", sa.CHAR(64), nullable=False, comment="完整性摘要")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


_file_key = mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite")


class EventDelivery(Base):
    """Shared transport receipts; the Outbox publisher owns business events and retry state."""

    __tablename__ = "event_delivery"
    __table_args__ = (
        sa.Index("idx_delivery_order_cursor", "order_id", "id"),
        {"sqlite_autoincrement": True},
    )
    id = sa.Column(_file_key, primary_key=True, autoincrement=True)
    order_id = sa.Column(_file_key, sa.ForeignKey("ride_order.id"), nullable=False)
    event_id = sa.Column(
        _file_key, sa.ForeignKey("outbox_event.id", ondelete="CASCADE"), nullable=False, unique=True
    )


class ProfileAvatar(Base):
    __tablename__ = "profile_avatar"
    account_id = sa.Column(
        _file_key, sa.ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True
    )
    file_id = sa.Column(_file_key, sa.ForeignKey("private_file.id", ondelete="CASCADE"), nullable=False)


class IdentityDocument(Base):
    """实名材料按申请版本保留。正面沿用 qualification_submission.file_id。"""

    __tablename__ = "identity_document"
    submission_id = sa.Column(
        _file_key, sa.ForeignKey("qualification_submission.id", ondelete="CASCADE"), primary_key=True
    )
    real_name = sa.Column(sa.String(64), nullable=False)
    document_type = sa.Column(sa.String(24), nullable=False)
    number_ciphertext = sa.Column(sa.LargeBinary, nullable=False)
    back_file_id = sa.Column(_file_key, sa.ForeignKey("private_file.id"), nullable=False)
    portrait_file_id = sa.Column(_file_key, sa.ForeignKey("private_file.id"), nullable=True)
    driving_file_id = sa.Column(
        _file_key, sa.ForeignKey("private_file.id", name="fk_identity_driving"), nullable=True
    )
    vehicle_file_id = sa.Column(
        _file_key, sa.ForeignKey("private_file.id", name="fk_identity_vehicle"), nullable=True
    )


class AdminStaff(Base):
    """系统分配的管理员职工资料。"""

    __tablename__ = "admin_staff"
    account_id = sa.Column(
        _file_key, sa.ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True
    )
    employee_no = sa.Column(sa.String(32), nullable=False, unique=True)
    department = sa.Column(sa.String(64), nullable=False)


@sa.event.listens_for(UserAccount, "after_insert")
def assign_staff_details(mapper, connection, account: UserAccount) -> None:
    if account.role == "ADMIN":
        connection.execute(
            AdminStaff.__table__.insert().values(
                account_id=account.id, employee_no=f"ADM-{account.id:06d}", department="平台运营部"
            )
        )
