"""Draw each reservoir's charts as SVG, from MITECO's weekly history.

Two charts per reservoir, both in greys that an ePaper screen shows cleanly:

    <id>-anual.svg       this year, week by week, against the last two years
                         and the ten-year average, with the ten-year range shaded
    <id>-historico.svg   monthly means since 1988, when MITECO's records begin

The workflow publishes them with GitHub Pages; the full view loads one as an
<img> when a single reservoir is selected. Text is drawn in the SVG itself in a
generic sans-serif, because an image cannot load the page's own fonts.

Standard library only.
"""

import os
from datetime import date, timedelta
from xml.sax.saxutils import escape

WIDTH, HEIGHT = 760, 300
LEFT, RIGHT, TOP, BOTTOM = 46, 12, 34, 28
MONTHS = "EFMAMJJASOND"
FONT = "font-family='Helvetica, Arial, sans-serif'"


def _percent(points, when, tolerance=4):
    """% full at the reading nearest `when`, or None."""
    for offset in range(tolerance + 1):
        for day in (when - timedelta(days=offset), when + timedelta(days=offset)):
            reading = points.get(day)
            if reading and reading[0]:
                return 100.0 * reading[1] / reading[0]
    return None


def _x(fraction):
    return LEFT + fraction * (WIDTH - LEFT - RIGHT)


def _y(percent):
    percent = min(max(percent, 0.0), 100.0)
    return TOP + (1 - percent / 100.0) * (HEIGHT - TOP - BOTTOM)


def _path(pairs):
    """'M x y L x y ...' through (fraction, percent) pairs, broken at gaps."""
    parts, pen_down = [], False
    for fraction, percent in pairs:
        if percent is None:
            pen_down = False
            continue
        parts.append(f"{'L' if pen_down else 'M'}{_x(fraction):.1f} {_y(percent):.1f}")
        pen_down = True
    return " ".join(parts)


def _frame(title):
    """The SVG header and the title, as a list of lines."""
    return [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {WIDTH} {HEIGHT}' "
            f"width='{WIDTH}' height='{HEIGHT}'>",
            f"<rect width='{WIDTH}' height='{HEIGHT}' fill='#fff'/>",
            f"<text x='{LEFT}' y='20' font-size='16' font-weight='bold' {FONT}>"
            f"{escape(title)}</text>"]


def _grid():
    """The percentage gridlines and their labels, drawn over any shading."""
    out = []
    for level in (0, 25, 50, 75, 100):
        y = _y(level)
        edge = level in (0, 100)
        dash = "" if edge else " stroke-dasharray='2 4'"
        out.append(f"<line x1='{LEFT}' x2='{WIDTH - RIGHT}' y1='{y:.1f}' y2='{y:.1f}' "
                   f"stroke='#000' stroke-width='{1.5 if edge else 0.6}'{dash}/>")
        out.append(f"<text x='{LEFT - 6}' y='{y + 5:.1f}' text-anchor='end' font-size='15' "
                   f"{FONT}>{level}%</text>")
    return out


def _legend(entries):
    """Legend along the top right: (label, stroke attributes) pairs."""
    out, x = [], WIDTH - RIGHT
    for label, stroke in reversed(entries):
        # 24px sample line, 6px gap, then the text at roughly 8.5px a character.
        x -= 30 + round(8.5 * len(label))
        out.append(f"<line x1='{x}' x2='{x + 24}' y1='15' y2='15' {stroke}/>")
        out.append(f"<text x='{x + 30}' y='20' font-size='15' {FONT}>{escape(label)}</text>")
        x -= 18
    return out


