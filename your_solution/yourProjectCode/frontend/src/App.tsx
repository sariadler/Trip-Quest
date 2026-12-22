import { useEffect } from "react";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Footer } from "./components/Footer";
import { Header } from "./components/Header";
import { useI18n, type Translator } from "./i18n";
import { HomePage } from "./pages/HomePage";
import { NotFound } from "./pages/NotFound";
import { ReplayPage } from "./pages/ReplayPage";
import { ScenarioPage } from "./pages/ScenarioPage";
import { useRoute, type Route } from "./router";

function pageTitle(route: Route, t: Translator): string {
  switch (route.name) {
    case "scenario":
      return t("title.scenario", { n: route.id.slice(1) });
    case "replay":
      return t("title.replay", { n: route.id.slice(1) });
    case "notfound":
      return t("title.notFound");
    default:
      return t("title.home");
  }
}

function skipToContent(event: React.MouseEvent<HTMLAnchorElement>): void {
  event.preventDefault();
  const main = document.getElementById("main");
  main?.focus();
  main?.scrollIntoView();
}

export default function App() {
  const route = useRoute();
  const { t } = useI18n();

  useEffect(() => {
    document.title = pageTitle(route, t);
  }, [route, t]);

  useEffect(() => {
    if (route.name === "home" && route.section) {
      // Wait one frame so the sections exist before scrolling to them.
      const frame = requestAnimationFrame(() => document.getElementById(route.section as string)?.scrollIntoView());
      return () => cancelAnimationFrame(frame);
    }
    window.scrollTo({ top: 0, left: 0, behavior: "instant" });
  }, [route]);

  return (
    <>
      <a className="skip-link" href="#main" onClick={skipToContent}>
        {t("skip")}
      </a>
      <Header />
      <ErrorBoundary key={JSON.stringify(route)}>
        {route.name === "home" && <HomePage />}
        {route.name === "scenario" && <ScenarioPage id={route.id} />}
        {route.name === "replay" && <ReplayPage id={route.id} />}
        {route.name === "notfound" && <NotFound />}
      </ErrorBoundary>
      <Footer />
    </>
  );
}
