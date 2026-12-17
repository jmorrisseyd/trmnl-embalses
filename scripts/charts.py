"""Draw each reservoir's charts as SVG, from MITECO's weekly history.

Five charts per reservoir, all in greys that an ePaper screen shows cleanly:

    anual       the past year, week by week, against the two years before and
                the ten-year average, with the ten-year range shaded
    3a, 5a, 10a the past 3, 5 or 10 years, week by week, against the ten-year
                average
    historico   monthly means since 1988, when MITECO's records begin

Each comes in three sizes, because type that reads well across the whole screen
is unreadable once the chart is shrunk into half of it:

    <id>-anual.svg, <id>-3a.svg, ...         760x300, one reservoir on screen
    <id>-anual-2-lg.svg, <id>-3a-2-lg.svg... 560x680, the same for the TRMNL X,
                                             which has the height to spare
    <id>-anual-2.svg, <id>-3a-2.svg, ...     560x340, two side by side: larger
                                             type, no title (the column above
                                             names the reservoir), and the
                                             annual one simplified to the past year
                                             against the ten-year average and
                                             range, without the two before

The workflow publishes them with GitHub Pages; the full view loads them as
<img>. Text is drawn in the SVG itself in a generic sans-serif, because an
image cannot load the page's own fonts.

Standard library only.
"""

import os
from datetime import date, timedelta
from math import fsum  # exact, so every Python version draws the same chart
from xml.sax.saxutils import escape

MONTHS = "EFMAMJJASOND"
FONT = "font-family='Helvetica, Arial, sans-serif'"


class Canvas:
    """One chart size: its dimensions, margins and type size."""

    def __init__(self, width, height, left, right, top, bottom, font, title, simple=False):
        self.width, self.height = width, height
        self.left, self.right, self.top, self.bottom = left, right, top, bottom
        self.font = font
        self.title = title    # whether to draw a title at top left
        self.simple = simple  # half width: fewer lines, and always the whole period

    def x(self, fraction):
        return self.left + fraction * (self.width - self.left - self.right)

    def y(self, percent):
        percent = min(max(percent, 0.0), 100.0)
        return self.top + (1 - percent / 100.0) * (self.height - self.top - self.bottom)

    def path(self, pairs):
        """'M x y L x y ...' through (fraction, percent) pairs, broken at gaps
        (a pair whose percent is None)."""
        parts, pen_down = [], False
        for fraction, percent in pairs:
            if percent is None:
                pen_down = False
                continue
            parts.append(f"{'L' if pen_down else 'M'}{self.x(fraction):.1f} {self.y(percent):.1f}")
            pen_down = True
        return " ".join(parts)

    def text(self, x, y, label, anchor="start", bold=False, size=None):
        weight = " font-weight='bold'" if bold else ""
        return (f"<text x='{x:.1f}' y='{y:.1f}' text-anchor='{anchor}' "
                f"font-size='{size or self.font}'{weight} {FONT}>{escape(label)}</text>")

    def frame(self, title):
        """The SVG header and, at the larger size, the title."""
        out = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {self.width} "
               f"{self.height}' width='{self.width}' height='{self.height}'>",
               f"<rect width='{self.width}' height='{self.height}' fill='#fff'/>"]
        if self.title:
            out.append(self.text(self.left, self.font + 5, title, bold=True, size=self.font + 1))
        return out

    def grid(self):
        """The percentage gridlines and their labels, drawn over any shading."""
        out = []
        for level in (0, 25, 50, 75, 100):
            y = self.y(level)
            edge = level in (0, 100)
            dash = "" if edge else " stroke-dasharray='2 4'"
            out.append(f"<line x1='{self.left}' x2='{self.width - self.right}' "
                       f"y1='{y:.1f}' y2='{y:.1f}' stroke='#000' "
                       f"stroke-width='{1.5 if edge else 0.6}'{dash}/>")
            out.append(self.text(self.left - 6, y + self.font / 3, f"{level}%", anchor="end"))
        return out

    def legend(self, entries):
        """Legend along the top right: (label, stroke attributes) pairs."""
        out, x = [], self.width - self.right
        baseline = self.font + 5
        for label, stroke in reversed(entries):
            # Sample line, a gap, then the text at roughly 0.57em a character.
            x -= 30 + round(0.57 * self.font * len(label))
            mid = baseline - self.font / 3
            if stroke == "band":  # a swatch of the shaded range
                out.append(f"<rect x='{x}' y='{mid - 7:.1f}' width='24' height='14' fill='#d0d0d0'/>")
            else:
                out.append(f"<line x1='{x}' x2='{x + 24}' y1='{mid:.1f}' y2='{mid:.1f}' {stroke}/>")
            out.append(self.text(x + 30, baseline, label))
            x -= 18
        return out


