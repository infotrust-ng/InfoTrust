"""Notification preference and history API contracts."""

from datetime import datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


class NotificationPreferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    topic: str = Field(min_length=1, max_length=255)
    location_scope: str | None = Field(default=None, max_length=255)
    enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("enabled", "is_enabled"),
        serialization_alias="enabled",
    )

    @field_validator("topic", "location_scope")
    @classmethod
    def normalise_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = " ".join(value.split())
        if not clean:
            raise ValueError("value must not be blank")
        return clean


class NotificationPreferencesUpdate(BaseModel):
    """An idempotent set of in-app preference updates.

    A single preference object is accepted as a convenience for clients that do
    not need to update multiple topics in one request.
    """

    model_config = ConfigDict(extra="forbid")
    subscriptions: list[NotificationPreferenceInput] = Field(min_length=1, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def accept_single_preference(cls, value: Any) -> Any:
        if isinstance(value, dict) and "subscriptions" not in value and "topic" in value:
            return {"subscriptions": [value]}
        return value

    @model_validator(mode="after")
    def reject_duplicate_keys(self) -> "NotificationPreferencesUpdate":
        keys = [(item.topic.casefold(), (item.location_scope or "").casefold()) for item in self.subscriptions]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate topic and location preference")
        return self


class NotificationPreference(BaseModel):
    id: str
    topic: str
    location_scope: str | None
    channel: str = "in_app"
    enabled: bool
    created_at: datetime
    updated_at: datetime


class NotificationHistoryItem(BaseModel):
    id: str
    report_id: str
    channel: str
    status: str
    sent_at: datetime | None
    created_at: datetime
