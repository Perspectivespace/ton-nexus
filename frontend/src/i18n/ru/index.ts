import { common } from "./common";
import { ach } from "./ach";
import { ads } from "./ads";
import { arena } from "./arena";
import { city } from "./city";
import { daily } from "./daily";
import { friend } from "./friend";
import { games } from "./games";
import { help } from "./help";
import { home } from "./home";
import { inbox } from "./inbox";
import { miner } from "./miner";
import { onboarding } from "./onboarding";
import { pause } from "./pause";
import { partner } from "./partner";
import { promo } from "./promo";
import { proof } from "./proof";
import { ratings } from "./ratings";
import { referrals } from "./referrals";
import { releases } from "./releases";
import { reactor } from "./reactor";
import { task } from "./task";
import { support } from "./support";
import { tasks } from "./tasks";
import { tower } from "./tower";
import { upgrade } from "./upgrade";
import { wallet } from "./wallet";
import { wheel } from "./wheel";

/** Русский словарь — эталон набора ключей; английский обязан повторять его целиком (i18n.test.ts) */
export const ru = {
  ...common,
  ...ach,
  ...ads,
  ...arena,
  ...city,
  ...daily,
  ...friend,
  ...games,
  ...help,
  ...home,
  ...inbox,
  ...miner,
  ...onboarding,
  ...pause,
  ...partner,
  ...promo,
  ...proof,
  ...ratings,
  ...referrals,
  ...releases,
  ...reactor,
  ...task,
  ...support,
  ...tasks,
  ...tower,
  ...upgrade,
  ...wallet,
  ...wheel,
};
