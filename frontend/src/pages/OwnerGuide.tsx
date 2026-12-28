import { lazy, Suspense, useCallback, useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useMe, useOnboardingSave } from "@/api/hooks";
import { IconAlert, IconBolt, IconCheck, IconChevron, IconCoins, IconGamepad, IconGift, IconLevel, IconOut, IconReactor, IconRules, IconTasks, IconUp, IconWallet } from "@/components/icons";
import { OwnerShell } from "@/components/owner/OwnerShell";
import { Button, ErrorPanel, List, ListRow, LoadingPanel, Panel, SectionLabel, Tag } from "@/components/ui";
import { haptic } from "@/lib/haptics";
import { fillGuide, guideVars, type GuideFacts } from "@/lib/ownerGuide";
import { CHAPTERS, parseGuideHash, type GuideBlock } from "@/lib/ownerGuideContent";
import { guideCardId, SETTINGS_CHAPTERS, type SettingGuide } from "@/lib/ownerGuideSettings";
import { GUIDE_SHOTS, type GuideShot } from "@/lib/ownerGuideShots";
import { hasGuideAnchor, markOwnerTourDone, ownerTourDecision, ownerTourLocalDone } from "@/lib/ownerTour";
import "@/styles/help.css";
import "@/styles/owner-guide.css";

const OwnerTour = lazy(() => import("@/components/owner/OwnerTour").then((m) => ({ default: m.OwnerTour })));

/**
 * «Гид владельца» (/owner-guide): настройки и механики для владельца и админов, только русский.
 * Каркас (оглавление, главы-аккордеон), «С чего начать», главы с описанием настроек владельца,
 * «Деньги проекта», «Касса».
 * Цифры в тексте берутся из текущих настроек через GET /api/v1/owner-guide.
 */

function useGuideFacts(enabled: boolean) {
  return useQuery({
    queryKey: ["owner-guide"],
    queryFn: () => api<GuideFacts>("/api/v1/owner-guide"),
    enabled,
    retry: false,
    staleTime: 15_000,
  });
}

const ICON: Record<string, ReactNode> = {
  start: <IconRules size={20} />,
  limits: <IconOut size={20} />,
  miner: <IconReactor size={20} />,
  upgrade: <IconUp size={20} />,
  rewards: <IconGift size={20} />,
  tasks: <IconTasks size={20} />,
  ads: <IconBolt size={20} />,
  games: <IconGamepad size={20} />,
  levels: <IconLevel size={20} />,
  wallets: <IconWallet size={20} />,
  money: <IconCoins size={20} />,
  kassa: <IconOut size={20} />,
};


function ShotFigure({ shot, onZoom }: { shot: GuideShot; onZoom?: (shot: GuideShot) => void }) {
  return (
    <figure className="og-shot" data-shot={shot.id}>
      <button
        type="button"
        className="og-shot-btn"
        aria-label={`Увеличить скриншот: ${shot.caption}`}
        onClick={() => {
          haptic.tap();
          onZoom?.(shot);
        }}
      >
        <img
          src={shot.src}
          alt={shot.alt}
          width={shot.w}
          height={shot.h}
          loading="lazy"
          decoding="async"
          className="og-shot-img"
        />
      </button>
      <figcaption className="og-shot-cap">
        <span className="og-shot-txt">{shot.caption}</span>
        <span className="og-shot-zoom" aria-hidden>Увеличить</span>
      </figcaption>
    </figure>
  );
}

function ShotLightbox({ shot, onClose }: { shot: GuideShot; onClose: () => void }) {
  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  const node = (
    <div
      className="og-lb"
      role="dialog"
      aria-modal="true"
      aria-label={shot.caption}
      onClick={onClose}
    >
      <div className="og-lb-box" onClick={(e) => e.stopPropagation()}>
        <div className="og-lb-bar">
          <p className="og-lb-cap">{shot.caption}</p>
          <button
            type="button"
            className="og-lb-close"
            aria-label="Закрыть просмотр"
            onClick={() => {
              haptic.tap();
              onClose();
            }}
          >
            Закрыть
          </button>
        </div>
        <div className="og-lb-scroll">
          <img
            src={shot.src}
            alt={shot.alt}
            width={shot.w}
            height={shot.h}
            className="og-lb-img"
          />
        </div>
      </div>
    </div>
  );
  return typeof document !== "undefined" ? createPortal(node, document.body) : node;
}

