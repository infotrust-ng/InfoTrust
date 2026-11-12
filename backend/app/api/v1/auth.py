from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.dependencies import current_principal
from app.core.config import Settings, get_settings
from app.core.security import Principal, Role, create_dev_token


router = APIRouter(prefix="/auth", tags=["auth"])


class DevTokenRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=255)
    role: Role = Role.PUBLIC_USER


@router.post("/dev-token")
def dev_token(body: DevTokenRequest, request: Request, settings: Settings = Depends(get_settings)):
    if not settings.enable_dev_auth or settings.app_env == "production":
        raise HTTPException(status_code=404, detail="Not found")
    if body.role != Role.PUBLIC_USER:
        raise HTTPException(status_code=403, detail="Privileged development roles require a signed token")
    return {"data": {"access_token": create_dev_token(body.subject, body.role, settings), "token_type": "bearer"}, "request_id": request.state.request_id}


@router.get("/me")
def me(request: Request, principal: Principal = Depends(current_principal)):
    return {"data": {"subject": principal.subject, "role": principal.role}, "request_id": request.state.request_id}
