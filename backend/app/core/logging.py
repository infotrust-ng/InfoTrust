import json
import logging
import re
from contextvars import ContextVar
from datetime import datetime, timezone


request_id_context: ContextVar[str | None] = ContextVar("request_id", default=None)


# Voice diagnostics: fixed codes and statuses only, never audio, text or keys.
_VOICE_LOGGERS = frozenset({"app.api.v1.voice", "app.modules.ai.providers.elevenlabs_voice"})
_VOICE_FIELDS = ("code", "provider", "purpose", "http_status", "provider_status", "zero_retention")

# Retrieval diagnostics: fixed classification fields only. Never messages, SQL
# text, connection strings, question content or source text.
_RETRIEVAL_LOGGERS = frozenset({"app.services.qa_retrieval", "app.api.v1.qa"})
_RETRIEVAL_MESSAGES = frozenset({
    "qa.retrieval.retry", "qa.retrieval.unavailable", "qa.retrieval.timeout",
    "qa.retrieval.unexpected", "qa.retrieval.isolation_fallback",
})
_RETRIEVAL_FIELDS = ("attempt", "max_attempts", "error_type", "cause_type", "orig_type",
                     "sqlstate", "stage", "retryable")


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_context.get(),
        }
        if record.name == "app.api.v1.qa" and record.msg in {"qa.evidence.selected", "qa.provider.unavailable"}:
            measurements = getattr(record, "qa", {})
            allowed = ("retrieval_ms", "selection_ms", "candidate_count", "selected_count", "coverage",
                       "temporal_interpretation", "superseded_exclusions", "conflict", "reasons",
                       "knowledge_cutoff_applied", "applicability_required", "requirements_satisfied", "category")
            payload["qa"] = {key: measurements[key] for key in allowed if key in measurements}
        if record.name in _RETRIEVAL_LOGGERS and record.msg in _RETRIEVAL_MESSAGES:
            retrieval = getattr(record, "retrieval", None)
            if isinstance(retrieval, dict):
                safe = {
                    key: retrieval[key]
                    for key in _RETRIEVAL_FIELDS
                    if key in retrieval
                    and isinstance(retrieval[key], (str, int, bool))
                    and len(str(retrieval[key])) <= 64
                }
                if safe:
                    payload["retrieval"] = safe
        if record.name == "app.services.embedding_index":
            error_type = getattr(record, "error_type", None)
            if isinstance(error_type, str):
                payload["error_type"] = error_type[:64]
        if record.name in _VOICE_LOGGERS:
            voice = getattr(record, "voice", None)
            if isinstance(voice, dict):
                payload["voice"] = {
                    key: voice[key]
                    for key in _VOICE_FIELDS
                    if key in voice and isinstance(voice[key], (str, int, bool)) and len(str(voice[key])) <= 64
                }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


# Apply after exception and argument formatting, including Celery's own formatters.
# The query match handles legacy URLs even when the old key is no longer configured.
_PROVIDER_QUERY_KEY = re.compile(r"([?&](?:key|api_key)=)[A-Za-z0-9._~+/%=-]+", re.IGNORECASE)


class ProviderSafeFormatter(logging.Formatter):
    def __init__(self, delegate: logging.Formatter, secrets: tuple[str, ...]):
        super().__init__()
        self.delegate = delegate
        self.secrets = tuple(value for value in secrets if value)

    def format(self, record: logging.LogRecord) -> str:
        rendered = self.delegate.format(record)
        for secret in self.secrets:
            rendered = rendered.replace(secret, "[REDACTED]")
        return _PROVIDER_QUERY_KEY.sub(r"\1[REDACTED]", rendered)


def provider_secrets(settings) -> tuple[str, ...]:
    """Every configured provider credential that log output must never contain."""
    return (
        settings.gemini_api_key,
        settings.jev_api_key,
        settings.elevenlabs_api_key,
        settings.voice_agent_tool_secret,
        settings.voice_token_secret,
    )


def protect_provider_logs(logger: logging.Logger, secrets: tuple[str, ...]) -> None:
    for handler in logger.handlers:
        formatter = handler.formatter or logging.Formatter()
        if isinstance(formatter, ProviderSafeFormatter):
            formatter = formatter.delegate
        handler.setFormatter(ProviderSafeFormatter(formatter, secrets))


def quiet_http_client_loggers() -> None:
    """HTTP client INFO logs print full request URLs; keep them out of app logs."""
    for name in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)


def configure_logging() -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    quiet_http_client_loggers()
    handler = logging.StreamHandler()
    handler.setFormatter(JSONFormatter())
    root.handlers = [handler]
    from app.core.config import get_settings

    settings = get_settings()
    secrets = provider_secrets(settings)
    for logger in (root, logging.getLogger("uvicorn"), logging.getLogger("uvicorn.error"),
                   logging.getLogger("uvicorn.access")):
        protect_provider_logs(logger, secrets)
