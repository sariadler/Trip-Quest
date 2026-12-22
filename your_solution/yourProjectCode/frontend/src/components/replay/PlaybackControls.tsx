import { ChevronLeft, ChevronRight, Pause, Play, RotateCcw } from "lucide-react";
import type { Playback } from "../../hooks";
import { useI18n } from "../../i18n";

interface Props {
  playback: Playback;
  total: number;
  compact?: boolean;
}

export function PlaybackControls({ playback, total, compact = false }: Props) {
  const { t } = useI18n();
  const percent = total > 0 ? ((playback.index + 1) / total) * 100 : 0;
  return (
    <div className={`controls${compact ? " controls-compact" : ""}`}>
      <div
        className="progress"
        role="progressbar"
        aria-label={t("ctl.progress")}
        aria-valuemin={1}
        aria-valuemax={total}
        aria-valuenow={playback.index + 1}
        aria-valuetext={t("ctl.progressText", { i: playback.index + 1, n: total })}
      >
        <span style={{ width: `${percent}%` }} />
      </div>
      <div className="controls-row">
        <div className="controls-buttons">
          <button type="button" className="icon-btn icon-btn-main" onClick={playback.toggle} aria-label={playback.playing ? t("ctl.pause") : playback.atEnd ? t("ctl.again") : t("ctl.play")}>
            {playback.playing ? <Pause size={18} /> : <Play size={18} />}
          </button>
          <button type="button" className="icon-btn" onClick={playback.prev} disabled={playback.index === 0} aria-label={t("ctl.prev")}>
            <ChevronLeft size={18} className="flip" />
          </button>
          <button type="button" className="icon-btn" onClick={playback.next} disabled={playback.atEnd} aria-label={t("ctl.next")}>
            <ChevronRight size={18} className="flip" />
          </button>
          <button type="button" className="icon-btn" onClick={playback.restart} aria-label={t("ctl.restart")}>
            <RotateCcw size={17} />
          </button>
        </div>
        <span className="controls-count" aria-hidden="true">
          {t("ctl.step", { i: playback.index + 1 })} <bdi dir="ltr">/ {total}</bdi>
        </span>
        {!compact && (
          <div className="speed" role="group" aria-label={t("ctl.speed")}>
            {[1, 2, 4].map((s) => (
              <button key={s} type="button" aria-pressed={playback.speed === s} onClick={() => playback.setSpeed(s)}>
                {s}×
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
