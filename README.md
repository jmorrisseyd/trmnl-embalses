# trmnl-embalses

A [TRMNL](https://usetrmnl.com) plugin showing the state of one or more Spanish
reservoirs, with the figures from the weekly [Boletín Hidrológico](https://www.miteco.gob.es/es/agua/temas/evaluacion-de-los-recursos-hidricos/boletin-hidrologico.html)
of the Ministerio para la Transición Ecológica (MITECO).

For each reservoir the screen shows how full it is now, how much water that is
against capacity, the change over the past week, and — as a marker on the fill
bar — where the same week sits in the ten-year average. With a single reservoir
configured you get a large single reading with the comparisons spelled out; with
several you get one row each, plus a summary line for Spain as a whole.

All four TRMNL layouts are covered: `full`, `half_horizontal`, `half_vertical`
and `quadrant`.

## How it fits together

MITECO publishes every reservoir's weekly figures since 1988 as one Microsoft
Access database, and TRMNL's polling strategy wants JSON, so something has to
sit in between:

```
MITECO BD-Embalses.zip  ->  scripts/embalses.py (GitHub Action, daily)  ->  docs/trmnl.json  ->  TRMNL polls it
                                  \-> data/reservoirs.json (ids, names, provinces, rivers)
```

The Action commits the JSON back to this repository, so there is no server to
run and nothing to pay for. The payload carries **every reservoir in MITECO's
weekly bulletin** (375 of them), and you choose which to show
from the plugin's own settings in TRMNL — no repo edit needed to change the
screen.

## Setup

### 1. Find the ids you want

The ids are the ones [embalses.net](https://www.embalses.net) uses — `Rules` at
`embalses.net/pantano-871-rules.html` is `871` — kept from when this plugin read
that site, so existing settings still work. They are listed with every
reservoir's name in [`data/reservoirs.json`](data/reservoirs.json), or search by
name here:

```bash
python3 scripts/embalses.py search cenajo
```

```
   id  name                           basin                province        cap hm3  fill
  795  El Cenajo                      Segura               Albacete            437   50.6%
```

You type those ids into the plugin's **Embalses** field in TRMNL (step 3), most
important first — the views show the first few and the narrow layouts only have
room for three.

[`config.json`](config.json) holds the fallback used when that field is left
empty:

```json
{
  "title": "Embalses",
  "reservoirs": [795, 830, 816, 799]
}
```

Figures are written the Spanish way (86,5%), by the templates for each
reservoir and by the build script for the national line.

Run the build once to check it works and to see the data you will get. It
downloads MITECO's database (about 10 MB) and reads it with
[mdbtools](https://github.com/mdbtools/mdbtools), so install that first
(`brew install mdbtools`, or `apt-get install mdbtools`):

```bash
python3 scripts/embalses.py build
```

That writes `docs/trmnl.json`. Apart from mdbtools the script is standard
library only — no `pip install` needed, here or in the Action. Pass
`--source BD-Embalses.zip` to build from a copy you already have.

A reservoir MITECO starts reporting is added to `data/reservoirs.json` with a
new id from 5000 up; give it a nicer name, province and river there by hand if
you like. One that MITECO renames keeps its id, when its figures for the last
published week identify it beyond doubt. One that drops out of the data gets a
warning on the Action's run page, and the screens that show it say
"871 sin datos" beside the date.

### 2. Publish the JSON

Push this repository to GitHub and enable Actions. The workflow in
[`.github/workflows/update.yml`](.github/workflows/update.yml) runs daily at
06:20 UTC, and commits `docs/trmnl.json` only when the figures have moved. Run
it once by hand first (Actions → Update reservoir data → Run workflow).

MITECO updates its archive about once a week, so a scheduled run first downloads
it (`embalses.py fetch`) and takes one SHA-256 over the archive and the build's
own inputs: `scripts/`, `src/`, `config.json` and `data/reservoirs.json`. It
compares that with `data/source.sha256`, recorded after the last successful
build. When they match it stops there: no mdbtools, no rebuild, no republishing
the charts. So a pushed change to the code or settings is published by the next
scheduled run even when MITECO has not updated; a manual run always rebuilds.

Your polling URL is then either of these — the raw URL needs no extra setup, the
Pages URL needs Settings → Pages → Source → **GitHub Actions**, which the charts
need anyway (see [The charts](#the-charts)):

```
https://raw.githubusercontent.com/<user>/<repo>/main/docs/trmnl.json
https://<user>.github.io/<repo>/trmnl.json
```

### 3. Create the TRMNL plugin

Private plugins need the Developer add-on (or a BYOD licence) on your TRMNL
account. In TRMNL: **Plugins → search "Private Plugin" → Add**.

Fill in the settings form:

- **Name**: Embalses (for your eyes only)
- **Strategy**: Polling
- **Polling URL**: your `raw.githubusercontent.com` URL from step 2
- **Polling verb**: GET
- **Form Fields**: paste the whole of [`src/form_fields.yml`](src/form_fields.yml),
  exactly as it is. That box wants a bare YAML array, so do not include a
  `custom_fields:` line above it — with one, TRMNL reads a dictionary and
  answers "Custom Fields should be a valid YAML array". This is what gives you
  the **Embalses** box to type ids into
- Leave the polling headers and body empty, and leave "remove bleed margin" off

Save. Then click **Edit Markup** and paste each file from [`src/`](src) into the
tab of the same name: `full`, `half_horizontal`, `half_vertical`, `quadrant`.
The templates deliberately have no `<div class="view">` wrapper — the editor
supplies it, and TRMNL's docs say those classes are for standalone pages only.

### Keeping the templates in step

TRMNL cannot pull markup from a repository — the plugin's only link to this one
is the polling URL, which carries the data. The templates are a copy, so they
drift as soon as either side changes. [`scripts/push_markup.py`](scripts/push_markup.py)
pushes `src/` over the top of them:

```bash
export TRMNL_API_KEY=trmnl_xxxxx     # Account > API keys, needs "content"
python3 scripts/push_markup.py --dry-run
python3 scripts/push_markup.py
```

It reads the plugin from `plugin_setting_id` in `config.json`, compares each
size before writing, and only pushes what differs. TRMNL's own
[CLI](https://docs.trmnl.com/go/private-api/cli.md) does the same thing
(`trmnl write-markup <id> markup_full < src/full.liquid`) if you would rather
not keep a key around.

**Or paste by hand: open [`docs/paste.html`](docs/paste.html)**, which puts all six blocks
— the polling URL, the form fields and the four templates — on one page with a
copy button each, in this order. Open it straight off disk:

```bash
open docs/paste.html
```

The GitHub Action regenerates it whenever the templates change, so it cannot
drift from `src/`.

Back on the plugin settings page, click **Force Refresh** to pull the JSON
straight away rather than waiting for the next poll. With a single polling URL
TRMNL puts the response at the root, so the markup reads `{{ reservoirs }}` and
`{{ national.percent_text }}` directly; you can see the whole payload under
"Your Variables" in the markup editor.

Finally add the plugin to a playlist and set its refresh rate. Twelve hours is
plenty — the source data only changes weekly.

## The charts

The **Gráfico** field picks a chart to show when one or two reservoirs are
selected — with two, they sit side by side with a chart each. `scripts/charts.py` draws them all for every reservoir from MITECO's
weekly history during the build, as SVG in greys that suit the screen:

| Choice | File | What it shows |
|--------|------|---------------|
| Último año | `charts/<id>-anual.svg` | The past 12 months week by week against the two years before, the ten-year average, and the ten-year range shaded |
| 3, 5, 10 años | `charts/<id>-3a.svg`, `-5a`, `-10a` | The past 3, 5 or 10 years week by week, against the ten-year average |
| Histórico | `charts/<id>-historico.svg` | Monthly means since 1988, with the long-run average |

With two reservoirs selected the charts sit side by side in half-width
versions with larger type and no title (shrinking the full-width ones would
leave their labels unreadable on the OG). The past-year one is simplified there
to that year, the ten-year average and the ten-year range, without the two years
before:

| File | Used on |
|------|---------|
| `<id>-anual-2.svg`, `<id>-3a-2.svg`, … | the OG, 560x340 |
| `<id>-anual-2-lg.svg`, `<id>-3a-2-lg.svg`, … | the TRMNL X, 560x680, tall enough to fill its screen |

The template picks between the two with a width media query in CSS (the X
renders 1872px wide, the OG 800px). Both images are in the page, so TRMNL's
renderer fetches both and hides one; a `<picture>` element would fetch only
one, but TRMNL's renderer showed the X the OG's chart with it (December 2026).

Two history charts side by side both start at the later of the pair's first
years on record (`h` in the payload), so their time axes line up. The charts
are drawn ahead of time without knowing the pairing, so every half-width
history chart is also drawn from each later year in which some reservoir's
record begins: `<id>-historico-2-<year>.svg` and `-2-lg-<year>.svg`. That is
most of the roughly 16,100 files (126 MB) the build draws. The 3, 5 and 10 year
charts need no such versions: they all end on the latest reading. When one of a
pair has no data that far back, the template drops both to the longest period
the two of them cover.

The workflow publishes them with **GitHub Pages** rather than committing them,
so the repository does not grow by thousands of files a week: set Settings → Pages →
Source to **GitHub Actions**. `charts_url` in [`config.json`](config.json)
says where they are and travels in the payload; leave it out and the views
simply show no chart.

Until December 2026 these were embalses.net's own images, including a third,
**Entradas** (monthly inflows). MITECO publishes no inflow figures, so that
choice now shows the past year. **Anual** was the calendar year until then; the
file and the saved setting keep that name, so existing plugins carry on working.

## Previewing without trmnlp

`trmnlp` needs Ruby 3. If you would rather not install it, there is a small
Python preview that renders all four views against real data using TRMNL's own
stylesheet:

```bash
pip install python-liquid
python3 scripts/preview.py            # every reservoir in the payload
python3 scripts/preview.py --limit 1  # the single-reservoir layouts
python3 scripts/preview.py --ids 871,883 --chart anual --device x
                                      # two reservoirs with charts, on a TRMNL X
open preview.html
```

## What the payload looks like

TRMNL rejects a polling payload over 100 kB, and this one carries every
reservoir so the form field can name any of them. Repeating long key names 375
times cost more than all the values put together, so entries are short keys
holding plain numbers and the templates do the formatting. That is 48 kB:

```json
{
  "as_of_label": "07/09/2026",
  "last_year_label": "2025",
  "default_ids": "795,830,816,799",
  "reservoirs": [
    {"id": "871", "n": "Rules", "b": "Med. Andaluza", "pv": "Granada",
     "r": "Guadalfeo", "v": 96, "c": 111, "d": -2, "p": 86.5, "ly": 72.1, "a": 68.5,
     "h": 2010}
  ],
  "national": { "...": "formatted strings for all of Spain" }
}
```

| key | meaning | key | meaning |
|-----|---------|-----|---------|
| `id` | the embalses.net id | `v` | hm³ stored |
| `n` | name | `c` | hm³ capacity |
| `b` | basin | `d` | hm³ change this week |
| `pv` | province | `p` | % full |
| `r` | river | `ly` | % the same week last year |
| `h` | first year on record | `a` | % ten-year average for this week |

`national` is a single object, so it keeps its pre-formatted strings — it is
where the thousands separators actually matter (35.073 hm³). Per-reservoir
figures are formatted in Liquid instead, which means no thousands separator on
the nine reservoirs holding over 1.000 hm³.

## Data source and courtesy

The figures are the Ministerio para la Transición Ecológica's weekly
[Boletín Hidrológico](https://www.miteco.gob.es/es/agua/temas/evaluacion-de-los-recursos-hidricos/boletin-hidrologico.html)
database (`BD-Embalses.zip`). A daily run is one download. "Same week last
year" is the reading nearest the same date a year earlier, and the ten-year
average is the mean of the ten previous years' readings for that week, each
taken against that week's own capacity — so it differs a little from what
embalses.net showed where a reservoir's capacity has changed.

Until December 2026 the figures were scraped from
[embalses.net](https://www.embalses.net), which compiles the same bulletin and
began refusing automated requests then. Provinces and rivers in
`data/reservoirs.json` come from that site.

## Licence

MIT for the code here. The data is not mine to license.
