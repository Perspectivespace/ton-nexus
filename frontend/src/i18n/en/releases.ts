import type { releases as ru } from "../ru/releases";

export const releases: Record<keyof typeof ru, string> = {
  "releases.title": "What's new",
  "releases.heading": "What's new · release {n} · {date}",
  "releases.close": "Got it",
  "releases.historyTitle": "Update history",
  "releases.historySub": "What changed in the app",
  "releases.historyEmpty": "No update notes yet.",
  "releases.item": "Release {n} · {date}",
};
