import uuid
from datetime import datetime
from enum import StrEnum
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.fetcher import canonicalize_url


class SourceType(StrEnum):
    OFFICIAL = "official"
    MEDIA = "media"
    CIVIL_SOCIETY = "civil_society"
    OTHER = "other"


class CrawlMethod(StrEnum):
    RSS = "rss"
    SITEMAP = "sitemap"
    API = "api"
    HTTP = "http"
    BROWSER = "browser"


class SourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    base_url: str
    publisher: str = Field(min_length=1, max_length=255)
    source_type: SourceType
    jurisdiction: str | None = Field(default=None, max_length=255)
    allowed_domains: list[str] = Field(min_length=1)
    allowed_paths: list[str] | None = None
    crawl_method: CrawlMethod = CrawlMethod.HTTP
    rate_limit_per_minute: int = Field(default=10, ge=1, le=60)
    crawl_interval_seconds: int = Field(default=3600, ge=60)
    priority: int = Field(default=0, ge=0, le=100)
    is_enabled: bool = False
    robots_policy_checked_at: datetime | None = None
    terms_reviewed_at: datetime | None = None
    publisher_owner: str | None = Field(default=None, max_length=255)
    ownership_type: str | None = Field(default=None, max_length=32)
    independence_group: str | None = Field(default=None, max_length=160)
    independence_notes: str | None = Field(default=None, max_length=4000)

    @field_validator("base_url")
    @classmethod
    def normalize_url(cls, value: str) -> str:
        return canonicalize_url(value)

    @field_validator("allowed_domains")
    @classmethod
    def validate_domains(cls, values: list[str]) -> list[str]:
        result = []
        for raw in values:
            host = raw.strip().lower().rstrip(".")
            if not host or any(ch in host for ch in "/:@?#\\") or ".." in host:
                raise ValueError("allowed_domains must contain bare hostnames")
            host = host.encode("idna").decode("ascii")
            result.append(host)
        return sorted(set(result))

    @field_validator("allowed_paths")
    @classmethod
    def validate_paths(cls, values: list[str] | None) -> list[str] | None:
        if values is not None and any(not value.startswith("/") or ".." in value for value in values):
            raise ValueError("allowed_paths must be absolute path prefixes")
        return values

    @model_validator(mode="after")
    def base_url_is_allowed(self):
        if urlsplit(self.base_url).hostname not in self.allowed_domains:
            raise ValueError("base_url host must appear in allowed_domains")
        if self.is_enabled and (self.robots_policy_checked_at is None or self.terms_reviewed_at is None):
            raise ValueError("robots policy and terms review are required before enabling a source")
        return self


class SourcePatch(BaseModel):
    base_url: str | None = None
    source_type: SourceType | None = None
    crawl_method: CrawlMethod | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)
    publisher: str | None = Field(default=None, min_length=1, max_length=255)
    jurisdiction: str | None = None
    allowed_domains: list[str] | None = None
    allowed_paths: list[str] | None = None
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=60)
    crawl_interval_seconds: int | None = Field(default=None, ge=60)
    priority: int | None = Field(default=None, ge=0, le=100)
    is_enabled: bool | None = None
    robots_policy_checked_at: datetime | None = None
    terms_reviewed_at: datetime | None = None
    publisher_owner: str | None = Field(default=None, max_length=255)
    ownership_type: str | None = Field(default=None, max_length=32)
    independence_group: str | None = Field(default=None, max_length=160)
    independence_notes: str | None = Field(default=None, max_length=4000)


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    base_url: str
    publisher: str
    source_type: SourceType
    jurisdiction: str | None
    allowed_domains: list[str]
    allowed_paths: list[str] | None
    crawl_method: CrawlMethod
    rate_limit_per_minute: int
    crawl_interval_seconds: int
    priority: int
    is_enabled: bool
    approved_at: datetime | None
    last_crawled_at: datetime | None
    last_success_at: datetime | None
    last_error_code: str | None
    publisher_owner: str | None = None
    ownership_type: str | None = None
    independence_group: str | None = None
    independence_notes: str | None = None
    independence_reviewed_at: datetime | None = None
