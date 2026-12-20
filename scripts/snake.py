"""Draws an animated snake that eats the contribution graph. Standard library only.

Usage: python scripts/snake.py <github-user> <output.svg>
Uses the GraphQL API when GITHUB_TOKEN is set, else the public contributions page.
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.request
from collections import deque

CELL, GAP = 12, 4
PITCH = CELL + GAP
COLS_PAD, TOP, LEFT = 3, 54, 24
STEP = 0.11                      # seconds per cell
START_LEN, MAX_LEN = 5, 18
EMPTY = "#1a1b3a"
LEVELS = [EMPTY, "#2e2a72", "#4c3bb0", "#7c4ddb", "#c084fc"]


def get(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "snake-svg", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read().decode()


def fetch(user):
    """Return [(date, level 0-4)]."""
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        query = ("query($u:String!){user(login:$u){contributionsCollection{contributionCalendar{"
                 "weeks{contributionDays{date contributionLevel}}}}}}")
        body = json.dumps({"query": query, "variables": {"u": user}}).encode()
        res = json.loads(get("https://api.github.com/graphql", body, {"Authorization": "bearer " + token}))
        weeks = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
        names = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]
        return [(d["date"], names.index(d["contributionLevel"])) for w in weeks for d in w["contributionDays"]]
    page = get(f"https://github.com/users/{user}/contributions")
    days = []
    for tag in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", page):
        date = re.search(r'data-date="([\d-]+)"', tag)
        level = re.search(r'data-level="(\d)"', tag)
        if date and level:
            days.append((date[1], int(level[1])))
    return sorted(days)


def grid(days):
    """Map (column, row) -> level, with Sunday as row 0."""
    first = dt.date.fromisoformat(days[0][0])
    origin = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    cells = {}
    for date, level in days:
        offset = (dt.date.fromisoformat(date) - origin).days
        cells[(offset // 7, offset % 7)] = level
    return cells


def route(start, goals, blocked, cols):
    """Shortest path from start to the nearest goal, not including start."""
    prev = {start: None}
    queue = deque([start])
    while queue:
        cur = queue.popleft()
        if cur in goals and cur != start:
            path = []
            while cur != start:
                path.append(cur)
                cur = prev[cur]
            return path[::-1]
        x, y = cur
        for nxt in ((x + 1, y), (x, y + 1), (x, y - 1), (x - 1, y)):
            if nxt not in prev and nxt not in blocked and -COLS_PAD <= nxt[0] < cols + COLS_PAD and 0 <= nxt[1] < 7:
                prev[nxt] = cur
                queue.append(nxt)
    return None


def plan(cells, cols):
    """Return the head's cell at every step, and {cell: step it gets eaten}."""
    food = {c for c, level in cells.items() if level}
    path = [(-COLS_PAD, 3)]
    eaten = {}

    def move(goals):
        length = min(MAX_LEN, START_LEN + len(eaten))
        body = set(path[-length:-1])
        # Avoid its own body; if boxed in, pass through rather than get stuck.
        leg = route(path[-1], goals, body, cols) or route(path[-1], goals, set(), cols)
        for cell in leg:
            path.append(cell)
            if cell in food:
                food.remove(cell)
                eaten[cell] = len(path) - 1

    while food:
        move(food)
    move({(cols + COLS_PAD - 1, 3)})
    # Carry on out of frame until the whole tail has left.
    x, y = path[-1]
    path += [(x + i, y) for i in range(1, MAX_LEN + 3)]
    return path, eaten


def xy(cell):
    return LEFT + cell[0] * PITCH, TOP + cell[1] * PITCH


def mix(a, b, t):
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t):02x}" for i in (1, 3, 5))


