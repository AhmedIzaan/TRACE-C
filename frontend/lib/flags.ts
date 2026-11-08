/** The pipeline writes sheet flags as short log lines. These turn them into sentences a reviewer can act on. */
export type FlagText = { text: string; items?: string[] };

const quote = (s: string) => `“${s}”`;

/** Checks on our own reading (the number came from the image only; two view boxes overlap). They say how
 * sure the tool is, not what is wrong with the sheet, so they lower the confidence but are not shown as problems. */
const INTERNAL = [/^sheet number .+ is not in the text \(read from image\)$/, /^view boxes overlap: /];
export const isInternalFlag = (flag: string) => INTERNAL.some((r) => r.test(flag));
/** The flags a reviewer should see, in sentences. */
export const sheetFlags = (flags: string[]) => flags.filter((f) => !isInternalFlag(f));

export function describeFlag(flag: string): FlagText {
  let m: RegExpMatchArray | null;
  if (flag === "sheet not read") return { text: "This sheet could not be read." };
  if (flag === "sheet number not found") return { text: "No sheet number was found on this sheet." };
  if (flag === "sheet title not found") return { text: "No sheet title was found on this sheet." };
  if ((m = flag.match(/^sheet number (.+) is not in the text \(read from image\)$/)))
    return { text: `The number ${m[1]} was read from the image. It is not in the page text, so check it by eye.` };
  if ((m = flag.match(/^bookmark says (.+)$/))) return { text: `The PDF bookmark calls this sheet ${m[1]}.` };
  if ((m = flag.match(/^sheet index title: (.+)$/))) return { text: `The sheet index titles this sheet ${quote(m[1])}, which differs from the title block.` };
  if ((m = flag.match(/^sheet (.+) is not in the sheet index$/))) return { text: `Sheet ${m[1]} is not listed in the sheet index.` };
  if ((m = flag.match(/^view boxes overlap: (.+)$/)))
    return { text: `Views ${m[1]} overlap on the page, so a callout to one of them may land on the wrong view.` };
  if ((m = flag.match(/^possible missed references \((\d+)\): ([\s\S]+)$/))) {
    const n = Number(m[1]);
    return {
      text: `The tool may have missed ${n === 1 ? "one callout" : `${n} callouts`} on this sheet, so ${n === 1 ? "it was" : "they were"} not checked. This is a gap in the tool's reading, not a problem with the sheet.`,
      items: m[2].split("; "),
    };
  }
  return { text: flag.charAt(0).toUpperCase() + flag.slice(1) + (/[.!?]$/.test(flag) ? "" : ".") };
}
