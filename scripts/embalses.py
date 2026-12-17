#!/usr/bin/env python3
"""Build the JSON payload a TRMNL plugin polls from MITECO's reservoir database.

Two subcommands:

    search <term>   look a reservoir up by name and print its id
    fetch           download the database; say whether a rebuild is needed
    digest          print the fingerprint fetch compares against
    build           download the database -> docs/trmnl.json

The source is the weekly Boletín Hidrológico of the Ministerio para la
Transición Ecológica (MITECO), which publishes every reservoir it reports on,
every week since 1988, as one Microsoft Access file:

    BD-Embalses.zip -> BD-Embalses.mdb -> table "T_Datos Embalses 1988-2026"
    AMBITO_NOMBRE, EMBALSE_NOMBRE, FECHA, AGUA_TOTAL, AGUA_ACTUAL, ELECTRICO_FLAG

AGUA_TOTAL is the capacity and AGUA_ACTUAL the water stored, both in hm3. The
history is what gives "same week last year" and the ten-year average.

Reading the .mdb needs mdbtools (`apt-get install mdbtools`, `brew install
mdbtools`); everything else is the standard library.

The ids are the ones embalses.net used, where this project scraped its figures
until that site began refusing automated requests in December 2026. Keeping them
means nobody has to change the ids in their plugin settings. data/reservoirs.json
maps each MITECO (basin, name) to its id, display name, province and river; a
reservoir MITECO adds later gets a new id there automatically.
"""

import argparse
import csv
import hashlib
import http.client
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone

import charts

SOURCE_PAGE = ("https://www.miteco.gob.es/es/agua/temas/"
               "evaluacion-de-los-recursos-hidricos/boletin-hidrologico.html")
DATABASE_URL = ("https://www.miteco.gob.es/content/dam/miteco/es/agua/temas/"
                "evaluacion-de-los-recursos-hidricos/boletin-hidrologico/"
                "Historico-de-embalses/BD-Embalses.zip")
USER_AGENT = (
    "trmnl-embalses/2.0 (+https://github.com/jmorrisseyd/trmnl-embalses) "
    "python-urllib"
)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# MITECO names the basins in full; the screens have always used these.
SHORT_BASIN = {
    "Miño - Sil": "Miño-Sil",
    "Cuenca Mediterránea Andaluza": "Med. Andaluza",
    "Cuencas Internas de Cataluña": "Cataluña Interna",
    "Cuencas Internas del País Vasco": "País Vasco Interna",
}
# New ids, for reservoirs MITECO starts reporting, start here: well clear of
# the embalses.net range, so they can never collide with an id someone has set.
FIRST_NEW_ID = 5000


# --------------------------------------------------------------------------
# fetching and reading the database
# --------------------------------------------------------------------------

def download(url, retries=6):
    """GET a URL into memory, resuming where a dropped connection left off.

    MITECO's server cuts responses off at 8 MiB and the archive is larger, so a
    plain GET never completes. Ask for the rest with a Range request each time
    the connection drops, until the whole Content-Length has arrived.
    """
    data = bytearray()
    total = None
    failures = 0
    while True:
        headers = {"User-Agent": USER_AGENT}
        if data:
            headers["Range"] = f"bytes={len(data)}-"
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=120) as response:
                if data and response.status != 206:
                    data.clear()  # the server ignored the Range; start over
                if total is None or response.status != 206:
                    length = response.headers.get("Content-Length")
                    total = int(length) if length else None
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    data.extend(chunk)
        except (urllib.error.URLError, TimeoutError, OSError,
                http.client.HTTPException) as error:
            failures += 1
            if failures > retries:
                raise RuntimeError(f"could not fetch {url}: {error}") from error
            print(f"  connection dropped at {len(data)} bytes ({error.__class__.__name__}); "
                  f"resuming", file=sys.stderr)
            time.sleep(2 * failures)
            continue
        if total is None or len(data) >= total:
            return bytes(data)
        failures += 1
        if failures > retries:
            raise RuntimeError(f"could not fetch {url}: got {len(data)} of {total} bytes")


