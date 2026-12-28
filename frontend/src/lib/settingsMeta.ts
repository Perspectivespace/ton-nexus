/**
 * Owner-facing metadata for economy settings: Russian titles, explanations
 * (derived from backend services), field labels, units and validation.
 */
import { friendRuleShort, readFriendRule } from "@/lib/friendRule";

/** bool — «Вкл/Выкл»; int_list — возрастающие целые одной строкой «20 50 100 200»; select — один из options */
export type FieldKind = "ton" | "int" | "num" | "pct_bp" | "pct_frac" | "text" | "bool" | "int_list" | "select";

export type FieldMeta = {
  label: string;
  kind: FieldKind;
  unit?: string;
  min?: number;
  max?: number;
  hint?: string;
  readOnly?: boolean;
  /** select: варианты значения и подписи */
  options?: ReadonlyArray<{ value: string; label: string }>;
  /** text: пустое значение разрешено */
  optional?: boolean;
};

export type SettingMeta = {
  title: string;
  short: string;
  about: string;
  fields?: Record<string, Partial<FieldMeta>>;
  /** Row-level lock: return true if a field in this row must stay read-only. */
  lockField?: (row: Record<string, unknown>, field: string) => boolean;
  /** Field used as a row title in arrays of objects. */
  rowTitle?: string;
  /** Подпись строки массива (если сырое значение rowTitle — технический ключ). */
  rowLabel?: (row: Record<string, unknown>) => string | undefined;
  /** Show live "шанс ≈ x%" under each top-level weight field. */
  chanceHints?: boolean;
  /** Каждое поле на всю ширину: длинные подсказки не должны сжиматься в половину экрана. */
  singleColumn?: boolean;
  /** Поля, которые не показываются в кабинете, но хранятся и сохраняются как есть (например, решено не использовать). */
  hiddenFields?: readonly string[];
  summary?: (v: unknown) => string;
};

/** Technical keys the backend/frontend logic relies on — never editable, not shown. */
export const HIDDEN_KEYS = new Set(["id", "key", "code", "type", "payout_mode"]);

/** Ключ скрыт: технический для всех настроек или спрятан у этой настройки (`hiddenFields`). */
export function isHiddenKey(settingKey: string, k: string): boolean {
  return HIDDEN_KEYS.has(k) || !!SETTINGS[settingKey]?.hiddenFields?.includes(k);
}

export const STAT_RU: Record<string, string> = {
  power: "Мощность",
  capacity: "Ёмкость",
  acceleration: "Ускорение",
  luck: "Удача",
  stability: "Стабильность",
};

export const INTEGRITY_TIER_RU: Record<string, string> = {
  exalted: "Превознесение",
  revered: "Почтение",
  honored: "Уважение",
  friendly: "Дружелюбие",
  neutral: "Нейтрально",
  unfriendly: "Настороженность",
  hostile: "Неприязнь",
};

const COMMON: Record<string, FieldMeta> = {
  ton: { label: "Сумма", kind: "ton", unit: "TON", min: 0 },
  xp: { label: "Опыт", kind: "int", unit: "XP", min: 0, max: 100000 },
  focus: { label: "Фокус", kind: "int", unit: "шт.", min: 0, max: 100 },
  block: { label: "Запрет", kind: "int", unit: "шт.", min: 0, max: 100 },
  success_boost_bp: {
    label: "Бонус к успеху",
    kind: "pct_bp",
    unit: "%",
    min: 0,
    max: 95,
    hint: "Прибавка к шансу успеха усиления майнера",
  },
  weight: { label: "Вес", kind: "int", min: 0, max: 10000 },
  label: { label: "Название", kind: "text" },
};

const pctBp = (bp: unknown) => `${Number(bp) / 100}%`;
const statWeights: Record<string, Partial<FieldMeta>> = Object.fromEntries(
  Object.entries(STAT_RU).map(([k, label]) => [k, { label, kind: "int", min: 0, max: 10000 }]),
);
const statCaps: Record<string, Partial<FieldMeta>> = Object.fromEntries(
  Object.entries(STAT_RU).map(([k, label]) => [k, { label, kind: "int", unit: "ур.", min: 1, max: 999 }]),
);

/** Поля призов топа: «Башня», рейтинги по уровню, заданиям и друзьям — одна модель (tower_prizes на сервере) */
const PRIZE_FIELDS: Record<string, Partial<FieldMeta>> = {
      enabled: { label: "Призы", kind: "bool" },
      budget_ton: {
        label: "Бюджет на месяц",
        kind: "ton",
        unit: "TON",
        min: 0,
        max: 100000,
        hint: "Остаток не тратится",
      },
      min_participants: { label: "Мин. игроков", kind: "int", min: 1, max: 100000, hint: "Меньше — призов нет" },
      base_places: { label: "Мест сначала", kind: "int", min: 1, max: 10, hint: "Меньше не бывает" },
      extra_place_every: { label: "+1 место за каждые", kind: "int", unit: "игроков", min: 0, max: 100000, hint: "Лесенка; 0 — без неё" },
      ladder_max_places: { label: "Лесенка до", kind: "int", unit: "мест", min: 1, max: 100 },
      places_percent: { label: "Мест от игроков", kind: "int", unit: "%", min: 0, max: 100, hint: "500 игроков × 5 % = 25 мест" },
      max_places: { label: "Макс. мест", kind: "int", min: 1, max: 1000 },
      min_prize_ton: { label: "Мин. приз", kind: "ton", unit: "TON", min: 0.0001, max: 100000, hint: "Не хватает — мест меньше" },
      individual_places: { label: "Своя сумма", kind: "int", unit: "мест", min: 1, max: 1000, hint: "Дальше — группы" },
      bands: {
        label: "Группы мест — верхние границы",
        kind: "int_list",
        hint: "20 50 100 200 → 11–20, 21–50, 51–100, 101–200",
      },
      min_score: { label: "Мин. счёт", kind: "int", min: 1, max: 1000000000, hint: "Кто набрал меньше, не считается" },
    };

function prizeSummary(v: unknown): string {
  const o = v as { enabled?: boolean; budget_ton?: unknown };
  const b = o.budget_ton != null && String(o.budget_ton) !== "0" ? `${String(o.budget_ton)} TON в месяц` : "";
  return o.enabled && b ? b : b ? `Выключены · ${b}` : "Выключены";
}

/** Настройки призов с одной моделью (проверки бюджета в редакторе — общие) */
export const PRIZE_KEYS = new Set(["tower_prizes", "level_prizes", "tasks_prizes", "friends_prizes"]);

