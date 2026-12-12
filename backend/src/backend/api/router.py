from fastapi import APIRouter

from backend.api import control, internal, pms_overrides, widget

api_router = APIRouter()
api_router.include_router(internal.router)
api_router.include_router(widget.router)
api_router.include_router(control.router)
api_router.include_router(pms_overrides.router)