def to_number(text):
    """'1.234,50' -> 1234.5 (MITECO writes Spanish decimals)."""
    text = (text or "").strip().replace(".", "").replace(",", ".")
    return float(text) if text else None


def export_rows(mdb_path):
    """Run mdb-export over the data table and return its rows as dicts."""
    if not shutil.which("mdb-export"):
        raise RuntimeError("mdb-export not found: install mdbtools "
                           "(apt-get install mdbtools / brew install mdbtools)")
    tables = subprocess.run(["mdb-tables", "-1", mdb_path], check=True,
                            capture_output=True, text=True).stdout.splitlines()
    # The table is renamed every year ("... 1988-2026"), so find it by prefix.
    table = next((t for t in tables if t.startswith("T_Datos")), None)
    if not table:
        raise RuntimeError(f"no T_Datos table in the database; found {tables}")
    output = subprocess.run(["mdb-export", "-T", "%Y-%m-%d", mdb_path, table],
                            check=True, capture_output=True).stdout
    return list(csv.DictReader(io.StringIO(output.decode("utf-8", errors="replace"))))


def load_series(source=None):
    """Return {(basin, name): {date: (capacity, volume)}} for every reservoir.

    `source` may be a local .zip or .mdb, to work without downloading.
    """
    with tempfile.TemporaryDirectory() as workdir:
        if source and source.endswith(".mdb"):
            mdb_path = source
        else:
            if source:
                with open(source, "rb") as fh:
                    blob = fh.read()
            else:
                print(f"Downloading {DATABASE_URL}", file=sys.stderr)
                blob = download(DATABASE_URL)
            with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                names = [n for n in archive.namelist() if n.lower().endswith(".mdb")]
                if not names:
                    raise RuntimeError(f"no .mdb in the archive: {archive.namelist()}")
                mdb_path = archive.extract(names[0], workdir)
        rows = export_rows(mdb_path)

    series = {}
    for row in rows:
        try:
            when = date.fromisoformat(row["FECHA"][:10])
        except (KeyError, ValueError):
            continue
        capacity = to_number(row.get("AGUA_TOTAL"))
        volume = to_number(row.get("AGUA_ACTUAL"))
        if capacity is None or volume is None:
            continue
        key = (row["AMBITO_NOMBRE"].strip(), row["EMBALSE_NOMBRE"].strip())
        series.setdefault(key, {})[when] = (capacity, volume)
    if not series:
        raise RuntimeError("the database export held no usable rows")
    return series


# --------------------------------------------------------------------------
# figures
# --------------------------------------------------------------------------

def percent_near(points, target, tolerance=4):
    """% full at the reading closest to `target`, within a few days."""
    best = None
    for offset in range(tolerance + 1):
        for when in (target - timedelta(days=offset), target + timedelta(days=offset)):
            if when in points:
                best = points[when]
                break
        if best:
            break
    if not best or not best[0]:
        return None
    capacity, volume = best
    return 100.0 * volume / capacity


def same_week(when, years_back):
    """The same calendar day `years_back` years earlier (29 Feb -> 28 Feb)."""
    try:
        return when.replace(year=when.year - years_back)
    except ValueError:
        return when.replace(year=when.year - years_back, day=28)


def history(points, when):
    """Last year's and the ten-year average % full for the week of `when`."""
    last_year = percent_near(points, same_week(when, 1))
    past = [percent_near(points, same_week(when, k)) for k in range(1, 11)]
    past = [p for p in past if p is not None]
    # Only call it a ten-year average when most of the ten years are there.
    # fsum, not sum: Python 3.12 made sum() more precise, so the two versions
    # could round the same average to different tenths.
    average = math.fsum(past) / len(past) if len(past) >= 7 else None
    return last_year, average


