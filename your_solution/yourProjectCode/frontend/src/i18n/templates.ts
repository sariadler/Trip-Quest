import { DESTINATION_NAMES, TRAVELER_NAMES } from "./names";

/**
 * English versions of the recorded Hebrew sentences that Python writes from fixed templates
 * (`trip_quest/orchestrator/hebrew.py`): budget overruns, accommodation splits, wishes, relaxations,
 * exclusions and participation. A sentence is translated only when it matches a known template exactly;
 * every number, name and ID is copied from the sentence itself. Anything else (for example text written
 * by an agent or by Gemini) returns `null`, so the original Hebrew stays on screen instead of an
 * invented translation.
 */

const NAME = "(נועה|דנה|איתי|רן|יעל)";
const CITY = "(אילת|אתונה|לונדון)";

const HE_TO_EN_NAME: Record<string, string> = Object.fromEntries(
  Object.values(TRAVELER_NAMES).map((names) => [names.he, names.en]),
);
const HE_TO_EN_CITY: Record<string, string> = Object.fromEntries(
  Object.values(DESTINATION_NAMES).map((names) => [names.he.name, names.en.name]),
);

const name = (hebrew: string): string => HE_TO_EN_NAME[hebrew] ?? hebrew;
const city = (hebrew: string): string => HE_TO_EN_CITY[hebrew] ?? hebrew;
const money = (value: string): string => `₪${Number(value).toLocaleString("en-US")}`;
const WEEKDAY: Record<string, string> = { ראשון: "Sunday", שני: "Monday", שלישי: "Tuesday", רביעי: "Wednesday", חמישי: "Thursday", שישי: "Friday", שבת: "Saturday" };
const WISH: Record<string, string> = { שקט: "quiet", טבע: "nature", "חיי לילה": "nightlife" };

/** `_ids` lists: IDs (optionally with a step count) and an optional "ועוד N" tail. */
function idList(text: string): string {
  return text.replace(/ ועוד (\d+)$/, ", and $1 more").replace(/\((\d+) מדרגות\)/g, "($1 steps)");
}

type Rule = [RegExp, (m: RegExpExecArray) => string | null];

/** Why the whole group cannot share one hotel (`shared_hotel_blockers` in hebrew.py). */
function sharedBlockers(text: string): string | null {
  const parts = text.split(", וגם ").map((part) => {
    let m = /^(\d+) מדרגות, יותר מהמקסימום של (.+)$/.exec(part);
    if (m) {
      const limits = m[2].split(", ").map((item) => new RegExp(`^${NAME} \\((\\d+)\\)$`).exec(item));
      if (limits.some((limit) => limit === null)) return null;
      return `${m[1]} steps, more than the maximum of ${limits.map((limit) => `${name(limit![1])} (${limit![2]})`).join(", ")}`;
    }
    m = /^הלוגיסטיקה עם כל הקבוצה במלון עולה לפחות (\d+) ₪, מעל תקציב הקבוצה של (\d+) ₪$/.exec(part);
    if (m) return `logistics with the whole group in this hotel cost at least ${money(m[1])}, above the group budget of ${money(m[2])}`;
    m = new RegExp(`^העלות האישית של ${NAME} בלוגיסטיקה בלבד היא לפחות (\\d+) ₪, מעל התקרה האישית של (\\d+) ₪$`).exec(part);
    if (m) return `${name(m[1])}’s logistics cost alone would be at least ${money(m[2])}, above the personal cap of ${money(m[3])}`;
    if (part === "אין סידור חדרים שעומד גם בתקציב הקבוצה וגם בתקרות האישיות") return "no room arrangement meets both the group budget and the personal caps";
    m = /^הסידור לא עבר את בדיקת המנוע \((.*)\)$/.exec(part);
    if (m) return `the arrangement did not pass the engine check (${m[1]})`;
    return part === "אין סידור חדרים מתאים" ? "no suitable room arrangement" : null;
  });
  return parts.every((part) => part !== null) ? parts.join(", and ") : null;
}

function names(list: string): string | null {
  const parts = list.split(", ");
  if (!parts.every((part) => part in HE_TO_EN_NAME)) return null;
  return parts.map(name).join(", ");
}

