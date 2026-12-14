import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.app_config import app_config


_READ_ONLY_SQL = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
_WRITE_KEYWORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|replace|call|load|outfile)\b",
    re.IGNORECASE,
)
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DICTIONARY_CODE_PREFIXES = {
    "cust_lvl_cd": "100",
    "cust_status": "200",
    "gender_cd": "500",
    "edu_cd": "600",
    "prof_cd": "700",
}


class DWMySQLRepository:
    def __init__(self, dw_session: AsyncSession):
        self.dw_session = dw_session

    @staticmethod
    def _quote_identifier(identifier: str) -> str:
        if not _IDENTIFIER.fullmatch(identifier):
            raise ValueError(f"Invalid SQL identifier: {identifier!r}")
        return f"`{identifier}`"

    @staticmethod
    def _json_safe(value: Any) -> Any:
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return value

    async def get_column_types(self, table_name: str) -> dict[str, str]:
        """
        获取表中各字段类型
        :param table_name:表名称
        :return: 各字段类型字典
        """
        table = self._quote_identifier(table_name)
        sql = text(f"show columns from {table}")
        result = await self.dw_session.execute(sql)
        return {row.Field: row.Type for row in result.fetchall()}

    async def get_column_values(self, table_name: str, column_name: str, limit: int) -> list[Any]:
        table = self._quote_identifier(table_name)
        column = self._quote_identifier(column_name)
        sql = text(f"""
            select
                {column} as column_value
            from {table}
            group by {column}
            order by {column}
            limit {int(limit)}
        """)
        result = await self.dw_session.execute(sql)
        return [self._json_safe(row.column_value) for row in result.fetchall()]

    async def get_db_info(self) -> dict[str, str]:
        """
        获取数据仓库信息
        :return: 数据仓库信息
        """
        dialect = self.dw_session.get_bind().dialect.name

        sql = text("select version() as version")
        result = await self.dw_session.execute(sql)
        version = result.scalar()
        return {"dialect": dialect, "version": version}

    async def get_date_info(self) -> dict[str, str]:
        """
        获取日期信息
        :return: 日期信息
        """
        sql = text("select now() as now")
        result = await self.dw_session.execute(sql)
        now = result.scalar()
        return {"date": now.strftime("%Y-%m-%d"), "weekday": now.strftime("%A"), "quarter": now.strftime("%Q")}

    @staticmethod
    def ensure_read_only(query: str):
        normalized = query.strip()
        if not _READ_ONLY_SQL.match(normalized) or _WRITE_KEYWORDS.search(normalized):
            raise ValueError("只允许执行单条只读 SELECT 或 WITH 查询")

    @staticmethod
    def normalize_sql(query: str) -> str:
        # `describe` is also a MySQL command keyword and must be quoted when used as a column.
        return re.sub(r"(?<!`)\bdescribe\b(?!`)", "`describe`", query)

    @staticmethod
    def validate_dictionary_rules(query: str):
        for column, prefix in _DICTIONARY_CODE_PREFIXES.items():
            pattern = re.compile(
                rf"\b{column}\b\s*=\s*'([^']*)'",
                re.IGNORECASE,
            )
            for match in pattern.finditer(query):
                value = match.group(1)
                if not value.startswith(prefix):
                    raise ValueError(
                        f"{column} 必须使用字典编码，不能直接比较 {value!r}。"
                        f"请连接 dim_public，限定 code_type_id='{prefix}' 后比较 describe。"
                    )

    async def validate_sql(self, query):
        normalized = self.normalize_sql(query)
        self.ensure_read_only(normalized)
        self.validate_dictionary_rules(normalized)
        await self.dw_session.execute(text(f"explain {normalized}"))

    async def execute_sql(self, sql):
        normalized = self.normalize_sql(sql)
        self.ensure_read_only(normalized)
        self.validate_dictionary_rules(normalized)
        await self.dw_session.execute(
            text(f"SET SESSION MAX_EXECUTION_TIME={int(app_config.query.timeout_ms)}")
        )
        result = await self.dw_session.execute(text(normalized))
        rows = [dict(row) for row in result.mappings().fetchmany(app_config.query.max_rows + 1)]
        if len(rows) > app_config.query.max_rows:
            raise ValueError(
                f"查询结果超过 {app_config.query.max_rows} 行，请增加过滤条件或聚合维度"
            )
        return rows
