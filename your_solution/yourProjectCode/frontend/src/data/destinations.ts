/**
 * Destination imagery from the design kit: generated illustrations of the three
 * destinations in the supplied package (ETH Eilat, ATH Athens, LON London).
 * Files live in public/destinations.
 */
export interface DestinationPhoto {
  code: string;
  key: "eilat" | "athens" | "london";
  name: string;
  country: string;
  alt: string;
  file: string;
  /** CSS object-position inside the arch crop. */
  focus: string;
  /** Moves the picture down inside the arch (percent of height) so the top of the subject is not cut by the curve. */
  shift: number;
  /** Fills the strip the shift uncovers; matches the sky of the picture. */
  sky: string;
}

export const DESTINATION_PHOTOS: DestinationPhoto[] = [
  {
    code: "ETH",
    key: "eilat",
    name: "Eilat",
    country: "Israel",
    alt: "Illustration of a white sailboat on the clear turquoise Red Sea at Eilat, with desert mountains and hotels behind",
    file: "destinations/eilat.webp",
    focus: "30% 0%",
    shift: 5,
    sky: "#2a90e8",
  },
  {
    code: "ATH",
    key: "athens",
    name: "Athens",
    country: "Greece",
    alt: "Illustration of the Parthenon on the Acropolis seen through olive branches, with Athens below",
    file: "destinations/athens.webp",
    focus: "45% 20%",
    shift: 0,
    sky: "#6ea8e6",
  },
  {
    code: "LON",
    key: "london",
    name: "London",
    country: "United Kingdom",
    alt: "Illustration of Big Ben and Westminster Bridge over the River Thames on a bright day",
    file: "destinations/london.webp",
    focus: "38% 10%",
    shift: 0,
    sky: "#6aa6e8",
  },
];

export function photoFor(code: string): DestinationPhoto | undefined {
  return DESTINATION_PHOTOS.find((p) => p.code === code);
}

export function imageUrl(photo: DestinationPhoto): string {
  return `${import.meta.env.BASE_URL}${photo.file}`;
}