function SettingCard({ item, settings, highlighted }: { item: SettingGuide; settings: Record<string, unknown> | undefined; highlighted?: boolean }) {
  const rows = settings ? item.values(settings) : item.values({});
  return (
    <section id={guideCardId(item.key)} className={highlighted ? "og-set og-set-hit" : "og-set"} data-setting={item.key} aria-label={item.title}>
      <div className="og-set-hd">
        <h3 className="og-set-ttl">{item.title}</h3>
        {item.off && <Tag tone="amber">пока не работает</Tag>}
      </div>
      <p className="og-set-where">{item.where}</p>
      {item.off && <p className="og-set-off">{item.off}</p>}
      <div className="og-set-now">
        <p className="og-set-k">Сейчас</p>
        <dl className="og-set-vals">
          {rows.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </div>
      <p className="og-set-p"><span className="og-set-l">Что делает. </span>{item.does}</p>
      {item.fields && (
        <dl className="og-set-fields">
          {item.fields.map((f) => (
            <div key={f.label}>
              <dt>{f.label}{f.off && <Tag tone="amber">пока не работает</Tag>}</dt>
              <dd>{f.text}</dd>
            </div>
          ))}
        </dl>
      )}
      {item.up && <p className="og-set-p"><span className="og-set-l">{item.upLabel ?? "Если увеличить"}. </span>{item.up}</p>}
      {item.down && <p className="og-set-p"><span className="og-set-l">{item.downLabel ?? "Если уменьшить"}. </span>{item.down}</p>}
      {item.risk && <p className="hp-note warn"><IconAlert size={16} /><span><b>Важно. </b>{item.risk}</span></p>}
      {item.partial && (
        <div className="og-off">
          <Tag tone="amber">пока не работает</Tag>
          <p className="hp-tx">{item.partial}</p>
        </div>
      )}
    </section>
  );
}

function Blocks({ blocks, vars, onJump, settings, highlightedCard, onZoom }: {
  blocks: GuideBlock[]; vars: Record<string, string>; onJump: (id: string) => void; settings?: Record<string, unknown>; highlightedCard?: string | null; onZoom?: (shot: GuideShot) => void;
}) {
  const f = (s: string) => fillGuide(s, vars);
  return (
    <>
      {blocks.map((b, i) => {
        switch (b.t) {
          case "lead":
            return <p key={i} className="hp-lead">{f(b.text)}</p>;
          case "head":
            return <p key={i} className="hp-head">{b.text}</p>;
          case "steps":
            return (
              <ol key={i} className="hp-steps">
                {b.items.map((s, k) => (
                  <li key={k}>
                    <span className="n" aria-hidden>{String(k + 1).padStart(2, "0")}</span>
                    <span className="tx">{f(s)}</span>
                  </li>
                ))}
              </ol>
            );
          case "dots":
            return (
              <ul key={i} className="hp-dots">
                {b.items.map((s, k) => <li key={k}>{f(s)}</li>)}
              </ul>
            );
          case "kv":
            return (
              <dl key={i} className="hp-kv og-kv">
                {b.rows.map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{f(v)}</dd>
                  </div>
                ))}
              </dl>
            );
          case "note":
            return <p key={i} className={b.warn ? "hp-note warn" : "hp-note"}>{f(b.text)}</p>;
          case "off":
            return (
              <div key={i} className="og-off">
                <Tag tone="amber">пока не работает</Tag>
                <p className="hp-tx">{f(b.text)}</p>
              </div>
            );
          case "link":
            return b.href.startsWith("/") ? (
              <Link key={i} className="og-link" to={b.href} onClick={() => haptic.tap()}>
                <span className="main">
                  <span className="ttl">{b.label}</span>
                  <span className="sub">{b.sub}</span>
                </span>
                <IconChevron size={18} className="chev" />
              </Link>
            ) : (
              <a key={i} className="og-link" href={b.href} target="_blank" rel="noopener noreferrer">
                <span className="main">
                  <span className="ttl">{b.label}</span>
                  <span className="sub">{b.sub}</span>
                </span>
                <IconChevron size={18} className="chev" />
              </a>
            );
          case "shot": {
            const shot = GUIDE_SHOTS[b.id];
            return shot ? <ShotFigure key={i} shot={shot} onZoom={onZoom} /> : null;
          }
          case "settings": {
            const ch = SETTINGS_CHAPTERS.find((c) => c.id === b.chapter);
            if (!ch) return null;
            return (
              <div key={i} className="og-sets">
                <p className="hp-lead">{ch.lead}</p>
                {ch.items.map((it) => <SettingCard key={it.key} item={it} settings={settings} highlighted={highlightedCard === it.key} />)}
              </div>
            );
          }
          case "toc":
            return (
              <List key={i}>
                {b.items.map((x) => (
                  <ListRow key={x.id} title={x.title} sub={x.sub} chevron onClick={() => onJump(x.id)} />
                ))}
              </List>
            );
        }
      })}
    </>
  );
}

