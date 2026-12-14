from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.logging import logger


async def sql_failed(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    writer = runtime.stream_writer
    error = state.get("error") or "SQL校验失败"
    message = f"SQL在自动修复后仍无法执行：{error}"
    logger.error(message)
    writer({"error": message})
    return {}
