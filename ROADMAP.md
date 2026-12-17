# Roadmap

Ideas for improving the Embalses plugin, in suggested order. Written 16 December
2026; figures are from MITECO's 15 December reading. Nothing here is started
unless its box is ticked.

Effort: **S** under an hour's work, **M** a session, **L** several sessions.

## How to use this file

- Tick an item when it is live, and note the commit.
- Every template change has to go to **both** the repo and TRMNL (all four
  sizes), or TRMNL's sync bot reverts the repo.
- Confirm looks with TRMNL's own preview on `v2` (the X) and `og_plus`, not only
  in local Chrome.
- The payload is 50 kB of TRMNL's 100 kB limit. One small number per reservoir
  costs 2–4 kB.

## Phase 1: say more on the same screen

- [ ] **1.1 How unusual the level is (M).** "Más alto para estas fechas desde
  2012" (or "más bajo"). Today La Viñuela is at its highest for the date since
  2012, and Rules since 2018.
  - *Build:* compare with `percent_near(same_week(latest, k))` for every year on
    record; publish the last year at or above (and at or below) as one key.
  - *Decide:* only show it when notable (5+ years?), and what to say for a record.
  - *Done when:* it shows in the one- and two-reservoir views and fits on the OG.
- [ ] **1.2 A longer trend than one week (S).** MITECO rounds to whole hm³, so
  235 of 375 reservoirs show no change this week. Over four weeks it is 142;
  since 1 October, 100.
  - *Build:* add the four-week change to the payload; show it instead of, or
    beside, the weekly one. Same for the Spain total.
  - *Decide:* four weeks, since 1 October, or a setting.
- [ ] **1.3 Warn when the data is old (S).** Show "datos de hace 3 semanas" when
  the reading is over about 14 days old. The project began with a screen that
  had gone stale unnoticed.
  - *Build:* in Liquid, at render time, from `as_of`: the payload cannot say it
    is stale if the workflow has stopped. Allow for late holiday releases.

## Phase 2: charts