function Chapter({ id, icon, title, sub, open, onToggle, children }: {
  id: string; icon: ReactNode; title: string; sub: string; open: boolean; onToggle: () => void; children: ReactNode;
}) {
  const uid = useId();
  return (
    <Panel cut="s" lift={false} className={open ? "hp-acc on" : "hp-acc"} data-sec={id} id={`og-${id}`}>
      <h2 className="hp-acc-h">
        <button
          type="button"
          className="hp-acc-hd"
          id={`${uid}-h`}
          aria-expanded={open}
          aria-controls={`${uid}-b`}
          onClick={() => {
            haptic.tap();
            onToggle();
          }}
        >
          <span className="ic" aria-hidden>{icon}</span>
          <span className="main">
            <span className="ttl">{title}</span>
            <span className="sub">{sub}</span>
          </span>
          <IconChevron size={18} className="chev" />
        </button>
      </h2>
      <div className="hp-acc-bd" id={`${uid}-b`} role="region" aria-labelledby={`${uid}-h`} hidden={!open}>
        {children}
      </div>
    </Panel>
  );
}

export function OwnerGuideView({ allowed, loading, facts, factsFailed, initialOpen = null, highlightedCard = null, back = "/wallet", onReplayTour }: {
  allowed: boolean;
  loading: boolean;
  facts?: GuideFacts;
  factsFailed?: boolean;
  initialOpen?: string | null;
  highlightedCard?: string | null;
  back?: string;
  onReplayTour?: () => void;
}) {
  const [open, setOpen] = useState<string | null>(initialOpen);
  const [zoom, setZoom] = useState<GuideShot | null>(null);
  useEffect(() => {
    if (initialOpen) setOpen(initialOpen);
  }, [initialOpen]);
  const vars = useMemo(() => guideVars(facts), [facts]);
  const jump = (id: string) => {
    setOpen(id);
    window.setTimeout(() => document.getElementById(`og-${id}`)?.scrollIntoView({ block: "start", behavior: "smooth" }), 60);
  };

  if (loading) return <LoadingPanel label="Проверка доступа…" />;
  if (!allowed) {
    return (
      <OwnerShell eyebrow="Управление" title="Нет доступа" back="/wallet">
        <ErrorPanel message="Гид доступен только владельцу и админам." />
      </OwnerShell>
    );
  }

  const toc = CHAPTERS.map((c) => ({ id: c.id, title: c.title, sub: c.sub }));

  return (
    <OwnerShell eyebrow="Управление" title="Гид владельца" back={back}>
      <Panel cut="s" lift={false} className="og-intro">
        <p className="hp-lead">Настройки и механики приложения: что где лежит, кто что может и на что влияет каждая настройка.</p>
        <p className="hp-tx sm">Цифры в тексте берутся из текущих настроек владельца.</p>
        {factsFailed && (
          <p className="hp-note warn">
            <IconAlert size={16} />
            <span>Настройки сейчас не загрузились, поэтому вместо цифр стоит «…». Откройте гид ещё раз.</span>
          </p>
        )}
        {onReplayTour && (
          <Button kind="ghost" onClick={onReplayTour}>
            Пройти экскурсию заново
          </Button>
        )}
      </Panel>

      <section className="space-y-2" aria-label="Оглавление">
        <SectionLabel>Оглавление</SectionLabel>
        <Blocks blocks={[{ t: "toc", items: toc }]} vars={vars} onJump={jump} />
      </section>

      <div className="hp-accs og-accs">
        {CHAPTERS.map((c) => (
          <Chapter
            key={c.id}
            id={c.id}
            icon={ICON[c.id] ?? <IconCheck size={20} />}
            title={c.title}
            sub={c.sub}
            open={open === c.id}
            onToggle={() => setOpen((cur) => (cur === c.id ? null : c.id))}
          >
            <Blocks blocks={c.blocks} vars={vars} onJump={jump} settings={facts?.settings} highlightedCard={highlightedCard} onZoom={setZoom} />
          </Chapter>
        ))}
      </div>
      {zoom && <ShotLightbox shot={zoom} onClose={() => setZoom(null)} />}
    </OwnerShell>
  );
}