def annual_svg(points, latest):
    """This year against the previous two and the ten-year average and range."""
    year = latest.year
    jan1 = date(year, 1, 1)
    days = 366 if (date(year + 1, 1, 1) - jan1).days == 366 else 365
    weeks = [jan1 + timedelta(days=7 * k) for k in range(53) if 7 * k < days]

    def year_line(offset, until=None):
        pairs = []
        for day in weeks:
            if until and day > until:
                break
            try:
                when = day.replace(year=day.year - offset)
            except ValueError:
                when = day.replace(year=day.year - offset, day=28)
            pairs.append(((day - jan1).days / days, _percent(points, when)))
        return pairs

    average, low, high = [], [], []
    for day in weeks:
        values = []
        for back in range(1, 11):
            try:
                when = day.replace(year=day.year - back)
            except ValueError:
                when = day.replace(year=day.year - back, day=28)
            value = _percent(points, when)
            if value is not None:
                values.append(value)
        fraction = (day - jan1).days / days
        if len(values) >= 7:
            average.append((fraction, sum(values) / len(values)))
            low.append((fraction, min(values)))
            high.append((fraction, max(values)))
        else:
            average.append((fraction, None))

    out = _frame("Llenado semana a semana")
    if low:
        band = " ".join(f"{_x(f):.1f},{_y(p):.1f}" for f, p in high)
        band += " " + " ".join(f"{_x(f):.1f},{_y(p):.1f}" for f, p in reversed(low))
        out.append(f"<polygon points='{band}' fill='#d0d0d0'/>")
    out += _grid()
    for month in range(12):
        fraction = (date(year, month + 1, 1) - jan1).days / days
        out.append(f"<text x='{_x(fraction) + 4:.1f}' y='{HEIGHT - 8}' font-size='15' "
                   f"{FONT}>{MONTHS[month]}</text>")
    styles = [
        (str(year - 2), "stroke='#808080' stroke-width='2' stroke-dasharray='2 3'", year_line(2)),
        (str(year - 1), "stroke='#000' stroke-width='2' stroke-dasharray='7 4'", year_line(1)),
        ("Media 10 años", "stroke='#606060' stroke-width='3'", average),
        (str(year), "stroke='#000' stroke-width='5'", year_line(0, until=latest)),
    ]
    for _, stroke, pairs in styles:
        path = _path(pairs)
        if path:
            out.append(f"<path d='{path}' fill='none' {stroke} stroke-linejoin='round'/>")
    out += _legend([(label, stroke) for label, stroke, _ in styles[::-1]])
    out.append("</svg>")
    return "\n".join(out)


def historic_svg(points):
    """Monthly mean % full across every year MITECO has."""
    months = {}
    for when, (capacity, volume) in points.items():
        if capacity:
            months.setdefault((when.year, when.month), []).append(100.0 * volume / capacity)
    if not months:
        return None
    keys = sorted(months)
    first, last = keys[0], keys[-1]
    span = (last[0] - first[0]) * 12 + last[1] - first[1] or 1

    def fraction(key):
        return ((key[0] - first[0]) * 12 + key[1] - first[1]) / span

    pairs = []
    previous = None
    for key in keys:
        # Leave a gap where months are missing rather than bridging them.
        if previous and fraction(key) - fraction(previous) > 1.5 / span:
            pairs.append((None, None))
        values = months[key]
        pairs.append((fraction(key), sum(values) / len(values)))
        previous = key

    out = _frame(f"Media mensual desde {first[0]}")
    area = [p for p in pairs if p[0] is not None]
    polygon = " ".join(f"{_x(f):.1f},{_y(p):.1f}" for f, p in area)
    polygon += f" {_x(area[-1][0]):.1f},{_y(0):.1f} {_x(area[0][0]):.1f},{_y(0):.1f}"
    out.append(f"<polygon points='{polygon}' fill='#d0d0d0'/>")
    out += _grid()
    out.append(f"<path d='{_path(pairs)}' "
               f"fill='none' stroke='#000' stroke-width='2.5' stroke-linejoin='round'/>")
    mean = sum(p for _, p in area) / len(area)
    out.append(f"<line x1='{LEFT}' x2='{WIDTH - RIGHT}' y1='{_y(mean):.1f}' y2='{_y(mean):.1f}' "
               f"stroke='#000' stroke-width='1.5' stroke-dasharray='7 4'/>")
    out += _legend([(f"Media {mean:.0f}%".replace(".", ","),
                     "stroke='#000' stroke-width='1.5' stroke-dasharray='7 4'")])
    step = 5 if last[0] - first[0] > 12 else 1
    for year in range(first[0] + (-first[0]) % step, last[0] + 1, step):
        x = _x(fraction((year, 1)))
        if x < LEFT + 20:
            continue  # would collide with the 0% label
        out.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{_y(0):.1f}' y2='{_y(0) + 5:.1f}' "
                   f"stroke='#000' stroke-width='1.5'/>")
        out.append(f"<text x='{x:.1f}' y='{HEIGHT - 8}' text-anchor='middle' font-size='15' "
                   f"{FONT}>{year}</text>")
    out.append("</svg>")
    return "\n".join(out)


def write_charts(series_by_id, latest, outdir):
    """Write both charts for every reservoir; returns how many files."""
    os.makedirs(outdir, exist_ok=True)
    written = 0
    for reservoir_id, points in series_by_id.items():
        for name, svg in (("anual", annual_svg(points, latest)),
                          ("historico", historic_svg(points))):
            if not svg:
                continue
            with open(os.path.join(outdir, f"{reservoir_id}-{name}.svg"), "w",
                      encoding="utf-8") as fh:
                fh.write(svg)
            written += 1
    return written
