import { Component, type ErrorInfo, type ReactNode } from "react";
import { t } from "../i18n/core";
import { links } from "../router";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

/** Keeps one broken view from blanking the whole site. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error(t("error.log"), error, info.componentStack);
  }

  render(): ReactNode {
    if (!this.state.error) return this.props.children;
    return (
      <main id="main" tabIndex={-1} className="page">
        <div className="state" role="alert">
          <h2>{t("error.title")}</h2>
          <p className="state-card">{this.state.error.message}</p>
          <a className="btn btn-primary" href={links.home} onClick={() => this.setState({ error: null })}>
            {t("notFound.back")}
          </a>
        </div>
      </main>
    );
  }
}
