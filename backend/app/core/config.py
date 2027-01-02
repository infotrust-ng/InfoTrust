from functools import lru_cache
import warnings

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.modules.ai.config import KNOWN_RETIRED_MODELS


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_env: str = "development"
    # Production demos can hide /metrics, /docs and /openapi.json. Default keeps the
    # developer experience; the Render blueprint sets EXPOSE_OPS=false.
    expose_ops: bool = True
    database_url: str = "postgresql+psycopg://election:election@localhost:5432/election"
    redis_url: str = "redis://localhost:6379/0"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_bucket: str = "election-private"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    jwt_issuer: str | None = None
    jwt_audience: str = "election-api"
    jwt_jwks_url: str | None = None
    jwt_dev_secret: str = ""
    enable_dev_auth: bool = False
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    private_upload_retention_days: int = Field(default=30, gt=0)
    # A submission stuck in queued/processing for longer than this is requeued by
    # the maintenance worker (worker crash, lost broker message, forced restart).
    stuck_submission_minutes: int = Field(default=30, ge=5, le=1440)
    retrieval_timeout_ms: int = Field(default=5000, ge=100, le=120000)
    retrieval_max_attempts: int = Field(default=2, ge=1, le=3)
    retrieval_candidate_limit: int = Field(default=24, ge=8, le=100)
    # Retrieval observability. Diagnostics and candidate IDs are always safe to
    # retain; raw question text is opt-in and should remain off unless the
    # retention/privacy policy has been approved.
    qa_trace_enabled: bool = True
    # How long a checked answer is reused for the same question while the approved
    # evidence is unchanged (0 turns this off), and how many answers are kept.
    qa_answer_reuse_seconds: int = Field(default=1800, ge=0, le=86400)
    qa_answer_reuse_size: int = Field(default=500, ge=1, le=10000)
    qa_trace_store_text: bool = False
    qa_trace_text_retention_days: int = Field(default=30, ge=1, le=365)
    qa_trace_diagnostics_retention_days: int = Field(default=365, ge=1, le=3650)
    # Retrieval v2: FTS remains the default. Hybrid requires a hosted
    # embedding endpoint and pgvector; if configuration is incomplete the API
    # falls back to FTS rather than taking QA down.
    retrieval_mode: str = Field(default="fts", pattern=r"^(fts|hybrid)$")
    embedding_enabled: bool = False
    embedding_api_url: str = Field(default="", max_length=2048)
    embedding_api_key: str = ""
    embedding_model: str = Field(
        default="gemini-embedding-2",
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$",
    )
    embedding_dimensions: int = Field(default=1024, ge=64, le=4096)
    embedding_version: str = Field(default="gemini-embedding-2-ctx1", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    embedding_api_style: str = Field(default="gemini", pattern=r"^(gemini|openai|huggingface)$")
    embedding_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    embedding_batch_size: int = Field(default=32, ge=1, le=256)
    # Chunks overlap by 10%.
    passage_max_chars: int = Field(default=800, ge=200, le=4000)
    passage_overlap_chars: int = Field(default=80, ge=0, le=1000)
    ai_text_triage_enabled: bool = False
    ai_claim_extraction_enabled: bool = False
    allow_live_claim_extraction_tests: bool = False
    ai_mock_mode: bool = False
    jev_enabled: bool = False
    jev_endpoint: str = ""
    jev_api_key: str = ""
    jev_version: str = "jev-1.14.0"
    jev_model: str = "jev-1.14.0"
    gemini_api_key: str = ""
    gemini_model: str = Field(default="gemini-3.5-flash-lite", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    # Optional backup for English question answering while Gemini is rate limited or
    # down. Empty key = no backup.
    groq_api_key: str = ""
    groq_model: str = Field(default="openai/gpt-oss-120b", pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
    # Online-only voice (no offline/browser speech fallback). Model IDs verified
    # against this project's live models.list; see VOICE_ASSISTANT.md.
    voice_enabled: bool = True
    # Google's voice models. InfoTrust never uses them: they only make and check test clips (backend/scripts).
    gemini_transcribe_model: str = Field(default="gemini-3.5-transcribe", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    gemini_tts_model: str = Field(default="gemini-3.8-flash-tts", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    gemini_tts_voice: str = Field(default="Kore", pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
    # ElevenLabs, the only voice service: speech in/out and the optional Conversational
    # AI agent. InfoTrust always provides the grounded answer; the provider never
    # decides a verdict. With no key, the voice UI reports unavailable and typed
    # and search flows keep working unchanged.
    elevenlabs_api_key: str = ""
    elevenlabs_base_url: str = Field(
        default="https://api.elevenlabs.io/v1", pattern=r"^https://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+$"
    )
    elevenlabs_voice_id: str = Field(default="EXAVITQu4vr4xnSDxMaL", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    elevenlabs_tts_model: str = Field(default="eleven_multilingual_v2", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    # eleven_multilingual_v2 speaks no Nigerian language. Hausa and Yoruba are on the
    # eleven_v3 list. Igbo is on neither, and ElevenLabs never speaks it (providers/elevenlabs_voice.py).
    elevenlabs_nigerian_tts_model: str = Field(default="eleven_v3", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    elevenlabs_stt_model: str = Field(default="scribe_v3", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    # enable_logging=false asks ElevenLabs for Zero Retention Mode, which its API
    # reference says "may only be used by enterprise customers". Off by default:
    # requests then use the account's default history retention. Turn it on only
    # for an account that is entitled to it.
    elevenlabs_zero_retention: bool = False
    # Optional ElevenLabs Conversational AI agent. When set, the browser can open a
    # short-lived signed WebSocket session; when empty, the server-orchestrated
    # STT -> RAG -> TTS pipeline is the voice agent.
    elevenlabs_agent_id: str = Field(default="", pattern=r"^$|^[A-Za-z0-9_-]{1,64}$")
    # Shared secret for the agent's server-side RAG tool. Empty means the tool
    # endpoint is closed (fail closed) rather than an unauthenticated LLM proxy.
    voice_agent_tool_secret: str = ""
    # The phrase that starts a voice turn. Chosen in docs/VOICE_FIRST.md; it is
    # stripped from the transcript before the RAG query is built.
    voice_wake_phrase: str = Field(default="hey infotrust", pattern=r"^[A-Za-z0-9 ]{2,40}$")
    voice_token_secret: str = ""
    voice_token_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    voice_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    voice_max_upload_bytes: int = Field(default=3 * 1024 * 1024, gt=0, le=20 * 1024 * 1024)
    voice_max_duration_ms: int = Field(default=60_000, ge=1000, le=120_000)
    voice_max_transcript_chars: int = Field(default=1000, ge=10, le=4000)
    voice_max_speech_chars: int = Field(default=3000, ge=100, le=4000)
    # Spoken audio kept in memory and reused for the same words (app/services/speech_cache.py).
    # 0 turns it off. About 1 MB holds 20 seconds of speech.
    voice_audio_cache_mb: int = Field(default=32, ge=0, le=512)
    voice_audio_cache_seconds: int = Field(default=86400, ge=60, le=7 * 86400)
    # Whether InfoTrust speaks a language. Only English is on (owner, 2026-12-28). In production
    # another one also needs its five questions passed by three real people
    # (modules/ai/voice_trials.py); its switch does nothing before that. With its voice off, a
    # language is still understood when spoken, and answered in writing.
    voice_speak_english: bool = True
    voice_speak_pidgin: bool = False
    voice_speak_hausa: bool = False
    voice_speak_yoruba: bool = False
    voice_speak_igbo: bool = False
    # Languages whose ElevenLabs voice a native speaker has approved for answers that nobody checked
    # beforehand. A language that is on but not named here speaks only the prepared texts that have a
    # recording or an approved clip (services/recordings.py), and answers all else in writing.
    # Igbo cannot be named: ElevenLabs must never speak it.
    voice_computer_languages: str = Field(default="en", pattern=r"^\s*(?:(?:en|pcm|ha|yo)\s*(?:,\s*|$))*$")
    # Spitch, a speech service for Nigerian languages. SWITCHED OFF: it may not be used on the site before it has
    # given written permission. It would hear and speak only the languages named here, and ElevenLabs would take
    # over whenever it fails. Empty lists or no key: it is not used at all.
    spitch_api_key: str = ""
    spitch_hears: str = Field(default="", pattern=r"^\s*(?:(?:pcm|ha|yo|ig)\s*(?:,\s*|$))*$")
    spitch_speaks: str = Field(default="", pattern=r"^\s*(?:(?:pcm|ha|yo|ig)\s*(?:,\s*|$))*$")
    spitch_voices: str = Field(default="pcm=boma,ha=amina,yo=sade,ig=ngozi",
                               pattern=r"^(?:(?:pcm|ha|yo|ig)=[a-z0-9_]{1,64}(?:,|$)){4}$")
    # Its documentation asks for ISO 639 codes but never says which one Pidgin has.
    spitch_pidgin_code: str = Field(default="pcm", pattern=r"^[A-Za-z][A-Za-z-]{1,15}$")
    voice_experimental_languages: list[str] = Field(default_factory=lambda: ["pcm", "ha", "yo", "ig"])
    # Private submission storage. "s3" (S3-compatible), "azure" (Blob Storage)
    # or "local" (single-host demo: private directory, files 0600, never served
    # statically).
    storage_backend: str = Field(default="s3", pattern=r"^(s3|local|azure)$")
    local_storage_dir: str = ""
    azure_storage_connection_string: str = ""
    azure_storage_container: str = Field(
        default="election-private",
        pattern=r"^[a-z0-9](?:[a-z0-9-]{1,61}[a-z0-9])$",
    )
    # Multimodal fact-check limits (decoded bytes / media duration).
    media_max_image_bytes: int = Field(default=10 * 1024 * 1024, gt=0, le=20 * 1024 * 1024)
    media_max_pdf_bytes: int = Field(default=15 * 1024 * 1024, gt=0, le=20 * 1024 * 1024)
    media_max_pdf_pages: int = Field(default=30, ge=1, le=200)
    media_max_audio_bytes: int = Field(default=10 * 1024 * 1024, gt=0, le=20 * 1024 * 1024)
    media_max_audio_duration_ms: int = Field(default=300_000, ge=1000, le=600_000)
    media_max_video_bytes: int = Field(default=14 * 1024 * 1024, gt=0, le=20 * 1024 * 1024)
    media_max_video_duration_ms: int = Field(default=180_000, ge=1000, le=600_000)
    media_extraction_model: str = Field(default="gemini-3.5-flash-lite", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
    media_extraction_timeout_seconds: float = Field(default=90.0, gt=0, le=300)
    media_max_claims: int = Field(default=12, ge=1, le=50)
    # Bounded per-client rate limits (Redis fixed window; in-process fallback).
    rate_limit_enabled: bool = True
    rate_limit_qa_per_minute: int = Field(default=20, ge=1, le=10_000)
    rate_limit_voice_per_minute: int = Field(default=10, ge=1, le=10_000)
    rate_limit_submissions_per_hour: int = Field(default=20, ge=1, le=10_000)
    # Public report-integrity verification is cheap but unauthenticated; bound it
    # so canonicalising attacker-supplied manifests cannot be used to burn CPU.
    rate_limit_verify_per_minute: int = Field(default=60, ge=1, le=10_000)
    # Authentication endpoints are cheap but unauthenticated; bound token checks
    # and development token minting per client so they cannot be used as a free
    # amplification surface (each /auth/me triggers a JWKS lookup at most once
    # per cache lifespan, but failed tokens still cost a verification attempt).
    rate_limit_auth_per_minute: int = Field(default=30, ge=1, le=10_000)
    rate_limit_provider_concurrency: int = Field(default=4, ge=1, le=256)
    # Comma-separated IPs/CIDRs of the deployment's reverse proxy. When the direct
    # peer is a trusted proxy, the first untrusted X-Forwarded-For hop becomes the
    # per-citizen rate-limit identity. Empty means "trust no proxy" (safe default).
    trusted_proxy_ips: str = ""
    # Public base URL used to build clickable citations for published reports.
    public_api_base_url: str = Field(default="https://api.infotrust.ng", pattern=r"^https://[A-Za-z0-9.-]+$")
    blockchain_rpc_url: str = "https://arb1.arbitrum.io/rpc"
    blockchain_chain_id: int = 42161
    blockchain_contract_address: str = "0xfa0adCE32c62862027E6eac315C49fB46e7E2899"
    batch_confirmations_required: int = Field(default=12, gt=0)
    cors_origins: str = "https://infotrust.ng,https://www.infotrust.ng,http://localhost:5173"
    cors_origin_regex: str | None = r"^https://infotrust[a-z0-9-]*\.vercel\.app$"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Ensure PostgreSQL URLs from PaaS providers (e.g. Render) use psycopg v3."""
        if isinstance(value, str):
            if value.startswith("postgres://"):
                return "postgresql+psycopg://" + value[len("postgres://"):]
            if value.startswith("postgresql://"):
                return "postgresql+psycopg://" + value[len("postgresql://"):]
        return value

    def parsed_cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_auth(self) -> "Settings":
        if self.app_env == "production" and self.enable_dev_auth:
            raise ValueError("development authentication is forbidden in production")
        if self.enable_dev_auth and not self.jwt_dev_secret:
            raise ValueError("JWT_DEV_SECRET is required for development authentication")
        if not self.jwt_jwks_url and not self.enable_dev_auth:
            raise ValueError("JWT_JWKS_URL is required when development authentication is disabled")
        if self.jwt_jwks_url and not self.jwt_issuer:
            raise ValueError("JWT_ISSUER is required with JWT_JWKS_URL")
        if self.ai_claim_extraction_enabled and not self.ai_mock_mode and not self.gemini_api_key.strip():
            raise ValueError("GEMINI_API_KEY is required when AI claim extraction is enabled")
        if self.ai_text_triage_enabled and not self.gemini_api_key.strip():
            raise ValueError("GEMINI_API_KEY is required when AI text triage is enabled")
        if self.gemini_model in KNOWN_RETIRED_MODELS:
            if self.ai_text_triage_enabled:
                raise ValueError(
                    f"Configured GEMINI_MODEL '{self.gemini_model}' was shut down by Google and cannot be used when AI triage is enabled"
                )
            warnings.warn(
                f"Configured GEMINI_MODEL '{self.gemini_model}' was shut down by Google. Update to a supported model family.",
                DeprecationWarning,
                stacklevel=2,
            )
        if self.app_env == "production" and self.ai_mock_mode:
            raise ValueError("AI_MOCK_MODE cannot be enabled in production; production must fail safely rather than serving mock assessments")
        if self.elevenlabs_agent_id and not self.elevenlabs_api_key.strip():
            raise ValueError("ELEVENLABS_API_KEY is required when ELEVENLABS_AGENT_ID is set")
        if self.elevenlabs_base_url and not self.elevenlabs_base_url.startswith("https://"):
            raise ValueError("ELEVENLABS_BASE_URL must use https")
        if self.jev_enabled and self.jev_model in {"jev-latest", "jev-preview"}:
            warnings.warn(
                f"Configured JEV_MODEL '{self.jev_model}' is a moving alias. Pin a versioned model "
                "such as 'jev-1.14.0' so tuned thresholds remain reproducible.",
                UserWarning,
                stacklevel=2,
            )
        return self

    @property
    def voice_speech_languages(self) -> list[str]:
        """The languages whose voice is on."""
        switches = {"en": self.voice_speak_english, "pcm": self.voice_speak_pidgin, "ha": self.voice_speak_hausa,
                    "yo": self.voice_speak_yoruba, "ig": self.voice_speak_igbo}
        from app.modules.ai.voice_trials import passed

        return [code for code, on in switches.items() if on and (self.app_env != "production" or passed(code))]

    def uses_spitch(self, language: str | None, *, to: str) -> bool:
        """Whether Spitch is meant to "hear" or to "speak" this language."""
        named = {"hear": self.spitch_hears, "speak": self.spitch_speaks}[to]
        return bool(self.spitch_api_key.strip()) and language in {code.strip() for code in named.split(",") if code.strip()}

    @property
    def voice_computer_speaks(self) -> list[str]:
        """Those of them in which the computer voice may speak any checked answer."""
        named = {code.strip() for code in self.voice_computer_languages.split(",")}
        return [code for code in self.voice_speech_languages if code in named]


@lru_cache
def get_settings() -> Settings:
    return Settings()
