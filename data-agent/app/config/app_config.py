from dataclasses import dataclass
from pathlib import Path

from app.config.config_loader import load_config


# 日志配置
@dataclass
class File:
    enable: bool
    level: str
    path: str
    rotation: str
    retention: str


@dataclass
class Console:
    enable: bool
    level: str


@dataclass
class LoggingConfig:
    file: File
    console: Console


# 数据库配置
@dataclass
class DBConfig:
    host: str
    port: int
    user: str
    password: str
    database: str


@dataclass
class QdrantConfig:
    host: str
    port: int
    grpc_port: int
    embedding_size: int
    column_collection: str
    metric_collection: str


@dataclass
class EmbeddingConfig:
    host: str
    port: int
    model: str


@dataclass
class ESConfig:
    host: str
    port: int
    index_name: str


@dataclass
class LLMProfile:
    provider: str
    model_name: str
    api_key: str
    base_url: str
    temperature: float
    timeout_seconds: int
    max_retries: int
    max_tokens: int
    expand_keywords: bool
    include_examples: bool
    enable_thinking: bool | None = None


@dataclass
class LLMConfig:
    active_profile: str
    profiles: dict[str, LLMProfile]

    def active(self) -> LLMProfile:
        if self.active_profile not in self.profiles:
            available = ", ".join(sorted(self.profiles))
            raise ValueError(
                f"Unknown LLM profile {self.active_profile!r}; available profiles: {available}"
            )
        return self.profiles[self.active_profile]


@dataclass
class QueryConfig:
    max_rows: int
    max_correction_attempts: int
    timeout_ms: int


@dataclass
class AppConfig:
    logging: LoggingConfig
    db_meta: DBConfig
    db_dw: DBConfig
    qdrant: QdrantConfig
    embedding: EmbeddingConfig
    es: ESConfig
    llm: LLMConfig
    query: QueryConfig


config_file = Path(__file__).parents[2] / 'conf' / 'app_config.yaml'
app_config: AppConfig = load_config(AppConfig, config_file)

if __name__ == '__main__':
    print(app_config.db_meta.port)
