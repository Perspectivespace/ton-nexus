import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { haptic } from "@/lib/haptics";
import { fillGuide, guideVars, type GuideFacts } from "@/lib/ownerGuide";
import { GUIDE_SHOTS, type GuideShotId } from "@/lib/ownerGuideShots";
import "@/styles/owner-tour.css";

export type OwnerTourVariant = "owner" | "admin";

type Slide = { title: string; text: string; shot: GuideShotId };

/** Четыре экрана владельца: гид, настройки, Касса, роли и где открыть снова. */
function ownerSlides(vars: Record<string, string>): Slide[] {
  const f = (s: string) => fillGuide(s, vars);
  return [
    {
      title: "Гид и живые цифры",
      text: f("Этот гид объясняет настройки и механики. Цифры в тексте берутся из текущих настроек: минимальный вывод {w.min} TON, скорость майнера {miner.rate} TON в час. Если настройки не загрузились, на месте числа стоит «…»."),
      shot: "profile-control",
    },
    {
      title: "Настройки и гид",
      text: "Все параметры игры меняются в «Кабинет владельца», вкладка «Экономика». На карточке настройки есть ссылка «Подробнее в гиде»: она открывает нужную карточку, прокручивает к ней и на короткое время выделяет рамкой.",
      shot: "economy-miner",
    },
    {
      title: "Касса и вывод",
      text: f("Заявки на вывод проверяют в Кассе. Сейчас минимум {w.min} TON, больше всего за одну заявку {w.eff}, пауза между заявками {w.cooldown}. Крупные заявки {w.review} помечены для ручной проверки. Порог и лимиты меняет владелец."),
      shot: "economy-withdraw",
    },
    {
      title: "Роли и Управление",
      text: "Инструменты команды лежат в Профиле, раздел «Управление». Админов назначает владелец на экране «Роли». Гид снова открывается из «Управление», строка «Гид владельца». Экскурсию можно пройти заново кнопкой под вступлением в гиде.",
      shot: "owner-roles",
    },
  ];
}

/**
 * Четыре экрана админа: его реальные задачи.
 * По коду админ видит Модерацию, Кассу, создание «Перехода» и гид.
 * Кабинет, экономика, роли, «Кампания» и «Партнёрская услуга» админу закрыты.
 */
function adminSlides(vars: Record<string, string>): Slide[] {
  const f = (s: string) => fillGuide(s, vars);
  return [
    {
      title: "Гид для админа",
      text: f("Гид открыт владельцу и админам. Цифры берутся из текущих настроек владельца: минимальный вывод {w.min} TON. Менять экономику админ не может: кабинет владельца админу не открывается."),
      shot: "profile-control",
    },
    {
      title: "Сдачи и задания",
      text: "В «Модерации» проверяйте сдачи игроков и задания, которые ждут публикации. «Новое задание» админ может сразу выложить в ленту или сохранить черновиком. Админ создаёт и правит «Переход». «Кампанию» и «Партнёрскую услугу» создаёт и меняет только владелец.",
      shot: "economy-tasks",
    },
    {
      title: "Касса: выплаты",
      text: f("Касса открыта админу: можно выплатить заявку на вывод. Сейчас минимум {w.min} TON, больше всего за одну заявку {w.eff}, крупные {w.review}. Зачислять пополнения и призы Башни может только владелец. Лимиты вывода админ не меняет."),
      shot: "economy-withdraw",
    },
    {
      title: "Что есть в Управлении",
      text: "В «Управлении» у админа строки «Модерация», «Касса», «Новое задание» и «Гид владельца». Экраны «Кабинет владельца» и «Роли» админу закрыты. Экскурсию можно пройти заново кнопкой под вступлением в гиде.",
      shot: "profile-control",
    },
  ];
}

export function ownerTourSlides(variant: OwnerTourVariant, facts?: GuideFacts | null): Slide[] {
  const vars = guideVars(facts);
  return variant === "admin" ? adminSlides(vars) : ownerSlides(vars);
}

/**
 * Экскурсия при первом открытии /owner-guide: четыре экрана, свайп, точки,
 * «Пропустить», «Далее», «Готово», закрытие по Escape. Только русский.
 */
export function OwnerTour({
  variant,
  facts,
  onDone,
}: {
  variant: OwnerTourVariant;
  facts?: GuideFacts | null;
  onDone: () => void;
}) {
  const slides = ownerTourSlides(variant, facts);
  const [i, setI] = useState(0);
  const startX = useRef<number | null>(null);
  const last = i === slides.length - 1;
  const label = variant === "admin" ? "Экскурсия гида для админа" : "Экскурсия гида владельца";

  const close = () => onDone();
  const go = (n: number) => {
    const k = Math.max(0, Math.min(slides.length - 1, n));
    if (k !== i) haptic.select();
    setI(k);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [onDone]);

  return (
    <div
      className="ot"
      role="dialog"
      aria-modal="true"
      aria-label={label}
      data-variant={variant}
      onPointerDown={(e) => (startX.current = e.clientX)}
      onPointerUp={(e) => {
        if (startX.current == null) return;
        const dx = e.clientX - startX.current;
        startX.current = null;
        if (Math.abs(dx) > 48) go(i + (dx < 0 ? 1 : -1));
      }}
    >
      <div className="ot-top">
        <span className="ot-step">
          {i + 1} / {slides.length}
        </span>
        <Button kind="ghost" onClick={close}>
          Пропустить
        </Button>
      </div>
      <div className="ot-view">
        <div className="ot-track" style={{ transform: `translate3d(${-i * 100}%, 0, 0)` }}>
          {slides.map((s, k) => {
            const shot = GUIDE_SHOTS[s.shot];
            return (
              <section key={s.title} className="ot-slide" aria-hidden={k !== i}>
                <div className="ot-art">
                  <img
                    className="ot-shot"
                    src={shot.src}
                    alt={shot.alt}
                    width={shot.w}
                    height={shot.h}
                    draggable={false}
                  />
                </div>
                <h2 className="ot-title">{s.title}</h2>
                <p className="ot-text">{s.text}</p>
              </section>
            );
          })}
        </div>
      </div>
      <div className="ot-foot">
        <div className="ot-dots" role="tablist" aria-label="Экраны экскурсии">
          {slides.map((s, k) => (
            <button
              key={s.title}
              type="button"
              role="tab"
              aria-selected={k === i}
              aria-label={`Экран ${k + 1}`}
              className={k === i ? "on" : ""}
              onClick={() => go(k)}
            />
          ))}
        </div>
        <Button kind="primary" size="lg" block onClick={() => (last ? close() : go(i + 1))}>
          {last ? "Готово" : "Далее"}
        </Button>
      </div>
    </div>
  );
}
