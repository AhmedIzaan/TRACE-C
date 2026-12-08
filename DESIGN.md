---
version: alpha
name: TRACE-C-design-system
description: |
  TRACE-C wears the Cohere-derived system supplied by the founders (DESIGN-cohere.md): a controlled, enterprise editorial voice on a white canvas. Near-black ink (#212121) and a near-black pill action (#17171c), soft-stone surfaces (#eeece7), thin cool hairlines (#d9d9dd), 8px cards and 22px media cards, light weights (400, 500), Inter for the interface and Space Grotesk for display (the documented stand-ins for the proprietary Unica77 and CohereText). Deep green (#003c33) for the product bands. Nothing here is the Cohere brand: no Cohere marks, imagery or copy. The TRACE-C identity (the mark, the county badge, the drawn illustration kit, the journey strip, the boxed finding) sits on top, and the boxed finding uses action blue.

colors:
  primary: "#17171c"        # the action (button-primary, a near-black pill); `--cta` in code
  primary-hover: "#3a3a44"
  on-primary: "#ffffff"
  found: "#ff7759"          # what was found and where you are (boxes, the logo square, current steps); the system's coral, a warm product marker; `--primary` in code, never text
  action-blue: "#1863dc"    # link hover and editorial emphasis only
  focus: "#4c6ee6"
  form-focus: "#9b60aa"     # the text-input focus border
  ink: "#212121"
  body: "#616161"
  mute: "#5f5f6e"           # helper text; source slate #75758a is 4.4:1 on soft stone, this is 5.4:1
  ash: "#93939f"            # disabled only
  hairline: "#d9d9dd"
  hairline-soft: "#e5e7eb"
  canvas: "#ffffff"
  surface-soft: "#f6f5f1"
  stone: "#eeece7"          # product cards, media cards, soft blocks
  green-deep: "#003c33"     # dark product bands and the close
  green-wash: "#edfce9"
  blue-wash: "#f1f5ff"
  coral: "#ff7759"          # taxonomy chips only
  coral-soft: "#ffad9b"
  green: "#2c8c66"
  red: "#cd4239"
  purple: "#7c44a6"

typography:
  family: Inter (400, 500) for the interface; Space Grotesk (400, 500) for display; Source Code Pro (400, 500) for data
  display: up to 96px / 400 / 1.0 / -0.02em (landing hero and close only); page title 32px / 400 / 1.2
  heading: 48px, 32px, 24px at 400; 20px at 500
  body: 16px / 400 / 1.5; lead 18px to 20px
  caption: 12px to 14px / 400 to 500
  button: 14px / 500

rounded:
  xs: 4px      # `--r-sm`: fields, thumbnails, small marks
  sm: 8px      # `--r`: cards, menus, dialogs
  md: 16px     # `--r-md`: grouped blocks on a phone
  lg: 22px     # `--r-lg`: signature media cards and bands
  xl: 30px     # `--r-xl`: taxonomy chips
  pill: 9999px # `--r-pill`: buttons, tags, the segmented switcher

spacing: { xxs: 2px, xs: 6px, sm: 8px, md: 12px, lg: 16px, xl: 24px, xxl: 32px, section: 80px }
---

# TRACE-C design system

The rulebook is the founders' Cohere-derived file, kept in `docs/design/cohere-reference.md`; this document records how TRACE-C applies it. Tokens live in `frontend/app/styles/base.css` (`:root`), the identity layer and the shape layer in `identity.css`, brand components in `frontend/components/brand/`. Icons are thin-line outline icons (Lucide, 1.75 stroke) behind one wrapper, `frontend/components/icons.tsx`, which keeps the names the code uses; an icon takes its colour from `color`. The illustration kit is the system's own drawn line style.

## Surfaces

| Surface | Mode | Who | Notes |
|---|---|---|---|
| Platform landing page (`/welcome`) | Persuade | A county building official deciding whether to try it | White canvas, soft-stone media cards, deep-green bands, one near-black action. See below. |
| Applicant portal (`/[county]/...`) | Persuade at the county landing, Operate in forms and status pages | Architects, engineers, owners; often on a phone | The county's name and logo lead. TRACE-C sits in the footer. |
| Review workspace (`/`, `/projects/...`) | Operate | County reviewers at a desk, long sessions | Dense and calm: 240px sidebar, white table cards, the drawing and the checking list stay on screen. |
| County admin and platform screens | Operate | County admins, platform staff | Plain forms and tables. |
| Sign-in, reset, verify, invitation | Operate | Anyone | See Sign-in below. No product sales line or drawing beside a form. |

## Colour roles

- **Canvas** `#ffffff` is the page everywhere. **Cards, fields, menus and dialogs are white** with a 1px `hairline` border and no shadow. **Soft stone** `#eeece7` is for media cards, soft blocks and secondary buttons; pale green and pale blue washes sit behind grouped content.
- **Near-black (`--cta`, #17171c)** is the one action: the primary pill button, the skip link, the sticky bar. At most one per view where the layout allows. On the deep-green bands and the sticky bar the primary flips to a white pill with ink text.
- **Coral (`--primary`, #ff7759)** means *what was found* (the boxed place on a sheet, the thumbnail and viewer boxes, the logo's square) and *where you are* (the current step's mark). It is a marker, never text and never a button fill.
- **Links** are ink and underlined (the system: "most link text" is ink); the action blue `#1863dc` shows on hover and nowhere else. Focus is the system's focus blue `#4c6ee6`; text-input focus is its violet `#9b60aa`.
- **Coral** is also used on small taxonomy chips. Never a broad surface, never an action.
- **Status** is state only and always comes with a word or icon: green (done, confirmed), yellow (needs a look), red (issue, blocking), blue soft (info, in progress), purple soft (reference). Tags are pills.
- **Deep green** (`#003c33`) is the product band: Your first Monday, the "why it is different" list and the closing band. Text on it is white; sample cards inside it stay white.
- **County colours are data.** A county's own brand colour appears on its top-bar rule, its swatch and its own mark, never as a TRACE-C colour.

## Type

Inter for the interface and Space Grotesk for display (hero, closing heading, county landing title), both at light weights: 400 for headings and body, 500 for labels and buttons. Hierarchy comes from size, spacing and surface contrast, not bold. Page titles 32px/400; section titles 20px/500; table heads 12px/500; body 16px; helper text 12px in `--ink-helper`. Source Code Pro for record numbers, sheet numbers, counts and code, and for small uppercase system labels. Tabular numerals for every count and date. Display type is tight (line-height 1.0 to 1.1, -0.02em), at most one oversized headline per view.

## Shape and depth

8px on cards, tables, menus and dialogs; 4px on fields and small marks; 22px on media cards and bands; pills for buttons, tags and the segmented switcher. Flat everywhere: hairlines and surface changes separate things. The only shadow is the overflow and dropdown menu panel.

## Components

- **Buttons**: 40px pill, 14px/500. Primary near-black; secondary soft stone; tertiary outlined in ink; ghost transparent. A second action in a hero is an underlined text link (`wl-textlink`). Small is 32px.
- **Fields**: white, 1px hairline, 4px radius, 40px high. Focus is a violet border with a translucent ring.
- **Segmented switcher** (`seg`): a pill track; each option is as wide as its words, the chosen one an ink pill with white text. On phones the options wrap inside the track.
- **Tabs**: words on a hairline rule, the chosen one ink and underlined; they wrap on phones. Switchers filter a list; tabs change what a page shows.
- **Tables**: a white card with a hairline, a soft head row, hairline row rules, a pale-blue selected row.
- **Side nav** (240px): the current link is a soft pill with a blue icon. It shrinks to a 56px icon rail while the viewer is open.
- **Journey strip, form steps, review steps**: small rounded squares on a rail; done is ink with a check, current is a blue frame and blue dot, to do is empty.
- **Evidence thumbnail and viewer boxes**: the boxed region in blue on the page image.
- **Viewer layers**: one chip per kind of box. Views (drawn plans, sections, details: dotted) and Images (pasted photos, maps, scans: dashed, thin) are on by default; Other areas (title blocks, legends, key plans, revision blocks: dotted, faint) start off. Both are drawn under every other box so the smaller marks inside them stay clickable; a click shows the model's title and description.
- **Checking bar**: one cell per finding, ink once checked.

## Sign-in

- **A county's sign-in** (`/[county]/login`): the county is the host. At 900px and up a deep-green county panel (22px, inset) on the left (badge, name in the display face, three plain facts about what an account does, contact, a link to the permit types) and the form on the right; below 900px the form comes first. No TRACE-C mark in the body.
- **Pages with no county** (staff sign-in, reset, verify, invitation, second step; `AuthCard`): one white card, 440px, 22px, centred on deep green. A broken or finished link draws `error` or `done` above a plain title, says what happened, and offers one primary action.
- Log in, create account and forgot password are separate addresses (`?mode=`), switched by text links, never tabs. A full-width primary button. Passwords have a Show/Hide toggle (`PasswordField`); "Forgot password?" sits beside the password label.
- A page that needs a login redirects to sign-in with `next` and returns there; no page renders only a "log in" placeholder. Sent to sign-in on the way to a permit, the page names it.

## Dashboards

Signed in, both sides of the product are the same kind of screen: a deep-green side menu, a soft working surface (`--surface-1`), white panels with a hairline and 16px corners, and one near-black action.
- **Head** (`DashHead` / `PageHead`): the page name in the display face at 32px, one line under it, the action on the right. No colour band inside the signed-in app.
- **Counts** (`Stats`): four tiles, each leading to its list (`?tab=`). The one that is waiting for this person turns deep green when it is above zero.
- **Panels** (`Panel`): a title, a "see all" text link, rows inside. Never a panel inside a panel.
- **Rows** (`.apptable`): what it is, where it stands, how far, one action; columns drop as the panel narrows, and rows stack on a phone.
- **Two columns**: the work on the left, a 320px column for activity, help and numbers; one column below 1180px.
- **One panel deep**: inside a panel, parts are divided by a rule or a soft block, never a second panel. Loose content (a list, an editor, an empty state) gets one panel.
- **Head actions** line up with the page name. A filter row has the switcher first, then search, the count at the far end.
- **Short tables stack on phones** (`.dt--stack`, with `data-label`) so their actions are not off to the side.
- **Say it once**: a status tag in a row needs no sentence beside it; events that follow each other on one application share its name; contact details already in the side menu are not repeated on the page.

## Applicant portal

- **Signed out** the portal is public pages: the county bar, a deep-green header (county home, permit list, one permit), the near-black footer. Sign-in is asked on Start. County staff have their own door on these pages: "Staff sign in" in the bar (in the footer on phones) and a line under the county sign-in form.
- **Signed in** it is a dashboard (`PortalNav`): Dashboard, My applications (with the number waiting), New application, Account; the county's contact at the foot of the menu. Icons only while the form is open and on tablets; a bottom bar on phones.
- **Dashboard** (`/[county]`): counts (Needs your action, Drafts, With the county, Closed), the next thing to do as the one deep-green panel (journey and button), the other applications, recent activity, permit types. A new person sees the permit types and how it goes.
- **My applications** (`/[county]/applications`): every application, filtered by list, searchable.
- **One application**: titled by its name; the next-step panel (deep green when it is the applicant's turn), tabs in a panel, a summary column. The corrections tab lists what to answer before the button that starts.
- **The form**: in one panel; Back and Next stay at the bottom of the window; the documents step shows what is needed now and folds the rest under "Other documents you can add"; the review lists only answered sections and names the unanswered ones in one line.

## Colour in the product (portal and staff frame)

The same surfaces as the landing page, used by job:
- **Deep green** is the product colour: the public headers (county home, permit and permit list, signed out), the error and unknown-address pages, the county panel on sign-in, the background of sign-in and link pages, the side menus, the count that is waiting for this person, and the next-step panel when it is the applicant's turn. White text; the primary flips to a white pill, secondary to a white outline; focus rings white.
- **Soft stone** holds secondary blocks: How it works, a next step that is the county's turn, the approval, a restricted page.
- **Near-black** closes the portal (footer) and is the one action on light surfaces.
- **Coral** marks where you are (journey node, the dot beside the current side-menu item). Never a surface.
- **22px** radius on these blocks and the white card that sits on or overlaps a band; **Space Grotesk** for band titles and page titles; Source Code Pro uppercase only for the side menu's group labels.
- No pale blue or pale green washes.

## Staff pages

- **Side menu** (deep green, 232px; icons only inside a project; one "Menu" on phones), grouped Work (Dashboard, Applications, My work, Reports), Review setup (Permit types, Queues, Standard comments), County (Members, County settings, AI usage), Platform. A link is in the menu only when the person's role can use the page behind it (`useStaffGroups`, `useMay`); a page they could only look at is not listed.
- **Inside an application** the side menu holds the review in order (Overview, Findings, Corrections) and one **Evidence** entry; Evidence opens a strip of tabs (`EvidenceTabs`: Sheets, References, Drawing notes, Design values, Report outlines, Compare, Versions) over its pages. Files is the footer link: the submitted files for everyone, the step-by-step processing controls for leads and admins only. The intake decision is on the Overview while an application waits at intake; the Corrections page carries a strip saying what goes to the applicant and where to release the round.
- **Applicant** (application page): one next step on top, the quiet "Withdraw this application" link under it (confirmation dialog, closed record afterwards), county comments in one place (inside Your response while it is the applicant's turn, a tab afterwards). A page the person may open but not use says who can, with the way back.
- **Dashboard** (`/`): counts of what is at intake, in progress, waiting on the applicant and mine; my tasks; applications waiting on the county, oldest first; open applications by state; review times for those who may read them. The projects list is `/projects`.
- **Surface:** list, settings and overview pages sit on the soft surface with white panels. The review screens (findings, the viewer, evidence tables) stay white.
- **Forms** are rows (`.frow`): what the part is on the left, its fields on the right, a rule between parts, the actions pinned at the bottom.
- **Choosing among a few things** with explanations: radio rows (`.choice`); the chosen row sits on stone.
- **People by group** (queues): one table, people down the side, groups across, one save for all changes; stacked per person on phones.
- **Many similar items to word** (emails): a list on the left (a drop-down on phones), one editor, a stone preview.
- **Configuration** is built from the thing itself (questions, conditions picked from questions). Stored names and raw JSON sit under "advanced"; they are never the first way in.
- Internal ids are never shown as labels: queues, emails and checks have words (`queueName`, the email names).

## The idea we draw

A finding is traced to a box on a sheet. That is the whole product, so it is the whole identity: viewfinder corner marks, a straight trace line, a blue square where it lands.

- **Mark** (`Mark.tsx`): four corner marks, a trace line, a blue square. **Lockup**: mark, `TRACE-C` (600, +0.08em), `Plan review` in muted ink. **County badge**: the county's logo or a monogram tile; counties are never shown as TRACE-C.
- **Illustration kit** (`Illustration.tsx`): scenes `trace`, `sheets`, `done`, `error`, `search`, `approved`, drawn from what we handle (sheets, grid bubbles, dimension lines, callout leaders). Flat, one stroke weight, the system's inks and the found-blue. This is where the source system uses a mascot; TRACE-C draws its own subject and never imitates another brand's character.

## Landing page (`/welcome`)

- **Rhythm** (eight sections, light and dark by purpose): deep-green hero, stone (the mismatch), deep-green (Your first Monday), white (the six checks), near-black (the review desk), stone (the county demo), white (questions), deep-green close, near-black footer. Dark bands are the product's moments and the ask; light bands explain; no two dark bands touch except the close and the footer. Surfaces are white, soft stone, deep green and the near-black, plus coral markers on the drawings.
- **Hero**: on deep green, three short beats in the display face (up to 96px, 400), one lead sentence, one near-black primary (a pilot request when the pilot address is set, else the demo county), an underlined text link as the second action (the pilot, when the address is set), a risk-reversal line.
- **Your first Monday**: the drawing is pinned while four steps scroll past; the step nearest the middle sets its state. Step text is always readable; the drawing is `aria-hidden`.
- **Conversion**: one action repeated (hero, the sticky bar after the hero, the closing form), a lower-commitment second action, objections in a native `details` list, a short form that opens the visitor's own email. No testimonials, customers or measured numbers exist: the figures strip is counted from the product; the estimator uses the visitor's own numbers; example figures sit in one block set apart by a dashed rule and one coral "Example" tag until real ones replace them (`app/welcome/results.ts`).
- Sample sheets, findings, letters and counties are made up and say so.
- **Three photographs, cropped.** Two people pointing at a place on a plan lead the hero, alone and still (the sample sheet moved down to the mismatch section); two crops of hands over building plans sit beside the checks and county headings (Unsplash License, provenance in `frontend/public/welcome/SOURCES.md`). 22px media-card radius, no filter, shadow or motion. Rules: professional setting, no readable third-party names or logos, never presented as customers (alt text says "Stock photo", the footer credits the photographers). The product itself is still drawn, never photographed.
- **Components borrowed from a reference marketing site, adapted** (structure and interaction only): the announcement strip; a menu of two dropdowns whose items each carry a one-line description (one Menu panel on a phone; the dropdown panel may use the system's one shadow); rolling-digit figures; a statement whose words darken on scroll; a peeking carousel of the six checks with a drawn cut of the sample sheet and viewfinder corner marks per card; a split "why it is different" panel.

## Motion

- One easing for things that arrive, `--ease-expo` (cubic-bezier .16, 1, .3, 1), 280 to 700ms. Pages rise 8px once. Rows stagger in. The trace line draws once on the sign-in and landing drawings; the blue node lands with a short overshoot.
- State changes ease 110 to 280ms. Nothing loops except loading sweeps. On the landing page: hero entrance and box landings once, sheet drift on scroll, sections rise once (`Reveal`), the active step brightens.
- `prefers-reduced-motion: reduce` turns it all off and shows end states.

## Responsive

- Landing: single column below 1000px; the Monday drawing stays pinned at the top on phones (and unpins on short screens); the menu becomes one Menu panel below 720px and the wordmark stays visible.
- Workspace: tables hide `data-col="low"` below 1040px and `data-col="mid"` below 760px of the main area; the sidebar becomes an icon rail below 1100px and a bottom bar below 640px; the viewer becomes a full-width panel.
- Bar: search hides at 560px, the user's name at 1100px, "Log out" shrinks to the icon at 860px. Touch targets 40px+ on the portal.

## Do not

- No drop shadows on cards; no gradients (colour is flat); no full-bleed mid-tone page backgrounds.
- No second near-black pill competing with the primary action; no blue buttons or blue link text; coral is a marker, never a broad surface; no pale blue or pale green washes.
- Do not use another brand's mascot, marks or imagery.
- No icon-over-heading card grids as page structure; no gradient text; no side-stripe accents; no heavy bold.
- No new colour for a one-off: use a token. County colours are data.

## Where this departs from the source file

The source `DESIGN-cohere.md` is a marketing system and documents no in-product chrome. Departures, all deliberate: Inter and Space Grotesk instead of the proprietary Unica77 and CohereText (the file's own documented fallbacks); base text 16px; the helper ink darkened to #5f5f6e for AA contrast on stone and the pale washes; action blue doubles as "what was found" and the link colour; links underlined; a drawn illustration kit instead of photography or 3D media (the product is drawn); navigation counts are neutral pills (red is kept for issues); the top-bar rule shows the county's own colour (data) on staff screens too; the landing page's stone media card, deep-green bands and display type follow the source's product pages, with no Cohere content.