const NETWORK_OPTIONS = [
  { value: "mainnet", label: "Основная (mainnet)" },
  { value: "testnet", label: "Тестовая (testnet)" },
] as const;

export const SETTINGS: Record<string, SettingMeta> = {
  ton_deposits: {
    title: "Пополнение TON",
    short: "Кошелёк проекта, минимум и опрос сети",
    about:
      "Игроки переводят TON на кошелёк проекта с личным комментарием (мемо). Сервер раз в несколько секунд читает новые переводы и зачисляет их на баланс. Перевод без мемо или меньше минимума попадает в «Касса → Пополнения» для ручного зачисления. Сеть берётся из настройки «Кошелёк TON».",
    fields: {
      enabled: { label: "Включено", kind: "bool" },
      project_address: { label: "Кошелёк проекта", kind: "text", optional: true, hint: "Адрес в любом виде — сохранится как UQ…" },
      min_ton: { label: "Минимум", kind: "ton", unit: "TON", min: 0.000000001 },
      poll_seconds: { label: "Опрос сети", kind: "int", unit: "с", min: 5, max: 120 },
    },
    summary: (v) => {
      const o = v as { enabled?: boolean; min_ton?: unknown; project_address?: string };
      if (!o.project_address) return "Выключено · нет кошелька проекта";
      return `${o.enabled ? "Включено" : "Выключено"} · от ${String(o.min_ton ?? "0.1")} TON`;
    },
  },
  ton_payouts: {
    title: "Выплаты TON",
    short: "Кошелёк, с которого платятся выводы",
    about:
      "Касса → «Вывод» → «Выплатить»: владелец или админ подключает этот кошелёк через TON Connect и подтверждает перевод на адрес из заявки. Другой подключённый кошелёк Касса не пустит. Сервер находит перевод в сети по комментарию «TN payout #id», сверяет адрес и сумму и закрывает заявку. Сеть берётся из настройки «Кошелёк TON».",
    fields: {
      enabled: { label: "Включено", kind: "bool" },
      payout_wallet: { label: "Кошелёк выплат", kind: "text", optional: true, hint: "Адрес в любом виде — сохранится как UQ… Включить можно только с адресом" },
    },
    summary: (v) => {
      const o = v as { enabled?: boolean; payout_wallet?: string };
      if (!o.payout_wallet) return "Выключено · нет кошелька выплат";
      const w = o.payout_wallet;
      return `${o.enabled ? "Включено" : "Выключено"} · ${w.slice(0, 6)}…${w.slice(-4)}`;
    },
  },
  arena: {
    title: "Арена",
    short: "Вход в комнаты со ставкой",
    about:
      "Главный выключатель «Арены». Выключено — игроки не видят комнат и не могут войти (владельцы могут — для теста до открытия); начатые бои доигрываются, выйти из комнаты до старта и вернуть ставку можно всегда, просроченные комнаты возвращают ставки сами. Комиссия — доля банка комнаты, которую забирает платформа; остальное делится между призовыми местами (4 места — всё 1-му, 8 мест — 50 : 22). При 10 % призы 0,36 TON и 0,50 / 0,22 TON. Новая комиссия — только для новых комнат: уже собранные считаются по своей.",
    fields: {
      enabled: { label: "Включено", kind: "bool" },
      commission_bp: {
        label: "Комиссия",
        kind: "pct_bp",
        unit: "%",
        min: 0,
        max: 30,
        hint: "0–30 %, только для новых комнат",
      },
    },
    summary: (v) => {
      const o = v as { enabled?: boolean; commission_bp?: number };
      return `${o?.enabled ? "Включено" : "Выключено"} · комиссия ${pctBp(o?.commission_bp ?? 1000)}`;
    },
  },
  ton_wallet: {
    title: "Кошелёк TON",
    short: "Сеть и срок подтверждения",
    about: "Сеть для привязки кошелька (mainnet или testnet) и срок действия подтверждения в минутах.",
    fields: {
      enabled: { label: "Включено", kind: "bool" },
      network: { label: "Сеть", kind: "select", options: NETWORK_OPTIONS, hint: "Одна сеть для привязки кошелька и пополнений" },
      proof_ttl_minutes: { label: "Срок подтверждения", kind: "int", unit: "мин", min: 1, max: 30 },
      unique_address: { label: "Один адрес — один аккаунт", kind: "bool" },
    },
  },
  upgrade_base_cost: {
    title: "Цена попытки усиления",
    short: "Базовая стоимость одной попытки, TON",
    about:
      "Сколько TON списывается за одну попытку усиления майнера. Итоговая цена = эта сумма + надбавка × (сумма уровней всех 5 статов − 5). При неудачной попытке TON сгорают.",
    fields: { ton: { label: "Цена", min: 0 } },
  },
  upgrade_cost_scale: {
    title: "Надбавка к цене усиления",
    short: "Рост цены с уровнями статов",
    about:
      "На сколько TON дорожает попытка усиления за каждый уровень статов сверх стартовых (сумма уровней всех 5 статов минус 5).",
    fields: { per_total_levels: { label: "За 1 уровень", kind: "ton", unit: "TON", min: 0 } },
  },
  upgrade_type_weights: {
    title: "Шансы статов при усилении",
    short: "Какой стат выпадает при попытке",
    about:
      "При попытке усиления сначала случайно выбирается стат — по этим весам. Шанс стата = его вес / сумма весов. Стат, достигший мягкого потолка, не выпадает. «Фокус» умножает вес выбранного стата, «Запрет» исключает стат из выбора.",
    fields: statWeights,
    chanceHints: true,
  },
  upgrade_success_base_bp: {
    title: "Шанс успеха усиления",
    short: "Базовый и минимальный шанс",
    about:
      "Шанс, что попытка усиления удастся: базовый шанс − снижение за уровень × (уровень стата − 1) + бонусы игрока. Шанс не опускается ниже минимального и не поднимается выше 95%.",
    fields: {
      base: { label: "Базовый шанс", kind: "pct_bp", unit: "%", min: 0, max: 95 },
      min: { label: "Минимальный шанс", kind: "pct_bp", unit: "%", min: 0, max: 95 },
    },
    summary: (v) => {
      const o = v as Record<string, unknown>;
      return `${pctBp(o.base)} · мин. ${pctBp(o.min)}`;
    },
  },
  upgrade_success_decay_per_level_bp: {
    title: "Снижение шанса за уровень",
    short: "Чем выше стат, тем сложнее",
    about:
      "На сколько процентных пунктов падает шанс успеха за каждый уровень стата, который усиливается. Стабильность майнера смягчает снижение на 0,1% за каждый свой уровень выше первого, но не больше чем наполовину.",
    fields: { decay: { label: "Снижение", kind: "pct_bp", unit: "%", min: 0, max: 50 } },
  },
  soft_caps: {
    title: "Потолки статов",
    short: "Максимальный уровень каждого стата",
    about:
      "Уровень, после которого стат больше не выпадает при усилении. Когда все статы на потолке, усиление недоступно. Игроки, у которых стат уже выше потолка, его не теряют: стат просто больше не выпадает. По умолчанию: Мощность 5, Ёмкость 6, остальные 20–25.",
    fields: statCaps,
  },
  focus_weight_bonus: {
    title: "Сила жетона «Фокус»",
    short: "Множитель веса выбранного стата",
    about:
      "Во сколько раз жетон «Фокус» увеличивает вес выбранного стата при попытке усиления. Жетон тратится за одну попытку.",
    fields: { multiplier: { label: "Множитель", kind: "num", unit: "×", min: 1, max: 20 } },
  },
  miner_session_hours: {
    title: "Длительность цикла майнера",
    short: "Сколько часов длится один цикл",
    about:
      "Базовая длительность цикла майнинга. После цикла майнер останавливается и ждёт, пока игрок заберёт добычу. Ускорение удлиняет цикл на 6% за каждый уровень, поэтому заходить нужно реже.",
    fields: { hours: { label: "Длительность", kind: "num", unit: "ч", min: 0.5, max: 168 } },
  },
  miner_base_rate: {
    title: "Скорость добычи",
    short: "TON в час на базовом майнере",
    about:
      "Сколько TON в час добывает майнер с Мощностью 1. Каждый уровень Мощности выше первого добавляет процент из «Прибавки за Мощность». Добыча за цикл = скорость × длительность цикла. По умолчанию 0,00013889 TON/ч, это около 0,1 TON в месяц при добыче без пропусков.",
    fields: { ton_per_hour: { label: "Скорость", kind: "ton", unit: "TON/ч", min: 0 } },
  },
  miner_power_mult: {
    title: "Прибавка за Мощность",
    short: "Рост скорости добычи за уровень",
    about:
      "На сколько процентов растёт скорость добычи за каждый уровень Мощности выше первого. Например, 8% при Мощности 3 дают +16%.",
    fields: { per_level: { label: "За 1 уровень", kind: "pct_frac", unit: "%", min: 0, max: 100 } },
  },
  miner_luck_roll_bp: {
    title: "Бросок Удачи при сборе",
    short: "Разброс выплаты майнера",
    about:
      "При сборе выплата майнера умножается на случайный множитель в этих границах. Диапазон растёт с уровнем Удачи: на 1-м уровне броска нет, каждый уровень даёт 4% диапазона, полный — с 26-го уровня. По умолчанию −1%…+5%: удача чаще помогает, чем вредит.",
    fields: {
      min_bp: { label: "Нижняя граница", kind: "pct_bp", unit: "%", min: -50, max: 0 },
      max_bp: { label: "Верхняя граница", kind: "pct_bp", unit: "%", min: 0, max: 50 },
    },
    summary: (v) => {
      const o = v as { min_bp?: number; max_bp?: number };
      return `${(o.min_bp ?? 0) / 100}% … +${(o.max_bp ?? 0) / 100}%`;
    },
  },
  miner_capacity_mult: {
    title: "Прибавка за Ёмкость",
    short: "Рост добычи за цикл за уровень",
    about:
      "На сколько процентов растёт добыча за цикл за каждый уровень Ёмкости выше первого. Хранилище становится больше и наполняется быстрее в той же доле, поэтому к концу цикла оно заполнено ровно на 100%. Например, 6% при Ёмкости 6 дают +30% TON за цикл.",
    fields: { per_level: { label: "За 1 уровень", kind: "pct_frac", unit: "%", min: 0, max: 100 } },
  },
  success_boost_cap_bp: {
    title: "Потолок бонуса к успеху",
    short: "Сколько бонуса с колеса можно накопить",
    about:
      "Бонус «к успеху» с колеса копится от выигрыша к выигрышу, но не выше этого потолка. Весь накопленный бонус прибавляется к шансу следующей попытки усиления и тратится на ней — и при успехе, и при неудаче.",
    fields: { bp: { label: "Потолок", kind: "pct_bp", unit: "%", min: 0, max: 95 } },
  },
  task_platform_commission_bp: {
    title: "Комиссия платформы",
    short: "Процент сверх бюджета задания",
    about:
      "Запасной процент для уже опубликованных заданий старого формата. Для новых типов (переход / кампания / партнёр) комиссия задаётся в «Тариф заданий».",
    fields: { bp: { label: "Комиссия", kind: "pct_bp", unit: "%", min: 0, max: 100 } },
  },
  task_tariff: {
    title: "Тариф заданий",
    short: "Цены и комиссии по типам",
    about:
      "Три типа заданий. «Переход на сторонний ресурс» — цену за выполнение и комиссию владельца задаёте здесь; создавать смогут пользователи и амбассадоры. «Кампания» — цену вводите вручную на задании, здесь только комиссия и XP по умолчанию (только владелец). «Партнёрская услуга» — покупатель платит из баланса в приложении, партнёр получает сумму минус комиссия с продажи (только владелец). Создание заданий берёт цены, комиссии и опыт отсюда.",
    fields: {
      visit: { label: "Переход на сторонний ресурс" },
      campaign: { label: "Кампания" },
      partner: { label: "Партнёрская услуга" },
      reward: {
        label: "Цена выполнения",
        kind: "ton",
        unit: "TON",
        min: 0.00000001,
        max: 100,
        hint: "Столько получит исполнитель за одно выполнение",
      },
      commission_bp: {
        label: "Комиссия владельца",
        kind: "pct_bp",
        unit: "%",
        min: 0,
        max: 100,
        hint: "Сверху к сумме наград — платит заказчик",
      },
      fee_bp: {
        label: "Комиссия с продажи",
        kind: "pct_bp",
        unit: "%",
        min: 0,
        max: 100,
        hint: "Доля платформы; остальное — партнёру",
      },
      xp: { label: "Опыт", kind: "int", unit: "XP", min: 0, max: 100000 },
      min_slots: { label: "Мин. выполнений", kind: "int", min: 1, max: 10000 },
      max_slots: { label: "Макс. выполнений", kind: "int", min: 1, max: 10000 },
    },
    summary: (v) => {
      const o = v as {
        visit?: { reward?: unknown; commission_bp?: unknown };
        partner?: { fee_bp?: unknown };
      };
      const r = o.visit?.reward;
      const c = o.visit?.commission_bp;
      const f = o.partner?.fee_bp;
      if (r == null) return "не задан";
      const pct = (bp: unknown) => (bp == null ? "?" : `${Number(bp) / 100}%`);
      return `переход ${r} TON · комиссия ${pct(c)} · партнёр ${pct(f)}`;
    },
  },
  city_ads: {
    title: "Реклама в городе",
    short: "Цены мест за сутки, сроки, длина текста",
    about:
      "Платная реклама в городе и районах. Центр: бегущая строка на реакторной башне, два голо-баннера и две неоновые вывески. «Неон-ряды»: экран на фасаде рынка (пока только текст), строка над навесами, вывеска у входа и голо-баннер над крышей. «Порт»: строка на стреле крана, голо-баннеры на контейнерах и на станции трамвая, вывеска над воротами склада. «Арена-дистрикт»: экран на фасаде чаши, строка вдоль кольца, вывеска над воротами и голо-баннер над площадью — цена по типу места, продаются сразу. Рекламодатель выбирает район, место и даты (сутки по МСК, одно объявление на место в сутки) и платит с баланса в приложении: цена места за сутки × число суток. Цена места — своя (если задана) или цена его типа. Каждое объявление сначала проверяет владелец. «Продаётся» — выключите, чтобы место временно не покупали (уже одобренные показы останутся). Мин. уровень — кто может покупать (1 — игрок любого уровня, так по умолчанию). Длина текста — сколько символов помещается на месте.",
    fields: {
      min_level: { label: "Мин. уровень", kind: "int", min: 1, max: 1000, hint: "Кто может покупать рекламу · 1 — любой уровень" },
      min_days: { label: "Мин. срок", kind: "int", unit: "сут", min: 1, max: 30 },
      max_days: { label: "Макс. срок", kind: "int", unit: "сут", min: 1, max: 30 },
      body_max: {
        label: "Текст объявления",
        kind: "int",
        unit: "симв",
        min: 0,
        max: 2000,
        hint: "Подробный текст в карточке при нажатии",
      },
      spots: { label: "Места и цены" },
      tower_line: { label: "Бегущая строка · башня" },
      banner_sky: { label: "Голо-баннер · над площадью" },
      banner_street: { label: "Голо-баннер · у мостовой" },
      neon_left: { label: "Неон · слева" },
      neon_right: { label: "Неон · справа" },
      rows_facade: { label: "Неон-ряды · экран на фасаде рынка" },
      rows_line: { label: "Неон-ряды · строка над навесами" },
      rows_neon: { label: "Неон-ряды · вывеска у входа" },
      rows_banner: { label: "Неон-ряды · баннер над крышей" },
      port_line: { label: "Порт · строка на стреле крана" },
      port_banner_cargo: { label: "Порт · баннер на контейнерах" },
      port_banner_tram: { label: "Порт · баннер на станции трамвая" },
      port_neon: { label: "Порт · вывеска над воротами склада" },
      arena_facade: { label: "Арена · экран на фасаде чаши", hint: "Всегда афиша Арены, не продаётся" },
      arena_line: { label: "Арена · строка вдоль кольца" },
      arena_neon: { label: "Арена · вывеска над воротами" },
      arena_banner: { label: "Арена · баннер над площадью" },
      prices: { label: "Цена по типу места" },
      price_day: { label: "Цена за сутки", kind: "ton", unit: "TON", min: 0.00000001, max: 1000 },
      enabled: { label: "Продаётся", kind: "bool" },
      limits: { label: "Длина текста в городе" },
      line: { label: "Бегущая строка" },
      banner: { label: "Голо-баннер" },
      neon: { label: "Неоновая вывеска" },
      facade_screen: { label: "Экран на фасаде" },
      title_max: { label: "Текст", kind: "int", unit: "симв", min: 1, max: 64 },
      subtitle_max: { label: "Подпись", kind: "int", unit: "симв", min: 0, max: 32 },
    },
    summary: (v) => {
      const o = v as { spots?: Record<string, { price_day?: unknown; enabled?: boolean }>; min_level?: unknown };
      const sp = o.spots ?? {};
      const p = (k: string) => (sp[k]?.price_day == null ? "?" : String(sp[k]!.price_day));
      const off = Object.values(sp).filter((x) => x && x.enabled === false).length;
      return `строка ${p("tower_line")} · баннер ${p("banner_sky")} · неон ${p("neon_left")} TON${
        off ? ` · снято с продажи: ${off}` : ""
      } · ${Number(o.min_level) <= 1 ? "любой ур." : `с ${String(o.min_level ?? "?")} ур.`}`;
    },
  },
  integrity_rules: {
    title: "Честность",
    short: "Репутация 0–1000 · теневой режим",
    about:
      "Скрытый счёт добросовестности 0–1000 (старт 500) по семи тирам: Неприязнь 0–199, Настороженность 200–399, Нейтрально 400–599, Дружелюбие 600–749, Уважение 750–849, Почтение 850–949, Превознесение 950–1000. Счёт складывается из событий: принятые и отклонённые сдачи (по коду причины), одобрение, отклонение, снятие за нарушение и завершение заданий автора, медленная проверка, ручные правки владельца. Каждое событие со временем затухает: через «полураспад» дней его вклад вдвое меньше (0 — не затухает). Принятые сдачи дают не больше лимита за сутки МСК, штраф за медленную проверку — не больше лимита за 7 дней. Крупные падения (событие ниже порога или сумма за сутки ниже порога) и «поддельное доказательство» ждут решения владельца. Снятие за нарушение применяется сразу: решение уже принял владелец. Теневой режим: счёт только копится — игроки его не видят, ни на что он не влияет; выключить теневой режим и включить ограничения пока нельзя. Запрет создавать задания после трёх снятий считается отдельно, не по этому счёту.",
    rowTitle: "key",
    rowLabel: (row) => INTEGRITY_TIER_RU[String(row.key)],
    fields: {
      enabled: { label: "Копить события", kind: "bool" },
      shadow_mode: { label: "Теневой режим", kind: "bool", readOnly: true, hint: "Пока всегда включён" },
      start: { label: "Старт", kind: "int", min: 0, max: 1000, hint: "Счёт нового игрока" },
      tiers: { label: "Тиры (нижняя граница)" },
      min: { label: "От", kind: "int", min: 0, max: 1000 },
      weights: { label: "События" },
      delta: { label: "Изменение", kind: "int", min: -1000, max: 1000 },
      half_life_days: { label: "Полураспад", kind: "int", unit: "дн", min: 0, max: 3650, hint: "0 — не затухает" },
      submission_accepted: { label: "Сдача принята" },
      submission_streak_10: { label: "10 принятых подряд" },
      submission_rejected_low_quality: { label: "Отказ: низкое качество" },
      submission_rejected_wrong_task: { label: "Отказ: не то задание" },
      submission_rejected_duplicate: { label: "Отказ: повтор" },
      submission_rejected_forged: { label: "Отказ: поддельное доказательство" },
      author_task_approved: { label: "Задание автора одобрено" },
      author_task_rejected_bad: { label: "Задание автора отклонено как плохое" },
      author_task_violation: { label: "Задание снято за нарушение" },
      author_task_completed: { label: "Задание автора выполнено" },
      author_review_slow: { label: "Медленная проверка сдачи" },
      appeal_upheld: { label: "Апелляция против игрока (позже)" },
      month_clean: { label: "Месяц без отказов (позже)" },
      stars_chargeback: { label: "Возврат Stars (позже)" },
      fraud: { label: "Мошенничество (вручную)" },
      caps: { label: "Лимиты" },
      accepted_per_day: { label: "Принятые за сутки", kind: "int", min: 0, max: 1000 },
      review_slow_per_week: { label: "Медленная проверка за 7 дн", kind: "int", min: -1000, max: 0 },
      review_slow_hours: { label: "Медленно — дольше", kind: "int", unit: "ч", min: 1, max: 720 },
      review_thresholds: { label: "На проверку владельцу" },
      event: { label: "Событие от", kind: "int", min: -1000, max: -1 },
      day: { label: "За сутки от", kind: "int", min: -1000, max: -1 },
      gates: { label: "Ограничения по счёту" },
      "gates.enabled": { label: "Включены", kind: "bool", readOnly: true, hint: "В теневом режиме — нет" },
    },
    summary: (v) => {
      const o = v as { enabled?: boolean; start?: unknown };
      return `${o.enabled === false ? "выключено" : "копит события"} · старт ${String(o.start ?? 500)} · теневой режим`;
    },
  },
  write_rate_limits: {
    title: "Ограничение частоты записи",
    short: "Защита API от спама · 3 группы",
    about:
      "Защита API от спама на запросах записи (POST, PUT, PATCH, DELETE). Три независимые группы: общая запись, чувствительные действия (вывод, пополнение, кошелёк, задания, реклама, промо, тикеты) и отчёты об ошибках по IP. Служебные маршруты бота и обновления теста не ограничиваются. Значение 0 отключает отдельную группу. Хранение в памяти рассчитано на один процесс uvicorn.",
    fields: {
      enabled: {
        label: "Включено",
        kind: "bool",
        hint: "Выключите, чтобы полностью снять общее ограничение",
      },
      exempt_staff: {
        label: "Освободить владельца и админов",
        kind: "bool",
        hint: "Владельцы и админы не попадают под общий лимит",
      },
      window_seconds: {
        label: "Окно подсчёта",
        kind: "int",
        unit: "с",
        min: 10,
        max: 3600,
        hint: "От 10 до 3600 секунд",
      },
      general_per_window: {
        label: "Общая запись",
        kind: "int",
        min: 0,
        max: 10000,
        hint: "Запросов на игрока за окно. 0 отключает группу",
      },
      sensitive_per_window: {
        label: "Чувствительные запросы",
        kind: "int",
        min: 0,
        max: 10000,
        hint: "Вывод, пополнение, кошелёк, задания, реклама, промо, тикеты. 0 отключает",
      },
      client_errors_per_window: {
        label: "Отчёты об ошибках (IP)",
        kind: "int",
        min: 0,
        max: 10000,
        hint: "Считается по IP, в том числе без входа. 0 отключает",
      },
    },
    singleColumn: true,
    summary: (v) => {
      const o = v as Record<string, unknown>;
      if (o.enabled === false) return "выключено";
      const w = Number(o.window_seconds ?? 60);
      return `${String(o.general_per_window ?? 60)} / ${String(o.sensitive_per_window ?? 10)} / ${String(o.client_errors_per_window ?? 20)} за ${w} с`;
    },
  },
  min_withdraw_ton: {
    title: "Минимальный вывод",
    short: "Наименьшая сумма заявки на вывод",
    about:
      "Заявку на вывод TON меньше этой суммы создать нельзя. Должна быть больше 0 и не выше включённых потолков из «Лимитов вывода» (максимум за заявку, сутки на игрока).",
    fields: { ton: { label: "Минимум", min: 0.000000001, max: 1000000, hint: "Больше 0" } },
  },
  withdraw_limits: {
    title: "Лимиты вывода",
    short: "Потолки, пауза, ручная проверка, оповещения",
    about:
      "Всё здесь настраивает владелец. Уже действуют максимум за заявку, сутки на игрока, пауза и «Только на привязанный кошелёк»; игрок видит эти лимиты в форме вывода. Порог ручной проверки работает в Кассе: заявки от него помечены «Крупная · проверь вручную». Оповещения владельцу уходят в закрытый Telegram-чат, если на сервере задан SUPPORT_CHAT_ID. Режим «Автоматически» пока только сохраняется. Общий потолок в сутки на всех игроков не нужен (решение 09.12.2026) и в кабинете не показывается. Суммы в TON, 0 — выключено, сутки по Москве. Минимум заявки — в «Минимальный вывод».",
    hiddenFields: ["global_daily_ton", "global_cap_action"],
    fields: {
      mode: {
        label: "Режим",
        kind: "select",
        options: [
          { value: "manual", label: "Вручную (Касса)" },
          { value: "auto", label: "Автоматически" },
        ],
        hint: "Автовыплате нужен горячий кошелёк с ключом на сервере. Его пока нет, поэтому «Автоматически» только запоминается, всё идёт вручную через Кассу",
      },
      review_threshold_ton: {
        label: "Всегда вручную от",
        kind: "ton",
        unit: "TON",
        min: 0,
        max: 1000000,
        hint: "Заявки на вывод от этой суммы включительно помечаются в Кассе «Крупная · проверь вручную». Перед выплатой такой заявки Касса покажет подтверждение с адресом, привязанным кошельком игрока и его прошлыми заявками. Выплату метка не запрещает. Метка считается по текущему порогу, поэтому после изменения порога очередь пересчитается. Игрок метку не видит. 0 — метки нет",
      },
      max_per_request_ton: {
        label: "Максимум за заявку",
        kind: "ton",
        unit: "TON",
        min: 0,
        max: 1000000,
        hint: "0 — без ограничения. Не меньше минимума вывода",
      },
      daily_per_user_ton: {
        label: "В сутки на игрока",
        kind: "ton",
        unit: "TON",
        min: 0,
        max: 1000000,
        hint: "Сумма заявок одного игрока за сутки по Москве. 0 — без ограничения. Если ниже «Максимума за заявку», действует меньший",
      },
      global_daily_ton: {
        label: "Общий потолок в сутки",
        kind: "ton",
        unit: "TON",
        min: 0,
        max: 1000000,
        hint: "Сумма заявок всех игроков за сутки по Москве. 0 — выключен",
      },
      global_cap_action: {
        label: "Когда общий потолок исчерпан",
        kind: "select",
        options: [
          { value: "refuse", label: "Отказать с сообщением" },
          { value: "hold", label: "Принять и придержать до завтра" },
        ],
        hint: "Нужно, только если потолок включён",
      },
      cooldown_hours: {
        label: "Пауза между заявками",
        kind: "int",
        unit: "ч",
        min: 0,
        max: 720,
        hint: "Считается от прошлой заявки игрока. 0 — без паузы, не больше 720",
      },
      linked_wallet_only: {
        label: "Только на привязанный кошелёк",
        kind: "bool",
        hint: "Заявка принимается только на кошелёк, привязанный игроком через TON Connect (адрес сверяется по сути, в любой записи UQ/EQ). Нет привязанного кошелька — отказ с просьбой привязать. В форме адрес подставляется сам и не вводится. Выключено — игрок вводит любой адрес сам. Открытая заявка идёт на адрес, указанный при её создании",
      },
      alerts_enabled: {
        label: "Оповещения владельцу",
        kind: "bool",
        hint: "Новые заявки от порога «Оповещать от» уходят текстовой карточкой в закрытый Telegram-чат. Нужен SUPPORT_CHAT_ID на сервере. Выплата идёт в Кассе",
      },
      alert_threshold_ton: {
        label: "Оповещать от",
        kind: "ton",
        unit: "TON",
        min: 0,
        max: 1000000,
        hint: "Заявки от этой суммы пойдут в оповещение. 0 — обо всех",
      },
    },
    singleColumn: true,
    summary: (v) => {
      const o = v as Record<string, unknown>;
      const num = (x: unknown) => Number(x ?? 0);
      const parts = [o.mode === "auto" ? "Авто (пока вручную)" : "Вручную"];
      if (num(o.max_per_request_ton) > 0) parts.push(`макс. ${String(o.max_per_request_ton)}`);
      if (num(o.daily_per_user_ton) > 0) parts.push(`${String(o.daily_per_user_ton)}/сут`);
      if (num(o.cooldown_hours) > 0) parts.push(`${String(o.cooldown_hours)} ч`);
      return parts.join(" · ");
    },
  },
  referral_reward: {
    title: "Реферальная награда",
    short: "TON пригласившему за уровень друга",
    about:
      "Когда приглашённый достигает целевого уровня, пригласивший один раз получает эту сумму на баланс. 0 — выдача выключена, связи при этом сохраняются. Целевой уровень — целое от 2. Уже выданные награды новая сумма не пересчитывает.",
    fields: {
      ton: { label: "Награда", min: 0, hint: "0 — выдача выключена" },
      target_level: { label: "Целевой уровень", kind: "int", min: 2, max: 1000, hint: "Награда, когда приглашённый достигает этого уровня" },
    },
    summary: (v) => {
      const o = v as Record<string, unknown>;
      const ton = String(o.ton ?? "0");
      const level = Number(o.target_level ?? 3);
      if (Number(ton) <= 0) return `выдача выкл. · с ${level} ур.`;
      return `${ton} TON · с ${level} ур.`;
    },
  },
  daily_rewards: {
    title: "Ежедневная награда",
    short: "7 дней по кругу",
    about:
      "Награда за ежедневный вход, 7 дней по кругу. Серия растёт, если забирать награду каждый день подряд; пропуск дня сбрасывает её на день 1. После 7-го дня круг начинается снова с дня 1, а счётчик серии растёт дальше (8-й день серии = день 1 круга). TON идут на баланс, опыт повышает уровень аккаунта, Фокус — жетоны для усиления. Дни, которых нет в настройке, берут значения по умолчанию.",
    fields: {
      day_1: { label: "День 1" },
      day_2: { label: "День 2" },
      day_3: { label: "День 3" },
      day_4: { label: "День 4" },
      day_5: { label: "День 5" },
      day_6: { label: "День 6" },
      day_7: { label: "День 7" },
    },
    summary: (v) => {
      const o = v as Record<string, Record<string, unknown>>;
      const first = o.day_1?.ton;
      const last = o.day_7?.ton;
      return first != null && last != null ? `${first} → ${last} TON` : `${Object.keys(o).length} дн.`;
    },
  },
  xp_per_level: {
    title: "Опыт для уровня",
    short: "Кривая роста уровня аккаунта",
    about:
      "Сколько опыта нужно на следующий уровень аккаунта: база × рост^(уровень − 1). Опыт приходит из ежедневной награды, промокодов и заданий; уровень открывает задания с минимальным уровнем.",
    fields: {
      base: { label: "База", kind: "int", unit: "XP", min: 1, max: 100000 },
      growth: { label: "Рост за уровень", kind: "num", unit: "×", min: 1, max: 5 },
    },
  },
  prize_wheel: {
    title: "Колесо призов",
    short: "Вращения и шансы секторов",
    about:
      "Сколько бесплатных вращений в день и что выпадает. Шанс сектора = его вес / сумма весов; игроки видят эти шансы в окне «Шансы» на экране колеса. Сектор с весом 0 не выпадает (на колесе он остаётся). Если сумма весов 0, сервер крутит по весам по умолчанию. Награда начисляется сразу: TON на баланс, опыт, жетоны Фокус и Запрет для усиления, бонус к шансу успеха усиления (копится до потолка из «Потолка бонуса к успеху», тратится на следующей попытке). Набор секторов совпадает с колесом в игре, поэтому секторы нельзя добавлять или удалять.",
    rowTitle: "label",
    fields: {
      free_spins_per_day: { label: "Бесплатных вращений в день", kind: "int", unit: "шт.", min: 0, max: 50 },
      items: { label: "Секторы колеса" },
      label: { label: "Название", readOnly: true },
    },
    lockField: (row, field) => row.id === "nothing" && field !== "weight",
    summary: (v) => {
      const o = v as { free_spins_per_day?: unknown; items?: unknown[] };
      return `${o.free_spins_per_day ?? 0} вращ./день · ${o.items?.length ?? 0} секторов`;
    },
  },
  tower_prizes: {
    title: "Призы топа «Башни»",
    short: "Бюджет TON на лучших игроков месяца",
    about:
      "Бюджет делится между призовыми местами месяца. Меньше «Мин. игроков» — призов нет. Мест — больше из лесенки (3, с 21 игрока 4, с 41 — 5) и «% от игроков», но не больше «Макс. мест». Доля места — 1/место: 1-е вдвое больше 2-го. До «Своя сумма» у каждого места своя сумма, дальше группы с одним призом. Каждому — не меньше «Мин. приза», иначе мест меньше. Суммы вниз до 0.0001 TON, остаток не тратится. Платит владелец вручную после 00:00 МСК 1-го.",
    fields: PRIZE_FIELDS,
    summary: prizeSummary,
  },
  level_prizes: {
    title: "Призы рейтинга по уровню",
    short: "Бюджет TON на тех, кто набрал больше опыта за месяц",
    about:
      "Месячный топ «Опыт за месяц»: сумма опыта, набранного с 1-го числа по Москве (задания, колесо, отметки, промокоды). Пока призы выключены, в рейтинге только уровень за всё время; включите — появится переключатель «Месяц». Деление бюджета — как у «Башни». Итоги и выплата — в следующем обновлении, сейчас игроки видят фонд и призы мест.",
    fields: { ...PRIZE_FIELDS, min_score: { ...PRIZE_FIELDS.min_score, label: "Мин. опыт", unit: "XP", hint: "Кто набрал меньше за месяц, не считается" } },
    summary: prizeSummary,
  },
  tasks_prizes: {
    title: "Призы топа исполнителей",
    short: "Бюджет TON на тех, у кого больше принятых заданий за месяц",
    about:
      "Топ «Задания» за месяц: принятые после проверки задания с 1-го числа по Москве; при равенстве выше тот, кто успел раньше. Деление бюджета — как у «Башни». Итоги и выплата — в следующем обновлении, сейчас игроки видят фонд и призы мест.",
    fields: { ...PRIZE_FIELDS, min_score: { ...PRIZE_FIELDS.min_score, label: "Мин. заданий", unit: "шт.", hint: "Кто выполнил меньше за месяц, не считается" } },
    summary: prizeSummary,
  },
  friends_prizes: {
    title: "Призы топа друзей",
    short: "Бюджет TON на тех, кто привёл больше друзей",
    about:
      "Топ «Друзья» пока в статусе «скоро»: приглашения начнут считаться вместе с реферальной программой. Настройку можно подготовить заранее; друг засчитывается по условию «Когда друг засчитывается».",
    fields: { ...PRIZE_FIELDS, min_score: { ...PRIZE_FIELDS.min_score, label: "Мин. друзей", unit: "чел.", hint: "Кто привёл меньше за месяц, не считается" } },
    summary: prizeSummary,
  },
  friend_rule: {
    title: "Когда друг засчитывается",
    short: "Уровень и/или задания приглашённого друга",
    about:
      "Друг идёт в топ «Друзья», когда выполнит условие: дойдёт до уровня и/или выполнит столько заданий. 0 — условие выключено; оба 0 — засчитывается сразу. «Нужны оба» — условие «и», иначе хватит любого. Надписи у игроков (подпись топа, «скоро», «Вас нет в топе») собираются из этой настройки сами.",
    fields: {
      min_level: { label: "Уровень друга", kind: "int", min: 0, max: 1000, hint: "0 — без условия по уровню" },
      min_tasks: { label: "Принятых заданий", kind: "int", unit: "шт.", min: 0, max: 100000, hint: "0 — без условия по заданиям" },
      need_both: { label: "Нужны оба условия", kind: "bool", hint: "Выкл — хватит любого" },
    },
    summary: (v) => friendRuleShort(readFriendRule(v)),
  },

};


