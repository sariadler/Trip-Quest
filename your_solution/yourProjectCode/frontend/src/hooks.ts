import { useCallback, useEffect, useRef, useState } from "react";
import { loadRecordedExecution, type ScenarioBundle } from "./data/adapter";
import { buildReplay, type Replay } from "./data/replay";

/** True when the visitor asked the OS for less motion. Re-evaluated live. */
export function usePrefersReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const onChange = () => setReduced(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

export type ReplayState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "unavailable" }
  | { status: "ready"; replay: Replay };

const replayCache = new Map<string, Replay>();

/** Loads the recorded run behind a scenario's submitted output and turns it into replay steps. */
export function useReplay(bundle: ScenarioBundle | undefined): [ReplayState, () => void] {
  const [state, setState] = useState<ReplayState>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!bundle) return;
    if (!bundle.recordedRun) {
      setState({ status: "unavailable" });
      return;
    }
    const key = `${bundle.recordedRun.runId}/${bundle.id}`;
    const cached = replayCache.get(key);
    if (cached) {
      setState({ status: "ready", replay: cached });
      return;
    }
    let cancelled = false;
    setState({ status: "loading" });
    loadRecordedExecution(bundle)
      .then((execution) => {
        const replay = buildReplay(execution);
        replayCache.set(key, replay);
        if (!cancelled) setState({ status: "ready", replay });
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ status: "error", message: error instanceof Error ? error.message : String(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [bundle, attempt]);
  return [state, useCallback(() => setAttempt((n) => n + 1), [])];
}

export interface Playback {
  index: number;
  playing: boolean;
  speed: number;
  atEnd: boolean;
  play(): void;
  pause(): void;
  toggle(): void;
  restart(): void;
  next(): void;
  prev(): void;
  seek(index: number): void;
  setSpeed(speed: number): void;
}

const STEP_MS = 2800;

/** Step-by-step playback of a recorded replay. Paced for reading, not real time. */
export function usePlayback(total: number, autoStart: boolean, resetKey: string): Playback {
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(autoStart);
  const [speed, setSpeed] = useState(1);
  const first = useRef(true);

  useEffect(() => {
    // New scenario: go back to the first step (and keep the user's play/pause choice only on first mount).
    setIndex(0);
    if (!first.current) setPlaying(autoStart);
    first.current = false;
  }, [resetKey]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!playing || total === 0) return;
    if (index >= total - 1) {
      setPlaying(false);
      return;
    }
    const timer = window.setTimeout(() => setIndex((i) => Math.min(i + 1, total - 1)), STEP_MS / speed);
    return () => window.clearTimeout(timer);
  }, [playing, index, total, speed]);

  const atEnd = total > 0 && index >= total - 1;
  return {
    index,
    playing,
    speed,
    atEnd,
    play: () => {
      if (atEnd) setIndex(0);
      setPlaying(true);
    },
    pause: () => setPlaying(false),
    toggle: () => {
      if (playing) setPlaying(false);
      else {
        if (atEnd) setIndex(0);
        setPlaying(true);
      }
    },
    restart: () => {
      setIndex(0);
      setPlaying(true);
    },
    next: () => setIndex((i) => Math.min(i + 1, Math.max(total - 1, 0))),
    prev: () => setIndex((i) => Math.max(i - 1, 0)),
    seek: (i) => setIndex(Math.min(Math.max(i, 0), Math.max(total - 1, 0))),
    setSpeed,
  };
}

