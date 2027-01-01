import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from app.db.base import Base
from app.db.timestamp import CreatedAt


class DemoJourney(Base):
    """Development-only persistent, manually advanced simulator state."""

    __tablename__ = "demo_journey"
    order_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("ride_order.id", ondelete="CASCADE"),
        primary_key=True,
    )
    scenario_id = sa.Column(
        sa.String(32), sa.ForeignKey("city_scenario.id", ondelete="CASCADE"), nullable=False
    )
    phase = sa.Column(sa.String(16), nullable=False)
    route_json = sa.Column(sa.JSON, nullable=False)
    travelled_m = sa.Column(sa.DECIMAL(12, 3), nullable=False)
    target_m = sa.Column(sa.DECIMAL(12, 3), nullable=False)
    updated_at = sa.Column(sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"), nullable=False)
    revision = sa.Column(sa.Integer(), nullable=False)


class CityScenario(Base):
    """Development-only city simulation, ownership and explicitly managed fleet."""

    __tablename__ = "city_scenario"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("user_account.id"),
        nullable=False,
        index=True,
    )
    network_id = sa.Column(
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("road_network.id"),
        nullable=False,
    )
    config_json = sa.Column(sa.JSON, nullable=False)
    fleet_json = sa.Column(sa.JSON, nullable=False)
    trace_json = sa.Column(sa.JSON, nullable=False)
    created_at = sa.Column(sa.DateTime(), nullable=False)


