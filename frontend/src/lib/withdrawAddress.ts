/** Тот же формат, что проверяет сервер при свободном вводе адреса */
export const TON_ADDR = /^(UQ|EQ)[A-Za-z0-9_-]{46}$/;

export type AddressProblem = "loading" | "linkFirst" | "enter" | "format";

/**
 * Адрес вывода в форме. `lock` — владелец включил «только на привязанный кошелёк»: адрес не вводится,
 * берётся привязанный (сервер всё равно сверяет). Выключено — поле свободное, по умолчанию в нём привязанный адрес.
 * `typed` — то, что игрок успел набрать (null — не трогал); `walletLoaded` — ответ про привязку уже пришёл.
 */
export function withdrawAddress(o: { lock: boolean; linked: string; typed: string | null; walletLoaded: boolean }): {
  addr: string;
  problem: AddressProblem | null;
} {
  if (o.lock) {
    if (!o.walletLoaded) return { addr: "", problem: "loading" };
    return o.linked ? { addr: o.linked, problem: null } : { addr: "", problem: "linkFirst" };
  }
  const addr = (o.typed ?? o.linked).trim();
  if (!addr) return { addr, problem: "enter" };
  return { addr, problem: TON_ADDR.test(addr) ? null : "format" };
}
