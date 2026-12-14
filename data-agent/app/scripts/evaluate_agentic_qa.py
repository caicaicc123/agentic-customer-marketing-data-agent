import argparse
import asyncio
import json
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from app.agent.graph import graph
from app.agent.state import DataAgentState
from app.clients.embedding_client import embedding_client_manager
from app.clients.es_client import es_client_manager
from app.clients.mysql_client import dw_client_manager, meta_client_manager
from app.clients.qdrant_client import qdrant_client_manager
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw_mysql_repository import DWMySQLRepository
from app.repositories.mysql.meta_mysql_repository import MetaMySQLRepository
from app.repositories.qdrant.column_repository_qdrant import ColumnQdrantRepository
from app.repositories.qdrant.metric_repository_qdrant import MetricQdrantRepository


CASES = [
    {
        "id": "Q1",
        "question": "学历本科及以上的男性客户，年龄大于50岁的有多少个",
        "golden_sql": """
            SELECT COUNT(DISTINCT a.pty_id) AS customer_count
            FROM ads_cust_info_d a
            LEFT JOIN dim_public edu ON a.edu_cd=edu.code AND edu.code_type_id='600'
            LEFT JOIN dim_public gender ON a.gender_cd=gender.code AND gender.code_type_id='500'
            WHERE edu.`describe` IN ('博士','硕士','学士')
              AND gender.`describe`='男'
              AND a.cust_age>50
        """,
    },
    {
        "id": "Q2",
        "question": (
            "不同客户年龄段资产分布情况，规则：小于30；大于等于30且小于50；"
            "大于等于50且小于60；大于等于60"
        ),
        "golden_sql": """
            SELECT CASE
                     WHEN a.cust_age<30 THEN '小于30'
                     WHEN a.cust_age<50 THEN '大于等于30且小于50'
                     WHEN a.cust_age<60 THEN '大于等于50且小于60'
                     ELSE '大于等于60'
                   END AS age_group,
                   SUM(COALESCE(b.nm_tot_aset,0)+COALESCE(b.fc_pur_aset,0)) AS total_asset
            FROM ads_cust_info_d a
            LEFT JOIN dws_cust_aset_d b
              ON a.pty_id=b.pty_id AND b.data_dt='20260331'
            WHERE a.data_dt='20260531'
            GROUP BY age_group
            ORDER BY age_group
        """,
    },
    {
        "id": "Q3",
        "question": (
            "钻石卡男性客户，年龄大于40岁，2026年3月31日持有比亚迪市值超过1000元，"
            "列出客户号和2026年一季度估算盈亏，只返回这两列"
        ),
        "golden_sql": """
            WITH custinfo AS (
                SELECT a.pty_id
                FROM ads_cust_info_d a
                JOIN dim_public level_dict
                  ON a.cust_lvl_cd=level_dict.code AND level_dict.code_type_id='100'
                JOIN dim_public gender_dict
                  ON a.gender_cd=gender_dict.code AND gender_dict.code_type_id='500'
                WHERE level_dict.`describe`='紫金理财钻石卡客户'
                  AND gender_dict.`describe`='男'
                  AND a.cust_age>40
            ),
            prdtinfo AS (
                SELECT h.pty_id, SUM(h.mkt_val) AS mkt_val
                FROM dwd_cust_hold_d h
                JOIN dim_product p ON h.prdt_id=p.prdt_id
                JOIN custinfo c ON h.pty_id=c.pty_id
                WHERE p.prdt_name='比亚迪' AND h.data_dt='20260331'
                GROUP BY h.pty_id
                HAVING SUM(h.mkt_val)>1000
            ),
            fin AS (
                SELECT pty_id,
                       SUM(cash_in+tran_in+assign_in) AS aset_in,
                       SUM(cash_out+tran_out+assign_out) AS aset_out
                FROM dws_cust_fin_d
                WHERE data_dt BETWEEN '20260101' AND '20260331'
                GROUP BY pty_id
            )
            SELECT p.pty_id,
                   COALESCE(end_asset.nm_tot_aset,0)+COALESCE(end_asset.fc_pur_aset,0)
                   -(COALESCE(begin_asset.nm_tot_aset,0)+COALESCE(begin_asset.fc_pur_aset,0))
                   -COALESCE(fin.aset_in,0)+COALESCE(fin.aset_out,0) AS estimated_profit
            FROM prdtinfo p
            LEFT JOIN dws_cust_aset_d end_asset
              ON p.pty_id=end_asset.pty_id AND end_asset.data_dt='20260331'
            LEFT JOIN dws_cust_aset_d begin_asset
              ON p.pty_id=begin_asset.pty_id AND begin_asset.data_dt='20260101'
            LEFT JOIN fin ON p.pty_id=fin.pty_id
            ORDER BY p.pty_id
        """,
    },
    {
        "id": "Q4",
        "question": "分公司各营业部按客户省份和城市分析客户数量",
        "golden_sql": """
            SELECT b.up_org_name, b.org_name, a.prov_name, a.city_name,
                   COUNT(DISTINCT a.pty_id) AS customer_count
            FROM ads_cust_info_d a
            JOIN dim_branch b
              ON a.org_id=b.org_id AND a.data_dt=b.data_dt
            GROUP BY b.up_org_name, b.org_name, a.prov_name, a.city_name
            ORDER BY b.up_org_name, b.org_name, customer_count DESC
        """,
    },
    {
        "id": "Q5",
        "question": "2026年Q1交易过招商银行，且2026年Q1末普通账户持有中国平安的客户数量",
        "golden_sql": """
            SELECT COUNT(DISTINCT tran.pty_id) AS customer_count
            FROM dwd_cust_tran_d tran
            JOIN dim_product traded_product
              ON tran.prdt_id=traded_product.prdt_id
            JOIN dwd_cust_hold_d holding
              ON tran.pty_id=holding.pty_id
            JOIN dim_product held_product
              ON holding.prdt_id=held_product.prdt_id
            WHERE tran.data_dt BETWEEN '20260101' AND '20260331'
              AND traded_product.prdt_name='招商银行'
              AND traded_product.prdt_type_name='A股'
              AND holding.data_dt='20260331'
              AND holding.sys_source='nm'
              AND held_product.prdt_name='中国平安'
              AND held_product.prdt_type_name='A股'
        """,
    },
    {
        "id": "Q6",
        "question": (
            "2026年Q1日均资产大于30万且股票交易额大于10万的客户，"
            "其2026年Q1末各一级和二级产品大类的持仓市值分别是多少"
        ),
        "golden_sql": """
            WITH customer_pool AS (
                SELECT a.pty_id
                FROM dws_cust_aset_d a
                WHERE a.data_dt BETWEEN '20260101' AND '20260331'
                GROUP BY a.pty_id
                HAVING AVG(COALESCE(a.nm_tot_aset,0)+COALESCE(a.fc_pur_aset,0))>300000
            ),
            trading_pool AS (
                SELECT t.pty_id, SUM(t.buy_amt+t.sell_amt) AS turnover
                FROM dwd_cust_tran_d t
                JOIN dim_product p ON t.prdt_id=p.prdt_id
                WHERE t.data_dt BETWEEN '20260101' AND '20260331'
                  AND p.up_prdt_type_name='股票'
                GROUP BY t.pty_id
                HAVING SUM(t.buy_amt+t.sell_amt)>100000
            )
            SELECT p.up_prdt_type_name, p.prdt_type_name, SUM(h.mkt_val) AS market_value
            FROM customer_pool c
            JOIN trading_pool t ON c.pty_id=t.pty_id
            JOIN dwd_cust_hold_d h
              ON c.pty_id=h.pty_id AND h.data_dt='20260331'
            JOIN dim_product p ON h.prdt_id=p.prdt_id
            GROUP BY p.up_prdt_type_name, p.prdt_type_name
            ORDER BY p.up_prdt_type_name, p.prdt_type_name
        """,
    },
    {
        "id": "Q7",
        "question": (
            "2026年1月10日到2026年2月15日，科创板交易额大于25万的客户，"
            "按分公司和营业部汇总科创板交易额"
        ),
        "golden_sql": """
            SELECT b.up_org_name, b.org_name, SUM(t.turnover) AS turnover
            FROM (
                SELECT tran.pty_id, SUM(tran.buy_amt+tran.sell_amt) AS turnover
                FROM dwd_cust_tran_d tran
                JOIN dim_product p ON tran.prdt_id=p.prdt_id
                WHERE tran.data_dt BETWEEN '20260110' AND '20260215'
                  AND p.prdt_type_name='科创板'
                GROUP BY tran.pty_id
                HAVING SUM(tran.buy_amt+tran.sell_amt)>250000
            ) t
            JOIN ads_cust_info_d c ON t.pty_id=c.pty_id
            JOIN dim_branch b ON c.org_id=b.org_id AND c.data_dt=b.data_dt
            GROUP BY b.up_org_name, b.org_name
            ORDER BY b.up_org_name, b.org_name
        """,
    },
]


