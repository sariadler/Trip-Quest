import { BedDouble, Bus, CalendarDays, Check, FileText, Plane, Route, Scale, Users, Wallet, X, type LucideIcon } from "lucide-react";
import { useMemo } from "react";
import { analyzePlan, formatDate, formatMoney, wishEvidence } from "../../data/analysis";
import { photoFor, imageUrl } from "../../data/destinations";
import { world } from "../../data/world";
import type { PlanBody, Scenario } from "../../data/types";
import { destinationCountry, destinationName, travelerLabel } from "../../data/vocab";
import { entityName, recordedText, wishLabel } from "../../i18n/content";
import { useI18n } from "../../i18n";
import { Avatar } from "../Avatar";
import { HebrewText } from "../HebrewText";
import { Recorded } from "../Recorded";
import { Itinerary } from "./Itinerary";

const BUDGET_ROWS = [
  { key: "transport", label: "plan.cat.transport" },
  { key: "lodging", label: "plan.cat.lodging" },
  { key: "activities", label: "plan.cat.activities" },
  { key: "documents", label: "plan.cat.documents" },
  { key: "local_transport", label: "plan.cat.local" },
] as const;

const MODE_ICON: Record<string, LucideIcon> = { bus: Bus, flight: Plane };

/** Who a ticket, stay or document is for: a stack of portraits and a short label. */
function Who({ ids, everyone }: { ids: string[]; everyone: string[] }) {
  const { t } = useI18n();
  const all = ids.length === everyone.length;
  return (
    <span className="who">
      <span className="avatar-stack" aria-hidden="true">
        {ids.map((id) => (
          <Avatar key={id} id={id} size={24} />
        ))}
      </span>
      <span className="who-label">{all ? t("plan.allTravelers", { n: ids.length }) : ids.map(travelerLabel).join(", ")}</span>
    </span>
  );
}

function TechIds({ ids }: { ids: string[] }) {
  const { t } = useI18n();
  if (ids.length === 0) return null;
  return (
    <details className="tech-ids">
      <summary>{t("plan.techDetails")}</summary>
      <p>
        <span className="step-recorded-label">{t("plan.techIds")}</span> <code dir="ltr">{ids.join(" · ")}</code>
      </p>
    </details>
  );
}

/** In English, the original Hebrew of a translated recorded text stays available in a collapsed block. */
function OriginalRecorded({ texts }: { texts: string[] }) {
  const { t, lang } = useI18n();
  if (lang !== "en" || texts.every((text) => recordedText(text, "en").original)) return null;
  return (
    <details className="tech-ids">
      <summary>{t("plan.techDetails")}</summary>
      <p>
        <span className="step-recorded-label">{t("plan.recordedBy")}</span>
      </p>
      {texts.map((text, i) => (
        <HebrewText key={i} as="p" text={text} />
      ))}
    </details>
  );
}

interface Props {
  plan: PlanBody;
  scenario: Scenario;
}

