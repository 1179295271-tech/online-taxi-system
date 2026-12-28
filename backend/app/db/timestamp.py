from sqlalchemy import DateTime
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.expression import FunctionElement


class CreatedAt(FunctionElement):
    type = DateTime()
    inherit_cache = True


@compiles(CreatedAt, "mysql")
def mysql_utc_default(element, compiler, **kw):
    return "CURRENT_TIMESTAMP(3)"


@compiles(CreatedAt)
def utc_default(element, compiler, **kw):
    return "CURRENT_TIMESTAMP"