FULL = Canvas(760, 300, left=46, right=12, top=34, bottom=28, font=15, title=True)
# The charts of a fixed period: file name -> years up to the latest reading. The
# past year keeps the name "anual" from when it was the calendar year, so the
# settings people have already saved still find it.
PERIODS = {"anual": 1, "3a": 3, "5a": 5, "10a": 10}

HALF = Canvas(560, 340, left=64, right=10, top=40, bottom=34, font=20, title=False,
              simple=True)
# The X has room for half-width charts taller than they are wide: 680 fills
# the height the two-column view leaves on its 1872x1404 screen.
HALF_TALL = Canvas(560, 680, left=64, right=10, top=40, bottom=34, font=20, title=False,
                   simple=True)


def _percent(points, when, tolerance=4):
    """% full at the reading nearest `when`, or None."""
    for offset in range(tolerance + 1):
        for day in (when - timedelta(days=offset), when + timedelta(days=offset)):
            reading = points.get(day)
            if reading and reading[0]:
                return 100.0 * reading[1] / reading[0]
    return None


def _years_back(day, years):
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # 29 February
        return day.replace(year=day.year - years, day=28)


def _readings(points, start, end):
    """(date, % full) for each reading from `start` to `end`, with a None where
    weeks are missing, so the line breaks there instead of bridging them."""
    out, previous = [], None
    for when in sorted(w for w in points if start <= w <= end):
        capacity, volume = points[when]
        if not capacity:
            continue
        if previous and (when - previous).days > 10:
            out.append((when, None))
        out.append((when, 100.0 * volume / capacity))
        previous = when
    return out


def _typical_year(points, latest):
    """[(date, mean, low, high)] for each week of the year to `latest`, from the
    same week in the ten years before it; only where seven or more have data."""
    weeks = []
    for k in range(52, -1, -1):
        day = latest - timedelta(days=7 * k)
        values = [v for v in (_percent(points, _years_back(day, back)) for back in range(1, 11))
                  if v is not None]
        if len(values) >= 7:
            weeks.append((day, fsum(values) / len(values), min(values), max(values)))
    return weeks


