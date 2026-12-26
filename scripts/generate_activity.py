"""A trail from the contribution calendar visible to signed-out GitHub visitors.

The last 20 weeks end on the latest active date in the trailing year. The chart
doesn't drift or generate a new git commit while nothing happens. Python 3.11+.
"""
from base64 import b64encode
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree
import os
import re
import sys

OWNER = "SachitBabbar07"
OUT = Path(__file__).resolve().parents[1] / "assets" / "activity"
DAY = timedelta(days=1)
WEEKS = 20
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class CalendarError(Exception):
    """Fail closed if GitHub changes its markup or withholds any calendar data."""


class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = {}
        self.tips = {}
        self.active = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "td" and "data-date" in a:
            if a["id"] in self.days:
                raise CalendarError("Repeated cell.")
            self.days[a["id"]] = (date.fromisoformat(a["data-date"]), int(a["data-level"]))
        if tag == "tool-tip" and "for" in a:
            self.active = a["for"]
        if tag == "h2" and a.get("id") == "js-contribution-activity-description":
            self.active = "summary"

    def handle_endtag(self, tag):
        if tag in ("tool-tip", "h2"):
            self.active = None

    def handle_data(self, data):
        if self.active and data.strip():
            self.tips[self.active] = self.tips.get(self.active, "") + data.strip() + " "


def parse_calendar(html, year, through):
    parser = Parser()
    parser.feed(html)
    parser.close()
    summary = re.match(r"([\d,]+)\s+contributions?\b",parser.tips.get("summary",""),re.I)
    if not summary:
        raise CalendarError("Missing public calendar summary.")
    values = {}
    for key,(day,level) in parser.days.items():
        if day.year != year:
            continue
        tip = re.match(r"(No|[\d,]+)\s+contributions? on\b",parser.tips.get(key,""),re.I)
        if not tip or day in values:
            raise CalendarError("Partial or duplicate calendar data.")
        count = 0 if tip[1].lower()=="no" else int(tip[1].replace(",",""))
        if not 0 <= level <= 4 or bool(level) != bool(count):
            raise CalendarError("The visible activity level and daily count disagree.")
        values[day] = count
    first = date(year,1,1)
    if any(first+i*DAY not in values for i in range((through-first).days+1)):
        raise CalendarError("One or more required dates were missing.")
    if sum(values.values()) != int(summary[1].replace(",","")):
        raise CalendarError("Daily counts do not match GitHub's published total.")
    return values


def fetch(year):
    target = (f"https://github.com/users/{OWNER}/contributions"
              f"?from={year}-01-01&to={year}-12-31")
    req = Request(target,headers={"User-Agent":"github-profile-art","Accept-Language":"en-US"})
    for attempt in range(3):
        try:
            with urlopen(req,timeout=25) as response:
                return response.read().decode("utf-8")
        except HTTPError as exc:
            if exc.code in (403,429):
                raise CalendarError("GitHub denied or rate-limited the request.") from None
            if exc.code not in (408,500,502,503,504):
                raise CalendarError(f"GitHub returned HTTP {exc.code}.") from None
        except (HTTPException,OSError):
            pass
        if attempt < 2:
            sleep(2**(attempt+1))
    raise CalendarError("GitHub was temporarily unavailable.")


def window(today,loader=fetch):
    values = {}
    for year in range(today.year, (today-503*DAY).year-1, -1):
        end = min(today, date(year,12,31))
        values.update(parse_calendar(loader(year),year,end))
        last = max((d for d,n in values.items() if n and 0 <= (today-d).days < 365),default=None)
        if last:
            start = last-(7*WEEKS-1)*DAY
            if start >= date(year,1,1):
                return [(start+i*DAY,values[start+i*DAY]) for i in range(WEEKS*7)]
        elif date(year,1,1) <= today-364*DAY:
            break
    return []


def metrics(days):
    streak = best = 0
    for _,count in days:
        streak = streak+1 if count else 0
        best = max(streak,best)
    return sum(n for _,n in days),sum(bool(n) for _,n in days),best


def short(day, with_year=True):
    return f"{day.day} {MONTHS[day.month-1]}" + (f" {day.year}" if with_year else "")


def span(days):
    a,b = days[0][0],days[-1][0]
    return short(a,a.year!=b.year) + " – " + short(b)


INK = "#122d36"
RED = "#c33b17"
CREAM = "#fff3da"


