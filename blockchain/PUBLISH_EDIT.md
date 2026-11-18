# Edits to backend/app/services/report_publication.py (propose to backend engineer)

1. Imports
```python
from app.services.integrity import anchor_hash, build_manifest, canonical_hash, utc_ts
```
(replace `from app.services.integrity import canonical_hash`)

2. `_approved_evidence`: give every item an id, whole-second timestamps, content hash
```python
return [{"id": str(e.id), "url": e.url, "publisher": e.publisher, "excerpt": e.relevant_excerpt,
         "direction": e.evidence_direction,
         "published_at": utc_ts(e.published_at) if e.published_at else None,
         "retrieved_at": utc_ts(e.retrieved_at),
         "content_hash": getattr(e, "content_hash", None)} for e, _, _ in rows]
```

3. `publish()`: whole-second clock, reviewed_at in the payload, hash the manifest
```python
now = datetime.now(timezone.utc).replace(microsecond=0)
...
payload = {..., "published_at": utc_ts(now), "last_checked_at": utc_ts(now),
           "reviewed_at": utc_ts(assessment.reviewed_at), ...}   # rest unchanged
digest = canonical_hash(build_manifest(payload))
```

4. Outbox: integrity event gets its own payload (the shared one lacks fields)
```python
anchor_payload = {"event_id": str(uuid.uuid4()), "schema_version": 1,
    "report_id": str(report.id), "report_version_id": str(version.id),
    "report_version": number, "report_hash": anchor_hash(digest),
    "manifest_schema_version": "1.0", "canonicalisation_version": "jcs-rfc8785-v1",
    "hash_algorithm": "sha256", "occurred_at": utc_ts(now), "correlation_id": request_id}
for kind in (event_type, "notification.requested", "integrity.anchor_requested"):
    db.add(OutboxEvent(event_type=kind, aggregate_type="report_version", aggregate_id=version.id,
                       payload_json=anchor_payload if kind == "integrity.anchor_requested" else event_payload))
```

5. Dependency: backend/pyproject.toml needs the blockchain package. Docker build context is
   backend/, which cannot see ../blockchain. Either build with the repo root as context or
   copy blockchain/ into the image.
