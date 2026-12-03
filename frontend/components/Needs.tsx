import type { PublicSlot } from "@/lib/api";
import { t } from "@/lib/i18n";
import { Tag } from "./ui";

const LABEL = { required: () => t("upload.required"), conditional: () => t("needs.conditional"), optional: () => t("upload.optional") } as const;

/** "What you'll need": the documents a permit type asks for, each with whether it is always, sometimes or never required (and why, in words). */
export default function Needs({ slots, tags = true }: { slots: PublicSlot[]; tags?: boolean }) {
  return (
    <ul className="needs">
      {slots.map((s) => (
        <li key={s.key} className="needs__item">
          <div className="needs__text">
            <span className="needs__label">{s.label}</span>
            {s.reason && <span className="needs__why">{s.reason}</span>}
            {s.help && <span className="helper">{s.help}</span>}
          </div>
          {tags && <Tag tone={s.requirement === "required" ? "blue" : "gray"}>{LABEL[s.requirement]()}</Tag>}
        </li>
      ))}
    </ul>
  );
}
