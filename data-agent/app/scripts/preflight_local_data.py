"""Verify that local retrieval stores and business tables contain data."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.clients.es_client import es_client_manager
from app.clients.mysql_client import dw_client_manager, meta_client_manager
from app.clients.qdrant_client import qdrant_client_manager
from app.config.app_config import app_config


async def _table_has_rows(session, table_name: str) -> bool:
    result = await session.execute(
        text(f"SELECT EXISTS(SELECT 1 FROM `{table_name}` LIMIT 1)")
    )
    return bool(result.scalar())


def _write_report(report: dict[str, Any], output: Path | None) -> None:
    if output is None:
        return
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"本地数据预检报告：{output}")


async def main() -> int:
    parser = argparse.ArgumentParser(description="检查本地检索库和业务数据")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    qdrant_collections = [
        app_config.qdrant.column_collection,
        app_config.qdrant.metric_collection,
    ]
    dw_tables = [
        "ads_cust_info_d",
        "dwd_cust_tran_d",
        "dwd_cust_hold_d",
        "dim_product",
    ]
    meta_tables = [
        "table_info",
        "column_info",
        "metric_info",
    ]
    report: dict[str, Any] = {
        "qdrant": {},
        "elasticsearch": {},
        "mysql_dw": {},
        "mysql_meta": {},
        "errors": [],
    }

    dw_client_manager.init()
    meta_client_manager.init()
    qdrant_client_manager.init()
    es_client_manager.init()
    try:
        for name in qdrant_collections:
            try:
                collection = await qdrant_client_manager.client.get_collection(name)
                report["qdrant"][name] = {
                    "points_count": int(collection.points_count or 0),
                    "ok": int(collection.points_count or 0) > 0,
                }
            except Exception as exc:
                report["qdrant"][name] = {"points_count": 0, "ok": False}
                report["errors"].append(f"Qdrant {name}: {exc}")

        try:
            count_result = await es_client_manager.client.count(
                index=app_config.es.index_name
            )
            count = int(count_result["count"])
            report["elasticsearch"][app_config.es.index_name] = {
                "documents": count,
                "ok": count > 0,
            }
        except Exception as exc:
            report["elasticsearch"][app_config.es.index_name] = {
                "documents": 0,
                "ok": False,
            }
            report["errors"].append(f"Elasticsearch: {exc}")

        async with dw_client_manager.session_factory() as session:
            for table_name in dw_tables:
                try:
                    present = await _table_has_rows(session, table_name)
                    report["mysql_dw"][table_name] = {"has_rows": present, "ok": present}
                except Exception as exc:
                    report["mysql_dw"][table_name] = {"has_rows": False, "ok": False}
                    report["errors"].append(f"DW MySQL {table_name}: {exc}")

        async with meta_client_manager.session_factory() as session:
            for table_name in meta_tables:
                try:
                    present = await _table_has_rows(session, table_name)
                    report["mysql_meta"][table_name] = {
                        "has_rows": present,
                        "ok": present,
                    }
                except Exception as exc:
                    report["mysql_meta"][table_name] = {
                        "has_rows": False,
                        "ok": False,
                    }
                    report["errors"].append(f"Meta MySQL {table_name}: {exc}")
    finally:
        await dw_client_manager.close()
        await meta_client_manager.close()
        await qdrant_client_manager.close()
        await es_client_manager.close()

    checks = []
    for group in ("qdrant", "elasticsearch", "mysql_dw", "mysql_meta"):
        checks.extend(item.get("ok", False) for item in report[group].values())
    report["ok"] = bool(checks) and all(checks) and not report["errors"]
    _write_report(report, args.output)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