/** Пример строки для тарифа заданий (100 выполнений / покупка 1 TON) — только UI. */
export function taskTariffExamples(v: {
  visit?: { reward?: unknown; commission_bp?: unknown };
  partner?: { fee_bp?: unknown };
}): { visit: string; partner: string } {
  const reward = Number(v.visit?.reward ?? 0);
  const cBp = Number(v.visit?.commission_bp ?? 0);
  const feeBp = Number(v.partner?.fee_bp ?? 0);
  const slots = 100;
  const payout = reward * slots;
  const commission = (payout * cBp) / 10000;
  const total = payout + commission;
  const amount = 1;
  const fee = (amount * feeBp) / 10000;
  const partnerGets = amount - fee;
  const fmt = (n: number) => {
    const s = n.toFixed(8).replace(/\.?0+$/, "");
    return s || "0";
  };
  return {
    visit: `100 выполнений: заказчик платит ${fmt(total)} TON, исполнители получают ${fmt(payout)} TON, комиссия ${fmt(commission)} TON`,
    partner: `покупка 1 TON: партнёр получает ${fmt(partnerGets)} TON, комиссия платформы ${fmt(fee)} TON`,
  };
}

export function fieldMeta(
  settingKey: string,
  field: string,
  sample: unknown,
  /** полный путь до поля: подпись по «a.b» важнее подписи по имени поля */
  path?: ReadonlyArray<string | number>,
): FieldMeta {
  const fields = SETTINGS[settingKey]?.fields;
  const byPath = path && path.length > 1 ? fields?.[path.filter((x) => typeof x === "string").join(".")] : undefined;
  const own = byPath ? { ...fields?.[field], ...byPath } : fields?.[field];
  const base: FieldMeta | undefined = COMMON[field];
  const inferred: FieldMeta = {
    label: field.replace(/_/g, " "),
    kind:
      typeof sample === "number"
        ? Number.isInteger(sample)
          ? "int"
          : "num"
        : typeof sample === "string" && /^\d+(\.\d+)?$/.test(sample)
          ? "ton"
          : "text",
  };
  return { ...inferred, ...base, ...own } as FieldMeta;
}

