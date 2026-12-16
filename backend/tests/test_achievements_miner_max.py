"""Достижения (#210): максимум «уровня майнера» в ответах игрока и владельца — сумма потолков статов.

Запуск из папки backend: python -m unittest tests.test_achievements_miner_max
"""

from __future__ import annotations

import json
import unittest
import warnings
from decimal import Decimal

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import EconomySetting, User
from app.services import achievements as svc

warnings.filterwarnings("ignore", message=".*Decimal objects natively.*")


class MinerLevelMax(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.addAsyncCleanup(self.engine.dispose)
        self.S = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

    async def set_caps(self, s, caps):
        s.add(EconomySetting(key="soft_caps", value_json=caps if isinstance(caps, str) else json.dumps(caps)))
        await s.flush()

    async def test_default_is_76(self):
        async with self.S() as s:
            self.assertEqual(await svc.miner_level_max(s), 76)

    async def test_follows_owner_caps(self):
        async with self.S() as s:
            await self.set_caps(s, {"power": 8, "capacity": 9, "acceleration": 20, "luck": 20, "stability": 25})
            self.assertEqual(await svc.miner_level_max(s), 82)
            u = User(telegram_id=99001, balance=Decimal("0"))
            s.add(u)
            await s.flush()
            view = await svc.player_view(s, u)
            self.assertEqual(view["miner_level_max"], 82)
            self.assertEqual((await svc.owner_summary(s))["miner_level_max"], 82)

    async def test_broken_caps_fall_back_to_76(self):
        async with self.S() as s:
            await self.set_caps(s, {"power": "oops", "capacity": 6})
            self.assertEqual(await svc.miner_level_max(s), 76)


if __name__ == "__main__":
    unittest.main()
