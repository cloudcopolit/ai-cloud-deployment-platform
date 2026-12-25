# 34 · Frontend design: decisions, components, prototype

**Status: in force.** The product owner agreed to all eight questions of §8 on 23 December 2026, and every page of both applications follows this text since. What was measured on the prototype is in §6; what was measured on the product is in the [report](batch-reports/batch-3-redesign.md).

Contents: [1 Direction](#1-direction) · [2 Theme, colour, type](#2-theme-colour-type) · [3 Libraries](#3-libraries) · [4 Component contracts](#4-component-contracts) · [5 The three pages](#5-the-three-pages) · [6 Evidence](#6-evidence-of-the-prototype) · [7 Rules for the change](#7-rules-for-the-change) · [8 Decisions of the product owner](#8-decisions-of-the-product-owner)

## 1. Direction

One product with two kinds of pages. The kind follows from what a person does there, not from the part of the product.

| | Control room | Engineering document |
|---|---|---|
| The person | watches, compares, looks for the cause | reads, judges, signs |
| Pages | overview, environment, logs, metrics, lists, connections | plan and approval, destroying, price, audit, the report of an analysis |
| First thing on the page | state | one sentence about the consequence |
| Text | 14 px, tables | 16 px for what is decided on, lines of at most 75 letters |
| Order | worst first | danger, exposure, changes, price, rules, who |
| Sections | plain headings | numbered, so that people can talk about "section 1" |

Three things hold both together:

- **The title block.** Facts stand in a ruled grid on top, as on a technical drawing: same label, same place, on a plan and on an environment.
- **The signs.** `−` removed, `±` replaced, `~` changed, `+` new, always with the word. Engineers know them from their planning tools.
- **Production is filled.** Everything else is an outline. It works in both themes and without colour, and leaves amber to what is wrong.

Not taken: the map as main navigation (empty for one service, crowded for twenty, needs an equal list anyway). The diagram stays where a design is reviewed.

## 2. Theme, colour, type

### Two themes, and the device decides at first

Both themes are equal, and so is "follow the device", which is what a first visit gets. Dark is black ([ADR-103](12-decisions-adr.md)). The start page is black for everybody. Until 24 December 2026 light was the default and dark a blue-grey; the owner changed both.

What was said for light still holds for a plan: laboratory studies found reading to be a little better with dark text on light, more so at small sizes ([summary by Nielsen Norman Group](https://www.nngroup.com/articles/dark-mode/)); a later study with charts found no advantage of either ([While and Sarvghad](https://arxiv.org/abs/2409.10841)). Printed reports are always light.

### Tokens

The values are in `src/app/globals.css`; the operations console reads the same file.

| Token | Light | Dark | Use |
|---|---|---|---|
| background / foreground | `#ffffff` / `#11161d` | `#000000` / `#ededed` | page |
| card, popover | `#ffffff` | `#0a0a0a`, `#111111` | a block, always with a border |
| muted / muted-foreground | `#f3f5f8` / `#4a5566` | `#111111` / `#a1a1a1` | heads of tables, second line |
| border / border-strong | `#dde2e9` / `#6b7687` | `#2e2e2e` / `#8a8a8a` | lines / the one block that asks for a decision |
| input | `#7a8595` | `#707070` | edge of a control, at least 3 : 1 |
| primary | `#1f5ae6` | `#ededed` | the main button |
| info = ring | `#1f5ae6` | `#7ca2ff` | links, what is chosen, work that goes on, focus |
| destructive | `#b42318` | `#ff8078` | deletes data, failed |
| warning | `#8a5300` | `#f5b84a` | interrupts, waits |
| success | `#0f7a3d` | `#4ade80` | healthy, done; never "new" |
| series-1 to -4, series-rest | `#1f5ae6` `#0b9c8f` `#6a3fd6` `#d6569f`, grey | `#4f86f7` `#12b3a2` `#9a6cf0` `#e86aa8`, grey | parts of a stack, in this order, never a fifth colour ([ADR-111](12-decisions-adr.md)) |

`frontend/scripts/contrast.mjs` checks every pair in both themes. The colours of the series were also checked for the three common kinds of colour blindness.

Red, amber and green mean a state or a risk and nothing else. Money has no colour: dearer is not wrong.

### Type

| | Decision | Measured |
|---|---|---|
| Interface | **IBM Plex Sans**, variable, 400 to 600 | 46 KB. `I`, `l` and `1` differ (0.28, 0.16 and 0.50 em wide), digits have one width without a setting |
| Code, commits, addresses, log lines | **IBM Plex Mono** 400, 500 | 15 KB each |
| Arabic | **IBM Plex Sans Arabic** | about 45 KB for each weight, fetched only where Arabic letters are |
| Logo and public pages | Rajdhani | 61 KB, and only there |

Geist is smaller (29 KB) and also good. It has no Arabic, `I` is a plain bar (0.09 em), and digits need a setting to line up. In this product people compare commits, addresses and prices, and Arabic is planned: that decided for Plex. All three are under the Open Font License 1.1 and are served by us.

Rajdhani's letters are not lower than Plex's (x-height 0.51 and 0.52 em; an earlier report said otherwise). It is 11% narrower, `I` and `l` are the same stroke, and digits differ in width.

Sizes: 12 (labels, second lines), 14 (interface), 16 (what is decided on), 18 (sections), 24 (page). Nothing else, and nothing below 12 except the initials in a picture of a person.
Radii: 6 for controls, 8 for blocks, full for badges. Space in steps of 4.

## 3. Libraries

**Changed on 24 December 2026** by the owner: four libraries that stood here as "no" or "later" are in use. The table below keeps the reasoning of the day before.

| Library | For what | How it is kept small | Decision |
|---|---|---|---|
| TanStack Query 5 | everything that changes while somebody looks (`lib/query/use-live.ts`); the hook `usePoll` is gone | 11 KB on signed-in pages | [ADR-106](12-decisions-adr.md) |
| React Flow 13 | designs, running deployments, the board of the start page (`components/board`) | 86 KB, fetched when a drawing comes near the screen; until then a still SVG of the same size | [ADR-105](12-decisions-adr.md) |
| Recharts 3 | bars and stacks (`components/charts`); metrics keep our own chart | 127 KB, fetched when a chart comes near the screen | [ADR-107](12-decisions-adr.md) |
| Motion 15 | the start page | only its functions, fetched when the browser is idle; the product uses CSS | [ADR-104](12-decisions-adr.md) |
| NumberFlow | estimates that change under somebody's hand; never the price of a plan | fetched after the page; at rest the number is plain text | [ADR-108](12-decisions-adr.md) |
| TanStack Virtual 3 | logs from 500 lines on | 5 KB on the pages with logs | [ADR-108](12-decisions-adr.md) |
| React Hook Form with zod | an environment, its settings, a deployment | on those pages | §4 |

Not taken, and not to be added without a new decision: MUI, Ant Design, Chakra, Aceternity, React Bits, Three.js, Lenis.

Sizes are measured: the parts named, bundled and compressed (gzip), without React and zod. Versions and licences are from the npm registry on 23 December 2026.

| Candidate | Today | For | Against | Licence | Size | Effort | Decision |
|---|---|---|---|---|---|---|---|
| **shadcn/ui on Radix** (radix-ui 1.9.1) | 16 parts in our repository | works, is maintained, "fully supported" by shadcn after its change of default [1] | no list with search of its own | MIT | 43 KB for six parts | none | **Keep** |
| Base UI 1.10.0 | — | default of shadcn for new projects, has a combobox | replaces a working foundation; `asChild` and data attributes differ in 16 files | MIT | 75 KB for the same six parts, combobox 54 KB | M | **No** for now. Look again when Radix stops releasing, or when a part is missing that we cannot build |
| React Aria 1.23.0 | — | strongest for keyboard and right to left | a second foundation | Apache-2.0 | 52 KB, combobox 62 KB | M–L | **No** |
| **cmdk** 1.1.1 | — | one small part for lists with search and for "Go to"; what shadcn uses on Radix | last release August 2025; its fuzzy search offered "warehouse" for "sho", so we search by "contains" | MIT | **4.7 KB** beside Radix | S | **Add** |
| **React Hook Form** 7 with the zod resolver | installed, imported nowhere | knows what is not saved, puts the focus on the first error, same zod rules | one more way to write forms, if the old one stays | MIT | 15 KB on pages with such a form | M, form by form | **Use** from four fields on, or where changes can be lost. One or two fields stay plain. `@hookform/resolvers` is two major versions behind |
| **TanStack Query** 5 | own `usePoll`, state copied by hand in five panels | one state for the same thing on two pages, "this is old", retry, cancelling | a provider and keys to learn | MIT | 10 KB | M, page by page | **Add with the first live page** (overview), then replace `usePoll`. Not in the prototype: it talks to no API |
| TanStack Table 9 | nine tables by hand | choosing columns, selecting rows, many sort rules | our `DataTable` (130 lines) sorts, stacks on phones and is enough for lists up to 100 | MIT | 13 KB | S–M | **Later**, when a table needs two of these |
| **Shiki** 4 | code without colour | colours on the server, so the browser gets text | about 16 MB more in the server's packages, most of it languages we do not need | MIT | **0 KB** in the browser | S | **Add** for reading code |
| CodeMirror 6 with merge view | — | right for editing | nothing in the product is edited as code today | MIT | 149 KB | M | **Later**, loaded on demand, if people may edit Dockerfiles |
| Monaco | — | the editor of VS Code | needs workers, weak on phones | MIT | 1.2 MB | L | **No** |
| Own `DiffView` | — | 60 lines, readable aloud, marks without colour alone | no words inside a line | ours | under 1 KB | done | **Use** |
| Recharts 3 | own SVG chart | bars, stacks | 136 KB for lines and bars | MIT | 136 KB | S | **Later**, decided with billing. Our own chart stays for metrics |
| React Flow 13 | own SVG diagram | real editing on a canvas | reviewing needs no canvas | MIT | 87 KB | L | **No**. If editing designs becomes important, only on that page |
| Motion 15 | CSS | layout animations | nothing here needs it | MIT | 59 KB | S | **No** |
| Storybook 11 | none | visual tests per part | a second build to keep alive | MIT | — | M + upkeep | **No**. The page `/design/components` shows all states; pictures of it can be compared in CI |
| axios | used in the browser | — | `fetch` does the same | MIT | 22 KB | S | **Removed** |
| jose | installed, imported nowhere | — | — | MIT | — | S | **Removed** |

[1] [shadcn/ui, July 2026](https://ui.shadcn.com/docs/changelog/2026-07-base-ui-default)

**Templates.** References for details, never a base: `arhamkhnz/next-shadcn-admin-dashboard`, `Kiranism/next-shadcn-dashboard-starter`, `satnaing/shadcn-admin` (all MIT). Nothing was copied from them. Tailwind Plus and Catalyst are commercial, and this repository is public: not used. No template has the pages that carry this product.

## 4. Component contracts

One component for each job. `/design/components` shows every state with invented data (`DESIGN_PREVIEW=true`; without the variable it does not exist).

### Shared rules

| | Rule |
|---|---|
| Height of controls | 36 px, small 32, large 40; 44 with a finger (`pointer: coarse`). From tokens (`--control-md`), the same for buttons, inputs and lists. |
| Focus | 2 px ring in `ring`, visible in both themes |
| Hover | background `muted`; never the only sign that something can be pressed |
| Disabled | half opacity, plus a sentence why, where it is not obvious. A choice that is not possible stays in the list with its reason |
| Loading | under a second nothing; then a skeleton in the shape of the content. A button keeps its size and says "Approving…" |
| Empty | what will be here, why it is empty, one next step |
| Error | what happened, what goes on working, one next step. Our code, never a provider's raw message |
| Words | sentence case, no exclamation marks, buttons say what happens ("Destroy it", not "OK"). `…` on a button means: asks first |
| Right to left | `start`/`end` instead of `left`/`right`; code, addresses and commits stay left to right |
| Links | Signed-in pages use `components/app/link.tsx` and `useGo`, which know when a page is in the other language ([ADR-112](12-decisions-adr.md)) |
| Two languages | Texts of pages that exist in Arabic go through `t('…')` (`src/lib/text`, [ADR-086](12-decisions-adr.md)). Names that people gave stand in `<bdi>`; words that people wrote stand in `<Written>`. Arabic headings use IBM Plex Sans Arabic: Rajdhani has no Arabic letters |
| Motion | under 200 ms, only where a state changes, off with `prefers-reduced-motion`. Nothing moves around a decision: plan, `DecisionPanel`, `ConfirmAction` ([ADR-104](12-decisions-adr.md)) |

### Components

| Component | File | Contract | Replaces |
|---|---|---|---|
| `Button` | `ui/button` | variants default (one per page), outline, ghost, destructive; sizes from tokens | — |
| `Select` | `ui/select` | the browser's own list; up to 11 options | — |
| `Combobox` | `app/combobox` | from 12 options on; search by "contains"; impossible choices last, with their reason; the focus returns to the field | — |
| `SearchField` | `app/search-field` | says in its label whether it filters what is here (and says "3 of 14") or searches (asks the server, shows that it works, can fail) | own searches in guide and logs |
| `useLive` | `lib/query/use-live` | the one way to show something that changes: first answer from the server, slower while nothing changes, silent in a hidden tab, ends with the work, keeps no session alive | `usePoll` and nine copies of state |
| `useRemoteSearch` | `lib/use-remote-search` | waits 250 ms, from two letters on, cancels the older question; old results stay visible | — |
| `Field`, `CheckboxField` | `app/field` | label, hint and error connected by id; an error has a sign and words; "(optional)" instead of a star | nine hand-written ticks |
| `SaveBar` | `app/save-bar` | names what is not saved, stays in view, asks before the tab closes, says "Saved" | four ways of feedback |
| `ConfirmAction` | `app/confirm-action` | three strengths: **ask** (can be undone with work), **reason** (somebody reads it later), **type** (cannot be undone). First focus on the way back; errors stay in the dialog | three ways of asking |
| Toast | `ui/sonner` | only for something that happened away from where the person looks. Never for errors of a form | — |
| `StatusBadge` | `app/status-badge` | word, shape, colour, in this order of importance; `moving` for work that goes on | **two components of this name, merged** |
| `EnvironmentBadge` | `deployments/badges` | production filled, staging outline, development dashed; adds the word "production" when the name lacks it | — |
| `Time` | `app/time` | relative in lists, exact with zone in decisions and proofs. First drawing from the server's moment, so nothing jumps and server and browser agree | four formats, five hydration errors |
| `Person` | `app/person` | a person, a token *of* a person, a rule, or "Not recorded" | — |
| `Money`, `MoneyChange` | `app/money` | two decimals, one width of digits, sign and words for a change, no colour | — |
| `Cells`, `Cell` | `app/cells` | the title block | — |
| `StepProgress` | `app/step-progress` | steps that are done of steps that exist. Without known steps: that it works, and since when. Never an invented percentage | bar in the deployment's header |
| `DataTable` | `app/data-table` | `moves` lets rows glide when their order changes; caption, sorting by keyboard, `aria-sort`; becomes labelled blocks by its *own* width | nine tables in four styles |
| `Disclosure` | `app/disclosure` | the browser's `details` | thirteen copies |
| `CodeBlock`, `CopyButton` | `app/code-block` | numbered, copy, coloured on the server, can be scrolled by keyboard | four black boxes |
| `DiffView` | `app/diff-view` | two numbers per line, sign and hidden word, equal parts folded | — |
| `LogLines` | `observe/log-lines` | wrap, copy, JSON opens as fields, zone in the heading; from 500 lines on only the lines in sight are drawn | two lists of lines |
| `Board` | `components/board` | a shape (places, frames, links) as a still picture and then as React Flow; zoom by buttons, never by the wheel; opens a part with Enter; mirrored from right to left; the same as a list always beside it | our own SVG |
| `LiveDrawing` | `architecture/live-drawing` | a deployment on the board, only from what the steps report ([ADR-110](12-decisions-adr.md)) | — |
| `StackedBars` | `charts/stacked-bars` | names above, numbers as a table below; at most four parts with a colour | — |
| `Rolling` | `app/rolling` | see §3 | — |
| `DangerousChanges`, `ChangeList`, `ChangeCounts` | `deployments/plan-changes` | see §5 | table of changes |
| `DecisionPanel` | `deployments/decision-panel` | see §5 | approval panel |
| "Go to" | `ui/command` | goes to places and never changes anything | — |

Skeletons stay as they are. `alert`, `separator`, `dropdown-menu`, `badge`, `card` and `label` in `ui` are gone: something above does their work.

The operations console draws its tables on the server and lets them scroll sideways (`ops/components/table`); it is made for a desk. Everything else it has is from this list.

## 5. The three pages

**Overview.** Three questions in this order: what waits for *my* decision, what is wrong, what do I have. The table is sorted by health, worst first, and can be filtered. An environment nobody watches says "Not watched", never "Healthy".

**Plan and approval.** `lib/deployments/changes.ts` puts each resource into exactly one group: removed or replaced (lost data, then interruption, then access), open to the internet, changed, new.

- Every type a plan may contain has a sentence about what its loss does. A test compares the list with the rules of the backend; a type without a sentence is shown as serious, never as harmless.
- What every release replaces (the task definition) stands apart as "nothing to decide". Alarms about routine teach people to look away.
- The panel repeats the counts, the price, who asked and the fingerprint. Deleting data needs a second tick that names the data. A rejection needs a reason in the person's own words.
- Afterwards the same place says who decided, when, until when it counts, and why.
- On a phone the order is danger, decision, details, and a bar leads to the decision. While the decision is in sight the bar is gone: it would lie over what somebody decides with.

The rules stay with the API: hash, second person, roles, expiry. The panel only explains them.

**Environment.** Health, release, who, price, open plan, alerts in one row; the most important problem below it; then visitors, services, latest errors, history. Destroying moves to the settings.

### What the API had to add

All of it is there since ([ADR-066](12-decisions-adr.md)).

| Need | Where |
|---|---|
| `GET /overview`: environments of a team with health, release, price, open plans, open alerts, and what needs attention | new; health and alerts come with batch 3.2 |
| `requested_by`, `decided_by`, `actor` as person, token or rule | deployment, approval, audit; the log has to record the token first |
| For each resource of a plan: exposed or not, names of the settings that force a replacement (never values) | plan summary |
| Replacements counted as such | today a replacement counts as "new" and "changed", never as "removed" |

## 6. Evidence of the prototype

Measured on 23 December 2026, before the change of libraries and themes. The numbers of today are in the [report of the change](batch-reports/ui-upgrade.md).

Local production build of the branch, Chrome, zone Africa/Cairo. The branch also changes existing pages in three small ways: one badge for all states, production filled, and `/aws-icons` no longer sent to the sign-in (the check for `/aws` matched it too). Everything else in them looks as before, because the new values count only on pages that ask for them.

| Check | Result |
|---|---|
| Own visits: 21 pages and states × 1440, 820, 390 px × light, dark = 126, with axe (WCAG 2.2 A and AA, best practices) | no finding; no script or hydration error; nothing cut off or wider than the page; layout shift under 0.05 |
| `e2e/design.spec.ts` | 15 of 15: approval, rejection, rights, keyboard, search, form, axe |
| Browser tests of the application on this branch | 32 of 32, including a server with the real agent and Docker |
| Unit tests | 114 of 114 (16 new) |
| Lint, types, contrast of the old tokens, `pnpm audit --prod` | passed |
| Right to left | layout mirrors; checked by eye with English text; since batch 4 also with Arabic on the public pages (`e2e/arabic.spec.ts`) |

Script of a page, same build, without prefetching, compressed:

| | Today | Prototype |
|---|---|---|
| Overview | 267 KB | 252 KB |
| Deployment / plan | 264 KB | 255 KB |
| Environment | 282 KB | 259 KB |
| Text faces | 61 KB | 76 to 91 KB, plus 61 KB for Rajdhani as long as every page loads it |

The prototype has no axios (22 KB) and asks no API, so real pages will be near today's size. The point is that the design does not make them heavier.

**Not checked:** screen readers, Safari, Firefox, real people, real answers of AWS, a plan with 200 changes, 50 environments.

To look at the components: `cd frontend && DESIGN_PREVIEW=true pnpm build && DESIGN_PREVIEW=true pnpm start`, then `/design/components`.

## 7. Rules for the change

1. Correctness and trust first, with today's look.
2. Then tokens and typefaces for the whole product in one step, so that no page is between two designs.
3. Then page by page: plan, environment, overview. Each page moves to the components of §4 and the old ones are deleted in the same change.
4. The operations console takes the same components. What only staff may see stays in `ops/`.
5. `/design/components` stays as the reference. The three example pages are gone, because the real ones exist.

A change is done when no old copy is left, the page passes the visits of §6, and its size did not grow by more than 10 KB without a reason in the pull request.

## 8. Decisions of the product owner

All eight were taken as recommended on 23 December 2026. On 24 December the owner changed 2 (the device decides) and 3 (pure black), and decided for the libraries of §3 and a new start page.

| | Question | Decided |
|---|---|---|
| 1 | The mix of control room and document, as in the prototype? | yes |
| 2 | Default theme at the first visit: light, or what the device says? | light; **since 24 December the device** |
| 3 | Dark as very dark grey instead of pure black? | yes; **since 24 December black** |
| 4 | Rajdhani only in the logo and on public pages? | yes |
| 5 | A second tick when a plan deletes data, a reason for every rejection? | yes, both |
| 6 | May every member of a team see who approved, also in restricted environments? | yes: name and time; the reason only with the right to see details |
| 7 | When does Arabic start? It decides whether texts are extracted during step 3 or afterwards | extract during step 3 |