def format_number(value, decimals=0, locale="es", signed=False):
    """Render a number the Spanish way (1.234,5) or the English way (1,234.5)."""
    if value is None:
        return "—"
    text = f"{abs(value):,.{decimals}f}"
    if locale == "es":
        text = text.translate(str.maketrans({",": ".", ".": ","}))
    if value < 0:
        return "-" + text
    if signed and value > 0:
        return "+" + text
    return text


def number(value):
    """Trim a float to an int where it is whole, to keep the payload small."""
    if value is None:
        return None
    return int(value) if float(value).is_integer() else round(float(value), 1)


# --------------------------------------------------------------------------
# the reservoir table (ids, display names, provinces, rivers)
# --------------------------------------------------------------------------

def fold(text):
    """Lowercase and strip accents, for comparing names and search terms."""
    stripped = unicodedata.normalize("NFD", text)
    stripped = "".join(c for c in stripped if unicodedata.category(c) != "Mn")
    return stripped.lower()


def display_name(miteco_name):
    """'Viñuela, La' -> 'La Viñuela', 'Loteta (La)' -> 'La Loteta'."""
    match = (re.fullmatch(r"(.*?),\s*(El|La|Los|Las|O|A|Os|As)", miteco_name)
             or re.fullmatch(r"(.*?)\s*\((El|La|Los|Las)\)", miteco_name))
    return f"{match.group(2)} {match.group(1)}" if match else miteco_name