def period_svg(points, latest, years, canvas=FULL):
    """The `years` years of weekly readings up to the latest one.

    The past year is drawn against the ten-year average and range and, at full
    width, the two years before it. Longer periods show the average of the same
    ten years repeated, so that wet and dry years stand out against it.

    Half-width charts always span the whole period, so a pair's time axes line
    up. The full-width one starts at the first reading if that is later.
    """
    c = canvas
    start = _years_back(latest, years)
    if not c.simple:
        start = max(start, min(points))
    days = (latest - start).days or 1

    def fraction(day, shift=0):
        """Where `day` falls on the axis, if it is `shift` years before it."""
        origin, end = _years_back(start, shift), _years_back(latest, shift)
        return (day - origin).days / ((end - origin).days or 1)

    def line(shift=0):
        return [(fraction(day, shift), value) for day, value in
                _readings(points, _years_back(start, shift), _years_back(latest, shift))]

    typical = _typical_year(points, latest)
    average = [(fraction(_years_back(day, back)), mean)
               for back in range(years - 1, -1, -1) for day, mean, _, _ in typical
               if _years_back(day, back) >= start]

    title = "Último año" if years == 1 else f"Últimos {years} años"
    if start > _years_back(latest, years):
        title = f"Desde {start:%d/%m/%Y}"  # a record shorter than the period
    out = c.frame(title)
    band = []
    if years == 1:
        band = [(fraction(day), low, high) for day, _, low, high in typical if day >= start]
    if band:
        corners = [(f, high) for f, _, high in band] + [(f, low) for f, low, _ in reversed(band)]
        polygon = " ".join(f"{c.x(f):.1f},{c.y(p):.1f}" for f, p in corners)
        out.append(f"<polygon points='{polygon}' fill='#d0d0d0'/>")
    out += c.grid()

    # Each 1 January gets a faint upright. Up to about a year is labelled by
    # month, longer periods by year, at roughly one label per 80px.
    monthly = days <= 400
    step = next(s for s in (1, 2, 5) if years / s <= (c.width - c.left - c.right) / 80)
    for year in range(start.year, latest.year + 1):
        for month in range(1, 13) if monthly else (1,):
            day = date(year, month, 1)
            if not start <= day <= latest:
                continue
            x = c.x(fraction(day))
            if month == 1:
                out.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{c.y(100):.1f}' y2='{c.y(0) + 5:.1f}' "
                           f"stroke='#000' stroke-width='0.6' stroke-dasharray='2 4'/>")
            if monthly and x + 4 + c.font * 0.8 <= c.width:
                out.append(c.text(x + 4, c.height - 8, MONTHS[month - 1]))
            elif (not monthly and year % step == latest.year % step
                  and x <= c.width - c.font * 1.2):
                out.append(c.text(x, c.height - 8, str(year), anchor="middle"))

    def label(shift):
        first, last = _years_back(latest, shift + 1).year, _years_back(latest, shift).year
        return f"{first}-{last % 100:02d}"

    width = {1: 5, 3: 3.5, 5: 3}.get(years, 2.5)
    grey = "#606060" if years == 1 else "#808080"  # darker to stand out on the band
    styles = [("Media 10 años", f"stroke='{grey}' stroke-width='3'", average),
              (label(0) if years == 1 else "Llenado", f"stroke='#000' stroke-width='{width}'", line())]
    if years == 1 and not c.simple and start == _years_back(latest, 1):
        styles = [
            (label(2), "stroke='#808080' stroke-width='2' stroke-dasharray='2 3'", line(2)),
            (label(1), "stroke='#000' stroke-width='2' stroke-dasharray='7 4'", line(1)),
        ] + styles
    entries = []
    for name, stroke, pairs in styles:
        path = c.path(pairs)
        if path:
            out.append(f"<path d='{path}' fill='none' {stroke} stroke-linejoin='round'/>")
            entries.insert(0, (name, stroke))
    if c.simple and band:
        entries.append(("Rango 10 años", "band"))
    out += c.legend(entries)
    out.append("</svg>")
    return "\n".join(out)


