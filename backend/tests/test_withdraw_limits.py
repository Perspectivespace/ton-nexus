"""Условия вывода для формы: минимум отдаётся тем же правилом, что проверяет заявка.

Запуск из папки backend: python -m unittest discover -s tests
"""

import asyncio
from datetime import datetime, timezone
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from app.services import withdraw as w_svc


def _setting(value):
    return mock.patch.object(w_svc, "get_setting", mock.AsyncMock(return_value={"ton": value}))


class LimitsTest(unittest.TestCase):
    def test_min_from_settings(self):
        with _setting("0.5"):
            self.assertEqual(asyncio.run(w_svc.min_withdraw(object())), Decimal("0.5"))

    def test_endpoint_returns_min(self):
        from app.api import withdraw as api
        # рассчитанные для игрока поля (остаток, пауза) проверяются в test_withdraw_limits_form.py
        pl = w_svc.PlayerLimits(
            min_ton=Decimal("0.2"),
            linked_wallet_only=True,
            max_per_request=Decimal("50"),
            daily_per_user=Decimal("20"),
            remaining_today=Decimal("20"),
            cooldown_until=None,
            day_reset_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
            now=datetime(2026, 12, 8, tzinfo=timezone.utc),
        )
        with mock.patch.object(w_svc, "player_limits", mock.AsyncMock(return_value=pl)):
            out = asyncio.run(api.withdraw_limits(user=SimpleNamespace(id=1), db=object()))
        self.assertEqual(out.min_ton, Decimal("0.2"))
        self.assertEqual(out.remaining_today_ton, Decimal("20"))

    def test_request_below_min_rejected_with_same_value(self):
        user = SimpleNamespace(id=1, is_banned=False)
        with _setting("0.5"):
            with self.assertRaises(w_svc.WithdrawError) as cm:
                asyncio.run(w_svc.create_request(object(), user=user, amount=Decimal("0.4"), wallet_address="UQ" + "a" * 46))
        self.assertIn("0.5", str(cm.exception))

    def test_wallet_format(self):
        self.assertTrue(w_svc.is_valid_wallet("  UQ" + "a" * 46 + " "))
        self.assertFalse(w_svc.is_valid_wallet("UQ123"))
        self.assertFalse(w_svc.is_valid_wallet("0:" + "a" * 64))


if __name__ == "__main__":
    unittest.main()
