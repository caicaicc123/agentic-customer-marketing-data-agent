import argparse
import asyncio
import csv
import re
from pathlib import Path

import asyncmy

from app.config.app_config import app_config


DATASET_FILES = [
    ("dim_product", "dim_product_*.csv", [
        "prdt_id", "prdt_name", "sor_prdt_id", "market_id",
        "prdt_type_id", "prdt_type_name", "up_prdt_type_id", "up_prdt_type_name",
    ]),
    ("dim_public", "dim_public_*.csv", ["code", "code_type_id", "describe"]),
    ("dim_branch", "dim_branch_*.csv", [
        "data_dt", "org_id", "org_name", "up_org_id", "up_org_name",
    ]),
    ("ads_cust_info_d", "ads_cust_info_d_*.csv", [
        "data_dt", "pty_id", "sor_pty_id", "cust_lvl_cd", "cust_status",
        "cust_type", "prov_name", "city_name", "birth_dt", "cust_age",
        "name", "gender_cd", "edu_cd", "prof_cd", "org_id",
    ]),
    ("dws_cust_aset_d", "dws_cust_aset_d_*.csv", [
        "data_dt", "pty_id", "nm_tot_aset", "nm_bal", "fc_pur_aset", "fc_bal",
    ]),
    ("dwd_cust_hold_d", "dwd_cust_hold_d_*.csv", [
        "data_dt", "pty_id", "prdt_id", "sys_source", "ccy", "hold_cnt", "mkt_val",
    ]),
    ("dwd_cust_tran_d", "dwd_cust_tran_d_*.csv", [
        "data_dt", "pty_id", "prdt_id", "sys_source", "ccy",
        "buy_cnt", "buy_mnt", "buy_rake", "buy_amt", "buy_fare",
        "sell_cnt", "sell_mnt", "sell_rake", "sell_amt", "sell_fare",
    ]),
    ("dws_cust_fin_d", "dws_cust_fin_d_*.csv", [
        "data_dt", "pty_id", "sys_source", "cash_in", "cash_out",
        "tran_in", "tran_out", "assign_in", "assign_out",
    ]),
]

RETAIL_TABLES = {
    "dw": [
        "dim_region", "dim_customer", "dim_product", "dim_date", "fact_order",
    ],
    "meta": [
        "table_info", "column_info", "metric_info", "column_metric",
    ],
}


def split_sql_statements(script: str) -> list[str]:
    return [
        statement.strip()
        for statement in re.split(r";\s*(?:\r?\n|$)", script)
        if statement.strip()
    ]


async def execute_script(connection, script_path: Path):
    script = script_path.read_text(encoding="utf-8")
    async with connection.cursor() as cursor:
        for statement in split_sql_statements(script):
            try:
                await cursor.execute(statement)
            except Exception as error:
                error_code = error.args[0] if error.args else None
                if statement.upper().startswith("GRANT") and error_code in (1044, 1142, 1227):
                    print(f"  跳过无权限执行的授权语句：{statement.splitlines()[0]}")
                    continue
                raise


async def archive_retail_tables(connection):
    async with connection.cursor() as cursor:
        for database, tables in RETAIL_TABLES.items():
            await connection.select_db(database)
            await cursor.execute("SHOW TABLES")
            existing = {row[0] for row in await cursor.fetchall()}
            for table in tables:
                backup = f"retail_{table}"
                if table in existing and backup in existing:
                    print(
                        f"  跳过归档 {database}.{table}：{database}.{backup} 已存在",
                        flush=True,
                    )
                elif table in existing:
                    await cursor.execute(
                        f"RENAME TABLE {quote_identifier(table)} TO {quote_identifier(backup)}"
                    )
                    print(f"  已归档 {database}.{table} -> {backup}")


def quote_identifier(identifier: str) -> str:
    return f"`{identifier}`"


async def load_csv(connection, table: str, csv_path: Path, columns: list[str], batch_size: int):
    placeholders = ", ".join(["%s"] * len(columns))
    column_sql = ", ".join(quote_identifier(column) for column in columns)
    sql = f"INSERT INTO {quote_identifier(table)} ({column_sql}) VALUES ({placeholders})"

    rows: list[tuple] = []
    loaded = 0
    with csv_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != columns:
            raise ValueError(
                f"{csv_path.name} 字段不匹配：expected={columns}, actual={reader.fieldnames}"
            )
        async with connection.cursor() as cursor:
            for row in reader:
                rows.append(tuple(row[column] if row[column] != "" else None for column in columns))
                if len(rows) >= batch_size:
                    await cursor.executemany(sql, rows)
                    loaded += len(rows)
                    print(f"  {table}: {loaded:,} rows", flush=True)
                    rows.clear()
            if rows:
                await cursor.executemany(sql, rows)
                loaded += len(rows)
    print(f"  {table}: 导入完成，共 {loaded:,} rows", flush=True)
    return loaded


async def main(args):
    project_root = Path(__file__).parents[2]
    dw_ddl = Path(args.dw_ddl) if args.dw_ddl else project_root / "docker/mysql_agentic/dw.sql"
    meta_ddl = Path(args.meta_ddl) if args.meta_ddl else project_root / "docker/mysql_agentic/meta.sql"
    data_dir = Path(args.data_dir)

    if not data_dir.is_dir():
        raise FileNotFoundError(f"数据集目录不存在：{data_dir}")

    connection = await asyncmy.connect(
        host=app_config.db_dw.host,
        port=app_config.db_dw.port,
        user=app_config.db_dw.user,
        password=app_config.db_dw.password,
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        if args.archive_retail:
            await archive_retail_tables(connection)
        print("初始化数据仓库表结构...")
        await execute_script(connection, dw_ddl)
        await connection.select_db(app_config.db_dw.database)

        if args.init_meta:
            print("初始化元数据表结构...")
            await execute_script(connection, meta_ddl)

        total = 0
        for table, pattern, columns in DATASET_FILES:
            matches = list(data_dir.glob(pattern))
            if len(matches) != 1:
                raise FileNotFoundError(f"{pattern} 应匹配 1 个文件，实际匹配 {len(matches)} 个")
            print(f"导入 {matches[0].name} -> {table}")
            await connection.select_db(app_config.db_dw.database)
            total += await load_csv(
                connection, table, matches[0], columns, args.batch_size
            )

        async with connection.cursor() as cursor:
            await connection.select_db(app_config.db_dw.database)
            print("导入结果：")
            for table, _, _ in DATASET_FILES:
                await cursor.execute(f"SELECT COUNT(*) FROM {quote_identifier(table)}")
                count = (await cursor.fetchone())[0]
                print(f"  {table}: {count:,}")
        print(f"全部导入完成，共 {total:,} rows")
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="创建并导入证券客户营销数据集")
    parser.add_argument("--data-dir", required=True, help="包含 CSV 的数据集目录")
    parser.add_argument("--batch-size", type=int, default=2000)
    parser.add_argument("--dw-ddl")
    parser.add_argument("--meta-ddl")
    parser.add_argument(
        "--skip-meta",
        action="store_false",
        dest="init_meta",
        help="不重建 meta_agentic 表结构",
    )
    parser.add_argument(
        "--archive-retail",
        action="store_true",
        help="导入前把旧零售表和元数据表重命名为 retail_ 前缀，便于回滚",
    )
    parser.set_defaults(init_meta=True)
    asyncio.run(main(parser.parse_args()))
