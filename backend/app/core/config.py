"""Settings from environment."""

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    url = (url or "").strip().strip('"').strip("'")
    if not url:
        return url
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    parsed = urlparse(url)
    q = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if "sslmode" in q:
        mode = q.pop("sslmode")
        if mode and mode != "disable":
            q.setdefault("ssl", "require")
    q.pop("channel_binding", None)
    if "ssl" not in q and "localhost" not in (parsed.hostname or ""):
        q["ssl"] = "require"
    return urlunparse(parsed._replace(query=urlencode(q)))


class Settings(BaseSettings):
    toncenter_api_key: str = ""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Neon Nexus"
    debug: bool = False
    database_url: str = "postgresql+asyncpg://nexus:nexus@localhost:5432/ton_nexus"
    telegram_bot_token: str = ""
    # Username бота без @ — для готовой ссылки-приглашения. Пусто: API отдаёт invite_url = null.
    telegram_bot_username: str = ""
    telegram_owner_ids: str = ""
    # Деплойеры из настроек сервера (через запятую): всегда деплойеры, из приложения не снимаются.
    telegram_deployer_ids: str = ""
    webapp_url: str = "https://example.com"
    dev_telegram_id: int = 1

    # Deploy from Telegram: API only writes requests into the spool dir,
    # the root-owned ton-nexus-deploy runner does the actual work.
    deploy_spool_dir: str = "/var/lib/ton-nexus-deploy"
    deploy_test_app_dir: str = "/opt/taskbot_test/miniapp"
    deploy_branch: str = "main"
    github_repo: str = "Perspectivespace/ton-nexus"
    github_token: str = ""  # optional, only raises GitHub API rate limit

    # Скриншоты-подтверждения заданий: каталог вне web root. Пусто — backend/var/proofs,
    # а если туда нельзя писать — ~/.local/state/ton-nexus/proofs пользователя API.
    proof_upload_dir: str = ""

    # Закрытый Telegram-чат для тикетов поддержки. Пусто — тикет сохраняется, в чат не уходит.
    support_chat_id: int | None = None
    # Необязательный ручной id темы форума. Пусто — бот создаёт тему сам при первой отправке.
    support_topic_tickets: int | None = None
    support_topic_reports: int | None = None
    support_topic_withdraws: int | None = None
    support_topic_alerts: int | None = None

    @field_validator("database_url", mode="before")
    @classmethod
    def _fix_db_url(cls, v: object) -> object:
        if isinstance(v, str):
            return normalize_database_url(v)
        return v

    @field_validator(
        "support_chat_id",
        "support_topic_tickets",
        "support_topic_reports",
        "support_topic_withdraws",
        "support_topic_alerts",
        mode="before",
    )
    @classmethod
    def _parse_support_chat_id(cls, v: object) -> object:
        if v is None or v == "":
            return None
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return None
            return int(s)
        return v


settings = Settings()
