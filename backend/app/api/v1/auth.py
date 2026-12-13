from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.dependencies import current_principal
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit
from app.core.security import Principal, Role, create_dev_token


router = APIRouter(prefix="/auth", tags=["auth"])


class DevTokenRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=255)
    role: Role = Role.PUBLIC_USER


@router.get("/config")
def auth_config(request: Request, settings: Settings = Depends(get_settings)):
    """Public auth capabilities so the UI never offers a sign-in that cannot work.

    Development personas (Citizen / Reviewer / Admin demo buttons) are only real
    when the backend has dev auth enabled; in production the browser must not
    mint tokens at all.
    """
    dev_auth_enabled = bool(settings.enable_dev_auth and settings.app_env != "production")
    return {
        "data": {
            "dev_auth_enabled": dev_auth_enabled,
            "reviewer_token_required": True,
            "jwks_configured": bool(settings.jwt_jwks_url),
            # The browser's account UI is Supabase-specific: it is only useful
            # when the API verifies Supabase JWTs (audience "authenticated").
            "external_auth_ready": bool(
                settings.jwt_jwks_url and settings.jwt_audience == "authenticated"
            ),
            "message": None if dev_auth_enabled else (
                "Demo sign-in is disabled on this deployment. Use a reviewer or administrator "
                "token issued by the InfoTrust operator."
            ),
        },
        "request_id": request.state.request_id,
    }


@router.post("/dev-token", dependencies=[Depends(rate_limit("auth"))])
def dev_token(body: DevTokenRequest, request: Request, settings: Settings = Depends(get_settings)):
    if not settings.enable_dev_auth or settings.app_env == "production":
        raise HTTPException(status_code=404, detail="Not found")
    if body.role != Role.PUBLIC_USER:
        raise HTTPException(status_code=403, detail="Privileged development roles require a signed token")
    return {"data": {"access_token": create_dev_token(body.subject, body.role, settings), "token_type": "bearer"}, "request_id": request.state.request_id}


@router.get("/me", dependencies=[Depends(rate_limit("auth"))])
def me(request: Request, principal: Principal = Depends(current_principal)):
    return {"data": {"subject": principal.subject, "role": principal.role}, "request_id": request.state.request_id}
