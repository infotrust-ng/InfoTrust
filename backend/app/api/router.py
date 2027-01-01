from importlib import import_module
from importlib.util import find_spec

from fastapi import APIRouter


def build_v1_router() -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    # Feature modules can land independently. An absent module is skipped; an import
    # error inside an existing module still fails startup so defects are visible.
    for name in (
        "health", "auth", "sources", "submissions", "review", "reports",
        "feed", "notifications", "preferences", "qa", "saved_answers", "voice",
    ):
        spec = find_spec(f"app.api.v1.{name}")
        if spec is not None:
            module = import_module(f"app.api.v1.{name}")
            router.include_router(module.router)
    return router
