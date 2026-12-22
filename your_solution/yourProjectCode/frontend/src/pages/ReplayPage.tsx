import { ArrowLeft, ArrowRight, Info } from "lucide-react";
import { useEffect, useRef } from "react";
import { AgentGraph } from "../components/replay/AgentGraph";
import { PlaybackControls } from "../components/replay/PlaybackControls";
import { ReplayLoader } from "../components/replay/ReplayLoader";
import { StepCard } from "../components/replay/StepCard";
import { ACTION_ICON, ACTION_TONE, AGENT_ICON } from "../components/replay/icons";
import { catalog, getBundle } from "../data/adapter";
import { explainStep, type ExplainContext } from "../data/explain";
import { trackLabel, type Replay } from "../data/replay";
import { actionLabel, agentShort } from "../data/vocab";
import { world } from "../data/world";
import { usePlayback, usePrefersReducedMotion, useReplay } from "../hooks";
import { useI18n } from "../i18n";
import { links } from "../router";
import { NotFound } from "./NotFound";
import { scenarioFacts } from "../data/summary";

export function ReplayPage({ id }: { id: string }) {
  const { t } = useI18n();
  const bundle = getBundle(id);
  const [state, retry] = useReplay(bundle);
  const reduced = usePrefersReducedMotion();
  const total = state.status === "ready" ? state.replay.steps.length : 0;
  const playback = usePlayback(total, !reduced, id);

  if (!bundle) return <NotFound what={t("notFound.scenario", { id })} />;
  const facts = scenarioFacts(bundle);
  const context: ExplainContext = { plan: bundle.plan, scenario: bundle.scenario, world };

  const formatDuration = (seconds: number): string => (seconds < 90 ? t("rp.seconds", { n: Math.round(seconds) }) : t("rp.minutes", { n: Math.round(seconds / 60) }));

  return (
    <main id="main" tabIndex={-1} className="page">
      <div className="wrap">
        <a className="back" href={links.scenario(id)}>
          <ArrowLeft size={16} aria-hidden="true" className="flip" /> {t("rp.back", { n: id.slice(1) })}
        </a>
        <header className="page-head replay-head">
          <div>
            <p className="eyebrow">{t("rp.eyebrow")}</p>
            <h1 className="display page-title">{t("rp.title", { n: id.slice(1) })}</h1>
            <p className="page-story" lang={facts.translated ? "en" : "he"}>
              {facts.title}
            </p>
          </div>
          <div className="seg seg-light" role="group" aria-label={t("rp.pick")}>
            {catalog.bundles.map((b) => (
              <a key={b.id} href={links.replay(b.id)} aria-current={b.id === id ? "page" : undefined} className="seg-link">
                S{b.id.slice(1)}
              </a>
            ))}
          </div>
        </header>

        <p className="notice-soft">
          <Info size={16} aria-hidden="true" />
          {state.status === "ready" ? t("rp.note", { duration: formatDuration(state.replay.durationSeconds) }) : t("rp.noteShort")}
        </p>

        <ReplayLoader state={state} onRetry={retry}>
          {(replay) => <ReplayBody replay={replay} playback={playback} scenarioId={id} context={context} />}
        </ReplayLoader>
      </div>
    </main>
  );
}

function ReplayBody({ replay, playback, scenarioId, context }: { replay: Replay; playback: ReturnType<typeof usePlayback>; scenarioId: string; context: ExplainContext }) {
  const { t } = useI18n();
  const step = replay.steps[Math.min(playback.index, replay.steps.length - 1)];
  const listRef = useRef<HTMLOListElement>(null);
  const reduced = usePrefersReducedMotion();

  useEffect(() => {
    const list = listRef.current;
    const current = list?.querySelector<HTMLElement>('[aria-current="step"]');
    if (!list || !current) return;
    const top = current.offsetTop - list.clientHeight / 2 + current.clientHeight / 2;
    list.scrollTo({ top: Math.max(0, top), behavior: reduced ? "auto" : "smooth" });
  }, [playback.index, reduced]);

  if (!step) return <p className="muted">{t("rp.empty")}</p>;
  const lastTrackOfStep = (i: number) => (i === 0 ? null : replay.steps[i - 1].track);

  return (
    <div className="replay-layout">
      <div className="replay-stage">
        <AgentGraph step={step} />
        <PlaybackControls playback={playback} total={replay.steps.length} />
        <div aria-live={playback.playing ? "off" : "polite"} key={step.index}>
          <StepCard step={step} total={replay.steps.length} context={context} detailed />
        </div>
        {playback.atEnd && (
          <a className="btn btn-primary btn-small end-link" href={links.scenario(scenarioId)}>
            {t("rp.finalResult")} <ArrowRight size={16} aria-hidden="true" className="flip" />
          </a>
        )}
      </div>

      <section aria-labelledby="timeline-title" className="timeline-wrap">
        <h2 id="timeline-title" className="timeline-title">
          {t("rp.timeline")} <span>{t("rp.actions", { count: replay.steps.length })}</span>
        </h2>
        <ol className="timeline" ref={listRef}>
          {replay.steps.map((s, i) => {
            const AgentIcon = AGENT_ICON[s.agent];
            const ActionIcon = ACTION_ICON[s.action];
            const newTrack = s.track !== lastTrackOfStep(i);
            return (
              <li key={s.seq} data-tone={ACTION_TONE[s.action]} data-state={i < playback.index ? "past" : i === playback.index ? "now" : "future"}>
                {newTrack && <p className="timeline-track">{trackLabel(s.track)}</p>}
                <button type="button" onClick={() => playback.seek(i)} aria-current={i === playback.index ? "step" : undefined}>
                  <span className="timeline-dot">
                    <ActionIcon size={14} aria-hidden="true" />
                  </span>
                  <span className="timeline-text">
                    <b>
                      {agentShort(s.agent)} <AgentIcon size={13} aria-hidden="true" />
                      <span className="timeline-action">{actionLabel(s.action)}</span>
                    </b>
                    <span>{explainStep(s, context).what}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      </section>
    </div>
  );
}