def text(x, y, value, size=18, align="middle", color=INK, weight=500, face="Arial,sans-serif"):
    return (f'<text x="{x}" y="{y}" text-anchor="{align}" font-family="{face}" '
            f'font-size="{size}" fill="{color}" font-weight="{weight}">{value}</text>')


def weeks(days):
    """Seven consecutive days per marker. The final one ends on the latest active day."""
    return [(days[i][0], days[i+6][0], sum(n for _, n in days[i:i+7]))
            for i in range(0, len(days), 7)]


def motion(mobile):
    # All coordinates are in the printed lake's own frame. The data path stays still.
    out = ["""<style>@media(prefers-reduced-motion:no-preference){
    @keyframes light{0%,100%{opacity:0}40%{opacity:.8}100%{transform:translateX(13px)}}
    .glint{animation:light 4s ease-in-out infinite}
    }</style>"""]
    shift = "translate(-46 231) scale(.54)" if mobile else "translate(0 64)"
    out.append(f'<g transform="{shift}" stroke="#fff5cf" stroke-linecap="round">')
    for i in range(19):
        x = 732 + (i * 23) % 58
        y = 450 + (i * 29) % 78
        out.append(f'<path opacity="0" class="glint" style="animation-delay:-{i*.37:.2f}s" '
                   f'd="M{x} {y}h{9+i%15}" stroke-width="{1+i%3}"/>')
    out.append('</g>')
    return out


def ridges(points, baseline):
    """Ink shadows and thin contour lines sit entirely inside the actual data."""
    pieces = []
    for (a, u), (b, v) in zip(points, points[1:]):
        if u == v == baseline:
            continue
        # Sunlight from the right separates the two slopes of each peak.
        color = "#29556a" if v < u else "#e9ad61"
        pieces.append(f'<path d="M{a} {baseline} V{u} L{b} {v} V{baseline}Z" fill="{color}"/>')
        if baseline-min(u,v) >= 15:
            lines = []
            for n in range(1, 8):
                t = n / 8
                x = a+(b-a)*t
                y = u+(v-u)*t
                dest = a+(b-a)*t*t if v<u else b-(b-a)*(1-t)**2
                lines.append(f"M{x:.1f} {y:.1f}L{dest:.1f} {baseline}")
            pieces.append(f'<path d="{"".join(lines)}" stroke="#ffefd1" stroke-width=".8" opacity=".67"/>')
    return '<g opacity=".84">' + "".join(pieces) + "</g>"


