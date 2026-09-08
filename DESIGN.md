# Design

The visual system for the Medi-Vu site (`web/`). Strategic context — register,
users, principles — lives in [PRODUCT.md](PRODUCT.md); this file is how it
looks and why.

## Theme

**An instrument face, lit, on a neutral bench.**

Light, achromatic, high-contrast. The surfaces carry no hue at all; every
coloured mark on screen is a measurement. A reader can tell the data from the
chrome without a legend and without learning a convention, because the rule is
absolute rather than mostly-followed.

Not a dark developer tool (this project shipped one — `web/legacy/index.html` —
and moved off it deliberately). Not a magazine. "Technical" here is carried by
tabular figures, exact alignment, honest units and unambiguous colour, not by
darkness, neon, or an editorial serif.

## Color

Strategy: **restrained** — neutral surfaces, one sequential data ramp, one
diverging pair. Colour appears only where a number does.

### Surfaces — chroma 0, on purpose

| Token | Value | Role |
|---|---|---|
| `--bg` | `#F3F3F3` | page plane |
| `--panel` | `#FFFFFF` | cards, rail, popovers |
| `--well` | `#EDEDED` | wells, table heads, chart tracks |
| `--hover` | `#F8F8F8` | hover wash |
| `--map-base` | `#FFFFFF` | the map plane — *lighter* than the page |

The previous build ran on `#F6F6F3`, a warm near-white named `--paper`. It broke
the system's own rule (a tinted surface is chrome carrying hue) and it competed
with the ramp sitting on it: the palest data step measured **1.07:1** against
the page, which is to say invisible. Neutralising the surface is what lets the
ramp keep a genuinely pale low end and still be seen.

The map plane is lighter than the page rather than darker. That one step of
separation is load-bearing — it is what `r0` is seen against (1.56:1).

### Ink — there is no fourth grey

| Token | Value | Min contrast |
|---|---|---|
| `--ink` | `#181818` | 15.2:1 |
| `--ink-2` | `#4C4C4C` | 7.3:1 |
| `--ink-3` | `#6B6B6B` | 4.55:1 |

`--ink-3` is the floor, and it clears 4.5:1 on **every** surface it is allowed
on, including `--well`. The old `--ink-4` (`#949B98`, 2.84:1) served nineteen
roles including every eyebrow, every stat-tile label, every chart caption and the
search placeholder. It is deleted rather than darkened: a muted grey that fails
AA reads as "the quiet one" at the call site and as unreadable on the screen,
and the only way to make that unreproducible is for the token not to exist.

### Rules

| Token | Value | Role |
|---|---|---|
| `--rule` | `#DCDCDC` | decorative hairlines — table rules, card edges |
| `--rule-soft` | `#E8E8E8` | quieter hairline |
| `--rule-control` | `#888888` | boundaries that **identify a control** |

Split because WCAG 1.4.11 applies to the second and not the first. Conflating
them is why the old search field had a 1.29:1 border — an input with no visible
edge.

### Data — sequential ramp

`--r0` `#E2CCAB` · `--r1` `#DFA667` · `--r2` `#D77C3A` · `--r3` `#B95021` ·
`--r4` `#832C18`

Single hue, 44° of ochre→rust, ordered by luminance. **Dark always means worse**,
on the map and in every chart. Greyscale luminance runs 159 > 112 > 74 > 41 > 17,
so the sequence survives a black-and-white print and a monochromat's screen.
Adjacent steps clear 1.35:1.

`--series` (`#B95021`, = `--r3`) is the single-series bar colour: dark enough to
carry a white inline label at 4.96:1, light enough that a column of them is not
a wall of ink.

### Data — diverging pair (cluster classification only)

`--hot` `#B44A17` · `--cold` `#2C6FA6` · `--neutral` `#D7D7D7` ·
`--no-data` `#989898`

The only place a second data hue appears, because the variable is genuinely
divergent rather than sequential. Under simulated deuteranopia the pair renders
`#767600` / `#6161a7` (ΔE 96.2); under protanopia ΔE 74.0. Unchanged from the
previous build — it was already right.

`--neutral` (tested, unremarkable) and `--no-data` (never tested) are two full
steps apart: 2.0:1, ΔE 23.1 under CVD. They encode different claims and must
never collide. The old pair sat at 1.16:1 / ΔE 5.7 — the same grey twice, with a
comment beside them insisting otherwise.

## Typography

**Two families, split on what a glyph *is* rather than on where it sits.**

