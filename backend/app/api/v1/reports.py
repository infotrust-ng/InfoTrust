"""Public version history and reviewer-controlled publication."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_roles
from app.core.rate_limit import RateLimitedRoute, rate_limit
from app.core.security import Principal, Role
from app.db.models import Report, ReportVersion, User
from app.services.accounts import AccountInactive, ensure_active
from app.schemas.reports import PublishInput, VerifyReportInput
from app.services.integrity import ManifestError, build_manifest, canonical_hash, canonical_json_bytes
from app.services.report_publication import (
    PublicationError, get_public_report, get_public_versions, publish,
)

router = APIRouter(prefix="/reports", tags=["reports"], route_class=RateLimitedRoute)
Database = Annotated[Session, Depends(get_db)]


def active_reviewer(
    principal: Annotated[Principal, Depends(require_roles(Role.REVIEWER, Role.ADMIN))],
    db: Database,
) -> Principal:
    """Reviewer/admin whose local account is still active (403 when disabled)."""
    user = db.scalar(select(User).where(User.external_subject == principal.subject))
    try:
        ensure_active(user)
    except AccountInactive as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return principal


ActiveReviewer = Annotated[Principal, Depends(active_reviewer)]

# Chain/transaction metadata cannot be validated offline; the verifier checks it
# only against trusted on-chain evidence, never the package itself.
_OFFLINE_METADATA_FIELDS = frozenset({
    "chain_id", "contract_address", "transaction_hash", "block_number",
    "block_hash", "confirmations", "confirmation_status", "confirmed_at",
})


def _public_version(db: Session, report_id: uuid.UUID, version: int | None) -> ReportVersion:
    statement = (select(ReportVersion).join(Report, ReportVersion.report_id == Report.id)
                 .where(Report.id == report_id, Report.visibility == "public",
                        Report.publication_status == "published"))
    if version is not None:
        statement = statement.where(ReportVersion.version_number == version)
    record = db.scalar(statement.order_by(ReportVersion.version_number.desc()).limit(1))
    if record is None:
        raise HTTPException(status_code=404, detail="Report version not found")
    return record


@router.get("/{report_id}")
def report(report_id: uuid.UUID, request: Request, db: Database):
    try:
        result = get_public_report(db, report_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


@router.get("/{report_id}/manifest")
def manifest(report_id: uuid.UUID, db: Database, version: Annotated[int | None, Query(ge=1)] = None):
    record = _public_version(db, report_id, version)
    return Response(content=canonical_json_bytes(build_manifest(record.public_payload_json)),
                    media_type="application/json; charset=utf-8")


@router.post("/{report_id}/verify", dependencies=[Depends(rate_limit("verify"))])
def verify_report(report_id: uuid.UUID, body: VerifyReportInput, request: Request, db: Database):
    record = _public_version(db, report_id, body.version)
    try:
        canonical_json_bytes(body.manifest)
        supplied_hash = canonical_hash(body.manifest)
    except (ManifestError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="Invalid report manifest") from exc

    expected_hash = "0x" + record.canonical_hash
    matches = supplied_hash == record.canonical_hash
    integrity = record.public_payload_json.get("integrity") or {}
    package = integrity.get("proof_package")
    outcome = "HASH_MISMATCH" if not matches else "ANCHOR_PENDING"
    if matches and package is not None:
        try:
            from integrity import verify_proof_package
        except ImportError:
            from blockchain.integrity import verify_proof_package
        # Offline verification never trusts package-supplied chain metadata, so
        # verify the hash/Merkle proof on a metadata-free copy. On-chain evidence
        # is checked separately when a verifier is available.
        offline_package = {
            key: value for key, value in package.items()
            if key not in _OFFLINE_METADATA_FIELDS
        }
        proof_outcome = verify_proof_package(body.manifest, offline_package, offline=True).value
        outcome = (
            "PROOF_VALID_OFFLINE"
            if proof_outcome in {"VERIFIED", "OFFLINE_CONSISTENT"}
            else proof_outcome
        )
    return {"data": {
        "outcome": outcome,
        "report_id": str(report_id),
        "report_version": record.version_number,
        "computed_report_hash": "0x" + supplied_hash,
        "expected_report_hash": expected_hash,
        "hash_matches": matches,
        "independently_verified": False,
    }, "request_id": request.state.request_id}


@router.get("/{report_id}/versions")
def versions(report_id: uuid.UUID, request: Request, db: Database):
    try:
        result = get_public_versions(db, report_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}


@router.post("/{report_id}/publish")
def publish_report(report_id: uuid.UUID, body: PublishInput, request: Request,
                   principal: ActiveReviewer,
                   db: Database):
    try:
        result = publish(db, report_id, principal, request.state.request_id, body.change_reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PublicationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"data": result, "request_id": request.state.request_id}