- [ ] **2.1 A one-reservoir chart for the X (S).** The single view uses the
  760x300 OG chart on a 1872x1404 screen. Add a taller canvas, as `HALF_TALL`
  does for pairs, chosen by the same CSS media query (`<picture>` does not work
  in TRMNL's renderer).
- [ ] **2.2 Charts with three or four reservoirs (M).** A 2x2 grid on the X. Too
  small on the OG, which should keep the bars.
- [ ] **2.3 Hydrological-year chart (M).** October to September, so a wet season
  is one continuous rise. A new "Año hidrológico" option under Gráfico.
- [ ] **2.4 Mark the latest value and the record (S).** A dot on the latest
  reading; perhaps a faint line for the all-time high and low.
- [ ] **2.5 Keep figures and charts in step (M).** TRMNL polls the figures every
  12 hours but loads charts on each render, so they can disagree after a
  release. Publish charts under a dated folder named in the payload and keep the
  previous week's. Doubles about 126 MB of charts.
- [ ] **2.6 Fewer chart files (M).** 10,470 of the 16,095 exist only so that two
  history charts can share a start year. Drawing them only for recent start
  years, or drawing in the template, would cut builds and make 2.5 cheap.
- [x] **2.7 Charts of the last 1, 3, 5 or 10 years (M).** Requested by the owner,
  17 December 2026, and live the same day (`01100b9`).
  - "Último año" (a rolling 12 months) replaces Anual, keeping its saved value
    and file name. 3, 5 and 10 years are new Gráfico options; Histórico stays.
  - A pair where one reservoir's record is too short drops to the longest period
    both cover, which avoids thousands of extra files.

## Phase 3: wider context

- [ ] **3.1 Basin total in the footer (S).** A "Cuenca" option beside España and
  Conjunto. Med. Andaluza: 720 of 1,174 hm³, 61.3%, over 12 reservoirs.
  - *Decide:* what to show when the chosen reservoirs span several basins.
- [ ] **3.2 Choose a whole basin or province (M).** "Everything in Granada"
  instead of a list of reservoirs.
- [ ] **3.3 Biggest movers (M).** The week's largest rises and falls in Spain, as
  an optional view or for the smaller sizes.
- [ ] **3.4 Map of Spain (L).** Basins shaded by how full they are.
- [ ] **3.5 Rain (L).** Recent or forecast rain near each reservoir, for example
  from AEMET. Needs coordinates, which the table lacks, and a second source that
  can break.
- [ ] **3.6 Hydroelectric reservoirs (S).** MITECO's `ELECTRICO_FLAG` is unused.
  It could mark them or split the national total.
- [ ] **3.7 Drought thresholds (L).** Show when a reservoir or basin enters alert
  or emergency. Basin authorities set these; check whether the data is usable.

## Phase 4: reliability and upkeep

- [ ] **4.1 Keep the tests (M).** The checks so far were throwaway scripts. Add a
  `tests/` folder (standard library `unittest`) and run it in the workflow
  before the build:
  - the yearly line ends on the latest reading and breaks at a missing week;
  - averages, and the fingerprint's skip or rebuild decision;
  - refused builds touch no file;
  - renames: one, a whole basin, all 375, and a lookalike that must not match;
  - every template renders for 0, 1, 2 and many ids, and for unknown ids.
- [ ] **4.2 Update the GitHub Actions (S).** `configure-pages`, `deploy-pages`
  and `upload-pages-artifact` (through `upload-artifact`) target the deprecated
  Node 20. Not breaking anything yet.
- [ ] **4.3 Say so when updates stop (S).** Make sure a failed run, or two weeks
  without new data, reaches the owner, for example by opening a GitHub issue.
- [ ] **4.4 Check TRMNL's copy against the repo (S).** A script that compares the
  four templates, to catch a forgotten upload.
- [ ] **4.5 Automatic uploads to TRMNL (M).** Push changed templates from the
  workflow. Needs a TRMNL key stored as a GitHub secret, by the owner.

## Phase 5: publish as a TRMNL recipe

Do 1.3 and 4.1 first: other people's screens would depend on this.

- [ ] **5.1 Choose reservoirs by name.** See below. The main blocker.
- [ ] **5.2 Language (M).** English (and perhaps Catalan, Galician, Basque)
  labels. `number_format` already supports English numbers in the payload, but
  the templates are Spanish only.
- [ ] **5.3 Setup for newcomers (S).** An `author_bio` field, sensible defaults,
  help text, and a message that helps when nothing is selected.
- [ ] **5.4 Source and terms (S).** Check MITECO's reuse terms and the attribution
  they ask for. `data/reservoirs.json` takes its ids, provinces and rivers from
  embalses.net: check that is fine to redistribute, or rebuild it from MITECO.
- [ ] **5.5 Stable hosting (S).** Every install would poll this repo's raw GitHub
  URL. Consider the GitHub Pages copy, and never rename the path.

### Looking reservoirs up by name

Today users type embalses.net ids ("871,883"). All 375 display names are unique,
none contains a comma, and 87 have accents, so names work as a key if matching
ignores accents and capitals.

TRMNL facts, from its
[form builder guide](https://help.trmnl.com/en/articles/10513740-custom-plugin-form-builder)
(read 16 December 2026; none of it tried here yet):
`select` takes label/value pairs and `multiple: true`; `indexable: true` lets
recipe search find a plugin by its option labels; `xhrSelect` fills a dropdown
from a URL, and `depends_on` chains two; `xhrSelectSearch` sends each search to
the URL.

| Option | How it feels | Hosting | Drawbacks |
| --- | --- | --- | --- |
| **A. Dropdowns from a file** (`xhrSelect`), one per slot: Embalse 1, 2, 3, 4 | Pick "Rules (Granada)" from a list; order is clear | A 12 kB JSON on GitHub Pages, rebuilt with the data | Long list; fixed number of slots |
| **B. Built-in dropdown** (`select`, `indexable`) | As A, and searching recipes for "Viñuela" finds the plugin | None | 375 options in the form's YAML, updated by hand when MITECO changes |
| **C. Province, then reservoir** (`depends_on`) | Two short lists; the longest province has 23 | One small JSON per province | Two fields per reservoir |
| **D. Search as you type** (`xhrSelectSearch`) | The nicest | Needs a small server: a static file cannot filter | Something to run and maintain |
| **E. Type names** in the current field: "Rules, La Viñuela" | Quick if you know the name | None | Typos; needs a "¿Quisiste decir…?" message |
| **F. Lookup page** on GitHub Pages | Search or browse a map, then copy the ids | Static page | Leaves TRMNL to set it up; a map needs coordinates |
| **G. Multi-select list** (`multiple: true`) | One field, any number | None | Ctrl-click through 375 rows; selection order may be lost |
| **H. Nearest to me** (`lat_lon`) | Type a town, get the closest reservoirs | None | Needs coordinates for all 375 |

**Recommended: A, plus E.** Four optional dropdowns cover most people without a
server, and the existing text field stays for longer lists, accepting names as
well as ids, so current installs keep working. Make the first dropdown B's
`select` if being found in recipe search matters. Add C if the long list proves
awkward, and D only if the recipe becomes popular.

Try first, as a 30-minute experiment in a copy of the plugin:

1. Does `xhrSelect` work with GitHub Pages? Pages only serves GET, so set
   `http_verb: GET`, and probably `exclude_csrf_token: true`. Pages does allow
   requests from other sites.
2. Can an optional `xhrSelect` be cleared again?
3. Does the saved value arrive in the template as the plain id?

Then build:

- [ ] `docs/reservoirs-options.json`, written by the build: label "Name
  (Province)", value id, sorted ignoring accents. Lechago has no province yet;
  fall back to the basin or fill it in.
- [ ] Templates: combine the dropdowns and the text field, in order, without
  duplicates.
- [ ] Name matching in the text field, with the folded name in the payload or
  accents replaced in Liquid.
- [ ] "Sin datos" and "¿Quisiste decir…?" messages that use names, not ids.

## Not planned

- **One download per chart with `<picture>`:** tried; TRMNL's renderer showed the
  X the OG's chart. About 12 kB saved per render, on TRMNL's side only.
- **Polling more than every 12 hours:** the data changes weekly. 2.5 is the
  better fix for figures and charts disagreeing.
- **Going back to embalses.net:** it refuses automated requests.