- **[Archivo](https://fonts.google.com/specimen/Archivo)** — words. Headings,
  UI, body, labels. A grotesque drawn from Roman No.1 and the American newspaper
  and signage grotesques, built for small-size setting under load; squared
  shoulders and tight apertures read as engineered. Variable 100–900, which is
  enough contrast to carry a display heading and an 11px label out of one
  family — so there is no separate display face.
- **[Spline Sans Mono](https://fonts.google.com/specimen/Spline+Sans+Mono)** —
  measured quantities. Every rank, ZIP, percentage, correlation and count, at
  tabular width.

That split is the type system's argument: this is a project about numbers and
how far they can be trusted, so a reader should be able to tell a measurement
from a sentence without reading either. Nothing is mono because it "looks
technical".

Replaced Fraunces + IBM Plex Sans + IBM Plex Mono — three faces that are
individually over-indexed in generated interfaces, and whose combination
(display serif + tracked mono labels + ruled separators on cream) is a saturated
aesthetic lane rather than a decision.

### Scale — modular, ratio 1.25, base 16px

| Token | px | Role |
|---|---|---|
| `--t-1` | 11 | micro labels, uppercase tracked only |
| `--t-2` | 13 | captions, table cells, chart labels, rail text |
| `--t-3` | 16 | body copy, UI text |
| `--t-4` | 20 | lede, selected-area title, card titles |
| `--t-5` | 25 | h2, stat figures |
| `--t-6` | 31 | rail headline |
| `--t-7` | `clamp(39px, …, 55px)` | page h1 |

The previous build had **23 distinct sizes** between 10px and 27px, most ~4%
apart. A 4% step is below the threshold where a size difference reads as a
decision, so nothing was visibly senior to anything else. These are 25% apart;
each step is meant to be seen. `--t-1` is the one sub-ratio step (1.18 off
`--t-2`), reserved for uppercase tracked labels whose cap-height reads about the
same as 13px lowercase, and never used for sentences.

## Components

Built here, no component library. All in `web/components/`.

- **`ui/Stat` + `Tiles`** — stat tiles. Values use proportional figures (tabular
  digits look gap-toothed at display size); labels are mono, uppercase, tracked.
- **`charts/Bars`** — single-series horizontal bars. One colour for every bar;
  values in an aligned right-hand column, so the chart is its own table view.
- **`charts/StackedBar`** — part-to-whole. Segments separated by a 2px surface
  gap, never a stroke. Inner labels only where they demonstrably fit; the count
  always also lives in the legend.
- **`charts/RankInterval`** — the signature figure. A rank drawn as the span it
  could plausibly occupy, against the full field. Grows outward from the median.
- **`charts/RankRow`** — a named area plus its interval. Name leads in the sans,
  ZIP follows quieter in the mono.
- **`map/*`** — `MapCanvas` (MapLibre + PMTiles), `LayerSwitch`, `Legend`,
  `AreaDetail`, `AreaSearch` (an ARIA combobox).

`lib/layers.ts` is the single definition of every map layer: it feeds the map
paint, the legend, the tooltip swatch and the methodology page's indicator
table. Adding a layer there adds it everywhere. The ascending-domain invariant
is thrown at module load rather than at paint time.

## Layout

- Map page: two-pane shell, fixed rail (`--rail-w` 25.5rem) + map. Stacks below
  900px, map first.
- Document pages: single measure column (`--measure` 68ch) with a sticky
  contents rail to its right; the rail is dropped, not stacked, below 1120px.
- `.grid` uses `repeat(auto-fit, minmax(17rem, 1fr))` — responsive without
  breakpoints.
- Semantic z-index scale (`--z-marker` → `--z-nav`). No arbitrary 999s.

## Motion

One entrance, used everywhere: 10px up and a fade, once, on first sight, via
`[data-reveal]` and the observer in `ui/Reveal.tsx`. Charts grow from their
wrapper's reveal state — written so a bar is at full size by *default* and only
pulled back to zero inside a reveal wrapper, so a chart with scripting off is
never stuck at zero width.

Easing is ease-out-quart (`cubic-bezier(0.25, 1, 0.5, 1)`). No overshoot
anywhere: a bounce on a measurement reads as a wobble in the measurement.

`prefers-reduced-motion: reduce` collapses every duration to 1ms and shows all
revealed content.

## Accessibility

WCAG 2.2 AA, plus CVD-safe categorical colour. See PRODUCT.md for the full bar.

**The invariants are checkable, and they are checked.** Contrast, ramp ordering,
step separation, the two-greys rule and the "no sub-AA grey exists" rule are all
verified by parsing the shipped `globals.css` rather than by eye. Change a token
and re-run that check before shipping it.

## Public-product surface

Added for the public release, all built from the tokens above:

- **URL state** (`lib/urlState.ts`): `?area=` and `?layer=`, read once on
  mount, rewritten with `replaceState`. Defaults are omitted so the plain URL
  stays plain. Copy link is exactly `location.href`.
- **Deselect**: click on empty map, Escape (unless the search combobox has
  focus), or the Clear action. The actions are text buttons in the eyebrow
  row — `--t-1` mono, uppercase — so they read as part of the label, not a
  toolbar.
- **How-to note**: a native `<details>` under the masthead, open on first
  visit, collapsed afterwards via `localStorage`. Native so keyboard, screen
  reader and no-script behaviour cost nothing.
- **`SiteFooter`**: document pages only, via the `app/(docs)` route group. The
  map page carries the same provenance in its rail. `--t-1`, `--ink-3`,
  links in `--ink-2` with a rule-coloured underline: findable, not competing.
- **Social card** (`app/opengraph-image.tsx`) and favicon (`app/icon.svg`)
  are both the signature figure — a rank drawn as the span it could occupy —
  in ink on the page ground. No hue, same as everything that is not data.

## Open

Known and not yet addressed:

- The keyboard path to select an area is the search combobox and the
  shortlist; the map canvas itself is not keyboard-navigable feature by
  feature.
- Four page-head eyebrows still restate the nav label directly above them.
- The Data page's source cards are structurally identical; About's are too.
