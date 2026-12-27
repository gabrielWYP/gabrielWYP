#!/usr/bin/env python3
"""Generate the profile README telemetry cards from the GitHub API."""

from __future__ import annotations

import datetime as dt
import json
import os
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

USER = os.environ.get("PROFILE_USER", "gabrielWYP")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

BG = "#0B0E0C"
PANEL = "#101510"
BORDER = "#1F2A22"
GRID = "#1B241E"
TEXT = "#F4F6F5"
MUTED = "#8A938C"
DIM = "#55625A"
ACCENT = "#BEF264"
SANS = "'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"
HEAT = ["#121814", "#2C4A20", "#568F2F", "#8CD33E", "#BEF264"]
BAR_COLORS = ["#BEF264", "#9CE05A", "#74C44D", "#4F9F3E", "#377A38", "#2A5C2D"]


def api(path: str):
    req = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "gabrielWYP-profile-stats",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def graphql(query: str, variables: dict):
    data = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=data,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "gabrielWYP-profile-stats",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if "errors" in body:
        raise RuntimeError(body["errors"])
    return body["data"]


def fetch_repos():
    repos = []
    page = 1
    while True:
        chunk = api(f"/users/{USER}/repos?per_page=100&type=owner&page={page}")
        repos.extend(chunk)
        if len(chunk) < 100:
            break
        page += 1
    return repos


def fetch_languages(repos):
    totals: dict[str, int] = defaultdict(int)
    for repo in repos:
        if repo.get("fork"):
            continue
        try:
            langs = api(f"/repos/{repo['full_name']}/languages")
        except (urllib.error.HTTPError, urllib.error.URLError):
            continue
        for name, size in langs.items():
            totals[name] += int(size)
    return totals


def neat(n: int) -> str:
    return f"{n:,}"


def compute_streaks(days):
    by_date = {d: c for d, c in days}
    dates = sorted(by_date)
    longest = cur = 0
    prev = None
    for d in dates:
        if by_date[d] > 0:
            cur = cur + 1 if prev is not None and (d - prev).days == 1 else 1
            longest = max(longest, cur)
        else:
            cur = 0
        prev = d

    today = dates[-1] if dates else dt.date.today()
    if by_date.get(today, 0) > 0:
        start = today
    elif by_date.get(today - dt.timedelta(days=1), 0) > 0:
        start = today - dt.timedelta(days=1)
    else:
        start = None
    current = 0
    probe = start
    while probe is not None and by_date.get(probe, 0) > 0:
        current += 1
        probe -= dt.timedelta(days=1)
    return current, longest