/** Shift decimal point in a non-negative decimal string (exact, no float noise). */
export function shiftDecimal(s: string, places: number): string {
  let [i, f = ""] = s.trim().split(".");
  if (places > 0) {
    f = f.padEnd(places, "0");
    i += f.slice(0, places);
    f = f.slice(places);
  } else if (places < 0) {
    const q = -places;
    i = i.padStart(q + 1, "0");
    f = i.slice(i.length - q) + f;
    i = i.slice(0, i.length - q);
  }
  i = i.replace(/^0+(?=\d)/, "");
  f = f.replace(/0+$/, "");
  return f ? `${i}.${f}` : i;
}

/** Value → input string. */
export function toInput(m: FieldMeta, v: unknown): string {
  if (m.kind === "bool") return v ? "1" : "0";
  if (m.kind === "int_list") return Array.isArray(v) ? v.map(String).join(" ") : "";
  if (v == null) return "";
  if (m.kind === "pct_bp") return String(Number(v) / 100);
  if (m.kind === "pct_frac") return shiftDecimal(String(v), 2);
  return String(v);
}

const DEC = /^\d+(\.\d+)?$/;

/** Input string → typed value (keeps original JS type for decimals). Throws Russian error. */
export function fromInput(m: FieldMeta, raw: string, original: unknown): unknown {
  const s = raw.trim().replace(",", ".");
  const range = (n: number) => {
    if (m.min != null && n < m.min) throw new Error(`не меньше ${m.min}`);
    if (m.max != null && n > m.max) throw new Error(`не больше ${m.max}`);
  };
  switch (m.kind) {
    case "bool":
      return raw === "1" || raw === "true";
    case "int_list":
      return parseIntList(raw, m.min, m.max);
    case "text":
      if (!s && !m.optional) throw new Error("не может быть пустым");
      return raw.trim();
    case "select":
      if (!m.options?.some((o) => o.value === raw)) throw new Error("выберите значение из списка");
      return raw;
    case "int": {
      if (!/^-?\d+$/.test(s)) throw new Error("нужно целое число");
      const n = Number(s);
      range(n);
      return n;
    }
    case "pct_bp": {
      if (!DEC.test(s)) throw new Error("нужно число");
      const n = Number(s);
      range(n);
      const bp = Math.round(n * 100);
      if (Math.abs(bp - n * 100) > 1e-6) throw new Error("не больше 2 знаков после запятой");
      return bp;
    }
    case "pct_frac": {
      if (!DEC.test(s)) throw new Error("нужно число");
      range(Number(s));
      const frac = shiftDecimal(s, -2);
      return typeof original === "number" ? Number(frac) : frac;
    }
    case "ton": {
      if (!DEC.test(s)) throw new Error("нужно число, например 0.001");
      if ((s.split(".")[1] ?? "").length > 9) throw new Error("не больше 9 знаков после точки");
      range(Number(s));
      return typeof original === "number" ? Number(s) : shiftDecimal(s, 0);
    }
    default: {
      if (!/^-?\d+(\.\d+)?$/.test(s)) throw new Error("нужно число");
      const n = Number(s);
      range(n);
      return typeof original === "string" ? s : n;
    }
  }
}