def render(user, days):
    cells = grid(days)
    cols = max(c for c, _ in cells) + 1
    path, eaten = plan(cells, cols)
    n = len(path) - 1
    total = n * STEP
    width = LEFT * 2 + cols * PITCH - GAP
    height = TOP + 7 * PITCH + 34

    def pct(i):
        return f"{100 * i / n:.3f}%"

    css = [f".s,.h{{animation:run {total:.2f}s linear infinite}}"]

    turns = [i for i in range(n + 1)
             if i in (0, n) or (path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1])
             != (path[i + 1][0] - path[i][0], path[i + 1][1] - path[i][1])]
    frames = "".join(f"{pct(i)}{{transform:translate({xy(path[i])[0]}px,{xy(path[i])[1]}px)}}" for i in turns)
    css.append(f"@keyframes run{{{frames}}}")

    angles, last = [], None
    for i in range(n):
        dx, dy = path[i + 1][0] - path[i][0], path[i + 1][1] - path[i][1]
        angle = {(1, 0): 0, (0, 1): 90, (-1, 0): 180, (0, -1): 270}[(dx, dy)]
        if angle != last:
            angles.append(f"{pct(i)}{{transform:rotate({angle}deg)}}")
            last = angle
    css.append(f".d{{transform-origin:6px 6px;animation:turn {total:.2f}s step-end infinite}}")
    css.append("@keyframes turn{" + "".join(angles) + "}")

    boxes, pops = [], []
    for cell, level in sorted(cells.items()):
        x, y = xy(cell)
        attrs = f'x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="3"'
        if cell not in eaten:
            boxes.append(f'<rect {attrs} fill="{LEVELS[level]}"/>')
            continue
        k, i = len(boxes), eaten[cell]
        boxes.append(f'<rect {attrs} fill="{LEVELS[level]}" style="animation:c{k} {total:.2f}s step-end infinite"/>')
        css.append(f"@keyframes c{k}{{0%{{fill:{LEVELS[level]}}}{pct(i)}{{fill:{EMPTY}}}}}")
        at, end = 100 * i / n, min(100 * (i + 5) / n, 100)
        pops.append(f'<circle cx="{x + 6}" cy="{y + 6}" r="6" fill="none" stroke="#e9d5ff" stroke-width="1.5" '
                    f'opacity="0" style="transform-origin:{x + 6}px {y + 6}px;animation:p{k} {total:.2f}s linear infinite"/>')
        css.append(f"@keyframes p{k}{{0%,{max(at - .001, 0):.3f}%{{opacity:0;transform:scale(.5)}}"
                   f"{at:.3f}%{{opacity:1;transform:scale(.6)}}{end:.3f}%,100%{{opacity:0;transform:scale(2.2)}}}}")

    # The snake grows by one segment per meal. Segment i trails the head by i steps.
    meals = sorted(eaten.values())
    body = []
    for i in range(MAX_LEN - 1, 0, -1):
        meal = i - START_LEN
        if meal >= len(meals):
            continue
        t = i / (MAX_LEN - 1)
        size = CELL - 4 * t
        rect = (f'<rect x="{(CELL - size) / 2:.2f}" y="{(CELL - size) / 2:.2f}" width="{size:.2f}" '
                f'height="{size:.2f}" rx="{size / 3:.2f}" fill="{mix("#e879f9", "#3b82f6", t)}"')
        if meal >= 0:
            rect += f' style="animation:g{i} {total:.2f}s step-end infinite"'
            css.append(f"@keyframes g{i}{{0%{{opacity:0}}{pct(meals[meal])}{{opacity:1}}}}")
        # Negative delay keeps every segment in phase from the first frame.
        body.append(f'<g class="s" style="animation-delay:{i * STEP - total:.2f}s">{rect}/></g>')

    head = ('<g class="h"><g class="d">'
            '<path d="M13 6h5l3-2.5M18 6l3 2.5" fill="none" stroke="#fb7185" stroke-width="1.3" class="t"/>'
            '<rect x="-1" y="-1" width="15" height="14" rx="6" fill="#f0abfc"/>'
            '<circle cx="9" cy="3" r="2.3" fill="#fff"/><circle cx="9" cy="9" r="2.3" fill="#fff"/>'
            '<circle cx="9.8" cy="3" r="1.2" fill="#0b0c24"/><circle cx="9.8" cy="9" r="1.2" fill="#0b0c24"/>'
            '</g></g>')
    css.append(".t{animation:lick .9s step-end infinite}@keyframes lick{0%{opacity:0}65%{opacity:1}}")

    months, seen, used = [], None, -9
    for date, _ in days:
        day = dt.date.fromisoformat(date)
        col = next_col = (day - dt.date.fromisoformat(days[0][0])
                          + dt.timedelta(days=(dt.date.fromisoformat(days[0][0]).weekday() + 1) % 7)).days // 7
        if day.month != seen:
            seen = day.month
            if next_col - used >= 3 and col < cols - 1:
                months.append(f'<text x="{LEFT + col * PITCH}" y="{TOP - 10}" class="m">{day:%b}</text>')
                used = col

    bar = width - LEFT * 2
    progress = [f"0%{{transform:scaleX(0)}}"]
    progress += [f"{pct(i)}{{transform:scaleX({(k + 1) / len(meals):.3f})}}" for k, i in enumerate(meals)]
    css.append(f".bar{{transform-origin:{LEFT}px 0;animation:fill {total:.2f}s step-end infinite}}")
    css.append("@keyframes fill{" + "".join(progress) + ("" if meals else "100%{transform:scaleX(0)}") + "}")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">
<title>Snake eating {user}'s contribution graph</title>
<style>.m{{font:11px 'Segoe UI',Ubuntu,sans-serif;fill:#8b8fc7}}{"".join(css)}</style>
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0b0c24"/><stop offset="1" stop-color="#1e1145"/></linearGradient>
<linearGradient id="bar" x1="0" x2="1"><stop offset="0" stop-color="#3b82f6"/><stop offset="1" stop-color="#e879f9"/></linearGradient>
<filter id="glow" filterUnits="userSpaceOnUse" x="0" y="0" width="{width}" height="{height}"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<clipPath id="card"><rect width="{width}" height="{height}" rx="14"/></clipPath>
</defs>
<g clip-path="url(#card)">
<rect width="{width}" height="{height}" fill="url(#bg)"/>
<text x="{LEFT}" y="24" style="font:600 14px 'Segoe UI',Ubuntu,sans-serif;fill:#e9d5ff">Contribution snake</text>
{"".join(months)}
{"".join(boxes)}
{"".join(pops)}
<g filter="url(#glow)">{"".join(body)}{head}</g>
<rect x="{LEFT}" y="{height - 18}" width="{bar}" height="4" rx="2" fill="{EMPTY}"/>
<rect class="bar" x="{LEFT}" y="{height - 18}" width="{bar}" height="4" rx="2" fill="url(#bar)"/>
</g>
<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="14" fill="none" stroke="#4c3bb0"/>
</svg>
'''


if __name__ == "__main__":
    user, out = sys.argv[1], sys.argv[2]
    days = fetch(user)
    if not days:
        sys.exit("No contribution data found")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(user, days))
    print(f"{out}: {len(days)} days, {sum(1 for _, l in days if l)} active")
