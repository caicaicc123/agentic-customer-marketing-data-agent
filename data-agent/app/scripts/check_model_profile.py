import json

from app.config.app_config import app_config


def main():
    profile = app_config.llm.active()
    print(json.dumps(
        {
            "active_profile": app_config.llm.active_profile,
            "provider": profile.provider,
            "model_name": profile.model_name,
            "base_url": profile.base_url,
            "timeout_seconds": profile.timeout_seconds,
            "max_retries": profile.max_retries,
            "max_tokens": profile.max_tokens,
            "api_key_configured": bool(profile.api_key),
            "expand_keywords": profile.expand_keywords,
            "include_examples": profile.include_examples,
            "enable_thinking": profile.enable_thinking,
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
