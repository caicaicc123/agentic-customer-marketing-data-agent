import asyncio

from langchain.chat_models import init_chat_model

from app.config.app_config import app_config

llm_profile = app_config.llm.active()

llm_options = {
    "model": llm_profile.model_name,
    "model_provider": llm_profile.provider,
    "api_key": llm_profile.api_key,
    "base_url": llm_profile.base_url,
    "temperature": llm_profile.temperature,
    "timeout": llm_profile.timeout_seconds,
    "max_retries": llm_profile.max_retries,
    "max_tokens": llm_profile.max_tokens,
}
if llm_profile.enable_thinking is not None:
    llm_options["extra_body"] = {
        "chat_template_kwargs": {
            "enable_thinking": llm_profile.enable_thinking,
        }
    }

llm = init_chat_model(
    **llm_options,
)

if __name__ == '__main__':
    async def test():
        print(await llm.ainvoke("中国的首都是哪里？"))


    print(asyncio.run(test()))
