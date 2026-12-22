import type { ReplayState } from "../../hooks";
import { useI18n } from "../../i18n";

interface Props {
  state: ReplayState;
  onRetry: () => void;
  children: (replay: Extract<ReplayState, { status: "ready" }>["replay"]) => React.ReactNode;
  compact?: boolean;
}

/** Shared loading, error and "no recording" states for anything that shows a replay. */
export function ReplayLoader({ state, onRetry, children, compact = false }: Props) {
  const { t } = useI18n();
  if (state.status === "ready") return <>{children(state.replay)}</>;
  return (
    <div className={`replay-state${compact ? " replay-state-compact" : ""}`} role={state.status === "error" ? "alert" : "status"}>
      {state.status === "loading" && (
        <>
          <span className="spinner" aria-hidden="true" />
          <p>{t("rp.loading")}</p>
        </>
      )}
      {state.status === "error" && (
        <>
          <p>
            <strong>{t("rp.error")}</strong>
          </p>
          <p className="muted">{state.message}</p>
          <button type="button" className="btn btn-ghost btn-small" onClick={onRetry}>
            {t("rp.retry")}
          </button>
        </>
      )}
      {state.status === "unavailable" && (
        <p>{t("rp.unavailable")}</p>
      )}
    </div>
  );
}
