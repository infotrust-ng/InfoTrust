from enum import StrEnum
from typing import Any, Generic, TypeVar

from pydantic import BaseModel


class VerificationLabel(StrEnum):
    SUPPORTED = "SUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    MISLEADING_CONTEXT = "MISLEADING_CONTEXT"
    OUTDATED = "OUTDATED"
    UNVERIFIED = "UNVERIFIED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


T = TypeVar("T")


class DataEnvelope(BaseModel, Generic[T]):
    data: T
    request_id: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody
    request_id: str