class RoadNetwork(Base):
    """登记独立路网及来源许可。"""

    __tablename__ = "road_network"
    __table_args__ = (
        sa.Index("uq_network_version", *["version_tag"], unique=True),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "路网版本表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    version_tag = sa.Column("version_tag", sa.VARCHAR(40), nullable=False, comment="版本号")
    source_name = sa.Column("source_name", sa.VARCHAR(200), nullable=False, comment="来源")
    license_note = sa.Column("license_note", sa.VARCHAR(500), nullable=False, comment="许可说明")
    coord_system = sa.Column("coord_system", sa.VARCHAR(16), nullable=False, comment="坐标系")
    region_json = sa.Column("region_json", sa.JSON, nullable=False, comment="区域边界")
    enabled = sa.Column("enabled", sa.BOOLEAN, nullable=False, server_default="0", comment="启用标记")
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class RoadNode(Base):
    """存储交叉口及允许上下车节点。"""

    __tablename__ = "road_node"
    __table_args__ = (
        sa.Index("uq_node_code", *["network_id", "node_code"], unique=True),
        sa.Index("idx_node_network", *["network_id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "路网节点表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    network_id = sa.Column(
        "network_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("road_network.id", name="fk_road_node_network_id", use_alter=False),
        nullable=False,
        comment="路网版本",
    )
    node_code = sa.Column("node_code", sa.VARCHAR(32), nullable=False, comment="版本内编号")
    name = sa.Column("name", sa.VARCHAR(100), nullable=False, comment="节点名")
    longitude = sa.Column("longitude", sa.DECIMAL(11, 7), nullable=False, comment="经度")
    latitude = sa.Column("latitude", sa.DECIMAL(10, 7), nullable=False, comment="纬度")
    pickup_allowed = sa.Column(
        "pickup_allowed", sa.BOOLEAN, nullable=False, server_default="0", comment="可上下车"
    )


class RoadEdge(Base):
    """存储道路拓扑及可用的预测属性。"""

    __tablename__ = "road_edge"
    __table_args__ = (
        sa.Index("idx_edge_from", *["network_id", "from_node_id"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "有向路段表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    network_id = sa.Column(
        "network_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("road_network.id", name="fk_road_edge_network_id", use_alter=False),
        nullable=False,
        comment="路网版本",
    )
    from_node_id = sa.Column(
        "from_node_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("road_node.id", name="fk_road_edge_from_node_id", use_alter=False),
        nullable=False,
        comment="起点",
    )
    to_node_id = sa.Column(
        "to_node_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("road_node.id", name="fk_road_edge_to_node_id", use_alter=False),
        nullable=False,
        comment="终点",
    )
    length_m = sa.Column("length_m", sa.DECIMAL(12, 3), nullable=False, comment="长度米")
    speed_limit_kmh = sa.Column("speed_limit_kmh", sa.DECIMAL(6, 2), nullable=False, comment="限速")
    signal_count = sa.Column(
        "signal_count",
        mysql.SMALLINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        nullable=False,
        server_default="0",
        comment="信号灯数",
    )
    geometry_json = sa.Column("geometry_json", sa.JSON, nullable=False, comment="道路折线")
    enabled = sa.Column("enabled", sa.BOOLEAN, nullable=False, server_default="1", comment="启用标记")


class RouteQuote(Base):
    """保存路线、时间预测及下单报价。"""

    __tablename__ = "route_quote"
    __table_args__ = (
        sa.Index("idx_quote_owner", *["account_id", "created_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "路线与报价快照表"},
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
        sa.ForeignKey("user_account.id", name="fk_route_quote_account_id", use_alter=False),
        nullable=False,
        comment="请求账户",
    )
    network_id = sa.Column(
        "network_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("road_network.id", name="fk_route_quote_network_id", use_alter=False),
        nullable=False,
        comment="路网",
    )
    route_kind = sa.Column("route_kind", sa.VARCHAR(16), nullable=False, comment="路线阶段")
    from_node_id = sa.Column(
        "from_node_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("road_node.id", name="fk_route_quote_from_node_id", use_alter=False),
        nullable=False,
        comment="起点",
    )
    to_node_id = sa.Column(
        "to_node_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("road_node.id", name="fk_route_quote_to_node_id", use_alter=False),
        nullable=False,
        comment="终点",
    )
    locations_json = sa.Column("locations_json", sa.JSON, nullable=False, comment="地点快照")
    edge_ids_json = sa.Column("edge_ids_json", sa.JSON, nullable=False, comment="路段顺序")
    distance_m = sa.Column("distance_m", sa.DECIMAL(12, 3), nullable=False, comment="路径长度")
    departure_at = sa.Column(
        "departure_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="预测出发时刻",
    )
    duration_s = sa.Column("duration_s", sa.DECIMAL(12, 3), nullable=True, comment="预计秒数")
    eta_method = sa.Column("eta_method", sa.VARCHAR(24), nullable=False, comment="预测方法")
    model_version = sa.Column("model_version", sa.VARCHAR(64), nullable=True, comment="模型版本")
    pricing_rule_id = sa.Column(
        "pricing_rule_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey("pricing_rule_version.id", name="fk_route_quote_pricing_rule_id", use_alter=False),
        nullable=True,
        comment="计价版本",
    )
    promotion_version_id = sa.Column(
        "promotion_version_id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        sa.ForeignKey(
            "promotion_version.id", name="fk_route_quote_promotion_version_id", use_alter=False
        ),
        nullable=True,
        comment="优惠版本",
    )
    fare_json = sa.Column("fare_json", sa.JSON, nullable=True, comment="预估明细")
    source = sa.Column(
        "source", sa.VARCHAR(24), nullable=False, server_default="SELF_DIJKSTRA", comment="路线来源"
    )
    expires_at = sa.Column(
        "expires_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        comment="报价失效",
    )
    created_at = sa.Column(
        "created_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=False,
        server_default=CreatedAt(),
        comment="创建时间",
    )


class AlgorithmRun(Base):
    """登记配置、数据集和可复现实验结果。"""

    __tablename__ = "algorithm_run"
    __table_args__ = (
        sa.Index("idx_run_type", *["run_type", "started_at"], unique=False),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "comment": "算法实验表"},
    )
    id = sa.Column(
        "id",
        mysql.BIGINT(unsigned=True).with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    run_type = sa.Column("run_type", sa.VARCHAR(16), nullable=False, comment="实验类型")
    dataset_version = sa.Column("dataset_version", sa.VARCHAR(64), nullable=False, comment="数据版本")
    config_json = sa.Column("config_json", sa.JSON, nullable=False, comment="算法及种子")
    status = sa.Column(
        "status", sa.VARCHAR(16), nullable=False, server_default="CREATED", comment="执行状态"
    )
    metrics_json = sa.Column("metrics_json", sa.JSON, nullable=True, comment="评价指标")
    artifact_path = sa.Column("artifact_path", sa.VARCHAR(255), nullable=True, comment="内部结果位置")
    started_at = sa.Column(
        "started_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="开始时间",
    )
    ended_at = sa.Column(
        "ended_at",
        sa.DateTime().with_variant(mysql.DATETIME(fsp=3), "mysql"),
        nullable=True,
        comment="结束时间",
    )
