"""Offline contract checks for the public calendar and trail renderer."""
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from xml.etree import ElementTree

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import generate_activity as app


def year_page(year,counts):
    first = date(year,1,1)
    total = sum(n for d,n in counts.items() if d.year==year)
    lines = [f'<h2 id="js-contribution-activity-description">{total:,} contributions in {year}</h2>']
    for i in range((date(year+1,1,1)-first).days):
        d = first+timedelta(days=i)
        n = counts.get(d,0)
        lines.append(f'<td id="c{i}" data-date="{d}" data-level="{min(n,4)}"></td>')
        lines.append(f'<tool-tip for="c{i}">{n or "No"} contribution{"s" if n!=1 else ""} on day {i}.</tool-tip>')
    return "".join(lines)


class TrailTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026,2,5)
        self.data = {date(2025,12,31):1, date(2026,1,1):2,
                     date(2026,1,3):6, self.today:1}
        self.loader = lambda year: year_page(year,self.data)
        tmp = TemporaryDirectory()
        self.folder = Path(tmp.name)
        self.addCleanup(tmp.cleanup)

    def test_across_years(self):
        days = app.window(self.today,self.loader)
        self.assertEqual(len(days),140)
        self.assertEqual(app.metrics(days),(10,4,2))
        self.assertEqual(app.span(days),"19 Sep 2025 – 5 Feb 2026")
        for mobile in [True,False]:
            for moving in [True,False]:
                xml = app.render(days,moving,mobile)
                ElementTree.fromstring(xml)
                self.assertEqual(xml.count("<title>"),21)
                self.assertEqual("@keyframes" in xml,moving)

    def test_weekly_totals_and_inactive_weeks(self):
        days = app.window(self.today,self.loader)
        series = app.weeks(days)
        self.assertEqual(len(series),20)
        self.assertEqual(series[0][0],days[0][0])
        self.assertEqual(series[-1][1],self.today)
        self.assertTrue(all((end-start).days == 6 for start,end,n in series))
        self.assertEqual(sum(n for start,end,n in series),10)
        self.assertEqual(series[0][-1],0)
        self.assertEqual(series[-1][-1],1)
        self.assertNotIn("animation:",app.render(days,False))
        self.assertIn("prefers-reduced-motion",app.render(days,True))

    def test_empty_calendar(self):
        days = app.window(self.today,lambda y:year_page(y,{}))
        self.assertEqual(days,[])
        self.assertIn("No activity",app.render(days))
        self.assertNotIn("tower",app.edition(days))

    def test_hidden_old_days_and_future_dates(self):
        self.data = {self.today-app.DAY*365:1,self.today+app.DAY:1}
        self.assertEqual(app.window(self.today,self.loader),[])

    def test_no_timestamp_updates(self):
        self.assertTrue(app.refresh(self.today,self.loader,self.folder))
        self.assertEqual(len(list(self.folder.iterdir())),5)
        self.assertFalse(app.refresh(self.today+app.DAY,self.loader,self.folder))
        self.data[self.today]+=1
        self.assertTrue(app.refresh(self.today,self.loader,self.folder))

    def test_bad_or_incomplete_calendars(self):
        full = self.loader(2026)
        for broken in ["",full.replace("9 contributions in","10 contributions in"),
                       full.replace('id="c0"','id="bad"'),
                       full.replace('data-level="2"','data-level="0"'),
                       full.replace('data-date="2026-01-01"','data-date="2026-01-02"')]:
            with self.assertRaises(app.CalendarError):
                app.parse_calendar(broken,2026,self.today)

    def test_keep_last_snapshot_on_fetch_failure(self):
        app.refresh(self.today,self.loader,self.folder)
        before = {p:p.read_bytes() for p in self.folder.iterdir()}
        def fail(year):
            if year==2026:
                return self.loader(year)
            raise app.CalendarError("rate limit")
        with self.assertRaises(app.CalendarError):
            app.refresh(self.today,fail,self.folder)
        self.assertEqual(before,{p:p.read_bytes() for p in self.folder.iterdir()})

    def test_rollback_on_io_failure(self):
        app.refresh(self.today,self.loader,self.folder)
        before = {p:p.read_bytes() for p in self.folder.iterdir()}
        self.data[self.today]+=10
        replace = app.os.replace
        def fail(src,dst):
            if dst.name=="trail.svg":
                raise OSError("simulated failure")
            replace(src,dst)
        with patch.object(app.os,"replace",side_effect=fail),self.assertRaises(OSError):
            app.refresh(self.today,self.loader,self.folder)
        self.assertEqual(before,{p:p.read_bytes() for p in self.folder.iterdir()})

    def test_rate_limit_and_retries(self):
        with patch.object(app,"sleep"),patch.object(app,"urlopen") as call:
            call.side_effect=HTTPError("",429,"rate limit",{},None)
            with self.assertRaises(app.CalendarError):
                app.fetch(2026)
            self.assertEqual(call.call_count,1)
            call.side_effect=[TimeoutError(),HTTPError("",502,"gateway",{},None),BytesIO(b"success")]
            self.assertEqual(app.fetch(2026),"success")
            self.assertEqual(call.call_count,4)
            self.assertNotIn("Authorization",call.call_args.args[0].headers)


if __name__=="__main__":
    unittest.main()