def load_table(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_table(path, table):
    table.sort(key=lambda entry: int(entry["id"]))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(table, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def same_reservoir(record, points, when):
    """Whether `points` is the history `record` was published from on `when`."""
    if when not in points:
        return False
    capacity, volume = points[when]
    last_year = percent_near(points, same_week(when, 1))
    return (number(capacity) == record.get("c") and number(volume) == record.get("v")
            and min(points).year == record.get("h")
            and (None if last_year is None else round(last_year, 1)) == record.get("ly"))


def find_renames(table, current, old):
    """Pair reservoirs that vanished from MITECO's data with new names for them.

    A rename relabels the whole history, so the new name's figures for the last
    published week equal the ones published under the old name. Only a pairing
    that is unique both ways counts: giving an id to the wrong reservoir would
    be worse than reporting it missing. Returns [(entry, new key)].
    """
    try:
        when = date.fromisoformat(old["as_of"])
        records = {r["id"]: r for r in old["reservoirs"]}
    except (TypeError, KeyError, ValueError):
        return []
    keys = {(e["miteco_basin"], e["miteco_name"]) for e in table}
    gone = [e for e in table if (e["miteco_basin"], e["miteco_name"]) not in current
            and e["id"] in records]
    new = [key for key in current if key not in keys]
    matches = {}
    for entry in gone:
        found = [key for key in new if same_reservoir(records[entry["id"]], current[key], when)]
        # When MITECO renames a basin, its reservoirs keep their own names.
        same_name = [key for key in found if key[1] == entry["miteco_name"]]
        matches[entry["id"]] = same_name or found
    claims = [key for found in matches.values() for key in found]
    return [(entry, matches[entry["id"]][0]) for entry in gone
            if len(matches[entry["id"]]) == 1 and claims.count(matches[entry["id"]][0]) == 1]


def warn(message):
    """Print a warning, as an annotation on the run's page in GitHub Actions."""
    prefix = "::warning::" if os.environ.get("GITHUB_ACTIONS") else "WARNING: "
    print(prefix + message, file=sys.stderr)


def reconcile(table, current_keys):
    """Give every reservoir in this week's data an entry, adding new ones."""
    known = {(e["miteco_basin"], e["miteco_name"]): e for e in table}
    next_id = max([FIRST_NEW_ID - 1] + [int(e["id"]) for e in table]) + 1
    added = []
    for basin, name in sorted(current_keys):
        if (basin, name) in known:
            continue
        entry = {"id": str(next_id), "miteco_basin": basin, "miteco_name": name,
                 "name": display_name(name), "basin": SHORT_BASIN.get(basin, basin)}
        table.append(entry)
        known[(basin, name)] = entry
        added.append(entry)
        next_id += 1
    return known, added


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def command_search(args):
    table = load_table(args.table)
    try:
        with open(args.out, encoding="utf-8") as fh:
            figures = {r["id"]: r for r in json.load(fh)["reservoirs"]}
    except (OSError, ValueError, KeyError):
        figures = {}
    needle = fold(" ".join(args.term))
    matches = [e for e in table
               if not needle or needle in fold(e["name"]) or needle in fold(e["miteco_name"])]
    if not matches:
        print(f"No reservoir matches {' '.join(args.term)!r}", file=sys.stderr)
        return 1
    print(f"{'id':>5}  {'name':<30} {'basin':<20} {'province':<14} {'cap hm3':>8}  fill")
    for entry in sorted(matches, key=lambda e: fold(e["name"])):
        record = figures.get(entry["id"], {})
        fill = f"{record['p']:5.1f}%" if "p" in record else "    —"
        capacity = record.get("c", 0)
        print(f"{entry['id']:>5}  {entry['name'][:30]:<30} {entry['basin'][:20]:<20} "
              f"{entry.get('province', '')[:14]:<14} {capacity:>8.0f}  {fill}")
    print(f"\n{len(matches)} reservoir(s). Put the ids in the plugin's Embalses field, "
          f"or in config.json to change the default.", file=sys.stderr)
    return 0


# TRMNL caps a polling payload at 100 kB, and every reservoir travels in this
# one so the plugin's form field can name any of them. Entries use short keys
# holding plain numbers, and the templates do the formatting:
#
#   id  id           n   name        b  basin     pv province   r  river
#   v   hm3 stored   c   hm3 total   d  hm3 change this week
#   p   % full       ly  % same week last year     a  % ten-year average

# Besides MITECO's archive, what a build's output depends on: change any of
# these and the next scheduled run rebuilds, even if MITECO has not updated.
BUILD_INPUTS = ("config.json", "data/reservoirs.json", "scripts", "src")


def inputs_digest(blob):
    """SHA-256 over the archive and every file in BUILD_INPUTS, in a fixed order."""
    digest = hashlib.sha256(blob)
    paths = []
    for name in BUILD_INPUTS:
        path = os.path.join(ROOT, name)
        if os.path.isdir(path):
            for folder, dirs, files in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                paths += [os.path.join(folder, f) for f in sorted(files)
                          if not f.endswith(".pyc")]
        elif os.path.exists(path):
            paths.append(path)
    for path in paths:
        # The name as well as the content, so a renamed file counts as a change.
        digest.update(os.path.relpath(path, ROOT).replace(os.sep, "/").encode() + b"\0")
        with open(path, "rb") as fh:
            digest.update(fh.read())
    return digest.hexdigest()


def command_fetch(args):
    """Download the database and say whether a build would differ from the last.

    MITECO updates the archive about once a week, but the workflow runs daily.
    Comparing a SHA-256 of the archive and the build's own inputs (the scripts,
    templates, config and reservoir table) with the one recorded after the last
    successful build lets the other six days stop here, before installing
    mdbtools, reading 222 MB and redrawing every chart, while a pushed change
    to the code or settings is still published by the next scheduled run.
    """
    blob = download(DATABASE_URL)
    with open(args.save, "wb") as fh:
        fh.write(blob)
    digest = inputs_digest(blob)
    try:
        with open(args.stamp, encoding="utf-8") as fh:
            previous = fh.read().strip()
    except FileNotFoundError:
        previous = ""
    changed = digest != previous
    print(f"Fetched {len(blob) // 1024} kB; inputs sha256 {digest[:12]}: "
          f"{'new since the last build' if changed else 'same as the last build'}",
          file=sys.stderr)
    # Steps after this one read these through ${{ steps.<id>.outputs }}.
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"changed={'true' if changed else 'false'}\nsha256={digest}\n")
    return 0


def command_digest(args):
    """Print the inputs' SHA-256 for a local archive: what the workflow records
    in data/source.sha256 once a build succeeds. Taken after the build, so a
    reservoir the build added to data/reservoirs.json is already counted."""
    with open(args.source, "rb") as fh:
        print(inputs_digest(fh.read()))
    return 0


def command_build(args):
    with open(args.config, encoding="utf-8") as fh:
        config = json.load(fh)
    locale = config.get("number_format", "es")

    try:
        series = load_series(args.source)
    except (RuntimeError, OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        print(f"Could not read MITECO's database: {error}", file=sys.stderr)
        return 1

    latest = max(when for points in series.values() for when in points)
    current = {key: points for key, points in series.items() if latest in points}
    previous_dates = sorted({w for p in current.values() for w in p if w < latest})
    previous = previous_dates[-1] if previous_dates else None

    old = None
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as fh:
                old = json.load(fh)
        except (OSError, ValueError):
            old = None

    # Changed in memory only; saved further down, once the checks have passed.
    table = load_table(args.table)
    renamed = find_renames(table, current, old)
    for entry, (basin, name) in renamed:
        warn(f"MITECO renamed {entry['miteco_name']} ({entry['miteco_basin']}) to "
             f"{name} ({basin}); it keeps id {entry['id']}")
        entry["miteco_basin"], entry["miteco_name"] = basin, name
    known, added = reconcile(table, current.keys())
    if added:
        print("New in MITECO's data: " + ", ".join(
            f"{e['name']} ({e['id']})" for e in added), file=sys.stderr)
    missing = [e for e in table if (e["miteco_basin"], e["miteco_name"]) not in current]
    if missing:
        warn(f"No figures for {latest.isoformat()}, so not published: " + ", ".join(
            f"{e['name']} ({e['id']})" for e in missing))

    reservoirs = []
    totals = {"capacity": 0.0, "volume": 0.0, "previous": 0.0}
    for key, points in current.items():
        entry = known[key]
        capacity, volume = points[latest]
        before = points.get(previous) if previous else None
        change = volume - before[1] if before else 0
        totals["capacity"] += capacity
        totals["volume"] += volume
        totals["previous"] += before[1] if before else volume
        last_year, average = history(points, latest)
        record = {
            "id": entry["id"],
            "n": entry["name"],
            "b": entry["basin"],
            "v": number(volume),
            "c": number(capacity),
            "d": number(change),
            "p": round(100.0 * volume / capacity, 1) if capacity else 0,
        }
        for short, field in (("pv", "province"), ("r", "river")):
            if entry.get(field):
                record[short] = entry[field]
        if last_year is not None:
            record["ly"] = round(last_year, 1)
        if average is not None:
            record["a"] = round(average, 1)
        # First year on record: two history charts side by side start at the
        # later of the pair's, and charts.py draws a version from each.
        record["h"] = min(points).year
        reservoirs.append(record)
    reservoirs.sort(key=lambda r: fold(r["n"]))

    national_change = totals["volume"] - totals["previous"]
    national = {
        "percent_text": format_number(100.0 * totals["volume"] / totals["capacity"], 1, locale),
        "volume_text": format_number(totals["volume"], 0, locale),
        "capacity_text": format_number(totals["capacity"], 0, locale),
        "change_text": format_number(national_change, 0, locale, signed=True),
        "trend_glyph": "▬" if not national_change else ("▲" if national_change > 0 else "▼"),
    }

    default_ids = [str(value) for value in (config.get("reservoirs") or [])]
    payload = {
        "title": config.get("title", "Embalses"),
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "as_of": latest.isoformat(),
        "as_of_label": latest.strftime("%d/%m/%Y"),
        "source": SOURCE_PAGE,
        "count": len(reservoirs),
        "default_ids": ",".join(default_ids),
        "last_year_label": str(latest.year - 1),
        "reservoirs": reservoirs,
        "national": national,
    }
    # Where the workflow publishes the charts (GitHub Pages); the full view
    # appends "<id>-anual.svg", "<id>-5a.svg" and so on.
    if config.get("charts_url"):
        payload["charts_url"] = config["charts_url"]

    # MITECO publishes once a week, so most daily runs produce the same figures
    # with a fresh timestamp. Keep the old timestamp then, and the Action has
    # nothing to commit instead of committing noise.
    unchanged = False
    if old:
        strip = lambda p: {k: v for k, v in p.items() if k != "generated_at"}
        unchanged = strip(old) == strip(payload)
        if unchanged:
            payload["generated_at"] = old.get("generated_at", payload["generated_at"])

    # A half-broken export produces a short payload rather than an error, and
    # writing it would gut the screen. Refuse, and keep the last good payload.
    old_count = len(old.get("reservoirs", [])) if old else 0
    if not reservoirs:
        print("No reservoirs in the latest week; refusing to publish.", file=sys.stderr)
        return 1
    if old_count and len(reservoirs) < old_count * 0.6 and not args.force_write:
        print(f"Only {len(reservoirs)} reservoirs, down from {old_count}; refusing "
              f"to publish. Re-run with --force-write if the drop is real.",
              file=sys.stderr)
        return 1
    if old and old.get("as_of", "") > payload["as_of"] and not args.force_write:
        print(f"MITECO's latest week ({payload['as_of']}) is older than the "
              f"published one ({old['as_of']}); refusing to go backwards.",
              file=sys.stderr)
        return 1

    # Every check has passed: only now touch any file, so a refused build leaves
    # the charts, the reservoir table and the payload as they were.
    if args.charts:
        written, _ = charts.write_charts(
            {known[key]["id"]: points for key, points in current.items()},
            latest, args.charts)
        print(f"Drew {written} charts into {args.charts}", file=sys.stderr)

    if added or renamed:
        save_table(args.table, table)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    size = os.path.getsize(args.out)
    if size > 100 * 1024:
        print(f"WARNING: {size} bytes is over TRMNL's 100 kB polling limit; the "
              f"plugin will refuse this payload.", file=sys.stderr)
    print(f"Wrote {args.out} ({'unchanged' if unchanged else 'updated'}): "
          f"{len(reservoirs)} reservoirs, {size // 1024} kB, data of {payload['as_of_label']}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--table", default=os.path.join(ROOT, "data", "reservoirs.json"),
                        help="ids, display names, provinces and rivers")
    parser.add_argument("--out", default=os.path.join(ROOT, "docs", "trmnl.json"))
    subparsers = parser.add_subparsers(dest="command", required=True)

    search = subparsers.add_parser("search", help="find a reservoir id by name")
    search.add_argument("term", nargs="*", help="part of the reservoir name")
    search.set_defaults(func=command_search)

    fetch = subparsers.add_parser("fetch", help="download the database and compare it "
                                                "with the one last built from")
    fetch.add_argument("--save", required=True, help="where to save the .zip")
    fetch.add_argument("--stamp", default=os.path.join(ROOT, "data", "source.sha256"),
                       help="file holding the SHA-256 of the inputs last built from")
    fetch.set_defaults(func=command_fetch)

    digest = subparsers.add_parser("digest", help="print the inputs' SHA-256 for a "
                                                  "local archive")
    digest.add_argument("--source", required=True, help="the BD-Embalses .zip")
    digest.set_defaults(func=command_digest)

    build = subparsers.add_parser("build", help="write the TRMNL JSON payload")
    build.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    build.add_argument("--source", help="a local BD-Embalses .zip or .mdb, "
                                        "instead of downloading it")
    build.add_argument("--charts", default=os.path.join(ROOT, "_site", "charts"),
                       help="folder to draw the SVG charts into ('' to skip)")
    build.add_argument("--force-write", action="store_true",
                       help="publish even if the reservoir count has collapsed")
    build.set_defaults(func=command_build)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
