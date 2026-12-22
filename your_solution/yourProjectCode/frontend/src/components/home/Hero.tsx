import { ArrowUpRight, Play, Sparkle } from "lucide-react";
import { useEffect, useState } from "react";
import { catalog, getBundle, isFeasible } from "../../data/adapter";
import { trackDestination } from "../../data/replay";
import { usePlayback, usePrefersReducedMotion, useReplay } from "../../hooks";
import { useI18n } from "../../i18n";
import { links } from "../../router";
import { HeroCarousel } from "../HeroCarousel";
import { ReplayPanel } from "../replay/ReplayPanel";

/** The recorded run shown in the hero. Scenario 2 is the default; the full replay page offers all four. */
const HERO_SCENARIO = "s2";

export function Hero() {
  const { t } = useI18n();
  const reduced = usePrefersReducedMotion();
  const bundle = getBundle(HERO_SCENARIO) ?? catalog.bundles[0];
  const [state, retry] = useReplay(bundle);
  const total = state.status === "ready" ? state.replay.steps.length : 0;
  const playback = usePlayback(total, !reduced, bundle?.id ?? "");

  // Which destination the replay is working on right now (null while it works at scenario level).
  const step = state.status === "ready" ? state.replay.steps[Math.min(playback.index, total - 1)] : undefined;
  const target = bundle && step ? trackDestination(step.track, bundle.plan) : null;
  const planCode = bundle && isFeasible(bundle.plan) ? bundle.plan.destination : "ETH";
  const followed = target?.code ?? planCode;

  // A manual choice lasts until the replay moves on to another destination.
  const [manual, setManual] = useState<string | null>(null);
  useEffect(() => setManual(null), [followed]);
  const shown = manual ?? followed;

  let note: string | undefined;
  if (manual === null && bundle) {
    if (target?.alternative) note = t("arch.altNote");
    else if (shown === planCode) note = t("arch.planNote", { n: bundle.id.slice(1) });
  }

  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="tq-wrap hero-grid">
        <div className="hero-copy">
          <p className="eyebrow eyebrow-star">
            <Sparkle size={16} fill="currentColor" aria-hidden="true" /> {t("hero.eyebrow")}
          </p>
          <h1 id="hero-title" className="tq-title hero-title">
            <span className="hero-title-line">{t("hero.line1")}</span>
            <em>{t("hero.line2")}</em>
          </h1>
          <p className="hero-sub">{t("hero.sub")}</p>
          <div className="hero-actions">
            <a className="btn btn-primary btn-hero" href={links.scenarios}>
              {t("hero.cta")} <ArrowUpRight size={18} aria-hidden="true" className="flip" />
            </a>
            <a className="watch-link" href={links.replay(bundle?.id ?? HERO_SCENARIO)}>
              <Play size={16} fill="currentColor" aria-hidden="true" />
              <span className="sr-only">{t("hero.watchSr", { n: bundle?.id.slice(1) ?? "" })}</span>
              {t("hero.watch")}
            </a>
          </div>
        </div>

        <div className="hero-visual">
          <HeroCarousel code={shown} onSelect={setManual} note={note} />
          <ReplayPanel bundle={bundle} state={state} playback={playback} onRetry={retry} />
        </div>
      </div>
    </section>
  );
}
