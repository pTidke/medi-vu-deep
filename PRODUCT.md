# Product

## Register

brand

The site is a career-portfolio piece: the design *is* part of what is being
evaluated. The map is the star exhibit and is held to product-register
discipline (fast to read, no decoration between the reader and the data), but
the four document pages carry the argument and are designed to be read, not
merely used.

## Users

**Primary: hiring managers and technical reviewers.** Data-science, analytics
and engineering leads, opening the site cold from a CV or a link, on a laptop,
giving it two to five minutes before deciding whether the author is careful.
Their job is to answer one question fast: *does this person actually know what
they are doing, or does it just look like it?*

They arrive sceptical of composite indices — with good reason, since most are
weights-by-vibes with a colourful map on top. They will look for the weights,
the validation, and whether the limitations section is honest or performative.

**Secondary: public-health researchers and policy staff.** Domain experts
looking for California areas worth investigating more closely. They need to
find a specific place and read the evidence behind its score.

## Product Purpose

Medi-Vu scores all 1,389 California ZIP code areas on healthcare access and
publishes every score with the uncertainty around it. Most maps like this show
a confident ranking; this one shows how much of that confidence the evidence
actually supports.

Success is a reviewer coming away with two things: the rural-access finding,
and the memory that the site refused to overclaim. The default map layer is
*probability of being in the worst decile*, not the rank — the single most
important design decision in the project, and the one every other decision
has to stay consistent with.

## Brand Personality

**Technical, instrumented, precise.**

The voice is that of a measuring instrument: it states what it measured, the
units, and the error. It never hedges to sound humble and never rounds up to
sound impressive. Where a limitation cuts against the project's own headline,
it says so plainly — that candour is the credibility.

Tone in copy: declarative, specific, unhurried. No exclamation, no marketing
verbs, no "powerful" or "seamless". Numbers carry the emphasis; adjectives do
not.

The tension to hold: *instrument-grade precision on a light, readable surface.*
Not a console. The precision comes from tabular figures, exact alignment,
honest units and unambiguous colour — not from darkness or neon.

## Anti-references

- **Generic SaaS landing page.** Gradient hero, rounded stat cards in a row of
  three, icon-heading-paragraph triplets, purple-to-blue everything. Any move
  that would look at home on a Series-A homepage is wrong here.
- **Dark-mode developer tool.** Near-black surfaces, neon accents, terminal
  chrome. This project shipped exactly that once (`web/legacy/index.html`) and
  moved off it deliberately; do not drift back. "Technical" is not "dark".
- Also avoid, by extension: civic-portal Bootstrap blue, and data-viz
  showmanship (scroll-jacking, animated counters, chart junk).

## Design Principles

1. **Never render a number more confidently than the evidence supports.** The
   interval is the finding. A bare rank, a smooth gradient implying resolution
   the classification lacks, or a chart that hides its n all violate this.

2. **Every figure comes from the pipeline.** Nothing is typed into a component.
   A page whose prose contradicts its own data is worse than one that quotes no
   numbers at all. This applies to prose too, not just to the digits.

3. **One rule, one place.** A definition that exists twice will eventually
   disagree with itself. (In this codebase, two copies of one aggregation rule
   published a zero-population airport as the 4th worst-served area in
   California.) The same discipline governs the design system: one ramp, one
   scale, one component per job.

4. **Absence is a fact, not a gap.** "We did not measure this" and "we measured
   this and found nothing" are different claims and must never share a colour, a
   dash, or a zero.

5. **Only data carries hue.** Every measurement on screen is drawn from the data
   palette; every control, rule and piece of chrome is achromatic. A reader can
   tell instantly which marks are evidence and which are interface, with no
   legend and no convention to learn.

## Accessibility & Inclusion

**WCAG 2.2 AA**, plus a colour-vision requirement the standard does not cover:

- Body text ≥ 4.5:1; large text and UI boundaries ≥ 3:1. Placeholder and caption
  text held to the same 4.5:1 as body — no muted grey exemptions.
- Every pair of hues that encodes a *categorical* distinction (the hot/cold
  cluster classification above all) must remain separable under deuteranopia and
  protanopia, not merely differ in contrast.
- Sequential data ramps ordered by luminance, so they survive greyscale and
  colour-blind rendering intact.
- Full keyboard paths, including the map's search combobox and layer switch.
- `prefers-reduced-motion` alternatives on every animation; no content whose
  visibility depends on a script-triggered transition.