def compute_levels(counts):
    positive = sorted(c for c in counts if c > 0)
    if not positive:
        return lambda c: 0
    n = len(positive)
    q1 = positive[min(n - 1, n // 4)]
    q2 = positive[min(n - 1, n // 2)]
    q3 = positive[min(n - 1, (3 * n) // 4)]

    def level(c):
        if c <= 0:
            return 0
        if c <= max(1, q1):
            return 1
        if c <= max(2, q2):
            return 2
        if c <= max(3, q3):
            return 3
        return 4

    return level


def build_activity(payload):
    weeks = payload["weeks"]
    days = [(dt.date.fromisoformat(d["date"]), int(d["contributionCount"]))
            for w in weeks for d in w["contributionDays"]]
    total = payload["totalContributions"]
    active = sum(1 for _, c in days if c > 0)
    best_date, best_count = max(days, key=lambda x: x[1]) if days else (dt.date.today(), 0)
    level_of = compute_levels([c for _, c in days])

    x0, y0, step, cell = 64, 78, 15, 12
    width, height = 900, 360

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Contribution activity for the last 12 months">',
        "<defs>",
        '<linearGradient id="flowFill" x1="0" y1="0" x2="0" y2="1">',
        f'<stop offset="0%" stop-color="{ACCENT}" stop-opacity="0.32"/>',
        f'<stop offset="100%" stop-color="{ACCENT}" stop-opacity="0"/>',
        "</linearGradient>",
        "</defs>",
        f'<rect x="0.75" y="0.75" width="{width-1.5}" height="{height-1.5}" rx="16" fill="{BG}" stroke="{BORDER}" stroke-width="1.5"/>',
        f'<rect x="28" y="24" width="4" height="18" rx="2" fill="{ACCENT}"/>',
        f'<text x="42" y="39" font-family="{MONO}" font-size="13" font-weight="700" letter-spacing="2.5" fill="{TEXT}">CONTRIBUTION FLOW</text>',
        f'<text x="{width-32}" y="39" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">LAST 12 MONTHS · {neat(total)} CONTRIBUTIONS</text>',
        f'<line x1="32" y1="56" x2="{width-32}" y2="56" stroke="{BORDER}" stroke-width="1"/>',
    ]

    # Month labels: first column of each month, skipping crowded edge labels.
    months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
    labels: list[tuple[int, int]] = []
    last_month = None
    for col, week in enumerate(weeks):
        if not week["contributionDays"]:
            continue
        d = dt.date.fromisoformat(week["contributionDays"][0]["date"])
        if d.month != last_month:
            labels.append((col, d.month))
            last_month = d.month
    if len(labels) >= 2 and labels[1][0] - labels[0][0] < 3:
        labels = labels[1:]
    spaced: list[tuple[int, int]] = []
    for col, month in labels:
        if not spaced or col - spaced[-1][0] >= 3:
            spaced.append((col, month))
    for col, month in spaced:
        x = x0 + col * step
        parts.append(f'<text x="{x}" y="70" font-family="{MONO}" font-size="9.5" fill="{MUTED}">{months[month-1]}</text>')

    for label, row in (("Mon", 1), ("Wed", 3), ("Fri", 5)):
        y = y0 + row * step + cell - 2
        parts.append(f'<text x="{x0-10}" y="{y}" text-anchor="end" font-family="{MONO}" font-size="9" fill="{DIM}">{label}</text>')

    weekly = []
    for col, week in enumerate(weeks):
        wtotal = 0
        for day in week["contributionDays"]:
            d = dt.date.fromisoformat(day["date"])
            count = int(day["contributionCount"])
            wtotal += count
            row = (d.weekday() + 1) % 7  # Sunday = 0
            x = x0 + col * step
            y = y0 + row * step
            parts.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{HEAT[level_of(count)]}">'
                f'<title>{d.isoformat()}: {count} contributions</title></rect>'
            )
        weekly.append(wtotal)

    # Weekly flow chart aligned to the same columns.
    chart_top, base_y, max_h = 224, 302, 66
    peak = max(weekly) if weekly else 1
    parts.append(f'<text x="{x0}" y="214" font-family="{MONO}" font-size="9.5" letter-spacing="1.4" fill="{MUTED}">WEEKLY PACE</text>')
    parts.append(f'<text x="{width-32}" y="214" text-anchor="end" font-family="{MONO}" font-size="9.5" fill="{DIM}">peak {neat(peak)} / week</text>')
    parts.append(f'<line x1="{x0}" y1="{base_y}" x2="{width-32}" y2="{base_y}" stroke="{GRID}" stroke-width="1"/>')
    parts.append(f'<line x1="{x0}" y1="{chart_top}" x2="{width-32}" y2="{chart_top}" stroke="{GRID}" stroke-width="1" stroke-dasharray="3 5"/>')

    # Area under the weekly curve.
    points = []
    for col, wtotal in enumerate(weekly):
        x = x0 + col * step + cell / 2
        h = 0 if peak == 0 else (wtotal / peak) * max_h
        y = base_y - h
        points.append((x, y))
    if points:
        line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        area = f"M {points[0][0]:.1f},{base_y} L " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in points) + f" L {points[-1][0]:.1f},{base_y} Z"
        parts.append(f'<path d="{area}" fill="url(#flowFill)"/>')
        parts.append(f'<polyline points="{line}" fill="none" stroke="{ACCENT}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
        lx, ly = points[-1]
        parts.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="3.5" fill="{ACCENT}" stroke="{BG}" stroke-width="1.5"/>')

    legend_y = 336
    parts.append(
        f'<text x="32" y="{legend_y}" font-family="{MONO}" font-size="10" fill="{MUTED}">'
        f'{active} active days · best day {neat(best_count)} on {best_date.strftime("%d %b %Y")}'
        "</text>"
    )
    lx = width - 32 - 26 - 8 - (5 * 13 - 3)
    parts.append(f'<text x="{lx-8}" y="{legend_y}" text-anchor="end" font-family="{MONO}" font-size="10" fill="{DIM}">less</text>')
    for i, color in enumerate(HEAT):
        parts.append(f'<rect x="{lx + i*13}" y="{legend_y-9}" width="10" height="10" rx="2" fill="{color}"/>')
    parts.append(f'<text x="{width-32}" y="{legend_y}" text-anchor="end" font-family="{MONO}" font-size="10" fill="{DIM}">more</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def build_stats(stats, languages, streaks):
    width, height = 900, 456
    margin = 32
    inner = width - margin * 2
    tiles = [
        ("CONTRIBUTIONS", neat(stats["total"])),
        ("COMMITS", neat(stats["commits"])),
        ("PULL REQUESTS", neat(stats["prs"])),
        ("REVIEWS", neat(stats["reviews"])),
        ("ISSUES", neat(stats["issues"])),
        ("PUBLIC REPOS", neat(stats["repos"])),
    ]
    gap = 10
    tile_w = (inner - gap * (len(tiles) - 1)) / len(tiles)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="GitHub statistics for {escape(USER)}">',
        f'<rect x="0.75" y="0.75" width="{width-1.5}" height="{height-1.5}" rx="16" fill="{BG}" stroke="{BORDER}" stroke-width="1.5"/>',
        f'<rect x="{margin}" y="24" width="4" height="18" rx="2" fill="{ACCENT}"/>',
        f'<text x="{margin+14}" y="39" font-family="{MONO}" font-size="13" font-weight="700" letter-spacing="2.5" fill="{TEXT}">GITHUB TELEMETRY</text>',
        f'<text x="{width-margin}" y="39" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">@{USER} · LAST 12 MONTHS</text>',
        f'<line x1="{margin}" y1="56" x2="{width-margin}" y2="56" stroke="{BORDER}" stroke-width="1"/>',
    ]

    for i, (label, value) in enumerate(tiles):
        x = margin + i * (tile_w + gap)
        y = 78
        parts.append(f'<rect x="{x:.1f}" y="{y}" width="{tile_w:.1f}" height="88" rx="12" fill="{PANEL}" stroke="{BORDER}" stroke-width="1"/>')
        value_color = ACCENT if i == 0 else TEXT
        parts.append(
            f'<text x="{x + tile_w/2:.1f}" y="{y+47}" text-anchor="middle" font-family="{MONO}" '
            f'font-size="28" font-weight="700" fill="{value_color}">{value}</text>'
        )
        parts.append(
            f'<text x="{x + tile_w/2:.1f}" y="{y+69}" text-anchor="middle" font-family="{MONO}" '
            f'font-size="9.5" letter-spacing="1.2" fill="{MUTED}">{label}</text>'
        )

    # Languages panel (left).
    parts.append(f'<text x="{margin}" y="212" font-family="{MONO}" font-size="10.5" letter-spacing="1.6" fill="{MUTED}">LANGUAGES</text>')
    lang_total = sum(languages.values()) or 1
    top = sorted(languages.items(), key=lambda kv: -kv[1])[:6]
    for i, (name, size) in enumerate(top):
        y = 240 + i * 31
        pct = 100.0 * size / lang_total
        parts.append(
            f'<text x="{margin}" y="{y}" font-family="{SANS}" font-size="13" font-weight="600" fill="{TEXT}">{escape(name)}</text>'
        )
        parts.append(
            f'<text x="{margin+486}" y="{y}" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">{pct:.1f}%</text>'
        )
        parts.append(f'<rect x="{margin}" y="{y+8}" width="486" height="6" rx="3" fill="#151C17"/>')
        w = max(3.0, 486 * pct / 100.0)
        parts.append(f'<rect x="{margin}" y="{y+8}" width="{w:.1f}" height="6" rx="3" fill="{BAR_COLORS[i % len(BAR_COLORS)]}"/>')

    # Streak / consistency panel (right).
    px = 560
    parts.append(f'<text x="{px}" y="212" font-family="{MONO}" font-size="10.5" letter-spacing="1.6" fill="{MUTED}">CONSISTENCY</text>')
    current, longest = streaks
    cards = [
        ("CURRENT STREAK", f"{current}", "days"),
        ("LONGEST STREAK", f"{longest}", "days"),
        ("ACTIVE DAYS", f"{stats['active']}", "/ 365"),
        ("DAILY AVG", f"{stats['avg']:.1f}", "contributions"),
    ]
    cw, ch, cg = 148, 78, 12
    for i, (label, value, unit) in enumerate(cards):
        col, row = i % 2, i // 2
        cx = px + col * (cw + cg)
        cy = 232 + row * (ch + cg)
        parts.append(f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="12" fill="{PANEL}" stroke="{BORDER}" stroke-width="1"/>')
        parts.append(f'<text x="{cx+14}" y="{cy+25}" font-family="{MONO}" font-size="9" letter-spacing="1.1" fill="{MUTED}">{label}</text>')
        parts.append(f'<text x="{cx+14}" y="{cy+57}" font-family="{MONO}" font-size="27" font-weight="700" fill="{TEXT}">{value}</text>')
        parts.append(f'<text x="{cx+cw-14}" y="{cy+57}" text-anchor="end" font-family="{MONO}" font-size="9" fill="{DIM}">{unit}</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def main():
    if not TOKEN:
        raise SystemExit("GITHUB_TOKEN is required")
    now = dt.datetime.now(dt.timezone.utc)
    start = now - dt.timedelta(days=365)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalIssueContributions
          totalPullRequestContributions
          totalPullRequestReviewContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays { date contributionCount }
            }
          }
        }
      }
    }
    """
    data = graphql(query, {
        "login": USER,
        "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "to": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    })["user"]
    contrib = data["contributionsCollection"]
    calendar = contrib["contributionCalendar"]
    days = [(dt.date.fromisoformat(d["date"]), int(d["contributionCount"]))
            for w in calendar["weeks"] for d in w["contributionDays"]]

    user = api(f"/users/{USER}")
    repos = fetch_repos()
    languages = fetch_languages(repos)
    streaks = compute_streaks(days)

    stats = {
        "total": int(calendar["totalContributions"]),
        "commits": int(contrib["totalCommitContributions"]),
        "prs": int(contrib["totalPullRequestContributions"]),
        "reviews": int(contrib["totalPullRequestReviewContributions"]),
        "issues": int(contrib["totalIssueContributions"]),
        "repos": int(user.get("public_repos", len([r for r in repos if not r.get("fork")]))),
        "active": sum(1 for _, c in days if c > 0),
        "avg": (int(calendar["totalContributions"]) / 365.0),
    }

    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "stats.svg").write_text(build_stats(stats, languages, streaks), encoding="utf-8")
    (ASSETS / "activity.svg").write_text(build_activity(calendar), encoding="utf-8")
    print(json.dumps({
        "stats": stats,
        "streaks": {"current": streaks[0], "longest": streaks[1]},
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1])[:6]),
    }, indent=2))


if __name__ == "__main__":
    main()
