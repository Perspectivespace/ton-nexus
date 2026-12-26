"""Юнит-тесты кнопок жалоб в закрытом чате (bot/reports.py)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

import httpx

import reports as R
import support as S

CHAT = -1001999000111  # условный id закрытого чата, не настоящий
OTHER = -1001988000222
ADMIN_ID = 4242


def cfg(**kw) -> S.SupportConfig:
    vals = dict(chat_id=CHAT, api_base="http://api.test", bot_token="test-bot-token")
    vals.update(kw)
    return S.SupportConfig(**vals)


class FakeApi:
    def __init__(self):
        self.resolves: list[dict] = []
        self.fail: S.TicketApiError | None = None

    async def resolve(self, report_id: int, decision: str, resolved_by_tg_id: int | None, note: str | None = None):
        self.resolves.append(
            {
                "report_id": report_id,
                "decision": decision,
                "resolved_by_tg_id": resolved_by_tg_id,
                "note": note,
            }
        )
        if self.fail:
            raise self.fail
        return {"id": report_id, "status": decision}


def user(*, uid=ADMIN_ID, is_bot=False, first_name="Админ"):
    return SimpleNamespace(id=uid, is_bot=is_bot, first_name=first_name)


def chat(cid=CHAT):
    return SimpleNamespace(id=cid, type="supergroup")


def msg(*, mid=10, cid=CHAT, text=None, message_thread_id=None, is_topic_message=False, forum_topic_created=None):
    return SimpleNamespace(
        message_id=mid,
        chat=chat(cid),
        text=text,
        caption=None,
        from_user=user(),
        reply_to_message=None,
        message_thread_id=message_thread_id,
        is_topic_message=is_topic_message,
        forum_topic_created=forum_topic_created,
    )


def query(*, data, message, from_user=None):
    return SimpleNamespace(data=data, message=message, from_user=from_user or user())


def handlers(api=None, **kw) -> tuple[R.ReportHandlers, FakeApi]:
    api = api or FakeApi()
    return R.ReportHandlers(cfg(**kw), api), api  # type: ignore[arg-type]


class ParseTest(unittest.TestCase):
    def test_parse_callback(self):
        self.assertEqual(R.parse_callback("report:accept:42"), ("accept", 42))
        self.assertEqual(R.parse_callback("report:reject:7"), ("reject", 7))
        self.assertIsNone(R.parse_callback("ticket:close:7"))
        self.assertIsNone(R.parse_callback("report:close:7"))
        self.assertIsNone(R.parse_callback("noop"))

    def test_ticket_reply_does_not_treat_report_card_as_ticket(self):
        self.assertIsNone(S.parse_card_ticket_id("Жалоба #12 · Спам или реклама\nЗадание: #5"))
        self.assertEqual(S.parse_card_ticket_id("Тикет #12 · Баг"), 12)


class CallbackTest(unittest.IsolatedAsyncioTestCase):
    async def test_ignores_other_chat_and_missing_config(self):
        h, api = handlers()
        actions = await h.handle_callback(query(data="report:accept:5", message=msg(cid=OTHER, mid=3)))
        self.assertEqual([a.kind for a in actions], ["answer_callback"])
        self.assertEqual(api.resolves, [])

        h2, api2 = handlers(chat_id=None)
        actions = await h2.handle_callback(query(data="report:reject:5", message=msg(cid=CHAT, mid=3)))
        self.assertEqual([a.kind for a in actions], ["answer_callback"])
        self.assertEqual(api2.resolves, [])

        h3, api3 = handlers(api_base="")
        actions = await h3.handle_callback(query(data="report:accept:5", message=msg(cid=CHAT, mid=3)))
        self.assertIn("не настроены", actions[0].text)
        self.assertEqual(api3.resolves, [])

    async def test_buttons_inside_forum_topic_still_work(self):
        h, api = handlers()
        card = msg(
            mid=101,
            text="Жалоба #8 · Спам или реклама",
            message_thread_id=12,
            is_topic_message=True,
        )
        actions = await h.handle_callback(query(data="report:accept:8", message=card))
        self.assertEqual(api.resolves[0]["decision"], "accepted")
        self.assertEqual([a.kind for a in actions], ["answer_callback", "edit_markup", "send"])
        self.assertEqual(actions[2].reply_to_message_id, 101)

        rejected = await h.handle_callback(query(data="report:reject:8", message=card))
        self.assertEqual(api.resolves[-1]["decision"], "rejected")
        self.assertEqual(rejected[0].text, "Жалоба #8 отклонена")

    async def test_forum_service_message_is_not_a_report_callback(self):
        h, api = handlers()
        created = msg(mid=2, text=None, message_thread_id=12, is_topic_message=True, forum_topic_created={"name": "Жалобы"})
        actions = await h.handle_callback(query(data="ticket:close:8", message=created))
        self.assertEqual(actions, [])
        self.assertEqual(api.resolves, [])

    async def test_accept_and_reject_clear_markup_without_player_dm(self):
        h, api = handlers()
        card = msg(mid=101, text="Жалоба #8 · Спам или реклама")
        actions = await h.handle_callback(query(data="report:accept:8", message=card))
        self.assertEqual(api.resolves[0]["decision"], "accepted")
        self.assertEqual(api.resolves[0]["resolved_by_tg_id"], ADMIN_ID)
        kinds = [a.kind for a in actions]
        self.assertEqual(kinds, ["answer_callback", "edit_markup", "send"])
        self.assertEqual(actions[0].text, "Жалоба #8 принята")
        self.assertIsNone(actions[1].reply_markup)
        self.assertEqual(actions[2].text, "Жалоба #8 принята")
        self.assertEqual(actions[2].reply_to_message_id, 101)
        # подтверждение уходит реплаем в закрытый чат, не игроку
        self.assertTrue(all(a.kind != "dm" for a in actions))

        actions = await h.handle_callback(query(data="report:reject:8", message=card))
        self.assertEqual(api.resolves[-1]["decision"], "rejected")
        self.assertEqual(actions[0].text, "Жалоба #8 отклонена")

    async def test_keeps_markup_when_backend_fails(self):
        h, api = handlers()
        api.fail = S.TicketApiError("down", unavailable=True)
        actions = await h.handle_callback(query(data="report:accept:8", message=msg(mid=101)))
        self.assertEqual([a.kind for a in actions], ["answer_callback"])
        self.assertTrue(actions[0].show_alert)
        self.assertIn("недоступен", actions[0].text.lower())

        api.fail = S.TicketApiError("forbidden", status=403, code="forbidden")
        denied = await h.handle_callback(query(data="report:reject:8", message=msg(mid=101)))
        self.assertIn("владелец и админы", denied[0].text)


class ReportApiHttpTest(unittest.IsolatedAsyncioTestCase):
    def _client(self, handler):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://api.test")

    async def test_headers_and_path(self):
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json={"id": 9, "status": "accepted"})

        async with self._client(handler) as client:
            api = R.ReportApi(cfg(), client)
            got = await api.resolve(9, "accepted", 77)
            self.assertEqual(got["id"], 9)

        self.assertEqual(seen[0].url.path, "/api/v1/support/internal/reports/9/resolve")
        self.assertEqual(seen[0].headers["X-Bot-Token"], "test-bot-token")
        payload = json.loads(seen[0].content.decode())
        self.assertEqual(payload, {"decision": "accepted", "resolved_by_tg_id": 77})

    async def test_http_error(self):
        def boom(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("nope", request=request)

        async with self._client(boom) as client:
            api = R.ReportApi(cfg(), client)
            with self.assertRaises(S.TicketApiError) as cm:
                await api.resolve(1, "rejected", 2)
            self.assertTrue(cm.exception.unavailable)


if __name__ == "__main__":
    unittest.main()