/** «20 50 100 200» → [20, 50, 100, 200]: целые, строго по возрастанию; пусто — []. */
export function parseIntList(raw: string, min = 1, max = 1000): number[] {
  const parts = raw.trim().split(/[\s;,/]+/).filter(Boolean);
  if (parts.length > 20) throw new Error("не больше 20 чисел");
  let prev = -Infinity;
  return parts.map((p) => {
    if (!/^\d+$/.test(p)) throw new Error(`«${p}»: нужно целое число`);
    const n = Number(p);
    if (n < min || n > max) throw new Error(`«${p}»: от ${min} до ${max}`);
    if (n <= prev) throw new Error(`по возрастанию: ${n} после ${prev}`);
    prev = n;
    return n;
  });
}

/** Гармоническое число H(n) = 1 + 1/2 + … + 1/n. */
const harmonic = (n: number) => Array.from({ length: n }, (_, i) => 1 / (i + 1)).reduce((a, b) => a + b, 0);

/**
 * Минимальный бюджет призов «Башни», при котором первые base_places мест получают не меньше мин. приза
 * (как на сервере: доля места — 1/место; если base_places больше «Своя сумма», хвост — одна группа).
 */
export function towerMinBudget(v: { base_places?: unknown; individual_places?: unknown; min_prize_ton?: unknown }): number {
  const n = Number(v.base_places ?? 3);
  const ind = Number(v.individual_places ?? 10);
  const m = Number(v.min_prize_ton ?? 0.1);
  const a = n <= ind ? n : ind + 1;
  const share = (harmonic(n) - harmonic(a - 1)) / (n - a + 1);
  return Math.ceil(((m * harmonic(n)) / share) * 10000 - 1e-6) / 10000;
}

