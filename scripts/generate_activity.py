"""A skyline from the contribution calendar visible to signed-out GitHub visitors.

The last 20 weeks end on the latest active date in the trailing year. The chart
doesn't drift or generate a new git commit while nothing happens. Python 3.11+.
"""
from base64 import b64encode
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from http.client import HTTPException
from math import log1p
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree
import os
import random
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


def text(x,y,value,size=24,color="#f3eeff",weight=500,align="start"):
    return (f'<text x="{x}" y="{y}" text-anchor="{align}" fill="{color}" '
            f'font-size="{size}" font-weight="{weight}">{value}</text>')


def defs(moving):
    gradient = """<defs>
<linearGradient id="sky" x2="0" y2="1">
<stop stop-color="#0b081d"/><stop offset=".52" stop-color="#241555"/>
<stop offset=".85" stop-color="#100b22"/><stop offset="1" stop-color="#0c091c"/></linearGradient>
<radialGradient id="dawn"><stop stop-color="#ad5cfa" stop-opacity=".62"/>
<stop offset="1" stop-color="#6a26c0" stop-opacity="0"/></radialGradient>
<linearGradient id="side" x2="0" y2="1">
<stop stop-color="#9954ed"/><stop offset="1" stop-color="#361981"/></linearGradient>
<linearGradient id="front" x2="0" y2="1">
<stop stop-color="#563abb"/><stop offset="1" stop-color="#181448"/></linearGradient>
<radialGradient id="glow"><stop stop-color="#e5bcff" stop-opacity=".8"/>
<stop offset="1" stop-color="#a05dff" stop-opacity="0"/></radialGradient>
<linearGradient id="sweep">
<stop stop-color="#cfb2ff" stop-opacity="0"/><stop offset="1" stop-color="#d3dcff" stop-opacity=".68"/></linearGradient>
<linearGradient id="mist" x2="0" y2="1">
<stop stop-color="#0b081d"/><stop offset=".32" stop-color="#120c30" stop-opacity=".95"/>
<stop offset=".68" stop-color="#240b35" stop-opacity=".18"/>
<stop offset=".87" stop-color="#120b28" stop-opacity=".84"/>
<stop offset="1" stop-color="#100b22"/></linearGradient>
<linearGradient id="band" x2="0" y2="1">
<stop stop-color="white" stop-opacity="0"/><stop offset=".28" stop-color="white"/>
<stop offset=".78" stop-color="white"/><stop offset="1" stop-color="white" stop-opacity="0"/></linearGradient>
<mask id="blend"><rect width="1200" height="380" fill="url(#band)"/></mask>
<clipPath id="frame"><rect width="1200" height="530" rx="30"/></clipPath></defs>"""
    if moving:
        gradient += """<style>@media(prefers-reduced-motion:no-preference){
@keyframes shine{0%,100%{opacity:.24}50%{opacity:1}}
@keyframes taxi{0%{transform:translateX(-150px);opacity:0}13%,80%{opacity:1}100%{transform:translateX(1180px);opacity:0}}
.light{animation:shine 4s ease-in-out infinite}
.pass{animation:taxi 12s linear infinite}
}</style>"""
    return gradient


def block(x,y,n,peak,idx):
    # Offset rows form an axonometric street. Zero days stay at ground level.
    h = round(23+128*log1p(n)/log1p(peak)) if n else 0
    lamp = "#8af1ff" if n == peak else "#f4c5ff" if n >= 5 else "#bf9aff"
    if not n:
        return (f'<path d="M{x} {y}h42l-14 12h-42z" fill="#201742" '
                'stroke="#6545a9" stroke-width="1" opacity=".78"/>')
    base = f'<g transform="translate({x} {y})"><title>{n} {"contribution" if n==1 else "contributions"}</title>'
    base += f'<ellipse cx="14" cy="6" rx="55" ry="17" fill="url(#glow)" opacity=".55"/>'
    base += (f'<path d="M-14 12v-{h}h42v{h}Z" fill="url(#front)" stroke="#ae83ff"/>'
             f'<path d="M28 12l14 -12v-{h}l-14 12Z" fill="url(#side)" stroke="#cba2ff"/>')
    panes = []
    for floor in range(0,h-8,9):
        for i in range(5):
            if (idx+3*i+floor*3)%7:
                panes.append(f"M{-9+i*7} {6-floor}h4")
    base += f'<path d="{"".join(panes)}" stroke="{lamp}" stroke-width="3.7" opacity=".85"/>'
    delay = (idx*17%40)/10
    base += (f'<g transform="translate(0 -{h})">'
             f'<path d="M0 0h42L28 12h-42z" fill="{lamp}" stroke="#feecff" stroke-width="1.6"/>'
             f'<g class="light" style="animation-delay:-{delay}s">'
             '<ellipse cx="14" cy="5" rx="43" ry="20" fill="url(#glow)"/>'
             f'<path d="M-14 12V{h+12}" stroke="{lamp}" stroke-width="2"/>')
    if n >= 5:
        base += ('<path d="M15 6V-16" stroke="#ebe3ff" stroke-width="1.8"/>'
                 '<circle cx="15" cy="-16" r="4" fill="#ffd493"/>'
                 '<circle cx="15" cy="-16" r="10" fill="#ffbc90" opacity=".19"/>')
    return base + "</g></g></g>"