const RULES: Rule[] = [
  // ---- group budget ------------------------------------------------------
  [
    /^החלופה עולה (\d+) ₪, מעל תקציב הקבוצה של (\d+) ₪ \(חריגה של (\d+) ₪\)$/,
    (m) => `The alternative costs ${money(m[1])}, above the group budget of ${money(m[2])} (excess: ${money(m[3])})`,
  ],
  [
    new RegExp(`^החלופה דורשת אישור של ${NAME} לחריגה מתקציב הקבוצה(?:, ולחריגה מהתקרה האישית של: (.+))?$`),
    (m) => {
      let tail = "";
      if (m[2]) {
        const items = m[2].split(", ").map((part) => new RegExp(`^${NAME} \\((\\d+) ₪\\)$`).exec(part));
        if (items.some((item) => item === null)) return null;
        tail = `, and to exceed the personal cap of: ${items.map((item) => `${name(item![1])} (${money(item![2])})`).join(", ")}`;
      }
      return `The alternative needs ${name(m[1])}’s approval to exceed the group budget${tail}`;
    },
  ],
  [
    new RegExp(
      `^החבילה הזולה ביותר ב-${CITY} \\((?:ETH|ATH|LON)\\) שעומדת בכל שאר האילוצים, בלי אף פעילות, עולה (\\d+) ₪, כבר מעל התקציב` +
        `(?:\\. אם ${NAME} מאשרת, הקבוצה משלמת (\\d+) ₪ מעבר למה שהוקצה)?$`,
    ),
    (m) =>
      `The cheapest package in ${city(m[1])} that meets every other constraint, with no activities, costs ${money(m[2])}, already over budget` +
      (m[3] ? `. If ${name(m[3])} approves, the group pays ${money(m[4])} more than was allocated` : ""),
  ],

  // ---- personal budget ---------------------------------------------------
  [
    new RegExp(`^העלות האישית של ${NAME} היא (\\d+) ₪, מעל התקרה האישית של (\\d+) ₪ \\(חריגה של (\\d+) ₪\\)$`),
    (m) => `${name(m[1])}’s personal cost is ${money(m[2])}, above the personal cap of ${money(m[3])} (excess: ${money(m[4])})`,
  ],
  [
    new RegExp(`^${NAME} נוסע/ת רק אם ${NAME} מאשרת חריגה מהתקרה האישית$`),
    (m) => `${name(m[1])} travels only if ${name(m[2])} approves exceeding the personal cap`,
  ],
  [
    new RegExp(
      `^התקרה האישית היא אילוץ קשיח בתרחיש, והחלופה משחררת אותו יחד עם תקציב הקבוצה\\. אישור החלופה פירושו ש${NAME} עובר/ת את התקרה שלו/ה ב-(\\d+) ₪$`,
    ),
    (m) =>
      `The personal cap is a hard constraint in this scenario, and the alternative relaxes it together with the group budget. Approving the alternative means ${name(m[1])} exceeds the cap by ${money(m[2])}`,
  ],

  // ---- accommodation split -----------------------------------------------
  [
    /^הקבוצה לא ישנה באותו מלון: (.+)$/,
    (m) => {
      const groups = m[1].split("; ").map((part) => /^(.+?) ב-(.+) \((H-[A-Z]{3}-\d+)\)$/.exec(part));
      if (groups.some((group) => group === null)) return null;
      const parts: string[] = [];
      for (const group of groups) {
        const who = names(group![1]);
        if (who === null) return null;
        parts.push(`${who} at ${group![3]}`);
      }
      return `The group does not sleep in the same hotel: ${parts.join("; ")}`;
    },
  ],
  [
    /^הקבוצה מפוצלת בין (\d+) מלונות; הפיצול אינו אילוץ קשיח ואינו נפסל$/,
    (m) => `The group is split between ${m[1]} hotels; staying together is not a hard rule, so this is recorded and not rejected`,
  ],
  [
    /^(?:נימוק כפי שנרשם בהצעת סוכן הלוגיסטיקה \(לא אומת בנפרד\): "([\s\S]*)"|סוכן הלוגיסטיקה לא רשם נימוק לפיצול)\. עובדות מאומתות מנתוני המלונות: (.+)\. בנתונים אין מידע על המרחק בין המלונות, ולכן הנוסעים לא נמצאים באותו מקום בלילה$/,
    (m) => {
      const facts = m[2].split("; ").map((part) =>
        /^(H-[A-Z]{3}-\d+): (\d+) כוכבים, (\d+) מדרגות, (שקט|לא מסומן כשקט), (\d+) ₪ ללילה לחדר יחיד ו-(\d+) ₪ לחדר זוגי$/.exec(part),
      );
      if (facts.some((fact) => fact === null)) return null;
      const listed = facts
        .map(
          (fact) =>
            `${fact![1]}: ${fact![2]} stars, ${fact![3]} steps, ${fact![4] === "שקט" ? "quiet" : "not marked quiet"}, ` +
            `${money(fact![5])} per night for a single room and ${money(fact![6])} for a double`,
        )
        .join("; ");
      const why =
        m[1] !== undefined
          ? `The Logistics Agent’s note as recorded (not verified separately; original wording kept): “${m[1]}”`
          : "The Logistics Agent did not record a reason for the split";
      return `${why}. Verified facts from the hotel records: ${listed}. The data has no information about the distance between the hotels, so the travelers are not in the same place at night`;
    },
  ],

  // ---- shared accommodation ----------------------------------------------
  [/^קיים מלון מאומת שמתאים לכל הקבוצה, והתוכנית המאושרת מפצלת אותה$/, () => "A verified hotel fits the whole group, and the approved plan splits it"],
  [/^הקבוצה מפוצלת בתוכנית המאושרת$/, () => "The group is split in the approved plan"],
  [
    /^לינה משותפת ב-(H-[A-Z]{3}-\d+) עומדת בכל האילוצים הקשיחים ועולה (\d+) ₪ בלוגיסטיקה, לעומת (\d+) ₪ בחבילה שנבחרה$/,
    (m) => `Shared lodging at ${m[1]} meets every hard constraint and costs ${money(m[2])} in logistics, against ${money(m[3])} in the chosen package`,
  ],
  [
    new RegExp(`^אין ב-${CITY} \\((?:ETH|ATH|LON)\\) מלון אחד שמתאים לכל הקבוצה$`),
    (m) => `No single hotel in ${city(m[1])} fits the whole group`,
  ],
  [/^הקבוצה מפוצלת כי לינה משותפת אינה אפשרית$/, () => "The group is split because shared lodging is not possible"],
  [
    /^(H-[A-Z]{3}-\d+: .+)$/,
    (m) => {
      const hotels = m[1].split("; ").map((part) => /^(H-[A-Z]{3}-\d+): (.+)$/.exec(part));
      if (hotels.some((hotel) => hotel === null)) return null;
      const parts = hotels.map((hotel) => {
        const why = sharedBlockers(hotel![2]);
        return why === null ? null : `${hotel![1]}: ${why}`;
      });
      return parts.every((part) => part !== null) ? parts.join("; ") : null;
    },
  ],
  [
    /^הקבוצה לנה יחד ב-(H-[A-Z]{3}-\d+), ולינה משותפת במלון השקט (H-[A-Z]{3}-\d+) (?:אינה אפשרית: (.+)|הייתה עולה (\d+) ₪ יותר בלוגיסטיקה|הייתה אפשרית בלי תוספת עלות, ולא נבחרה)$/,
    (m) => {
      const head = `The group sleeps together at ${m[1]}, and sharing the quiet hotel ${m[2]}`;
      if (m[3] !== undefined) {
        const why = sharedBlockers(m[3]);
        return why === null ? null : `${head} is not possible: ${why}`;
      }
      if (m[4] !== undefined) return `${head} would have cost ${money(m[4])} more in logistics`;
      return `${head} was possible at no extra cost, and it was not chosen`;
    },
  ],

  // ---- traveler alone in a hotel -----------------------------------------
  [
    new RegExp(`^${NAME} לן/ה לבד ב-(H-[A-Z]{3}-\\d+(?:, H-[A-Z]{3}-\\d+)*) ב-(\\d+) לילות, ושאר הקבוצה במלון אחר$`),
    (m) => `${name(m[1])} sleeps alone at ${m[2]} for ${m[3]} nights, while the rest of the group is in another hotel`,
  ],
  [new RegExp(`^${NAME} נשאר/ת לבד במלון בתוכנית המאושרת$`), (m) => `${name(m[1])} stays alone in that hotel in the approved plan`],
  [
    new RegExp(`^אין סידור לינה שעומד בכל האילוצים הקשיחים ובו ${NAME} חולק/ת מלון עם מטיילים אחרים$`),
    (m) => `No lodging arrangement that meets every hard constraint lets ${name(m[1])} share a hotel with other travelers`,
  ],
  [
    new RegExp(`^כל סידור מאומת שבו ${NAME} לא לבד מוציא את (.+) ממלון שקט; הזול מביניהם עולה (\\d+) ₪ בסך הכול$`),
    (m) => {
      const who = names(m[2]);
      return who === null
        ? null
        : `Every verified arrangement in which ${name(m[1])} is not alone takes ${who} out of a quiet hotel; the cheapest of them costs ${money(m[3])} in total`;
    },
  ],
  [
    new RegExp(
      `^הסידור המאומת הזול ביותר שבו ${NAME} לא לבד, בלי להוציא מטייל שביקש שקט ממלון שקט, עולה (\\d+) ₪ בסך הכול, ` +
        `(?:לא יותר מהתוכנית \\((\\d+) ₪\\), והוא לא נבחר|(\\d+) ₪ יותר מהתוכנית|אבל מגדיל את החריגה מהתקרות האישיות ב-(\\d+) ₪)$`,
    ),
    (m) => {
      const head = `The cheapest verified arrangement in which ${name(m[1])} is not alone, without taking a traveler who asked for quiet out of a quiet hotel, costs ${money(m[2])} in total`;
      if (m[3]) return `${head}, no more than the plan (${money(m[3])}), and it was not chosen`;
      if (m[4]) return `${head}, ${money(m[4])} more than the plan`;
      return `${head}, but it increases the personal cap overruns by ${money(m[5])}`;
    },
  ],

  // ---- wishes ------------------------------------------------------------
  [
    new RegExp(`^${NAME} ביקש/ה שקט, והמלון \\((.+)\\) לא מסומן כשקט$`),
    (m) => `${name(m[1])} asked for quiet, and the hotel (${idList(m[2])}) is not marked quiet`,
  ],
  [new RegExp(`^${NAME} לן/ה ב-(.+)$`), (m) => `${name(m[1])} stays at ${idList(m[2])}`],
  [new RegExp(`^אין ב-${CITY} \\((?:ETH|ATH|LON)\\) מלון שמסומן כשקט$`), (m) => `No hotel in ${city(m[1])} is marked quiet`],
  [
    /^המלון השקט (H-[A-Z]{3}-\d+) עולה (\d+) ₪ ללילה בחדר יחיד ו-(\d+) ₪ ללילה בחדר זוגי, והוא לא נבחר בחבילה המאומתת(?:; (.+))?$/,
    (m) => {
      const first = `The quiet hotel ${m[1]} costs ${money(m[2])} per night for a single room and ${money(m[3])} for a double, and it was not chosen in the verified package`;
      if (!m[4]) return first;
      const rest = translateTemplate(m[4]);
      return rest ? `${first}; ${rest}` : null;
    },
  ],
  [
    new RegExp(`^${NAME} ביקש/ה (טבע|חיי לילה), ואין לו/ה פעילות (?:טבע|חיי לילה) בתוכנית$`),
    (m) => `${name(m[1])} asked for ${WISH[m[2]]}, and the plan has no ${WISH[m[2]]} activity for them`,
  ],
  [
    new RegExp(`^התוכנית נשארת בלי פעילות (טבע|חיי לילה) ל${NAME}$`),
    (m) => `The plan stays without a ${WISH[m[1]]} activity for ${name(m[2])}`,
  ],
  [
    new RegExp(`^(.+?) היו מותרות ל${NAME} לפי הנתונים, והתוכנית המאושרת לא כוללת אותן(.*)$`),
    (m) => {
      const base = `${idList(m[1])} were allowed for ${name(m[2])} according to the data, and the approved plan does not include them`;
      const tail = m[3];
      if (!tail) return base;
      let more = /^; (A-[A-Z]{3}-\d+) \(הזולה מביניהן\) עולה (\d+) ₪ לאדם, ונשארו בתקציב הקבוצה רק (\d+) ₪$/.exec(tail);
      if (more) return `${base}; ${more[1]} (the cheapest of them) costs ${money(more[2])} per person, and only ${money(more[3])} was left in the group budget`;
      more = new RegExp(`^; (A-[A-Z]{3}-\\d+) \\(הזולה מביניהן\\) עולה (\\d+) ₪, ונשארו ל${NAME} בתקרה האישית רק (\\d+) ₪$`).exec(tail);
      if (more) return `${base}; ${more[1]} (the cheapest of them) costs ${money(more[2])}, and only ${money(more[4])} was left of ${name(more[3])}’s personal cap`;
      more = /^; (A-[A-Z]{3}-\d+) \(הזולה מביניהן\) עולה (\d+) ₪ ונשאר מקום בתקציב \((\d+) ₪ לקבוצה\), כך שזו בחירת תכנון ולא אילוץ$/.exec(tail);
      if (more) return `${base}; ${more[1]} (the cheapest of them) costs ${money(more[2])} and there was room in the budget (${money(more[3])} for the group), so this was a planning choice and not a constraint`;
      return null;
    },
  ],
  [
    new RegExp(`^פעילויות ה(טבע|חיי לילה) ביעד \\((.+)\\) לא מותרות ל${NAME} באף יום בטיול$`),
    (m) => `The ${WISH[m[1]]} activities at the destination (${idList(m[2])}) are not allowed for ${name(m[3])} on any day of the trip`,
  ],

  // ---- relaxations and exclusions ----------------------------------------
  [
    new RegExp(`^${CITY} \\((?:ETH|ATH|LON)\\) היא יעד בארץ, וההנהלה (?:דרשה חו"ל|דורשת יעד בחו"ל)$`),
    (m) => `${city(m[1])} is a domestic destination, and management required a trip abroad`,
  ],
  [new RegExp(`^${NAME} נוסע/ת רק אם כלל הדרכון לא נאכף$`), (m) => `${name(m[1])} travels only if the passport rule is not enforced`],
  [new RegExp(`^${NAME} לא נוסע/ת בחלופה הזאת$`), (m) => `${name(m[1])} does not travel in this alternative`],
  [
    /^החלופה כוללת רק את (.+)$/,
    (m) => {
      const who = names(m[1]);
      return who === null ? null : `The alternative includes only ${who}`;
    },
  ],
  [
    new RegExp(
      `^בלי ${NAME} החבילה הזולה המאומתת ב-${CITY} \\((?:ETH|ATH|LON)\\) עולה (\\d+) ₪; זו הצעה לבחירת מי שנשאר בבית, ולא חסם שקשור ל${NAME} עצמו/ה$`,
    ),
    (m) =>
      `Without ${name(m[1])} the cheapest verified package in ${city(m[2])} costs ${money(m[3])}; this is a proposal about who stays home, not a blocker related to ${name(m[4])}`,
  ],

  // ---- screening blockers (violated_constraints) ---------------------------
  [
    new RegExp(
      `^${CITY} \\((?:ETH|ATH|LON)\\): הדרכון של (.+) בתוקף עד (\\d{4}-\\d{2}-\\d{2}), ובאזור שנגן הוא צריך להיות בתוקף לפחות עד (\\d{4}-\\d{2}-\\d{2}) \\(3 חודשים אחרי היציאה ב-(\\d{4}-\\d{2}-\\d{2})\\)$`,
    ),
    (m) => {
      const who = names(m[2]);
      return who === null ? null : `${city(m[1])}: ${who}’s passport is valid until ${m[3]}, and in the Schengen area it must be valid until at least ${m[4]} (3 months after the ${m[5]} departure)`;
    },
  ],
  [
    new RegExp(
      `^${CITY} \\((?:ETH|ATH|LON)\\): הדרכון של (.+) בתוקף עד (\\d{4}-\\d{2}-\\d{2}), והוא צריך להיות בתוקף עד סוף השהות \\((\\d{4}-\\d{2}-\\d{2})\\)$`,
    ),
    (m) => {
      const who = names(m[2]);
      return who === null ? null : `${city(m[1])}: ${who}’s passport is valid until ${m[3]}, and it must be valid until the end of the stay (${m[4]})`;
    },
  ],
  [
    new RegExp(
      `^${CITY} \\((?:ETH|ATH|LON)\\): החבילה הזולה ביותר שעומדת בכל שאר האילוצים \\(תחבורה, לינה, מסמכים ותחבורה מקומית, בלי אף פעילות\\) עולה (\\d+) ₪, מעל תקציב הקבוצה של (\\d+) ₪$`,
    ),
    (m) =>
      `${city(m[1])}: the cheapest package that meets every other constraint (transport, lodging, documents and local transport, with no activities at all) costs ${money(m[2])}, above the group budget of ${money(m[3])}`,
  ],
  [
    new RegExp(`^${CITY} \\((?:ETH|ATH|LON)\\): העלות המינימלית של (.+) היא (\\d+) ₪, מעל התקרה האישית של (\\d+) ₪$`),
    (m) => {
      const who = names(m[2]);
      return who === null ? null : `${city(m[1])}: the minimum cost for ${who} is ${money(m[3])}, above the personal cap of ${money(m[4])}`;
    },
  ],
  [
    new RegExp(`^${CITY} \\((?:ETH|ATH|LON)\\): אין חבילה שעומדת גם בתקציב הקבוצה \\((\\d+) ₪\\) וגם בתקרות האישיות$`),
    (m) => `${city(m[1])}: no package meets both the group budget (${money(m[2])}) and the personal caps`,
  ],
  [
    new RegExp(`^${CITY} \\((?:ETH|ATH|LON)\\): אין מלון עם עד (\\d+) מדרגות עבור (.+)$`),
    (m) => {
      const who = names(m[3]);
      return who === null ? null : `${city(m[1])}: no hotel with at most ${m[2]} steps for ${who}`;
    },
  ],
  [
    new RegExp(`^${CITY} \\((?:ETH|ATH|LON)\\): אין תחבורה (הלוך|חזור) שפועלת ביום (ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת)$`),
    (m) => `${city(m[1])}: no ${m[2] === "הלוך" ? "outbound" : "return"} transport operates on ${WEEKDAY[m[3]]}`,
  ],
  [new RegExp(`^${CITY} \\((?:ETH|ATH|LON)\\): היעד לא מותר בתרחיש$`), (m) => `${city(m[1])}: the destination is not allowed in this scenario`],

  // ---- participation -----------------------------------------------------
  [
    new RegExp(`^${NAME} משתתף/ת ב-(\\d+) פעילויות בתוכנית המאושרת$`),
    (m) => `${name(m[1])} takes part in ${m[2]} activities in the approved plan`,
  ],
];