export function PlanView({ plan, scenario }: Props) {
  const { t, lang } = useI18n();
  const analysis = useMemo(() => analyzePlan(plan, scenario, world), [plan, scenario]);
  const photo = photoFor(plan.destination);
  const overBudget = plan.budget.total > scenario.group_budget_ils;
  const usedPercent = Math.min(100, (plan.budget.total / scenario.group_budget_ils) * 100);
  const everyone = plan.traveler_ids;
  const names = (id: string, original: string | undefined) => entityName(id, original);
  // Outbound tickets first, then the return ones, so both directions always read in the same order.
  const tickets = plan.transport
    .map((ticket) => ({ ticket, record: world.transport.get(ticket.transport_id) }))
    .sort((a, b) => Number(a.record?.direction === "return") - Number(b.record?.direction === "return"));

  return (
    <div className="plan">
      <div className="plan-hero">
        {photo && <img src={imageUrl(photo)} alt={photo.alt} style={{ objectPosition: photo.focus }} loading="lazy" decoding="async" />}
        <div className="plan-hero-shade" aria-hidden="true" />
        <div className="plan-hero-text">
          <span className="plan-hero-code">{destinationCountry(plan.destination)}</span>
          <h3>{destinationName(plan.destination)}</h3>
          <p>{t("plan.summary", { days: analysis.tripDays, nights: analysis.nights, n: plan.traveler_ids.length })}</p>
        </div>
        <dl className="plan-hero-cost">
          <dt>{t("plan.verified")}</dt>
          <dd>{formatMoney(plan.budget.total)}</dd>
          <dd className={overBudget ? "over" : undefined}>
            {overBudget
              ? t("plan.over", { amount: formatMoney(plan.budget.total - scenario.group_budget_ils), budget: formatMoney(scenario.group_budget_ils) })
              : t("plan.under", { amount: formatMoney(scenario.group_budget_ils - plan.budget.total), budget: formatMoney(scenario.group_budget_ils) })}
          </dd>
          <dd className="meter" aria-hidden="true">
            <span data-over={overBudget || undefined} style={{ width: `${usedPercent}%` }} />
          </dd>
        </dl>
      </div>

      <div className="plan-grid">
        <section className="plan-block" aria-labelledby={`transport-${plan.destination}`}>
          <h4 id={`transport-${plan.destination}`}>
            <Plane size={18} aria-hidden="true" /> {t("plan.transport")}
          </h4>
          <ul className="rows legs">
            {tickets.map(({ ticket, record }) => {
              const Icon = (record && MODE_ICON[record.mode]) || Route;
              const returning = record?.direction === "return";
              return (
                <li key={`${ticket.transport_id}-${ticket.traveler_ids.join()}`}>
                  <span className="leg-icon" data-mode={record?.mode}>
                    <Icon size={20} aria-hidden="true" />
                  </span>
                  <div className="row-main">
                    <b lang={lang}>{names(ticket.transport_id, record?.name)}</b>
                    <span className="leg-meta">
                      <span className="leg-dir" data-dir={returning ? "return" : "outbound"}>
                        {returning ? t("plan.return") : t("plan.outbound")}
                      </span>
                      <span>{formatDate(ticket.date)}</span>
                      {record && (
                        <bdi dir="ltr" className="leg-time">
                          {record.depart} → {record.arrive}
                        </bdi>
                      )}
                    </span>
                    <Who ids={ticket.traveler_ids} everyone={everyone} />
                  </div>
                  <span className="row-price">{record ? t("plan.pp", { amount: formatMoney(record.price_pp) }) : ""}</span>
                </li>
              );
            })}
          </ul>
          {plan.documents.length > 0 && (
            <>
              <h4 className="sub">
                <FileText size={18} aria-hidden="true" /> {t("plan.documents")}
              </h4>
              <ul className="rows legs">
                {plan.documents.map((doc) => (
                  <li key={doc.doc_id}>
                    <span className="leg-icon" data-mode="document">
                      <FileText size={20} aria-hidden="true" />
                    </span>
                    <div className="row-main">
                      <b lang={lang}>{names(doc.doc_id, world.documents[doc.doc_id]?.name)}</b>
                      <Who ids={doc.traveler_ids} everyone={everyone} />
                    </div>
                    <span className="row-price">{t("plan.pp", { amount: formatMoney(world.documents[doc.doc_id]?.fee_pp_ils ?? 0) })}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <TechIds ids={[...tickets.map(({ ticket }) => ticket.transport_id), ...plan.documents.map((doc) => doc.doc_id)]} />
        </section>

        <section className="plan-block" aria-labelledby={`lodging-${plan.destination}`}>
          <h4 id={`lodging-${plan.destination}`}>
            <BedDouble size={18} aria-hidden="true" /> {t("plan.accommodation")}
          </h4>
          <ul className="rows legs">
            {plan.lodging.map((stay) => {
              const hotel = world.hotels.get(stay.hotel_id);
              const nightCount = Math.round((Date.parse(stay.check_out) - Date.parse(stay.check_in)) / 86_400_000);
              return (
                <li key={`${stay.hotel_id}-${stay.check_in}-${stay.rooms.length}`} className="stay">
                  <span className="leg-icon" data-mode="stay">
                    <BedDouble size={20} aria-hidden="true" />
                  </span>
                  <div className="row-main">
                    <b lang={lang}>{names(stay.hotel_id, hotel?.name)}</b>
                    <span className="leg-meta">
                      <span>
                        {formatDate(stay.check_in)} → {formatDate(stay.check_out)}
                      </span>
                      <span>{t("plan.nightsCount", { count: nightCount })}</span>
                      {hotel && <span aria-label={`${hotel.stars}★`}>{"★".repeat(hotel.stars)}</span>}
                      {hotel?.quiet && <span className="chip chip-plain">{t("plan.quiet")}</span>}
                    </span>
                    <ul className="room-list">
                      {stay.rooms.map((room, i) => (
                        <li key={i}>
                          <span className="room-label">
                            <b>{t("plan.roomN", { n: i + 1 })}</b> · {room.room_type === "double" ? t("plan.double") : t("plan.single")}
                          </span>
                          <span className="room-guests">
                            {room.traveler_ids.map((id) => (
                              <span key={id} className="who-one">
                                <Avatar id={id} size={24} /> {travelerLabel(id)}
                              </span>
                            ))}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </li>
              );
            })}
          </ul>
          <TechIds ids={plan.lodging.map((stay) => stay.hotel_id)} />
        </section>
      </div>

      <section className="plan-block" aria-labelledby={`days-${plan.destination}`}>
        <h4 id={`days-${plan.destination}`}>
          <CalendarDays size={18} aria-hidden="true" /> {t("plan.daysTitle")}
        </h4>
        <Itinerary plan={plan} />
      </section>

      <div className={plan.tradeoffs.length === 0 ? "plan-grid plan-grid-stack" : "plan-grid"}>
        <section className="plan-block" aria-labelledby={`budget-${plan.destination}`}>
          <h4 id={`budget-${plan.destination}`}>
            <Wallet size={18} aria-hidden="true" /> {t("plan.budgetTitle")}
          </h4>
          <ul className="budget-rows">
            {BUDGET_ROWS.map(({ key, label }) => {
              const value = plan.budget.by_category[key];
              return (
                <li key={key}>
                  <span>{t(label)}</span>
                  <span className="bar" aria-hidden="true">
                    <span style={{ width: `${plan.budget.total ? (value / plan.budget.total) * 100 : 0}%` }} />
                  </span>
                  <b>{formatMoney(value)}</b>
                </li>
              );
            })}
            <li className="budget-total">
              <span>{t("plan.total")}</span>
              <span />
              <b>{formatMoney(plan.budget.total)}</b>
            </li>
          </ul>
          <p className="fine">
            {analysis.reconciles ? (
              <>
                <Check size={14} aria-hidden="true" /> {t("plan.reconciles")}
              </>
            ) : (
              <>
                <X size={14} aria-hidden="true" /> {t("plan.noReconcile")}
              </>
            )}
          </p>
        </section>

        <section className="plan-block" data-empty={plan.tradeoffs.length === 0 || undefined} aria-labelledby={`tradeoffs-${plan.destination}`}>
          <h4 id={`tradeoffs-${plan.destination}`}>
            <Scale size={18} aria-hidden="true" /> {t("plan.tradeoffs")}
          </h4>
          {plan.tradeoffs.length === 0 ? (
            <p className="muted">{t("plan.noTradeoffs")}</p>
          ) : (
            <ul className="tradeoffs">
              {plan.tradeoffs.map((item, i) => (
                <li key={i}>
                  <span className="chip chip-lav">{travelerLabel(item.traveler_id)}</span>
                  <p>
                    <Recorded as="b" text={item.issue} />
                  </p>
                  <Recorded as="p" text={item.decision} />
                  <Recorded as="p" className="muted" text={item.reason} />
                  <OriginalRecorded texts={[item.issue, item.decision, item.reason]} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {analysis.reconciles && (
        <section className="plan-block" aria-labelledby={`travelers-${plan.destination}`}>
          <h4 id={`travelers-${plan.destination}`}>
            <Users size={18} aria-hidden="true" /> {t("plan.each")}
          </h4>
          <div className="table-scroll">
            <table className="traveler-table">
              <thead>
                <tr>
                  <th scope="col">{t("plan.col.traveler")}</th>
                  <th scope="col">{t("plan.col.pays")}</th>
                  <th scope="col">{t("plan.col.cap")}</th>
                  <th scope="col">{t("plan.col.joined")}</th>
                  <th scope="col">{t("plan.col.wishes")}</th>
                </tr>
              </thead>
              <tbody>
                {analysis.travelers.map((entry) => (
                  <tr key={entry.traveler.id}>
                    <th scope="row">
                      <span className="who-one">
                        <Avatar id={entry.traveler.id} size={28} /> {travelerLabel(entry.traveler.id)}
                      </span>
                    </th>
                    <td>{formatMoney(entry.costs.total)}</td>
                    <td>
                      {entry.withinPersonalCap === null ? (
                        <span className="muted">{t("plan.none")}</span>
                      ) : (
                        <span className={`chip ${entry.withinPersonalCap ? "chip-good" : "chip-plum"}`}>
                          {entry.withinPersonalCap ? t("plan.within", { amount: formatMoney(entry.traveler.personal_budget_ils ?? 0) }) : t("plan.overCap", { amount: formatMoney(entry.traveler.personal_budget_ils ?? 0) })}
                        </span>
                      )}
                    </td>
                    <td>{t("plan.joinedOf", { n: entry.participations.length, total: entry.scheduledItems })}</td>
                    <td>
                      {entry.wishes.length === 0 ? (
                        <span className="muted">{t("plan.none")}</span>
                      ) : (
                        <ul className="wish-status">
                          {entry.wishes.map((w) => (
                            <li key={w.wish}>
                              <span className={`chip ${w.met === null ? "chip-plain" : w.met ? "chip-good" : "chip-plum"}`}>
                                {w.met === null ? null : w.met ? <Check aria-hidden="true" /> : <X aria-hidden="true" />}
                                {wishLabel(w.wish, lang)}
                              </span>
                              <span className="wish-evidence">{wishEvidence(w, world)}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="fine">{t("plan.costNote")}</p>
        </section>
      )}
    </div>
  );
}
