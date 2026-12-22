import { Pause, Play } from "lucide-react";
import type { ScenarioBundle } from "../../data/adapter";
import type { Replay } from "../../data/replay";
import { shortStepLabel } from "../../data/replay";
import type { Playback, ReplayState } from "../../hooks";
import { useI18n } from "../../i18n";
import { ACTION_ICON } from "./icons";

interface Props {
  bundle: ScenarioBundle | undefined;
  state: ReplayState;
  playback: Playback;
  onRetry: () => void;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** Index of the first of three consecutive steps to show so the current one is always visible. */
export function windowStart(index: number, total: number): number {
  if (total <= 3) return 0;
  return Math.min(Math.max(index - 1, 0), total - 3);
}

/**
 * Compact dark-glass replay shown over the hero. It plays a real recorded run, shows only
 * actual events, and leaves explanations, scenario choice and advanced controls to the full replay page.
 */
export function ReplayPanel({ bundle, state, playback, onRetry }: Props) {
  const { t } = useI18n();
  return (
    <aside className="tq-glass replay-mini" aria-label={t("mini.title")}>
      {state.status === "ready" ? (
        <Ready replay={state.replay} playback={playback} />
      ) : (
        <div className="replay-mini-state" role={state.status === "error" ? "alert" : "status"}>
          <p className="replay-mini-title">{t("mini.title")}</p>
          {state.status === "loading" && <p>{t("mini.loading")}</p>}
          {state.status === "unavailable" && <p>{t("mini.unavailable")}</p>}
          {state.status === "error" && (
            <>
              <p>{t("mini.error")}</p>
              <button type="button" className="replay-mini-retry" onClick={onRetry}>
                {t("mini.retry")}
              </button>
            </>
          )}
        </div>
      )}
      <span className="sr-only">{t("mini.scenarioSr", { n: bundle?.id.slice(1) ?? "" })}</span>
    </aside>
  );
}

function Ready({ replay, playback }: { replay: Replay; playback: Playback }) {
  const { t } = useI18n();
  const total = replay.steps.length;
  if (total === 0) return <p className="replay-mini-state">{t("mini.empty")}</p>;
  const index = Math.min(playback.index, total - 1);
  const start = windowStart(index, total);
  const visible = replay.steps.slice(start, start + 3);
  const current = replay.steps[index];
  const percent = total > 1 ? (index / (total - 1)) * 100 : 100;

  return (
    <>
      <header className="replay-mini-head">
        <h2 className="replay-mini-title">{t("mini.title")}</h2>
        <span className="replay-mini-count" aria-hidden="true">
          <bdi dir="ltr">{pad(index + 1)} / {pad(total)}</bdi>
        </span>
      </header>

      <ol className="replay-mini-steps" aria-label={t("mini.steps")}>
        {visible.map((step) => {
          const Icon = ACTION_ICON[step.action];
          const isCurrent = step.index === current.index;
          const done = step.index < current.index;
          return (
            <li key={step.index} data-state={isCurrent ? "current" : done ? "done" : "next"} aria-current={isCurrent ? "step" : undefined}>
              <span className="replay-mini-dot" data-tone={step.action}>
                <Icon size={14} aria-hidden="true" />
              </span>
              <span className="replay-mini-label">{shortStepLabel(step)}</span>
            </li>
          );
        })}
      </ol>

      <div className="replay-mini-controls">
        <button type="button" className="replay-mini-play" onClick={playback.toggle} aria-label={playback.playing ? t("mini.pause") : playback.atEnd ? t("mini.again") : t("mini.play")}>
          {playback.playing ? <Pause size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}
        </button>
        <input
          className="replay-mini-scrub"
          type="range"
          min={1}
          max={total}
          step={1}
          value={index + 1}
          style={{ ["--p" as string]: `${percent}%` }}
          onChange={(event) => playback.seek(Number(event.target.value) - 1)}
          aria-label={t("mini.position")}
          aria-valuetext={t("mini.positionText", { i: index + 1, n: total, label: shortStepLabel(current) })}
        />
      </div>
    </>
  );
}
