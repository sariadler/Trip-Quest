import { CalendarDays, Clock, Landmark, Moon, Mountain, Sparkles, Utensils, type LucideIcon } from "lucide-react";
import { useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { formatDate, formatMoney } from "../../data/analysis";
import { buildItinerary, formatSpan, type ItineraryDay, type ItineraryItem } from "../../data/itinerary";
import type { PlanBody } from "../../data/types";
import { travelerLabel } from "../../data/vocab";
import { entityName } from "../../i18n/content";
import { useI18n } from "../../i18n";
import { world } from "../../data/world";
import { Avatar } from "../Avatar";
import { HebrewText } from "../HebrewText";

const CATEGORY_ICON: Record<string, LucideIcon> = { culture: Landmark, nature: Mountain, nightlife: Moon, relax: Sparkles, food: Utensils };

const ALL = "all";

interface Props {
  plan: Pick<PlanBody, "days" | "traveler_ids" | "destination">;
}

/**
 * Interactive five-day itinerary: day tabs (number, weekday, date), the selected day's timeline by default,
 * and an optional "all days" view. Everything shown comes from the plan and the supplied package data.
 */
export function Itinerary({ plan }: Props) {
  const { t, dir } = useI18n();
  const uid = useId();
  const days = useMemo(() => buildItinerary(plan, world), [plan]);
  const [selected, setSelected] = useState<number | typeof ALL>(0);
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const everyone = plan.traveler_ids;
  const showAll = selected === ALL;
  const index = typeof selected === "number" ? Math.min(selected, days.length - 1) : 0;
  const tripTotal = days.reduce((sum, d) => sum + d.total, 0);
  const tripCount = days.reduce((sum, d) => sum + d.items.length, 0);

  const move = (to: number) => {
    const next = (to + days.length) % days.length;
    setSelected(next);
    tabRefs.current[next]?.focus();
  };
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    // In a right-to-left layout the first day is on the right, so the arrows swap direction.
    const forward = dir === "rtl" ? "ArrowLeft" : "ArrowRight";
    const backward = dir === "rtl" ? "ArrowRight" : "ArrowLeft";
    if (event.key === forward || event.key === "ArrowDown") move(index + 1);
    else if (event.key === backward || event.key === "ArrowUp") move(index - 1);
    else if (event.key === "Home") move(0);
    else if (event.key === "End") move(days.length - 1);
    else return;
    event.preventDefault();
  };

  if (days.length === 0) return <p className="muted">{t("itin.noDays")}</p>;

  return (
    <div className="itin">
      <div className="itin-bar">
        <div className="itin-tabs" role="tablist" aria-label={t("itin.chooseDay")} onKeyDown={onKeyDown} aria-orientation="horizontal">
          {days.map((day, i) => {
            const active = !showAll && i === index;
            return (
              <button
                key={day.date}
                ref={(el) => {
                  tabRefs.current[i] = el;
                }}
                type="button"
                role="tab"
                id={`${uid}-tab-${i}`}
                aria-selected={active}
                aria-controls={`${uid}-panel`}
                tabIndex={active || (showAll && i === 0) ? 0 : -1}
                className="itin-tab"
                data-empty={day.items.length === 0 || undefined}
                onClick={() => setSelected(i)}
              >
                <span className="itin-tab-num">{t("itin.day", { n: day.number })}</span>
                <span className="itin-tab-weekday">
                  {formatDate(day.date, { weekday: "short" })}
                  {day.items.length === 0 && !active && <span className="itin-tab-free"> · {t("itin.free")}</span>}
                </span>
                <span className="itin-tab-date">{formatDate(day.date, { day: "numeric", month: "short" })}</span>
              </button>
            );
          })}
        </div>
        <button type="button" className="itin-all" aria-pressed={showAll} onClick={() => setSelected(showAll ? 0 : ALL)}>
          <CalendarDays size={16} aria-hidden="true" /> {showAll ? t("itin.showOne") : t("itin.viewAll")}
        </button>
      </div>

      <p className="itin-summary">
        {t("itin.summary", { count: tripCount, days: days.length, total: formatMoney(tripTotal) })}
      </p>

      <div id={`${uid}-panel`} role="tabpanel" aria-labelledby={showAll ? undefined : `${uid}-tab-${index}`} aria-label={showAll ? t("itin.allDays") : undefined} tabIndex={0} className="itin-panel">
        {showAll ? (
          days.map((day) => <DaySection key={day.date} day={day} everyone={everyone} showTitle />)
        ) : (
          <DaySection day={days[index]} everyone={everyone} />
        )}
      </div>
    </div>
  );
}

