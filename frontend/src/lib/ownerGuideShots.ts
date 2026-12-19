import profileControl from "@/assets/owner-guide/profile-control.webp";
import ownerRoles from "@/assets/owner-guide/owner-roles.webp";
import economyWithdraw from "@/assets/owner-guide/economy-withdraw.webp";
import economyMiner from "@/assets/owner-guide/economy-miner.webp";
import economyUpgrade from "@/assets/owner-guide/economy-upgrade.webp";
import economyRewards from "@/assets/owner-guide/economy-rewards.webp";
import economyTasks from "@/assets/owner-guide/economy-tasks.webp";
import economyAds from "@/assets/owner-guide/economy-ads.webp";
import economyGames from "@/assets/owner-guide/economy-games.webp";
import economyTon from "@/assets/owner-guide/economy-ton.webp";

export type GuideShotId =
  | "profile-control"
  | "owner-roles"
  | "economy-withdraw"
  | "economy-miner"
  | "economy-upgrade"
  | "economy-rewards"
  | "economy-tasks"
  | "economy-ads"
  | "economy-games"
  | "economy-ton";

export type GuideShot = {
  id: GuideShotId;
  src: string;
  w: number;
  h: number;
  alt: string;
  caption: string;
};

/** Статические WebP-скриншоты экранов команды (синтетические данные, без реальных адресов и ID). */
export const GUIDE_SHOTS: Record<GuideShotId, GuideShot> = {
  "profile-control": {
    id: "profile-control",
    src: profileControl,
    w: 640,
    h: 889,
    alt: "Раздел Управление в Профиле со ссылками Модерация, Касса, Кабинет владельца, Гид владельца и Роли",
    caption: "Профиль, блок «Управление» с инструментами команды",
  },
  "owner-roles": {
    id: "owner-roles",
    src: ownerRoles,
    w: 640,
    h: 1149,
    alt: "Экран Роли с поиском пользователя по username или Telegram ID и списками владельцев и админов",
    caption: "Экран «Роли»: поиск и назначение команды",
  },
  "economy-withdraw": {
    id: "economy-withdraw",
    src: economyWithdraw,
    w: 640,
    h: 404,
    alt: "Группа Вывод в кабинете владельца с минимальным выводом и лимитами",
    caption: "Кабинет, вкладка «Экономика»: группа «Вывод»",
  },
  "economy-miner": {
    id: "economy-miner",
    src: economyMiner,
    w: 640,
    h: 1021,
    alt: "Группа Майнер в кабинете владельца со скоростью добычи, длительностью цикла и потолками статов",
    caption: "Кабинет, вкладка «Экономика»: группа «Майнер»",
  },
  "economy-upgrade": {
    id: "economy-upgrade",
    src: economyUpgrade,
    w: 640,
    h: 1175,
    alt: "Группа Усиление в кабинете владельца с ценой попытки, шансом успеха и весами статов",
    caption: "Кабинет, вкладка «Экономика»: группа «Усиление»",
  },
  "economy-rewards": {
    id: "economy-rewards",
    src: economyRewards,
    w: 640,
    h: 249,
    alt: "Группа Ежедневная награда в кабинете владельца",
    caption: "Кабинет, вкладка «Экономика»: «Ежедневная награда»",
  },
  "economy-tasks": {
    id: "economy-tasks",
    src: economyTasks,
    w: 640,
    h: 640,
    alt: "Группы Задания и Честность в кабинете владельца с комиссией платформы и тарифом заданий",
    caption: "Кабинет, вкладка «Экономика»: «Задания» и «Честность»",
  },
  "economy-ads": {
    id: "economy-ads",
    src: economyAds,
    w: 640,
    h: 249,
    alt: "Группа Реклама в городе в кабинете владельца с ценами за строку, баннер и неон",
    caption: "Кабинет, вкладка «Экономика»: «Реклама в городе»",
  },
  "economy-games": {
    id: "economy-games",
    src: economyGames,
    w: 640,
    h: 794,
    alt: "Группы Башня и Рейтинги в кабинете владельца с призами топов",
    caption: "Кабинет, вкладка «Экономика»: «Башня» и «Рейтинги»",
  },
  "economy-ton": {
    id: "economy-ton",
    src: economyTon,
    w: 640,
    h: 558,
    alt: "Группа TON в кабинете владельца с пополнением, выплатами и кошельком TON",
    caption: "Кабинет, вкладка «Экономика»: группа «TON»",
  },
};

/** Какой скриншот открывает соответствующую главу настроек. */
export const CHAPTER_SHOT: Partial<Record<string, GuideShotId>> = {
  limits: "economy-withdraw",
  miner: "economy-miner",
  upgrade: "economy-upgrade",
  rewards: "economy-rewards",
  tasks: "economy-tasks",
  ads: "economy-ads",
  games: "economy-games",
  wallets: "economy-ton",
};