def render(days,moving=True,mobile=False):
    total,active,best = metrics(days)
    w,h = (760,570) if mobile else (1200,530)
    if not days:
        h = 225
    title = (f"{span(days)}. {total} contributions on {active} days. Longest streak {best} days."
             if days else "No contributions shown on the public calendar over the last year.")
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" height="{h}" '
             f'viewBox="0 0 {w} {h}" font-family="Segoe UI,Arial,sans-serif" role="img">',
             f'<title>{title}</title>',defs(moving),
             f'<rect width="{w}" height="{h}" rx="28" fill="url(#sky)"/>']
    if not days:
        parts += [text(38,86,"GitHub activity",44,weight=700),
                  text(38,155,"No activity on the public calendar in the past year.",27),"</svg>"]
        return "\n".join(parts)
    shift = 209 if mobile else 0
    scale = w / 1200
    horizon = b64encode(Path(__file__).with_name("horizon.webp").read_bytes()).decode()
    parts += [f'<g transform="translate(0 {shift}) scale({scale})" clip-path="url(#frame)">',
              f'<g mask="url(#blend)"><image xlink:href="data:image/webp;base64,{horizon}" y="-20" width="1200" height="400" opacity=".78"/>',
              '<rect width="1200" height="380" fill="url(#mist)"/></g>',
              '<ellipse cx="608" cy="330" rx="664" ry="183" fill="url(#dawn)"/>']
    rng = random.Random(207)
    for _ in range(133):
        x,y = rng.randrange(15,1185),rng.randrange(135,342)
        parts.append(f'<circle cx="{x}" cy="{y}" r="{rng.choice([.8,1,1.5])}" '
                     f'fill="#e6ceff" opacity="{rng.choice([.28,.4,.72])}"/>')
    peak = max(n for _,n in days)
    for row in range(7):
        for col in range(WEEKS):
            idx = 7*col+row
            parts.append(block(138+col*50-18*row,327+row*16,days[idx][1],peak,idx))
    parts += ['<path d="M26 447H1118L1181 383" fill="none" stroke="#956bf6" opacity=".7"/>',
              '<g class="pass" opacity="0"><path d="M-101 447L0 446.9" stroke="url(#sweep)" stroke-width="4"/>'
              '<circle cy="447" r="12" fill="url(#glow)"/><circle cy="447" r="3" fill="#fff"/></g>',
              '</g>']
    parts.append(text(36 if mobile else 46,62 if mobile else 66,"GitHub activity",
                      45 if mobile else 44,weight=700))
    parts.append(text(36 if mobile else 47,108 if mobile else 110,span(days),
                      31 if mobile else 27,"#d1c2f7"))
    streak = f"{best} day" + ("s" if best != 1 else "")
    for i,(value,name) in enumerate(zip((total,active,streak),("Contributions","Active days","Best streak"))):
        x = (139+243*i) if mobile else (537+250*i)
        parts += [text(x,191 if mobile else 68,value,52 if mobile else 46,
                       ("#e0caff","#c7acff","#a7ecfe")[i],700,"middle"),
                  text(x,232 if mobile else 108,name,30 if mobile else 26,"#ede4ff",500,"middle")]
    parts.append(text(w//2,544 if mobile else 503, "Each tower marks an active day",
                      28 if mobile else 24,"#cfc2ec",500,"middle"))
    return "\n".join(parts+["</svg>\n"])


def edition(days):
    total,active,best = metrics(days)
    body = ["# GitHub activity",""]
    if not days:
        body.append("No contributions appear on the public calendar for the past year.")
    else:
        body.extend([f"**{span(days)}** · {total} contributions · {active} active days · "
                     f"{best}-day longest streak","",
                     "The skyline shows 20 weeks ending on the latest active date in the past year. "
                     "Read weeks left to right and days from back to front. Each raised tower is one "
                     "active day. Height grows on a logarithmic scale and cyan marks the busiest day or days. "
                     "The streak counts consecutive active dates inside this window.","",
                     "## Daily counts",""])
        body.extend(f"- {d} · {n}" for d,n in days if n)
    body += ["",f"[Public GitHub calendar](https://github.com/{OWNER})",""]
    return "\n".join(body)


def refresh(today,loader=fetch,target=OUT):
    days = window(today,loader)
    files = {"README.md":edition(days)}
    for mobile in (False,True):
        for moving in (True,False):
            name = "city" + ("-mobile" if mobile else "") + ("" if moving else "-still") + ".svg"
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
    print("Skyline refreshed." if changed else "Calendar unchanged.")