export function OwnerGuide() {
  const { data: me, isLoading, isError: meFailed } = useMe();
  const allowed = !!(me?.is_owner || me?.is_admin);
  const q = useGuideFacts(allowed);
  const save = useOnboardingSave();
  const loc = useLocation();
  const { chapterId, cardKey } = useMemo(() => parseGuideHash(loc.hash), [loc.hash]);
  const [hit, setHit] = useState<string | null>(cardKey);
  const rawBack = (loc.state as { back?: unknown } | null)?.back;
  const back = typeof rawBack === "string" && rawBack.startsWith("/") ? rawBack : "/wallet";
  const [replay, setReplay] = useState(false);
  const [tourClosed, setTourClosed] = useState(false);
  const hashAnchor = hasGuideAnchor(loc.hash);
  const decision = ownerTourDecision({
    allowed,
    loading: isLoading,
    meFailed,
    serverDone: me?.onboarding?.owner_tour_done,
    localDone: ownerTourLocalDone(),
    hashAnchor,
    replay,
  });
  const showTour = !tourClosed && decision === "show";
  const variant = me?.is_owner ? "owner" : "admin";

  useEffect(() => {
    if (decision === "resync" && !save.isPending) save.mutate({ owner_tour_done: true });
    // save.mutate стабилен; следим только за решением, как в Layout для знакомства игрока
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [decision]);

  const finishTour = useCallback(() => {
    markOwnerTourDone();
    setTourClosed(true);
    setReplay(false);
    save.mutate({ owner_tour_done: true });
  }, [save]);

  const replayTour = useCallback(() => {
    setTourClosed(false);
    setReplay(true);
  }, []);

  useEffect(() => {
    if (!allowed || isLoading) return;
    if (cardKey) {
      setHit(cardKey);
      const scrollTimer = window.setTimeout(() => {
        document.getElementById(guideCardId(cardKey))?.scrollIntoView({ block: "start", behavior: "smooth" });
      }, 90);
      const clearTimer = window.setTimeout(() => setHit(null), 2400);
      return () => {
        window.clearTimeout(scrollTimer);
        window.clearTimeout(clearTimer);
      };
    }
    setHit(null);
    if (chapterId) {
      const scrollTimer = window.setTimeout(() => {
        document.getElementById(`og-${chapterId}`)?.scrollIntoView({ block: "start", behavior: "smooth" });
      }, 90);
      return () => window.clearTimeout(scrollTimer);
    }
  }, [allowed, isLoading, chapterId, cardKey]);

  return (
    <>
      <OwnerGuideView
        allowed={allowed}
        loading={isLoading}
        facts={q.data}
        factsFailed={allowed && q.isError}
        initialOpen={chapterId}
        highlightedCard={hit}
        back={back}
        onReplayTour={allowed ? replayTour : undefined}
      />
      {showTour && (
        <Suspense fallback={null}>
          <OwnerTour variant={variant} facts={q.data} onDone={finishTour} />
        </Suspense>
      )}
    </>
  );
}
