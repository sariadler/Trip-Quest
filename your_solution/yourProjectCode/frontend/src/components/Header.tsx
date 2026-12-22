import { ArrowUpRight, Menu, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useI18n } from "../i18n";
import { GITHUB_URL, links } from "../router";
import { LanguageSwitch } from "./LanguageSwitch";
import { Logo } from "./Logo";

/** lucide-react ships no brand icons, so the GitHub mark is an inline SVG. */
export function GithubMark({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
    </svg>
  );
}

export function Header() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const nav = [
    { label: t("nav.scenarios"), href: links.scenarios },
    { label: t("nav.how"), href: links.howItWorks },
    { label: t("nav.about"), href: links.about },
  ];

  useEffect(() => {
    const close = () => setOpen(false);
    window.addEventListener("hashchange", close);
    return () => window.removeEventListener("hashchange", close);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <header className="site-header">
      <div className="tq-wrap site-header-row">
        <a className="logo-link" href={links.home} aria-label={t("nav.home")}>
          <Logo size={34} />
        </a>
        <nav className="site-nav" aria-label={t("nav.main")}>
          {nav.map((item) => (
            <a key={item.href} href={item.href}>
              {item.label}
            </a>
          ))}
        </nav>
        <div className="header-tools">
          <LanguageSwitch />
          <a className="nav-github" href={GITHUB_URL} target="_blank" rel="noreferrer">
            <GithubMark /> {t("nav.github")} <ArrowUpRight size={14} aria-hidden="true" className="flip" />
            <span className="sr-only">{t("nav.newTab")}</span>
          </a>
          <button
            type="button"
            className="menu-toggle"
            aria-expanded={open}
            aria-controls="mobile-nav"
            aria-label={open ? t("nav.menuClose") : t("nav.menuOpen")}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <X size={22} /> : <Menu size={22} />}
          </button>
        </div>
      </div>
      {open && (
        <nav id="mobile-nav" className="mobile-nav" aria-label={t("nav.main")}>
          {nav.map((item) => (
            <a key={item.href} href={item.href}>
              {item.label}
            </a>
          ))}
          <a href={GITHUB_URL} target="_blank" rel="noreferrer">
            <GithubMark /> {t("nav.github")} <ArrowUpRight size={16} aria-hidden="true" className="flip" />
          </a>
        </nav>
      )}
    </header>
  );
}
