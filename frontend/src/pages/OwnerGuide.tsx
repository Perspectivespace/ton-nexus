import { useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useMe } from "@/api/hooks";
import { IconAlert, IconCheck, IconChevron, IconCoins, IconOut, IconRules } from "@/components/icons";
import { OwnerShell } from "@/components/owner/OwnerShell";
import { ErrorPanel, List, ListRow, LoadingPanel, Panel, SectionLabel, Tag } from "@/components/ui";
import { haptic } from "@/lib/haptics";
import { fillGuide, guideVars, type GuideFacts } from "@/lib/ownerGuide";
import { CHAPTERS, SOON, type GuideBlock } from "@/lib/ownerGuideContent";
import "@/styles/help.css";
import "@/styles/owner-guide.css";

/**
 * «Гид владельца» (/owner-guide): настройки и механики для владельца и админов, только русский.
 * PR 1: каркас (оглавление, главы-аккордеон) и главы «С чего начать», «Деньги проекта», «Касса».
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
  money: <IconCoins size={20} />,
  kassa: <IconOut size={20} />,
};

function Blocks({ blocks, vars, onJump }: { blocks: GuideBlock[]; vars: Record<string, string>; onJump: (id: string) => void }) {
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
            return (
              <a key={i} className="og-link" href={b.href} target="_blank" rel="noopener noreferrer">
                <span className="main">
                  <span className="ttl">{b.label}</span>
                  <span className="sub">{b.sub}</span>
                </span>
                <IconChevron size={18} className="chev" />
              </a>
            );
          case "toc":
            return (
              <List key={i}>
                {b.items.map((x) => (
                  <ListRow
                    key={x.id}
                    title={x.title}
                    sub={x.sub}
                    chevron={!x.soon}
                    trailing={x.soon ? <Tag tone="neutral">скоро</Tag> : undefined}
                    onClick={x.soon ? undefined : () => onJump(x.id)}
                  />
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

export function OwnerGuideView({ allowed, loading, facts, factsFailed, initialOpen = null }: {
  allowed: boolean;
  loading: boolean;
  facts?: GuideFacts;
  factsFailed?: boolean;
  initialOpen?: string | null;
}) {
  const [open, setOpen] = useState<string | null>(initialOpen);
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

  const toc = [
    ...CHAPTERS.map((c) => ({ id: c.id, title: c.title, sub: c.sub })),
    ...SOON.map((c) => ({ ...c, soon: true })),
  ];

  return (
    <OwnerShell eyebrow="Управление" title="Гид владельца" back="/wallet">
      <Panel cut="s" lift={false} className="og-intro">
        <p className="hp-lead">Настройки и механики приложения: что где лежит, кто что может и на что влияет каждая настройка.</p>
        <p className="hp-tx sm">Цифры в тексте берутся из текущих настроек владельца.</p>
        {factsFailed && (
          <p className="hp-note warn">
            <IconAlert size={16} />
            <span>Настройки сейчас не загрузились, поэтому вместо цифр стоит «…». Откройте гид ещё раз.</span>
          </p>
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
            <Blocks blocks={c.blocks} vars={vars} onJump={jump} />
          </Chapter>
        ))}
      </div>
    </OwnerShell>
  );
}

export function OwnerGuide() {
  const { data: me, isLoading } = useMe();
  const allowed = !!(me?.is_owner || me?.is_admin);
  const q = useGuideFacts(allowed);
  const loc = useLocation();
  const hash = loc.hash.replace(/^#/, "");
  const initial = CHAPTERS.some((c) => c.id === hash) ? hash : null;
  useEffect(() => {
    if (initial) window.setTimeout(() => document.getElementById(`og-${initial}`)?.scrollIntoView({ block: "start" }), 100);
  }, [initial]);
  return (
    <OwnerGuideView
      allowed={allowed}
      loading={isLoading}
      facts={q.data}
      factsFailed={allowed && q.isError}
      initialOpen={initial}
    />
  );
}
