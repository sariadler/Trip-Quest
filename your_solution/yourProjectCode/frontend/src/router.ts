import { useEffect, useState } from "react";

/** Tiny hash router: works on any static host and needs no dependency. */
export type Route =
  | { name: "home"; section: string | null }
  | { name: "scenario"; id: string }
  | { name: "replay"; id: string }
  | { name: "notfound"; path: string };

const HOME_SECTIONS: Record<string, string> = {
  "/scenarios": "scenarios",
  "/how-it-works": "how-it-works",
  "/about": "about",
  "/travelers": "travelers",
};

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#/, "").split("?")[0] || "/";
  const clean = path.length > 1 ? path.replace(/\/+$/, "") : path;
  if (clean === "/") return { name: "home", section: null };
  if (HOME_SECTIONS[clean]) return { name: "home", section: HOME_SECTIONS[clean] };
  const scenario = /^\/scenario\/(s\d+)$/.exec(clean);
  if (scenario) return { name: "scenario", id: scenario[1] };
  const replay = /^\/replay\/(s\d+)$/.exec(clean);
  if (replay) return { name: "replay", id: replay[1] };
  return { name: "notfound", path: clean };
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

export const links = {
  home: "#/",
  scenarios: "#/scenarios",
  travelers: "#/travelers",
  howItWorks: "#/how-it-works",
  about: "#/about",
  scenario: (id: string) => `#/scenario/${id}`,
  replay: (id: string) => `#/replay/${id}`,
};

export const GITHUB_URL = "https://github.com/sariadler/Trip-Quest";
