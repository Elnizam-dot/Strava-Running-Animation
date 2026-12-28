#!/usr/bin/env python3
"""Write a synthetic interval-run GPX (not a real activity) for testing."""
import datetime as dt, math, sys

start = dt.datetime(2025, 1, 1, 22, 0, tzinfo=dt.timezone.utc)
t, angle, rows = 0, 0.0, []
for rep in range(5):
    for _ in range(60):
        angle += (3.5+rep*.2)/150  # radians per second on a 150 m circle
        lat = -6.2186 + 150*math.sin(angle)/111320
        lon = 106.8026 + 150*math.cos(angle)/110660
        when = (start+dt.timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append(f'<trkpt lat="{lat:.7f}" lon="{lon:.7f}"><time>{when}</time><extensions><power>{270+rep*12+int(14*math.sin(t/4))}</power><cad>{84+rep+int(2*math.sin(t/7))}</cad></extensions></trkpt>')
        t += 1
    t += 90
out = sys.argv[1] if len(sys.argv) > 1 else "sample.gpx"
with open(out, "w") as f:
    f.write('<?xml version="1.0"?><gpx version="1.1" creator="sample" xmlns="http://www.topografix.com/GPX/1/1">'
            "<trk><name>Sample Intervals</name><trkseg>" + "".join(rows) + "</trkseg></trk></gpx>")
print(out)
