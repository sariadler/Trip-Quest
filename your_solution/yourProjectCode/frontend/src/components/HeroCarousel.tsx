import { ChevronLeft, ChevronRight, MapPin } from "lucide-react";
import { DESTINATION_PHOTOS, imageUrl } from "../data/destinations";
import { destinationCountry, destinationName } from "../data/vocab";
import { useI18n } from "../i18n";

interface Props {
  /** Destination code currently shown. */
  code: string;
  onSelect: (code: string) => void;
  /** Short note below the place name, for example which recorded plan the picture belongs to. */
  note?: string;
}

/**
 * Arch-shaped destination picture. The picture follows the replay (or the visitor's manual choice);
 * there is no independent rotation, so nothing moves on its own beyond the replay itself.
 */
export function HeroCarousel({ code, onSelect, note }: Props) {
  const { t } = useI18n();
  const count = DESTINATION_PHOTOS.length;
  const index = Math.max(
    0,
    DESTINATION_PHOTOS.findIndex((p) => p.code === code),
  );
  const photo = DESTINATION_PHOTOS[index];
  const go = (delta: number) => onSelect(DESTINATION_PHOTOS[(index + delta + count) % count].code);

  return (
    <figure className="hero-arch" aria-roledescription="carousel" aria-label={t("arch.aria")}>
      <div className="tq-arch hero-arch-clip" style={{ background: photo.sky }}>
        {DESTINATION_PHOTOS.map((p, i) => (
          <img
            key={p.key}
            className="hero-arch-img"
            src={imageUrl(p)}
            alt={i === index ? p.alt : ""}
            aria-hidden={i === index ? undefined : true}
            data-active={i === index || undefined}
            data-shifted={p.shift ? true : undefined}
            style={{ objectPosition: p.focus, transform: p.shift ? `translateY(${p.shift}%)` : undefined }}
            loading={i === 0 ? "eager" : "lazy"}
            fetchPriority={i === 0 ? "high" : undefined}
            decoding="async"
          />
        ))}
        <div className="hero-arch-shade" aria-hidden="true" />

        <figcaption className="hero-arch-caption">
          <span className="hero-arch-place" aria-live="polite">
            <MapPin size={15} aria-hidden="true" />
            {t("arch.place", { name: destinationName(photo.code), country: destinationCountry(photo.code) })}
          </span>
          {note && <span className="hero-arch-note">{note}</span>}
          <span className="hero-arch-controls" role="group" aria-label={t("arch.controls")}>
            <button type="button" onClick={() => go(-1)} aria-label={t("arch.prev")}>
              <ChevronLeft size={18} aria-hidden="true" className="flip" />
            </button>
            <span className="hero-arch-dots">
              {DESTINATION_PHOTOS.map((p, i) => (
                <button key={p.key} type="button" aria-label={t("arch.show", { name: destinationName(p.code) })} aria-current={i === index ? "true" : undefined} onClick={() => onSelect(p.code)} />
              ))}
            </span>
            <button type="button" onClick={() => go(1)} aria-label={t("arch.next")}>
              <ChevronRight size={18} aria-hidden="true" className="flip" />
            </button>
          </span>
        </figcaption>
      </div>
    </figure>
  );
}
