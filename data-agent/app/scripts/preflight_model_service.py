"""Fast OpenAI-compatible model service preflight without printing secrets."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib import error, request

from app.config.app_config import app_config


def _headers(api_key: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _request_json(
    url: str,
    api_key: str,
    timeout: float,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        method = "POST"

    req = request.Request(
        url,
        data=data,
        headers=_headers(api_key),
        method=method,
    )
    with request.urlopen(req, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    parsed = json.loads(body)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected a JSON object from {url}")
    return parsed


def _extract_message_content(response: dict[str, Any]) -> str:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("Response does not contain choices")
    message = choices[0].get("message", {})
    content = message.get("content", "")
    if isinstance(content, list):
        return "".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict)
        )
    return str(content)


def _extract_json_object(text: str) -> dict[str, Any]:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("Model response does not contain a JSON object")
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Model JSON response is not an object")
    return parsed


def _chat_payload(profile, messages: list[dict[str, str]], max_tokens: int) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": profile.model_name,
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens,
    }
    if profile.enable_thinking is not None:
        payload["chat_template_kwargs"] = {
            "enable_thinking": profile.enable_thinking,
        }
    return payload


def _write_report(report: dict[str, Any], output: Path | None) -> None:
    if output is None:
        return
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"预检报告：{output}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="快速检查 OpenAI 兼容模型服务及结构化输出"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="单次网络请求超时秒数，默认 30",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--skip-models",
        action="store_true",
        help="跳过 GET /v1/models，只测试 chat/completions",
    )
    args = parser.parse_args()

    profile = app_config.llm.active()
    base_url = profile.base_url.rstrip("/")
    started_at = datetime.now().isoformat(timespec="seconds")
    report: dict[str, Any] = {
        "started_at": started_at,
        "profile": app_config.llm.active_profile,
        "model": profile.model_name,
        "base_url": base_url,
        "api_key_configured": bool(profile.api_key),
        "models_endpoint_ok": None,
        "chat_endpoint_ok": False,
        "structured_json_ok": False,
        "sql_output_ok": False,
        "model_ids": [],
        "errors": [],
    }

    if not args.skip_models:
        try:
            models = _request_json(
                f"{base_url}/models",
                profile.api_key,
                args.timeout,
            )
            model_items = models.get("data", [])
            report["model_ids"] = [
                item.get("id")
                for item in model_items
                if isinstance(item, dict) and item.get("id")
            ]
            report["models_endpoint_ok"] = True
        except Exception as exc:
            report["models_endpoint_ok"] = False
            report["errors"].append(f"/models: {exc}")

    json_prompt = (
        "严格只输出一个 JSON 对象，不要 Markdown，不要解释："
        '{"ok": true, "kind": "preflight"}'
    )
    chat_started = time.perf_counter()
    try:
        response = _request_json(
            f"{base_url}/chat/completions",
            profile.api_key,
            args.timeout,
            _chat_payload(
                profile,
                [{"role": "user", "content": json_prompt}],
                96,
            ),
        )
        elapsed = time.perf_counter() - chat_started
        report["chat_endpoint_ok"] = True
        report["chat_elapsed_seconds"] = round(elapsed, 3)
        report["usage"] = response.get("usage")

        content = _extract_message_content(response)
        report["response_preview"] = content[:300]
        parsed = _extract_json_object(content)
        report["structured_json_ok"] = (
            parsed.get("ok") is True and parsed.get("kind") == "preflight"
        )
    except (error.HTTPError, error.URLError, TimeoutError, ValueError) as exc:
        report["errors"].append(f"/chat/completions: {exc}")
    except json.JSONDecodeError as exc:
        report["errors"].append(f"JSON parse: {exc}")
    except Exception as exc:
        report["errors"].append(f"chat preflight: {exc}")

    if report["chat_endpoint_ok"]:
        sql_prompt = (
            "只输出一条可执行的 MySQL 8 查询语句，不要 Markdown，不要解释。"
            "查询 dim_product 表的产品名称。"
        )
        sql_started = time.perf_counter()
        try:
            response = _request_json(
                f"{base_url}/chat/completions",
                profile.api_key,
                args.timeout,
                _chat_payload(
                    profile,
                    [{"role": "user", "content": sql_prompt}],
                    160,
                ),
            )
            elapsed = time.perf_counter() - sql_started
            content = _extract_message_content(response).strip()
            normalized = content.lower()
            report["sql_elapsed_seconds"] = round(elapsed, 3)
            report["sql_response_preview"] = content[:500]
            report["sql_output_ok"] = (
                normalized.startswith("select")
                or normalized.startswith("```sql\nselect")
                or normalized.startswith("```\nselect")
            )
            if not report["sql_output_ok"]:
                report["errors"].append(
                    "SQL probe did not start with SELECT or a SQL code block"
                )
        except Exception as exc:
            report["errors"].append(f"SQL probe: {exc}")

    report["finished_at"] = datetime.now().isoformat(timespec="seconds")
    report["ok"] = (
        report["chat_endpoint_ok"]
        and report["structured_json_ok"]
        and report["sql_output_ok"]
    )
    _write_report(report, args.output)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
