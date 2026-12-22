import type { ElementType } from "react";
import { humanizeIds } from "../data/humanize";
import { recordedText } from "../i18n/content";
import { useI18n } from "../i18n";
import { HebrewText } from "./HebrewText";

interface Props {
  /** The original Hebrew text from a saved project file. */
  text: string;
  as?: ElementType;
  className?: string;
}

/**
 * Text recorded in the saved outputs. In English it is shown as a local translation when one exists;
 * otherwise (and always in Hebrew) the original is shown right-to-left.
 */
export function Recorded({ text, as: Tag = "span", className }: Props) {
  const { lang } = useI18n();
  const recorded = recordedText(text, lang);
  if (recorded.original) return <HebrewText as={Tag} className={className} text={humanizeIds(text, lang)} />;
  return (
    <Tag className={className} lang="en" dir="ltr">
      {humanizeIds(recorded.text, lang)}
    </Tag>
  );
}