export function formatField(m: FieldMeta, v: unknown): string {
  if (m.kind === "bool") return v ? "Вкл" : "Выкл";
  if (m.kind === "select") return m.options?.find((o) => o.value === v)?.label ?? String(v ?? "—");
  const val = toInput(m, v);
  return m.unit ? `${val} ${m.unit}`.replace(" %", "%") : val;
}

/** Collapsed one-line summary of a setting value. */
export function summarize(key: string, v: unknown): string {
  const meta = SETTINGS[key];
  try {
    if (meta?.summary) return meta.summary(v);
  } catch {
    /* fall through to generic */
  }
  if (v == null) return "—";
  if (typeof v !== "object") return String(v);
  if (Array.isArray(v)) return `${v.length} шт.`;
  const entries = Object.entries(v as Record<string, unknown>).filter(([k]) => !isHiddenKey(key, k));
  if (!entries.length) return "—";
  return entries
    .map(([k, x]) => {
      if (x !== null && typeof x === "object" && fieldMeta(key, k, x).kind !== "int_list") return `${fieldMeta(key, k, x).label}: …`;
      const m = fieldMeta(key, k, x);
      const val = formatField(m, x);
      return entries.length === 1 ? val : `${m.label} ${val}`;
    })
    .join(" · ");
}

// ton_wallet: настройки привязки кошелька (enabled, network, unique_address)

/** Пример по тарифу рекламы: сколько стоит место на N суток (точно, через нанотоны) */
export function cityAdsExample(priceDay: string, days: number): string | null {
  const s = String(priceDay ?? "").trim().replace(",", ".");
  if (!/^\d+(\.\d{1,9})?$/.test(s) || !Number.isInteger(days) || days < 1) return null;
  const [i, f = ""] = s.split(".");
  const NANO = BigInt(1_000_000_000);
  const total = (BigInt(i) * NANO + BigInt(f.padEnd(9, "0"))) * BigInt(days);
  const whole = total / NANO;
  const frac = (total % NANO).toString().padStart(9, "0").replace(/0+$/, "");
  return frac ? `${whole}.${frac}` : `${whole}`;
}
