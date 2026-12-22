import { BedDouble, Footprints, IdCard, Leaf, Moon, Salad, Sparkles, Wallet, X, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { catalog } from "../../data/adapter";
import { formatDate } from "../../data/analysis";
import { travelerProfile, type ProfileIcon, type ProfileItem } from "../../data/profile";
import { scenarioFacts } from "../../data/summary";
import { travelerLabel } from "../../data/vocab";
import { world } from "../../data/world";
import { travelerNote } from "../../i18n/content";
import { useI18n } from "../../i18n";
import { Avatar } from "../Avatar";

const ICON: Record<ProfileIcon, LucideIcon> = {
  steps: Footprints,
  food: Salad,
  budget: Wallet,
  passport: IdCard,
  quiet: BedDouble,
  nature: Leaf,
  nightlife: Moon,
  wish: Sparkles,
};
const DEFAULT_SCENARIO = "s2";

function Group({ title, items, empty, tone }: { title: string; items: ProfileItem[]; empty: string; tone: "must" | "dest" | "pref" }) {
  return (
    <section className="profile-group" data-tone={tone}>
      <h4>{title}</h4>
      {items.length === 0 ? (
        <p className="muted">{empty}</p>
      ) : (
        <ul>
          {items.map((item) => {
            const Icon = ICON[item.icon];
            return (
              <li key={item.text}>
                <Icon size={17} aria-hidden="true" />
                <span>{item.text}</span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

/**
 * "Meet the travelers": five portraits directly under the hero. Selecting one opens a details disclosure
 * that separates mandatory rules, destination-dependent restrictions and preferences. Everything is read
 * from the active scenario file and the travel rules, so it changes with the scenario.
 */
export function Travelers() {
  const { t, lang } = useI18n();
  const [scenarioId, setScenarioId] = useState(catalog.bundles.some((b) => b.id === DEFAULT_SCENARIO) ? DEFAULT_SCENARIO : (catalog.bundles[0]?.id ?? ""));
  const bundle = catalog.bundles.find((b) => b.id === scenarioId);
  const [openId, setOpenId] = useState<string | null>(null);
  if (!bundle) return null;

  const { scenario } = bundle;
  const facts = scenarioFacts(bundle);
  const selected = scenario.travelers.find((traveler) => traveler.id === openId);
  const selectedProfile = selected ? travelerProfile(selected, scenario, world) : undefined;

  return (
    <section id="travelers" className="travelers" aria-labelledby="travelers-title">
      <div className="tq-wrap">
        <div className="travelers-strip">
          <div className="travelers-head">
            <h2 id="travelers-title" className="travelers-title">
              {t("tr.title")}
            </h2>
            <p className="travelers-scn">{t("tr.scenario", { n: facts.number, dates: facts.dates })}</p>
          </div>

          <ul className="travelers-row" aria-label={t("tr.list")}>
            {scenario.travelers.map((traveler) => {
              const profile = travelerProfile(traveler, scenario, world);
              const open = traveler.id === openId;
              return (
                <li key={traveler.id}>
                  <button type="button" className="traveler-pick" aria-expanded={open} aria-controls="traveler-panel" onClick={() => setOpenId(open ? null : traveler.id)}>
                    <Avatar id={traveler.id} size={84} selected={open} />
                    <span className="traveler-text">
                      <span className="traveler-name">{travelerLabel(traveler.id)}</span>
                      <span className="traveler-hint">{profile.focus.label}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>

        <div id="traveler-panel" className="traveler-panel" hidden={!selected} role="region" aria-label={selected ? t("tr.panelOf", { name: travelerLabel(selected.id) }) : t("tr.panel")}>
          {selected && selectedProfile && (
            <>
              <div className="traveler-panel-top">
                <div className="seg seg-light" role="group" aria-label={t("tr.pickScenario")}>
                  {catalog.bundles.map((b) => (
                    <button key={b.id} type="button" aria-pressed={b.id === scenarioId} onClick={() => setScenarioId(b.id)}>
                      <span className="long">{t("tr.scenarioWord").replace(" ", "\u00a0")}</span>
                      {b.id.slice(1)}
                    </button>
                  ))}
                </div>
                <button type="button" className="icon-btn" onClick={() => setOpenId(null)} aria-label={t("tr.close")}>
                  <X size={18} aria-hidden="true" />
                </button>
              </div>

              <div className="traveler-panel-grid" aria-live="polite">
                <div className="traveler-detail-id">
                  <Avatar id={selected.id} size={88} selected />
                  <div>
                    <h3>{travelerLabel(selected.id)}</h3>
                    <p className="muted">{travelerNote(selected.id, selected.notes, lang)}</p>
                    <p className="traveler-reason">{selectedProfile.focus.reason}</p>
                  </div>
                </div>

                <div className="traveler-detail-body">
                  <p className="traveler-passport">
                    <IdCard size={17} aria-hidden="true" />
                    <span>
                      <b>{t("tr.passportUntil")}</b> {formatDate(selected.passport_expires, { day: "numeric", month: "short", year: "numeric" })}
                    </span>
                  </p>
                  <div className="profile-groups">
                    <Group title={t("tr.mandatory")} items={selectedProfile.mandatory} empty={t("tr.noneMandatory")} tone="must" />
                    <Group title={t("tr.destination")} items={selectedProfile.destination} empty={t("tr.noneDestination")} tone="dest" />
                    <Group title={t("tr.preferences")} items={selectedProfile.preferences} empty={t("tr.nonePreferences")} tone="pref" />
                  </div>
                  <p className="fine">{t("tr.fine")}</p>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