const PARTICIPATION_ISSUE = new RegExp(`^${NAME} לא משתתף/ת ב-(\\d+) מתוך (\\d+) הפעילויות המשותפות(?:; ל${NAME} אין פעילות ב-(.+))?$`);
const EMPTY_DAYS_ONLY = new RegExp(`^ל${NAME} אין פעילות ב-(.+)$`);

function participationIssue(text: string): string | null {
  const full = PARTICIPATION_ISSUE.exec(text);
  if (full) {
    const base = `${name(full[1])} does not take part in ${full[2]} of the ${full[3]} shared activities`;
    return full[5] ? `${base}; ${name(full[4])} has no activity on ${full[5]}` : base;
  }
  const empty = EMPTY_DAYS_ONLY.exec(text);
  return empty ? `${name(empty[1])} has no activity on ${empty[2]}` : null;
}

function participationClause(clause: string): string | null {
  let m = new RegExp(`^ב-(.+) יש יותר מדרגות מהמקסימום של ${NAME}, (\\d+) מדרגות$`).exec(clause);
  if (m) return `Too many steps for ${name(m[2])} (maximum ${m[3]} steps): ${idList(m[1])}`;
  m = new RegExp(`^(.+) לא מתאימות לתזונה הצמחונית של ${NAME}$`).exec(clause);
  if (m) return `Not suitable for ${name(m[2])}’s vegetarian diet: ${idList(m[1])}`;
  m = new RegExp(`^${NAME} מוכן/ה לפעילויות ביום ההגעה רק מ-(\\d{2}:\\d{2}), ו-(.+) מתחילות קודם$`).exec(clause);
  if (m) return `${name(m[1])} is ready for activities on arrival day only from ${m[2]}; starting earlier: ${idList(m[3])}`;
  m = new RegExp(`^ביום החזרה ${NAME} צריך/ה לצאת ב-(\\d{2}:\\d{2}), ו-(.+) נגמרות מאוחר יותר$`).exec(clause);
  if (m) return `On the return day ${name(m[1])} must leave at ${m[2]}; ending later: ${idList(m[3])}`;
  m = new RegExp(`^העלות האישית המאומתת של ${NAME} היא (\\d+) ₪ מתוך תקרה של (\\d+) ₪, והצטרפות ל-(.+) הייתה חורגת מהתקרה$`).exec(clause);
  if (m) return `${name(m[1])}’s verified personal cost is ${money(m[2])} of a ${money(m[3])} cap, and joining ${idList(m[4])} would have exceeded the cap`;
  m = new RegExp(`^עלות התוכנית (\\d+) ₪ מתוך תקציב של (\\d+) ₪, והצטרפות של ${NAME} ל-(.+) הייתה חורגת מהתקציב$`).exec(clause);
  if (m) return `The plan costs ${money(m[1])} of a ${money(m[2])} budget, and ${name(m[3])} joining ${idList(m[4])} would have exceeded the budget`;
  m = new RegExp(`^(.+): בחירת תכנון ולא אילוץ קשיח; ${NAME} היה/תה רשאי/ת להצטרף ויכול/ה לממן כל אחת מהן בנפרד$`).exec(clause);
  if (m) return `${idList(m[1])}: a planning choice, not a hard constraint; ${name(m[2])} was allowed to join and could afford each one separately`;
  m = new RegExp(`^ב-(\\d{4}-\\d{2}-\\d{2}): בחירת תכנון; פעילות מותרת וזולה ל${NAME} באותו יום היא (A-[A-Z]{3}-\\d+) ב-(\\d+) ₪$`).exec(clause);
  if (m) return `On ${m[1]}: a planning choice; an allowed and cheap activity for ${name(m[2])} that day is ${m[3]} at ${money(m[4])}`;
  m = new RegExp(`^ב-(\\d{4}-\\d{2}-\\d{2}) אין פעילות מותרת ל${NAME} שמתאימה ליתרת התקציב שלו/ה$`).exec(clause);
  if (m) return `On ${m[1]} there is no allowed activity for ${name(m[2])} that fits the remaining budget`;
  return null;
}

/** The English version of a templated Hebrew sentence, or `null` when the sentence is not a known template. */
export function translateTemplate(hebrew: string): string | null {
  for (const [pattern, build] of RULES) {
    const match = pattern.exec(hebrew);
    if (match) return build(match);
  }
  const issue = participationIssue(hebrew);
  if (issue) return issue;
  // Some clauses contain their own "; " (planning choice; what was allowed), so their second half is rejoined.
  const clauses = hebrew.split("; ").reduce<string[]>((joined, part) => {
    if ((part.startsWith("פעילות מותרת וזולה ל") || /^\S+ היה\/תה רשאי\/ת להצטרף/.test(part)) && joined.length > 0) joined[joined.length - 1] += `; ${part}`;
    else joined.push(part);
    return joined;
  }, []);
  if (clauses.length > 0) {
    const translated = clauses.map(participationClause);
    if (translated.every((item) => item !== null)) return translated.join("; ");
  }
  return null;
}
