"""ASGI: при паузе города рабочие API отвечают 503 всем, кроме владельца и деплоера."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import select
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.db.session import SessionLocal, get_db
from app.models.user import User
from app.services import city_pause as cp
from app.services.rate_limit import verify_telegram_id
from app.services.roles import can_deploy, is_platform_owner

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _open_session(app: Any):
    override = None
    overrides = getattr(app, "dependency_overrides", None)
    if isinstance(overrides, dict):
        override = overrides.get(get_db)
    if override is not None:
        gen = override()
        session = await gen.__anext__()
        try:
            yield session
        finally:
            try:
                await gen.aclose()
            except Exception:
                pass
        return
    async with SessionLocal() as session:
        yield session


async def _user_can_bypass(app: Any, telegram_id: int) -> bool:
    try:
        async with _open_session(app) as session:
            user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
            if user is None:
                return False
            return is_platform_owner(user) or can_deploy(user)
    except Exception:
        logger.debug("[city-pause] role lookup failed", exc_info=True)
        return False


class CityPauseMiddleware:
    """При paused=true закрывает /api/v1, кроме входа, /me и статуса паузы."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "GET")
        path = str(scope.get("path") or "")
        if not (path == "/api/v1" or path.startswith("/api/v1/")):
            await self.app(scope, receive, send)
            return
        if cp.path_is_open(method, path):
            await self.app(scope, receive, send)
            return

        fastapi_app = scope.get("app")
        try:
            async with _open_session(fastapi_app) as session:
                state = await cp.load_cached(session)
        except Exception:
            logger.debug("[city-pause] state load failed, city stays open", exc_info=True)
            await self.app(scope, receive, send)
            return

        if not state.get("paused"):
            await self.app(scope, receive, send)
            return

        raw_headers = {k.lower(): v for k, v in scope.get("headers") or ()}
        tg_id = verify_telegram_id(raw_headers)
        if tg_id is not None and await _user_can_bypass(fastapi_app, tg_id):
            await self.app(scope, receive, send)
            return

        resp = JSONResponse(status_code=503, content=cp.paused_payload(state))
        await resp(scope, receive, send)
