import "@fontsource/bodoni-moda/500.css";
import "@fontsource/bodoni-moda/500-italic.css";
import "@fontsource/dm-sans/400.css";
import "@fontsource/dm-sans/500.css";
import "@fontsource/dm-sans/700.css";
import "@fontsource-variable/heebo";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { applyDocumentLanguage, getLang } from "./i18n/core";
import { LanguageProvider } from "./i18n";
import "./styles/base.css";
import "./styles/layout.css";
import "./styles/replay.css";
import "./styles/pages.css";
import "./styles/i18n.css";

applyDocumentLanguage(getLang());

const root = document.getElementById("root");
if (!root) throw new Error("Missing #root element");
createRoot(root).render(
  <StrictMode>
    <LanguageProvider>
      <App />
    </LanguageProvider>
  </StrictMode>,
);
