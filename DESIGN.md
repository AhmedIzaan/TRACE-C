---
version: alpha
name: TRACE-C-design-system
description: |
  TRACE-C wears the PostHog-derived system supplied by the founders (DESIGN-posthog.md): a friendly engineering-blog voice on a warm cream canvas. Olive-charcoal ink (#23251d) for headlines, olive-gray (#4d4f46) for body, white cards with thin olive hairlines and 6px radii, IBM Plex Sans in weights 400 to 700, and one saturated yellow-orange action (#f7a501). Nothing here is the PostHog brand: no hedgehog and no PostHog marks. The TRACE-C identity (the mark, the county badge, the drawn illustration kit, the journey strip, the boxed finding) sits on top, and the boxed finding uses a second, quieter colour: accent blue.

colors:
  primary: "#f7a501"        # the action (button-primary); `--cta` in code
  primary-pressed: "#dd9001"
  primary-active: "#b17816"
  on-primary: "#23251d"
  accent: "#2c84e0"         # what was found, where you are; `--primary` in code (name kept from the earlier system)
  accent-soft: "#dceaf6"
  focus: "#1d4ed8"
  focus-ring: "rgba(59,130,246,0.5)"
  link: "#0e6c94"           # source link-teal #1078a3 is 4.28:1 on the canvas; this is 4.8:1
  ink: "#23251d"
  body: "#4d4f46"
  mute: "#5f6157"           # source #6c6e63 is 4.4:1 on the canvas; this is 5.4:1
  ash: "#9b9c92"            # disabled only
  stone: "#b6b7af"
  hairline: "#bfc1b7"
  hairline-soft: "#dcdfd2"
  canvas: "#eeefe9"
  surface-soft: "#e5e7e0"
  surface-card: "#ffffff"
  surface-doc: "#fcfcfa"
  surface-dark: "#23251d"
  green: "#2c8c66"
  green-soft: "#d9eddf"
  red: "#cd4239"
  red-soft: "#f7d6d3"
  purple: "#7c44a6"
  purple-soft: "#e7d8ee"
  yellow-soft: "#fbeec6"

typography:
  family: IBM Plex Sans (400, 500, 600, 700; the source's 800 is not published for Plex, so display uses 700)
  mono: Source Code Pro (400, 500)
  display: 68px / 700 / 1.04 / -0.03em (landing hero only); page title 32px / 700 / 1.25 / -0.6px
  heading: 24px / 700, 20px / 700, 16px / 600
  body: 15px / 400 / 1.5 (workspace and forms); 16px to 18px on the landing page
  caption: 12px to 13px / 500 to 700
  button: 14px / 700

rounded:
  xs: 2px
  sm: 4px
  md: 6px      # `--r`: buttons, fields, cards, menus, dialogs
  lg: 8px
  full: 9999px # `--r-pill`: tags, the segmented switcher, count badges

spacing: { xxs: 2px, xs: 4px, sm: 8px, md: 12px, lg: 16px, xl: 24px, xxl: 32px, section: 80px }
---

# TRACE-C design system

The rulebook is the founders' PostHog-derived file; this document records how TRACE-C applies it. Tokens live in `frontend/app/styles/base.css` (`:root`), the identity layer and the shape layer in `identity.css`, brand components in `frontend/components/brand/`. The long analysis of the earlier system (IBM Carbon) is kept in `docs/design/ibm-carbon-reference.md` for history. The Carbon **icon library** (`@carbon/icons-react`) stays: it supplies outline icons only.

## Surfaces

| Surface | Mode | Who | Notes |
|---|---|---|---|
| Platform landing page (`/welcome`) | Persuade | A county building official deciding whether to try it | Cream canvas, soft accent bands, one yellow action, a dark close. See below. |
| Applicant portal (`/[county]/...`) | Persuade at the county landing, Operate in forms and status pages | Architects, engineers, owners; often on a phone | The county's name and logo lead. TRACE-C sits in the footer. |
| Review workspace (`/`, `/projects/...`) | Operate | County reviewers at a desk, long sessions | Dense and calm: 240px sidebar, white table cards, the drawing and the checking list stay on screen. |
| County admin and platform screens | Operate | County admins, platform staff | Plain forms and tables. |
| Sign-in, invitation, reset | Persuade (briefly) | Anyone | Form on the left, the drawn idea on the right at 1000px and up. |

## Colour roles

- **Canvas** `#eeefe9` is the page everywhere. Never pure white as a page. **Cards, fields, menus and dialogs are white** with a 1px `hairline` border and no shadow.
- **Yellow-orange (`--cta`)** is the one action: the primary button, the skip link. At most one per view where the layout allows (a county's landing and the viewer's "Mark checked and next" are the usual ones). Text on it is ink.
- **Blue (`--primary`, #2c84e0)** means *what was found* (the boxed place on a sheet, the thumbnail box, the mark's square) and *where you are* (current node, current tab underline, selected row, current nav icon). It is never an action colour.
- **Links** are teal `--link`, underlined with a hairline (the source leaves links un-underlined; contrast between teal and olive body text is under 3:1, so the underline stays).
- **Status** is state only and always comes with a word or icon: green (done, confirmed), yellow (needs a look), red (issue, blocking), blue soft (info, in progress), purple soft (reference). Tags are pills.
- **Soft notices** (`notice--blue/green/red/yellow`) are the system's tip/warning/success/info banners: soft tint, ink text, 6px radius.
- **Dark** (`#23251d`) is for code, the landing page's closing band and its sticky action bar. There is no dark hero.
- **County colours are data.** A county's own brand colour appears on its top-bar rule, its swatch and its own mark, never as a TRACE-C colour. The made-up counties on the landing page use theirs on a swatch and a 3px bar rule only.

## Type

IBM Plex Sans throughout. Hierarchy is built from weight (400 body, 500 to 600 labels, 700 headings and buttons) more than size. Page titles 32px/700 with -0.6px tracking; section titles 20px/700; table heads 12px/700; body 15px; helper text 12px in `--ink-helper`. Source Code Pro for record numbers, sheet numbers, counts and code. Uppercase only for eyebrows, tag-like labels and the example tag. Tabular numerals for every count and date.

## Shape and depth

6px radius on buttons, fields, cards, tables (`tablewrap`), menus and dialogs; 4px on small marks (checkbox, journey node, thumbnails); pills (9999px) for tags, count badges and the segmented switcher. Flat everywhere: hairlines separate things. The only shadow is the overflow menu panel.

## Components

- **Buttons**: 40px, 6px radius, 14px/700. Primary yellow; secondary and default soft surface; tertiary outlined in a hairline; ghost transparent. Small is 32px. Pressed states darken (`--cta-hover`, `--cta-pressed`).
- **Fields**: white, 1px hairline, 6px radius, 40px high. Focus is a 2px blue border with a translucent ring.
- **Segmented switcher** (`seg`): a soft pill track with an ink pill thumb and white text on the selected option.
- **Tabs**: transparent; the selected tab lifts to white with a blue underline.
- **Tables**: a white card with a hairline, a soft head row (12px/700), hairline row rules, a blue-soft selected row.
- **Side nav** (240px): on the canvas; the current link is a white pill with a blue icon. It shrinks to a 56px icon rail while the viewer is open.
- **Journey strip, form steps, review steps**: small rounded squares on a rail; done is ink with a check, current is a blue frame and blue dot, to do is empty.
- **Evidence thumbnail and viewer boxes**: the boxed region in blue on the page image.
- **Checking bar**: one cell per finding, ink once checked.

## The idea we draw

A finding is traced to a box on a sheet. That is the whole product, so it is the whole identity: viewfinder corner marks, a straight trace line, a blue square where it lands.

- **Mark** (`Mark.tsx`): four corner marks, a trace line, a blue square. **Lockup**: mark, `TRACE-C` (600, +0.08em), `Plan review` in muted ink. **County badge**: the county's logo or a monogram tile; counties are never shown as TRACE-C.
- **Illustration kit** (`Illustration.tsx`): scenes `trace`, `sheets`, `done`, `error`, `search`, `approved`, drawn from what we handle (sheets, grid bubbles, dimension lines, callout leaders). Flat, one stroke weight, the system's inks and the found-blue. This is where the source system uses a mascot; TRACE-C draws its own subject and never imitates another brand's character.

## Landing page (`/welcome`)

- **Rhythm**: cream bar and hero, four soft tiles (blue, green, purple, yellow), a soft-blue band (Your first Monday), cream (both sides), a soft-purple band (your county), cream (your numbers, questions), a dark close, cream footer. The source keeps marketing on one continuous cream sheet; the founders asked for colour in the sections, so soft accent bands are a deliberate extension here and only here (flat tints, no gradients).
- **Hero**: three short beats (up to 68px, 700), one sentence, one yellow primary (a pilot request when the pilot address is set, else the demo county), an outlined second action, a risk-reversal line, and a drawn sample sheet on a soft blue panel with three blue boxes landing in turn.
- **Your first Monday**: the drawing is pinned while four steps scroll past; the step nearest the middle sets its state (pile, scan, short list, decided with the corrections letter). Step text is always readable; the drawing is `aria-hidden`.
- **Conversion**: one action repeated (hero, sticky bar after the hero that hides at the close, closing form), a lower-commitment second action, objections in a native `details` accordion, a short form that opens the visitor's own email. No testimonials, customers or measured numbers exist: the figures strip is counted from the product; the estimator uses the visitor's own numbers; example figures are labelled "Example" until real ones replace them (`app/welcome/results.ts`).
- Sample sheets, findings, letters and counties are made up and say so.
- **Components borrowed from a reference marketing site, adapted** (structure and interaction only; no copy, logos, claims or colours): an announcement strip (soft green, one link); a menu of two dropdowns whose items each carry a one-line description (one Menu panel on a phone; the dropdown panel is a menu, so it may use the system's one shadow); rolling-digit figures (a column of 0 to 9 per digit that slides into place once); a statement sentence whose words darken as it scrolls through; a vertical-tab showcase with one dark panel (white sample cards inside it); a peeking carousel of the six checks (scroll-snap, arrows and dots, a drawn cut of the sample sheet per card); a split "why it is different" panel (white lead, dark list). The cuts carry viewfinder corner marks, the identity's own device, and the photographs carry a single drafting-ruler tick scale along their top edge.
- **Photography (landing page only).** The source system uses no photography; the founders asked for photographs of people here. Rules: real stock photographs of people at work in professional settings (a job site, an office with plans, daylight), free-licence (Unsplash License) and downloaded into `frontend/public/welcome/` with provenance and licence in `SOURCES.md`; never presented as customers, endorsements or testimonials (alt text says "Stock photo" and a footer line credits the photographers); no readable third-party company names or logos at display size; shown at 6px to 8px radius inside a flat tinted panel, with no filters, shadows or offset slabs; a short, calm cross-fade only. The product itself is still drawn, never photographed.

## Motion

- One easing for things that arrive, `--ease-expo` (cubic-bezier .16, 1, .3, 1), 280 to 700ms. Pages rise 8px once. Rows stagger in. The trace line draws once on the sign-in and landing drawings; the blue node lands with a short overshoot.
- State changes ease 110 to 280ms. Nothing loops except loading sweeps. On the landing page: hero entrance and box landings once, sheet drift on scroll, sections rise once (`Reveal`), the active step brightens.
- `prefers-reduced-motion: reduce` turns it all off and shows end states.

## Responsive

- Landing: single column below 1000px; the Monday drawing stays pinned at the top on phones (and unpins on short screens); the section links move into a bar row below 720px.
- Workspace: tables hide `data-col="low"` below 1040px and `data-col="mid"` below 760px of the main area; the sidebar becomes an icon rail below 1100px and a bottom bar below 640px; the viewer becomes a full-width panel.
- Bar: search hides at 560px, the user's name at 1100px, "Log out" shrinks to the icon at 860px. Touch targets 40px+ on the portal.

## Do not

- No drop shadows on cards; no gradients (colour is flat); no pure-white page; no full-bleed dark hero.
- No second yellow-orange element competing with the primary action; no blue buttons.
- Do not use another brand's mascot or marks.
- No icon-over-heading card grids as page structure; no gradient text; no side-stripe accents.
- No new colour for a one-off: use a token. County colours are data.

## Where this departs from the source file

The source `DESIGN-posthog.md` is a marketing and docs system and documents no in-product chrome. Departures, all deliberate: base text 15px (workspace density); `mute` darkened to #5f6157 and `link` to #0e6c94 for AA contrast on the canvas; weight 800 replaced by 700 (not published for Plex); a second semantic colour (blue) for "found" and "where you are"; links underlined; the landing page's soft accent bands and dark close; a drawn illustration kit instead of a mascot (the product is drawn; only the landing page carries stock photographs of people); navigation counts are neutral pills (red is kept for issues); a soft blue ring (an outline, not a shadow) marks the applicant's own step on the journey strip; the top-bar rule shows the county's own colour (data) on staff screens too, so a county that picked blue shows a blue rule.
