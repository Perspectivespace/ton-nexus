# Схема БД (MVP)

PostgreSQL · SQLAlchemy 2 async · Alembic (миграции — следующий шаг)

## Таблицы

| Таблица | Назначение |
|---------|------------|
| `users` | Telegram-пользователь, баланс, XP/level, Фокус/Запрет; `integrity` / `integrity_tier` — «Честность» (теневой режим, игроку не видна); `onboarding` (JSON, миграция 028) — знакомство: `intro` пройдено, `hints` — показанные подсказки разделов |
| `balance_history` | Леджер credit/debit |
| `miners` | 1 слот: статы + сессия |
| `miner_upgrade_logs` | Аудит double-wheel и burn |
| `tasks` | Задания заказчика; `reject_reason` (bad_task/other), `min_integrity` (пока не проверяется) |
| `task_submissions` | Ответы + модерация; `reject_reason` (low_quality/wrong_task/duplicate/forged/other) |
| `economy_settings` | Ключ → JSON (без деплоя) |
| `promo_codes` / `promo_redemptions` | Промо |
| `daily_checkins` | Daily + streak |
| `withdraw_requests` | Вывод manual |
| `user_wallets` | Привязки TON-кошельков (TON Connect) |
| `ton_deposits` | Пополнения TON по мемо |
| `chain_cursors` | Курсор опроса toncenter |
| `wallet_proof_payloads` | Nonce для ton_proof |
| `arena_rooms` | «Арена»: комнаты (a4/a8), статус, ставка/комиссия в nanoTON, seed commit–reveal, доход с комиссии |
| `arena_entries` | «Арена»: места игроков, ставка в холде, итоговое место и приз (`docs/arena/RULES.md`) |
| `integrity_events` | «Честность»: журнал событий (только добавление; уникально по пользователь+тип+источник), Δ, полураспад, статус applied/pending_review/voided (`docs/tasks/05-integrity-core-shadow.md`, миграция 026) |

## Майнер

Мощность · Ёмкость · Ускорение · Удача · Стабильность  
Статус: `idle` | `running` | `ready`

## «Честность» (R1, теневой режим)

Счёт 0–1000, старт 500: `start + floor(Σ Δ × 0.5^(возраст/полураспад))` по applied-событиям. Тиры: Неприязнь 0–199 · Настороженность 200–399 · Нейтрально 400–599 · Дружелюбие 600–749 · Уважение 750–849 · Почтение 850–949 · Превознесение 950–1000. Настройка `integrity_rules` (веса, лимиты, пороги проверки, тиры); эффектов на игроков нет, API `/api/v1/integrity/*` — только владелец. Событие `author_task_violation` (снятие задания владельцем) пишется сразу `applied` и само по себе ничего не закрывает. Запрет создавать задания после трёх снятий за 90 дней считается по `task_owner_actions`, не по счёту.

## Файлы

`backend/app/models/*` · `backend/app/db/session.py`

## Ошибки клиента (P6, миграция 027)

`client_errors` — необработанные ошибки, отклонённые промисы и падения экрана из Mini App, сгруппированные по отпечатку (вид + сообщение + первая строка стека без номеров строк и хэша чанка): `count` случаев, `users` разных игроков (точно до 100), `first_seen_at` / `last_seen_at`, `route`, `build`, `platform`. Личных данных нет: адреса TON, initData и подписи, строки запроса, суммы и длинные числа вырезаются на клиенте и повторно на сервере (`services/client_errors.py`). Приём `POST /api/v1/client-errors` (можно без входа, лимит 20 за 10 мин на игрока и 600 в минуту на всех, сверх — тихо 204); просмотр и очистка — только владелец (`GET`/`DELETE /api/v1/client-errors`; у `GET` необязательные `days` и `scope=recent|all`, без параметров список полный; `DELETE` по умолчанию стирает все записи). Оповещения в закрытый чат — отдельным PR через `client_errors.on_new_error`.

## Достижения (миграция 029)

`achievement_awards` — полученные ступени: игрок, ветка (`tasks` / `miner` / `games` / `level` / `ambassador`), порог ступени (`tier`), TON и XP награды, статус (`paid` — получено; `pending` — ждёт владельца; `rejected` — награда отклонена, ступень пройдена; `baseline` — пройдено до «старта с нуля», без награды), `notified_at` (сообщение в боте), `seen_at` (праздничное окно). Уникально по игрок + ветка + порог. `users.ach_pin` — закреплённый в профиле значок (`ветка:порог`). Ступени, суммы и переключатели — `economy_settings` «achievements» (`services/achievement_rules.py`), прогресс считается из существующих таблиц (`services/achievements.py`).
