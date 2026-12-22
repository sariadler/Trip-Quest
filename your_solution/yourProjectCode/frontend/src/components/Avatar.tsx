import { useState } from "react";
import { travelerLabel } from "../data/vocab";

/**
 * Traveler portraits from the design kit (generated illustrations of fictional travelers),
 * served from public/avatars/<traveler id>.webp. If a file is missing, a monogram is shown.
 */
const KNOWN_PORTRAITS = new Set(["noa", "dana", "itai", "ran", "yael"]);

const PALETTE: Record<string, { bg: string; fg: string; ring: string }> = {
  noa: { bg: "#dffbf9", fg: "#0b8a85", ring: "#5cf4ec" },
  dana: { bg: "#ebeeff", fg: "#162abb", ring: "#253cff" },
  itai: { bg: "#f0ebff", fg: "#5b49c4", ring: "#ccbaff" },
  ran: { bg: "#e4eaf6", fg: "#091537", ring: "#384967" },
  yael: { bg: "#e5f3fb", fg: "#17658f", ring: "#4aa7d6" },
};

interface AvatarProps {
  id: string;
  size?: number;
  selected?: boolean;
}

export function Avatar({ id, size = 56, selected = false }: AvatarProps) {
  const [failed, setFailed] = useState(false);
  const palette = PALETTE[id] ?? PALETTE.ran;
  const showPhoto = KNOWN_PORTRAITS.has(id) && !failed;
  return (
    <span
      className="avatar"
      data-selected={selected || undefined}
      style={{ background: palette.bg, color: palette.fg, ["--ring" as string]: palette.ring, ["--avatar" as string]: `${size}px` }}
    >
      {showPhoto ? (
        <img src={`${import.meta.env.BASE_URL}avatars/${id}.webp`} alt="" width={size} height={size} loading="lazy" decoding="async" onError={() => setFailed(true)} />
      ) : (
        <span aria-hidden="true">{travelerLabel(id).charAt(0)}</span>
      )}
    </span>
  );
}