def historic_svg(points, canvas=FULL, start=None):
    """Monthly mean % full across every year MITECO has.

    `start`, a year, cuts the chart to begin that January. Two reservoirs side
    by side are both drawn from the later of their first years, so their time
    axes line up without one starting on an empty stretch.
    """
    months = {}
    for when, (capacity, volume) in points.items():
        if capacity:
            months.setdefault((when.year, when.month), []).append(100.0 * volume / capacity)
    if not months:
        return None
    if start:
        months = {k: v for k, v in months.items() if k[0] >= start}
        if not months:
            return None
    keys = sorted(months)
    first, last = ((start, 1) if start else keys[0]), keys[-1]
    since = first[0]
    span = (last[0] - first[0]) * 12 + last[1] - first[1] or 1

    def fraction(key):
        return ((key[0] - first[0]) * 12 + key[1] - first[1]) / span

    pairs, previous = [], None
    for key in keys:
        # Leave a gap where months are missing rather than bridging them.
        if previous and fraction(key) - fraction(previous) > 1.5 / span:
            pairs.append((None, None))
        values = months[key]
        pairs.append((fraction(key), fsum(values) / len(values)))
        previous = key

    c = canvas
    out = c.frame(f"Media mensual desde {since}")
    area = [p for p in pairs if p[0] is not None]
    polygon = " ".join(f"{c.x(f):.1f},{c.y(p):.1f}" for f, p in area)
    polygon += f" {c.x(area[-1][0]):.1f},{c.y(0):.1f} {c.x(area[0][0]):.1f},{c.y(0):.1f}"
    out.append(f"<polygon points='{polygon}' fill='#d0d0d0'/>")
    out += c.grid()
    out.append(f"<path d='{c.path(pairs)}' fill='none' stroke='#000' stroke-width='2.5' "
               f"stroke-linejoin='round'/>")
    mean = fsum(p for _, p in area) / len(area)
    out.append(f"<line x1='{c.x(fraction(keys[0])):.1f}' x2='{c.width - c.right}' y1='{c.y(mean):.1f}' "
               f"y2='{c.y(mean):.1f}' stroke='#000' stroke-width='1.5' stroke-dasharray='7 4'/>")
    out += c.legend([(f"Media {mean:.0f}%", "stroke='#000' stroke-width='1.5' "
                                            "stroke-dasharray='7 4'")])
    years = last[0] - first[0]
    # Roughly one label per 80px, on round years.
    room = (c.width - c.left - c.right) / 80
    step = next(s for s in (1, 2, 5, 10, 20) if years / s <= room)
    for year in range(first[0] + (-first[0]) % step, last[0] + 1, step):
        x = c.x(fraction((year, 1)))
        if x < c.left + c.font * 1.3:
            continue  # would collide with the 0% label
        out.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{c.y(0):.1f}' y2='{c.y(0) + 5:.1f}' "
                   f"stroke='#000' stroke-width='1.5'/>")
        out.append(c.text(x, c.height - 8, str(year), anchor="middle"))
    out.append("</svg>")
    return "\n".join(out)


def write_charts(series_by_id, latest, outdir):
    """Write every chart, in every size, for every reservoir.

    The half-width history charts are also drawn from each later year in which
    some other reservoir's record begins, as <id>-historico-2-<year>.svg (and
    -2-lg-<year>), so the template can start a pair at the later first year.

    Returns (files written, {id: first year on record}).
    """
    os.makedirs(outdir, exist_ok=True)
    firsts = {rid: min(w.year for w in points) for rid, points in series_by_id.items() if points}
    years = sorted(set(firsts.values()))
    written = 0

    def save(name, svg):
        nonlocal written
        if svg:
            with open(os.path.join(outdir, name), "w", encoding="utf-8") as fh:
                fh.write(svg)
            written += 1

    for rid, points in series_by_id.items():
        for kind, span in PERIODS.items():
            save(f"{rid}-{kind}.svg", period_svg(points, latest, span, FULL))
        save(f"{rid}-historico.svg", historic_svg(points, FULL))
        for suffix, canvas in (("-2", HALF), ("-2-lg", HALF_TALL)):
            for kind, span in PERIODS.items():
                save(f"{rid}-{kind}{suffix}.svg", period_svg(points, latest, span, canvas))
            save(f"{rid}-historico{suffix}.svg", historic_svg(points, canvas))
            for year in years:
                if year > firsts.get(rid, year):
                    save(f"{rid}-historico{suffix}-{year}.svg", historic_svg(points, canvas, year))
    return written, firsts
