import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";

/** The six checks, each with its own small drawing of what the system would point at (not six cuts of one sheet): two values that disagree, a callout to a sheet that is not there, an expired seal,
 * a report number that differs, a missing sheet in the index, a code edition that is not the one in force. All made up for this page; decorative, the sentence beside each says the same in words. */
const k = (key: string) => t(key as MessageKey);

function Vis({ n }: { n: number }) {
  if (n === 1) return (
    <div className="vs vs--pair">
      <span className="vs__cell">{"3,000 psf"}</span>
      <span className="vs__ne">{"≠"}</span>
      <span className="vs__cell vs__cell--hit">{"2,500 psf"}</span>
    </div>
  );
  if (n === 2) return (
    <div className="vs vs--callout">
      <span className="vs__bubble"><b>4</b><i>S-501</i></span>
      <span className="vs__leader" />
      <span className="vs__ghost">{t("welcome.cg.notinset")}</span>
    </div>
  );
  if (n === 3) return (
    <div className="vs vs--seal">
      <span className="vs__ring"><span className="vs__wave" /></span>
      <div><span className="vs__exp">{"EXP. 06/30/2025"}</span><span className="tag tag--text tag--red">{t("welcome.cg.expired")}</span></div>
    </div>
  );
  if (n === 4) return (
    <div className="vs vs--lines">
      <span>{"Report No. 2019-114"}</span>
      <span className="vs__hit">{"Report No. 2019-141"}</span>
      <span className="tag tag--text">{t("welcome.cg.differs")}</span>
    </div>
  );
  if (n === 5) return (
    <ul className="vs vs--index">
      {["S-101", "S-102", "S-103", "S-104"].map((s) => <li key={s} data-missing={s === "S-103"}><span className="mono">{s}</span>{s === "S-103" && <span className="tag tag--text tag--yellow">{t("welcome.cg.missing")}</span>}</li>)}
    </ul>
  );
  return (
    <div className="vs vs--lines">
      <span className="vs__hit">{"IBC 2018 §1807.2"}</span>
      <span>{"IBC 2021 §1807.2"}</span>
      <span className="tag tag--text">{t("welcome.cg.inforce")}</span>
    </div>
  );
}

export default function ChecksGrid() {
  return (
    <ul className="cg" aria-label={t("welcome.ck.aria")}>
      {[1, 2, 3, 4, 5, 6].map((n) => (
        <li key={n} className="cg__card" data-reveal data-reveal-delay={(n - 1) * 70}>
          <div className="cg__vis" aria-hidden><Vis n={n} /></div>
          <h3 className="wl-h4">{k(`welcome.ck.${n}.title`)}</h3>
          <p>{k(`welcome.ck.${n}.text`)}</p>
        </li>
      ))}
    </ul>
  );
}
