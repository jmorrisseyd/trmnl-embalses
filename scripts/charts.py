"""Draw each reservoir's charts as SVG, from MITECO's weekly history.

Two charts per reservoir, both in greys that an ePaper screen shows cleanly:

    anual       this year, week by week, against the last two years and the
                ten-year average, with the ten-year range shaded
    historico   monthly means since 1988, when MITECO's records begin

Each comes in two sizes, because type that reads well across the whole screen
is unreadable once the chart is shrunk into half of it:

    <id>-anual.svg,   <id>-historico.svg     760x300, one reservoir on screen
    <id>-anual-2.svg, <id>-historico-2.svg   560x340, two side by side: larger
                                             type, and no title, since the
                                             column above names the reservoir

The workflow publishes them with GitHub Pages; the full view loads them as
<img>. Text is drawn in the SVG itself in a generic sans-serif, because an
image cannot load the page's own fonts.

Standard library only.
"""

import os
from datetime import date, timedelta
from xml.sax.saxutils import escape

MONTHS = "EFMAMJJASOND"
FONT = "font-family='Helvetica, Arial, sans-serif'"


class Canvas:
    """One chart size: its dimensions, margins and type size."""

    def __init__(self, width, height, left, right, top, bottom, font, title):
        self.width, self.height = width, height
        self.left, self.right, self.top, self.bottom = left, right, top, bottom
        self.font = font
        self.title = title  # whether to draw a title at top left

    def x(self, fraction):
        return self.left + fraction * (self.width - self.left - self.right)

    def y(self, percent):
        percent = min(max(percent, 0.0), 100.0)
        return self.top + (1 - percent / 100.0) * (self.height - self.top - self.bottom)

    def path(self, pairs):
        """'M x y L x y ...' through (fraction, percent) pairs, broken at gaps."""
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
            out.append(f"<line x1='{x}' x2='{x + 24}' y1='{baseline - self.font / 3:.1f}' "
                       f"y2='{baseline - self.font / 3:.1f}' {stroke}/>")
            out.append(self.text(x + 30, baseline, label))
            x -= 18
        return out


FULL = Canvas(760, 300, left=46, right=12, top=34, bottom=28, font=15, title=True)
HALF = Canvas(560, 340, left=64, right=10, top=40, bottom=34, font=20, title=False)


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


def annual_svg(points, latest, canvas=FULL):
    """This year against the previous two and the ten-year average and range."""
    year = latest.year
    jan1 = date(year, 1, 1)
    days = (date(year + 1, 1, 1) - jan1).days
    weeks = [jan1 + timedelta(days=7 * k) for k in range(53) if 7 * k < days]

    def year_line(offset, until=None):
        return [((day - jan1).days / days, _percent(points, _years_back(day, offset)))
                for day in weeks if not until or day <= until]

    average, low, high = [], [], []
    for day in weeks:
        values = [v for v in (_percent(points, _years_back(day, back)) for back in range(1, 11))
                  if v is not None]
        fraction = (day - jan1).days / days
        if len(values) >= 7:
            average.append((fraction, sum(values) / len(values)))
            low.append((fraction, min(values)))
            high.append((fraction, max(values)))
        else:
            average.append((fraction, None))

    c = canvas
    out = c.frame("Llenado semana a semana")
    if low:
        band = " ".join(f"{c.x(f):.1f},{c.y(p):.1f}" for f, p in high)
        band += " " + " ".join(f"{c.x(f):.1f},{c.y(p):.1f}" for f, p in reversed(low))
        out.append(f"<polygon points='{band}' fill='#d0d0d0'/>")
    out += c.grid()
    for month in range(12):
        fraction = (date(year, month + 1, 1) - jan1).days / days
        out.append(c.text(c.x(fraction) + 4, c.height - 8, MONTHS[month]))
    styles = [
        (str(year - 2), "stroke='#808080' stroke-width='2' stroke-dasharray='2 3'", year_line(2)),
        (str(year - 1), "stroke='#000' stroke-width='2' stroke-dasharray='7 4'", year_line(1)),
        ("Media 10 años", "stroke='#606060' stroke-width='3'", average),
        (str(year), "stroke='#000' stroke-width='5'", year_line(0, until=latest)),
    ]
    for _, stroke, pairs in styles:
        path = c.path(pairs)
        if path:
            out.append(f"<path d='{path}' fill='none' {stroke} stroke-linejoin='round'/>")
    out += c.legend([(label, stroke) for label, stroke, _ in styles[::-1]])
    out.append("</svg>")
    return "\n".join(out)


def historic_svg(points, canvas=FULL, start=None):
    """Monthly mean % full across every year MITECO has.

    `start` is the (year, month) the axis begins at. Every chart is given the
    same one — where MITECO's records begin — so two side by side share a time
    axis, and a reservoir with a shorter record shows the gap honestly.
    """
    months = {}
    for when, (capacity, volume) in points.items():
        if capacity:
            months.setdefault((when.year, when.month), []).append(100.0 * volume / capacity)
    if not months:
        return None
    keys = sorted(months)
    since = keys[0][0]
    first, last = min(keys[0], start or keys[0]), keys[-1]
    span = (last[0] - first[0]) * 12 + last[1] - first[1] or 1

    def fraction(key):
        return ((key[0] - first[0]) * 12 + key[1] - first[1]) / span

    pairs, previous = [], None
    for key in keys:
        # Leave a gap where months are missing rather than bridging them.
        if previous and fraction(key) - fraction(previous) > 1.5 / span:
            pairs.append((None, None))
        values = months[key]
        pairs.append((fraction(key), sum(values) / len(values)))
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
    mean = sum(p for _, p in area) / len(area)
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
    """Write every chart, in both sizes, for every reservoir; returns how many."""
    os.makedirs(outdir, exist_ok=True)
    start = min(((w.year, w.month) for points in series_by_id.values() for w in points),
                default=None)
    written = 0
    for reservoir_id, points in series_by_id.items():
        for suffix, canvas in (("", FULL), ("-2", HALF)):
            for name, svg in (("anual", annual_svg(points, latest, canvas)),
                              ("historico", historic_svg(points, canvas, start))):
                if not svg:
                    continue
                with open(os.path.join(outdir, f"{reservoir_id}-{name}{suffix}.svg"), "w",
                          encoding="utf-8") as fh:
                    fh.write(svg)
                written += 1
    return written
