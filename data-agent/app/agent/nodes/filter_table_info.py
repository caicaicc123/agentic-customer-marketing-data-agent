from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.state import DataAgentState
from app.config.app_config import app_config
from app.core.logging import logger
from app.prompt.prompt_loader import load_prompt


def _compact_filter_tables(table_infos, query: str):
    candidate_tables = {table["name"]: table for table in table_infos}
    text = query.lower()

    def contains(*keywords):
        return any(keyword in text for keyword in keywords)

    selected_names = []
    if contains("客户", "年龄", "性别", "学历", "职业", "等级", "账户状态", "省份", "城市"):
        selected_names.append("ads_cust_info_d")
    if contains("资产", "净值", "aum", "日均", "盈亏", "收益"):
        selected_names.append("dws_cust_aset_d")
    if contains("持有", "持仓", "市值", "产品", "股票", "基金", "债券", "理财"):
        selected_names.append("dwd_cust_hold_d")
    if contains("交易", "成交", "买入", "卖出", "科创板", "招商银行", "平安", "比亚迪"):
        selected_names.append("dwd_cust_tran_d")
    if contains("资金", "转入", "转出", "净流入", "盈亏"):
        selected_names.append("dws_cust_fin_d")
    if contains("营业部", "分公司", "机构", "分布"):
        selected_names.append("dim_branch")
    if contains("产品", "股票", "基金", "债券", "理财", "持有", "市值", "科创板", "比亚迪"):
        selected_names.append("dim_product")
    if contains("客户", "年龄", "性别", "学历", "职业", "等级", "账户状态"):
        selected_names.append("dim_public")

    selected_names = [name for name in dict.fromkeys(selected_names) if name in candidate_tables]
    if not selected_names:
        selected_names = list(candidate_tables)

    selected_columns = {
        column["name"]
        for name in selected_names
        for column in candidate_tables[name]["columns"]
    }
    dictionary_columns = {
        "cust_lvl_cd", "cust_status", "gender_cd", "edu_cd", "prof_cd",
    }
    required_names = []
    if selected_columns & dictionary_columns:
        required_names.append("dim_public")
    if "org_id" in selected_columns:
        required_names.append("dim_branch")
    if "prdt_id" in selected_columns:
        required_names.append("dim_product")

    for name in required_names:
        if name in candidate_tables and name not in selected_names:
            selected_names.append(name)
    return [candidate_tables[name] for name in selected_names]


async def filter_table_info(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    writer({"stage": "筛选表信息"})

    table_infos = state["table_infos"]
    candidate_tables = {table["name"]: table for table in table_infos}
    metric_infos = state["metric_infos"]
    query = state["query"]

    try:
        if not app_config.llm.active().include_examples:
            filtered = _compact_filter_tables(table_infos, query)
            logger.info(f"表格筛选结果: {[table_info['name'] for table_info in filtered]}")
            return {"table_infos": filtered}

        prompt = PromptTemplate(
            template=load_prompt("filter_table_info"),
            input_variables=["query", "table_infos", "metric_infos"],
        )
        output_parser = JsonOutputParser()
        chain = prompt | llm | output_parser

        result = await chain.ainvoke(
            {"query": query, "table_infos": table_infos, "metric_infos": metric_infos}
        )
        for table_info in table_infos[:]:
            if table_info['name'] not in result:
                table_infos.remove(table_info)
            else:
                for column in table_info['columns'][:]:
                    if column['name'] not in result[table_info['name']]:
                        table_info['columns'].remove(column)
        selected_names = {table["name"] for table in table_infos}
        selected_columns = {
            column["name"]
            for table in table_infos
            for column in table["columns"]
        }
        required_tables = []
        dictionary_columns = {
            "cust_lvl_cd", "cust_status", "gender_cd", "edu_cd", "prof_cd",
        }
        if selected_columns & dictionary_columns:
            required_tables.append("dim_public")
        if "org_id" in selected_columns:
            required_tables.append("dim_branch")
        if "prdt_id" in selected_columns:
            required_tables.append("dim_product")

        for required_name in required_tables:
            if required_name in candidate_tables and required_name not in selected_names:
                table_infos.append(candidate_tables[required_name])
                selected_names.add(required_name)

        logger.info(f"表格筛选结果: {[table_info['name'] for table_info in table_infos]}")
        return {"table_infos": table_infos}
    except Exception as e:
        logger.error(f"表格筛选失败: {str(e)}")
        raise
