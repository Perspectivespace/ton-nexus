"""FastAPI entrypoint — Neon Nexus."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import text

from app.api import api_router
from app.core.config import settings
from app.core.messages import localize, request_lang
from app.db.session import SessionLocal, engine
from app.services.arena_rooms import poll_once as arena_poll_once
from app.services.economy_seed import seed_economy
from app.services.alerts import Server5xxAlertMiddleware
from app.services.city_pause_middleware import CityPauseMiddleware
from app.services.rate_limit import WriteRateLimitMiddleware
from app.services.ton_deposits import poll_once
from app.services.ton_payouts import poll_once as poll_payouts_once


async def deposit_loop():
    """Фоновый опрос: пополнения TON и подтверждение выплат (toncenter). Ошибки не останавливают цикл."""
    from app.services.economy import get_setting

    while True:
        try:
            await poll_once(SessionLocal)
        except Exception:
            logging.getLogger(__name__).exception("[deposits] poll error")
        try:
            await poll_payouts_once(SessionLocal)
        except Exception:
            logging.getLogger(__name__).exception("[payouts] poll error")
        try:
            async with SessionLocal() as s:
                cfg = await get_setting(s, "ton_deposits") or {}
                interval = min(max(int(cfg.get("poll_seconds", 15)), 5), 120)
        except Exception:
            interval = 15
        await asyncio.sleep(interval)


# «Арена»: ход длится 10 с, поэтому свой цикл с коротким шагом (интервал опроса пополнений — 5–120 с)
ARENA_TICK_S = 2


async def arena_loop():
    """Фоновый цикл «Арены»: возвраты ставок по таймауту набора и разрешение ходов с прошедшим дедлайном
    (если игроки не опрашивают комнату сами). Ошибки не останавливают цикл."""
    while True:
        try:
            await arena_poll_once(SessionLocal)
        except Exception:
            logging.getLogger(__name__).exception("[arena] poll error")
        await asyncio.sleep(ARENA_TICK_S)


# Скриншоты-подтверждения: проверенные удаляются через 23 ч, шаг цикла 10 мин → не позже 24 ч
PROOF_CLEANUP_S = 600


async def proof_cleanup_loop():
    """Фоновая очистка скриншотов заданий (очередь — task_proofs.delete_after). Ошибки не останавливают цикл."""
    from app.services.task_proofs import cleanup_once

    while True:
        try:
            n = await cleanup_once(SessionLocal)
            if n:
                logging.getLogger(__name__).info("[proofs] cleanup: удалено %s", n)
        except Exception:
            logging.getLogger(__name__).exception("[proofs] cleanup error")
        await asyncio.sleep(PROOF_CLEANUP_S)


# Реклама в городе: закрытие объявлений с прошедшим сроком (сутки МСК) — раз в 10 минут
CITY_ADS_EXPIRE_S = 600


async def city_ads_expire_loop():
    """Фоновое истечение рекламы: одобренные с прошедшим сроком → expired; так и не проверенные → expired
    с полным возвратом и освобождением суток. Ошибки не останавливают цикл."""
    from app.services.city_ad_images import purge_once
    from app.services.city_ads import expire_once

    while True:
        try:
            async with SessionLocal() as s:
                n = await expire_once(s)
                p = await purge_once(s)  # неприложенные и заменённые картинки экрана, старые — у закрытых
                await s.commit()
            if n:
                logging.getLogger(__name__).info("[city-ads] закрыто объявлений: %s", n)
            if p:
                logging.getLogger(__name__).info("[city-ads] удалено картинок: %s", p)
        except Exception:
            logging.getLogger(__name__).exception("[city-ads] expire error")
        await asyncio.sleep(CITY_ADS_EXPIRE_S)


# Достижения: сообщения в бот о новых и подтверждённых наградах — раз в 30 с
ACHIEVEMENTS_NOTIFY_S = 30


async def achievements_notify_loop():
    """Рассылка в бот о достижениях (services/achievements.notify_once). Ошибки не останавливают цикл."""
    from app.services.achievements import notify_once

    while True:
        try:
            await notify_once(SessionLocal)
        except Exception:
            logging.getLogger(__name__).exception("[achievements] notify error")
        await asyncio.sleep(ACHIEVEMENTS_NOTIFY_S)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        async with SessionLocal() as session:
            await seed_economy(session)
            await session.commit()
    except Exception as e:
        print(f"[startup] seed_economy skipped: {e}")
    try:
        # места рекламы в городе (их же сеет миграция 018; здесь — на случай базы без alembic)
        from app.services.city_ads import ensure_spots

        async with SessionLocal() as session:
            await ensure_spots(session)
            await session.commit()
    except Exception as e:
        print(f"[startup] city ad spots skipped: {e}")
    tasks = [
        asyncio.create_task(deposit_loop()),
        asyncio.create_task(arena_loop()),
        asyncio.create_task(proof_cleanup_loop()),
        asyncio.create_task(city_ads_expire_loop()),
        asyncio.create_task(achievements_notify_loop()),
    ]
    yield
    for task in tasks:
        task.cancel()
    for task in tasks:
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="Neon Nexus API",
    version="0.3.0",
    description="Task marketplace + miner circuit Mini App backend",
    lifespan=lifespan,
)

app.add_middleware(WriteRateLimitMiddleware)
app.add_middleware(Server5xxAlertMiddleware)
# Пауза снаружи алертов 5xx: ответ 503 city_paused — не сбой сервера.
app.add_middleware(CityPauseMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.exception_handler(StarletteHTTPException)
async def localized_http_error(request: Request, exc: StarletteHTTPException):
    """Текст ошибки — на языке интерфейса игрока (заголовок X-Lang); без заголовка — как есть."""
    lang = request_lang(request.headers.get("x-lang"))
    if lang:
        if isinstance(exc.detail, str):
            exc.detail = localize(exc.detail, lang)
        elif isinstance(exc.detail, dict) and isinstance(exc.detail.get("message"), str):
            exc.detail = {**exc.detail, "message": localize(exc.detail["message"], lang)}
    return await http_exception_handler(request, exc)


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    """Необработанное исключение: traceback и путь без query (там бывают токены)."""
    logging.getLogger(__name__).exception(
        "Unhandled %s %s",
        request.method,
        request.url.path,
    )
    return JSONResponse({"detail": "Internal Server Error"}, status_code=500)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "ton-nexus",
        "version": "0.3.0",
        "debug": settings.debug,
    }


@app.get("/")
async def root():
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "api": "/api/v1",
        "debug": settings.debug,
    }


HEALTH_DB_TIMEOUT_S = 3.0


async def _check_db() -> None:
    """Лёгкая проверка PostgreSQL: SELECT 1 через общий async engine."""
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


@app.api_route("/api/v1/health", methods=["GET", "HEAD"], include_in_schema=False)
async def api_health():
    """Проверка живости для внешних аптайм-сервисов: API + PostgreSQL.

    Без авторизации; GET/HEAD не попадают под общий rate limit записи.
    При ошибке или таймауте БД — 503 без деталей исключения.
    """
    headers = {"Cache-Control": "no-store"}
    try:
        await asyncio.wait_for(_check_db(), timeout=HEALTH_DB_TIMEOUT_S)
    except Exception:
        logging.getLogger(__name__).warning("[health] database check failed")
        return JSONResponse({"status": "degraded", "db": "error"}, status_code=503, headers=headers)
    return JSONResponse({"status": "ok", "db": "ok"}, status_code=200, headers=headers)