def render(days, moving=True, mobile=False):
    w, h = (450, 535) if mobile else (1000, 600)
    source = Path(__file__).with_name("lake-mobile.webp" if mobile else "lake.webp")
    print_data = b64encode(source.read_bytes()).decode("ascii")
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
             f'width="{w*2}" height="{h*2}" viewBox="0 0 {w} {h}" role="img">',
             '<title>Contribution trail. Each point represents seven days of public activity.</title>',
             f'<image width="{w}" height="{h}" xlink:href="data:image/webp;base64,{print_data}"/>']
    if not days:
        parts.append(text(w//2, 205, "No activity in the past year", 22))
        return "\n".join(parts+["</svg>\n"])
    total, active, best = metrics(days)
    summary = ((total, "Contributions"), (active, "Active days"),
               (f"{best} day" + ("s" if best != 1 else ""), "Best streak"))
    for i, (value, label) in enumerate(summary):
        x = [80, 231, 368][i] if mobile else [542, 721, 892][i]
        parts += [text(x, 113 if mobile else 76, value, 36 if mobile else 43,
                       color=INK, weight=500, face="Georgia,serif"),
                  text(x, 140 if mobile else 109, label, 17.5 if mobile else 19)]
    if mobile:
        parts.append(text(225, 181, "Weekly activity", 17, color=RED, weight=600))
    # Use one linear scale across all twenty weeks, including weeks with zero activity.
    weekly = weeks(days)
    peak = max(n for _, _, n in weekly)
    baseline = 298 if mobile else 259
    height = 81 if mobile else 108
    pad = 26 if mobile else 55
    points = [(round(pad+i*(w-2*pad)/(WEEKS-1), 2), round(baseline-height*n/max(peak,1), 2))
              for i, (_, _, n) in enumerate(weekly)]
    route = 'M' + ' L'.join(f'{x} {y}' for x, y in points)
    parts.extend([ridges(points, baseline),
                  f'<path d="M{pad} {baseline}H{w-pad}" stroke="{INK}" opacity=".4" stroke-dasharray="3 5"/>',
                  f'<path d="{route}" fill="none" stroke="{INK}" stroke-width="1.7" stroke-linejoin="round"/>'])
    if moving:
        parts += motion(mobile)
    first_peak = next(i for i, (_, _, n) in enumerate(weekly) if n == peak)
    for i, ((x, y), (start, end, n)) in enumerate(zip(points, weekly)):
        fill, edge = (RED, CREAM) if n else (CREAM, INK)
        radius = (4 if mobile else 5.5) if n else 3
        parts += [f'<g><title>{start} to {end} · {n} contributions</title>',
                  f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}" stroke="{edge}" stroke-width="1.7"/>',
                  '</g>']
        if i == first_peak:
            parts.append(text(x, y-11, str(n), 17 if mobile else 20, color=RED, weight=700))
    if moving:
        # Give every week the same amount of screen time, independent of height.
        stops = "".join(f"{i * 100 / (WEEKS-1):.4f}%{{transform:translate({x}px,{y}px)}}"
                        for i, (x, y) in enumerate(points))
        parts += ['<style>@media(prefers-reduced-motion:no-preference){@keyframes hike{'+stops+'}',
                  '@keyframes show{0%,100%{opacity:0}4%,96%{opacity:1}}',
                  '.sun{animation:hike 16s linear infinite,show 16s ease-in-out infinite}}</style>',
                  '<g class="sun" opacity="0"><circle r="12" fill="#ff6425" opacity=".23"/>',
                  '<circle r="6.5" stroke="#fff5da" stroke-width="2" fill="#ef461a"/></g>']
    for x, d, align in [(pad, days[0][0], "start"), (w-pad, days[-1][0], "end")]:
        parts.append(text(x, baseline+29, short(d), 17 if mobile else 19, align))
    return "\n".join(parts+["</svg>\n"])


def edition(days):
    total, active, best = metrics(days)
    body = ["# Contribution trail", ""]
    if not days:
        body.append("No contributions appear on the public calendar for the past year.")
    else:
        body.extend([f"**{span(days)}** · {total} contributions · {active} active days · "
                     f"{best}-day longest streak", "",
                     "Each point covers seven days. Read from left to right, ending on the last active "
                     "date. Height shows the number of contributions on a linear scale. Open circles "
                     "mark weeks with zero contributions. The streak counts consecutive active dates "
                     "inside this window.", "",
                     "## Weekly totals", "", "| From | Through | Contributions |",
                     "| --- | --- | ---: |"])
        body.extend(f"| {a} | {b} | {n} |" for a, b, n in weeks(days))
        body.extend(["", "## Daily counts", "", "Days without contributions are omitted.", ""])
        body.extend(f"- {d} · {n}" for d, n in days if n)
    body += ["", f"[Public GitHub calendar](https://github.com/{OWNER})", ""]
    return "\n".join(body)


def refresh(today,loader=fetch,target=OUT):
    days = window(today,loader)
    files = {"README.md":edition(days)}
    for mobile in (False,True):
        for moving in (True,False):
            name = "trail" + ("-mobile" if mobile else "") + ("" if moving else "-still") + ".svg"
            files[name] = render(days,moving,mobile)
            ElementTree.fromstring(files[name])
    target.mkdir(exist_ok=True,parents=True)
    old = {k:(target/k).read_bytes() if (target/k).exists() else None for k in files}
    changed = {k:v.encode() for k,v in files.items() if v.encode()!=old[k]}
    if not changed:
        return False
    with TemporaryDirectory(dir=target) as stage:
        for k,v in changed.items():
            (Path(stage)/k).write_bytes(v)
        installed = []
        try:
            for k in changed:
                os.replace(Path(stage)/k,target/k)
                installed.append(k)
        except OSError:
            for k in installed:
                if old[k] is None:
                    (target/k).unlink()
                else:
                    (Path(stage)/k).write_bytes(old[k])
                    os.replace(Path(stage)/k,target/k)
            raise
    return True


if __name__ == "__main__":
    try:
        changed = refresh(datetime.now(UTC).date())
    except (CalendarError,OSError,ValueError,KeyError,TypeError,ElementTree.ParseError) as err:
        print(str(err) if isinstance(err,CalendarError) else "Refresh failed. No update staged.",file=sys.stderr)
        sys.exit(1)
    print("Trail refreshed." if changed else "Calendar unchanged.")