def normalize(value):
    if isinstance(value, Decimal):
        return round(float(value), 4)
    if isinstance(value, str):
        age_labels = {
            "<30": "lt30",
            "小于30": "lt30",
            "[30,50)": "30-50",
            "30-50": "30-50",
            "大于等于30且小于50": "30-50",
            "[50,60)": "50-60",
            "50-60": "50-60",
            "大于等于50且小于60": "50-60",
            "[60,)": "60-plus",
            "60及以上": "60-plus",
            "大于等于60": "60-plus",
        }
        return age_labels.get(value.strip(), value)
    if isinstance(value, dict):
        return {key: normalize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item) for item in value]
    return value


def canonical_rows(rows: list[dict]) -> str:
    # 列别名由模型自由生成，结果一致性按每个返回行的值比较，不按列名比较。
    normalized = [
        tuple(sorted(normalize(row).values(), key=repr))
        for row in rows
    ]
    return json.dumps(sorted(normalized, key=repr), ensure_ascii=False, default=str)


async def evaluate(
    limit: int | None = None,
    ids: set[str] | None = None,
    output: Path | None = None,
):
    dw_client_manager.init()
    meta_client_manager.init()
    embedding_client_manager.init()
    qdrant_client_manager.init()
    es_client_manager.init()

    column_qdrant_repository = ColumnQdrantRepository(qdrant_client_manager.client)
    metric_qdrant_repository = MetricQdrantRepository(qdrant_client_manager.client)
    value_es_repository = ValueESRepository(es_client_manager.client)
    cases = CASES[:limit] if limit else CASES
    if ids:
        cases = [case for case in cases if case["id"] in ids]
    results = []
    try:
        async with (
            dw_client_manager.session_factory() as dw_session,
            meta_client_manager.session_factory() as meta_session,
        ):
            dw_repository = DWMySQLRepository(dw_session)
            meta_repository = MetaMySQLRepository(meta_session)
            for case in cases:
                case_started = time.perf_counter()
                stages = []
                golden_rows = await dw_repository.execute_sql(case["golden_sql"])
                agent_rows = []
                error = None
                async for chunk in graph.astream(
                    input=DataAgentState(query=case["question"]),
                    context={
                        "metric_qdrant_repository": metric_qdrant_repository,
                        "value_es_repository": value_es_repository,
                        "column_qdrant_repository": column_qdrant_repository,
                        "embedding_client": embedding_client_manager.client,
                        "meta_mysql_repository": meta_repository,
                        "dw_mysql_repository": dw_repository,
                    },
                    stream_mode="custom",
                ):
                    if "stage" in chunk:
                        stages.append(chunk["stage"])
                    if "result" in chunk:
                        agent_rows = chunk["result"]
                    if "error" in chunk:
                        error = chunk["error"]

                elapsed_seconds = time.perf_counter() - case_started
                matched = canonical_rows(golden_rows) == canonical_rows(agent_rows)
                item = {
                    "id": case["id"],
                    "question": case["question"],
                    "matched": matched,
                    "error": error,
                    "elapsed_seconds": round(elapsed_seconds, 3),
                    "stages": stages,
                    "golden_rows": normalize(golden_rows),
                    "agent_rows": normalize(agent_rows),
                }
                results.append(item)
                print(json.dumps(item, ensure_ascii=False, default=str))
    finally:
        await dw_client_manager.close()
        await meta_client_manager.close()
        await qdrant_client_manager.close()
        await es_client_manager.close()

    matched = sum(result["matched"] for result in results)
    print(f"\n执行结果一致：{matched}/{len(results)}")
    if output is not None:
        output = output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(
                {
                    "finished_at": datetime.now().isoformat(timespec="seconds"),
                    "matched": matched,
                    "total": len(results),
                    "elapsed_seconds": round(
                        sum(result["elapsed_seconds"] for result in results),
                        3,
                    ),
                    "results": results,
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        print(f"验收报告：{output}")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="运行证券客户营销问答基准")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--ids", help="逗号分隔的用例编号，例如 Q2,Q3,Q7")
    parser.add_argument("--output", type=Path, help="保存 JSON 验收报告")
    args = parser.parse_args()
    selected_ids = set(args.ids.split(",")) if args.ids else None
    asyncio.run(evaluate(args.limit, selected_ids, args.output))
