from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def metadata():
    # 注册各模块映射，外键在共享 metadata 中解析。
    from importlib import import_module

    for name in ("admin", "auth", "driver", "intelligent", "order", "passenger"):
        import_module(f"app.modules.{name}.models")
    return Base.metadata