function DaySection({ day, everyone, showTitle = false }: { day: ItineraryDay; everyone: string[]; showTitle?: boolean }) {
  const { t } = useI18n();
  const full = formatDate(day.date, { weekday: "long", day: "numeric", month: "long" });
  return (
    <section className="itin-day" aria-label={showTitle ? undefined : t("itin.dayAria", { n: day.number, date: full })}>
      <header className="itin-day-head">
        <h5>
          {showTitle && <span className="itin-day-badge">{t("itin.day", { n: day.number })}</span>}
          {full}
        </h5>
        <p className="itin-day-total">
          {day.items.length === 0 ? t("itin.nothing") : t("itin.dayTotal", { count: day.items.length, total: formatMoney(day.total) })}
        </p>
      </header>

      {day.items.length === 0 ? (
        <p className="itin-free">
          <CalendarDays size={20} aria-hidden="true" />
          <span>
            <b>{t("itin.freeDayTitle")}</b> {t("itin.freeDayText")}
          </span>
        </p>
      ) : (
        <ol className="itin-list">
          {day.items.map((item) => (
            <ItemRow key={`${item.activityId}-${item.start}`} item={item} everyone={everyone} />
          ))}
        </ol>
      )}
    </section>
  );
}

function ItemRow({ item, everyone }: { item: ItineraryItem; everyone: string[] }) {
  const { t, lang } = useI18n();
  const Icon = CATEGORY_ICON[item.category] ?? Clock;
  const categoryLabel = item.category in CATEGORY_ICON ? t(`cat.${item.category}` as "cat.culture") : item.category;
  const all = item.participants.length === everyone.length;
  const names = item.participants.map(travelerLabel).join(", ");
  return (
    <li className="itin-item" data-category={item.category}>
      <div className="itin-time">
        <time>
          {item.start}
          <span aria-hidden="true"> – </span>
          <span className="sr-only">{t("itin.to")}</span>
          {item.end}
        </time>
        <span className="itin-span">{formatSpan(item.minutes)}</span>
      </div>

      <span className="itin-dot" aria-hidden="true">
        <Icon size={17} />
      </span>

      <div className="itin-main">
        <h6 lang={lang === "en" && entityName(item.activityId, item.name) !== item.name ? "en" : "he"}>{entityName(item.activityId, item.name)}</h6>
        <p className="itin-meta">
          <span className="itin-cat" data-category={item.category}>
            {categoryLabel}
          </span>
          <span>{item.steps !== null && item.steps > 0 ? t("itin.steps", { n: item.steps }) : t("itin.stepFree")}</span>
        </p>
        <details className="itin-details">
          <summary>{t("itin.details")}</summary>
          <dl>
            <div>
              <dt>{t("itin.id")}</dt>
              <dd>{item.activityId}</dd>
            </div>
            {item.open && item.close && (
              <div>
                <dt>{t("itin.hours")}</dt>
                <dd>
                  {item.open}–{item.close}
                </dd>
              </div>
            )}
            {item.notes && (
              <div>
                <dt>{t("itin.note")}</dt>
                <dd>
                  <HebrewText text={item.notes} />
                </dd>
              </div>
            )}
          </dl>
        </details>
      </div>

      <div className="itin-aside">
        <p className="itin-price">
          <b>{formatMoney(item.pricePp)}</b> {t("itin.perPerson")}
        </p>
        <div className="itin-people">
          <span className="itin-stack" aria-hidden="true">
            {item.participants.map((id) => (
              <Avatar key={id} id={id} size={28} />
            ))}
          </span>
          <span className="itin-who">
            {all ? t("plan.everyone") : names} · {t("itin.groupTotal", { total: formatMoney(item.total) })}
          </span>
          {all && <span className="sr-only"> ({names})</span>}
        </div>
      </div>
    </li>
  );
}
