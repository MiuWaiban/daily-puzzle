#!/usr/bin/env python3
"""每日谜题：按日期种子在数独、迷宫与藏宝图之间轮换，并生成题目图和答案图。"""

from __future__ import annotations

import hashlib
import os
import random
import re
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CST = timezone(timedelta(hours=8), name="CST")
Grid = list[list[int]]


def seed_for(day: date) -> int:
    return int(hashlib.sha256(day.isoformat().encode("utf-8")).hexdigest()[:16], 16)


def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def load_cjk_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    name = "NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc"
    candidates = [
        f"/usr/share/fonts/opentype/noto/{name}",
        f"/usr/share/fonts/truetype/noto/{name}",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return load_font(size, bold)


def candidates_for(grid: Grid, row: int, col: int) -> list[int]:
    used = set(grid[row])
    used.update(grid[r][col] for r in range(9))
    box_r, box_c = (row // 3) * 3, (col // 3) * 3
    for r in range(box_r, box_r + 3):
        for c in range(box_c, box_c + 3):
            used.add(grid[r][c])
    return [n for n in range(1, 10) if n not in used]


def find_mrv_cell(grid: Grid) -> tuple[int, int, list[int]] | None:
    best = None
    best_candidates: list[int] | None = None
    for r in range(9):
        for c in range(9):
            if grid[r][c] == 0:
                options = candidates_for(grid, r, c)
                if not options:
                    return r, c, []
                if best_candidates is None or len(options) < len(best_candidates):
                    best = (r, c)
                    best_candidates = options
                    if len(options) == 1:
                        return r, c, options
    if best is None:
        return None
    return best[0], best[1], best_candidates or []


def count_solutions(grid: Grid, limit: int = 2) -> int:
    found = find_mrv_cell(grid)
    if found is None:
        return 1
    row, col, options = found
    if not options:
        return 0
    total = 0
    for value in options:
        grid[row][col] = value
        total += count_solutions(grid, limit - total)
        grid[row][col] = 0
        if total >= limit:
            break
    return total


def generate_solution(rng: random.Random) -> Grid:
    grid: Grid = [[0] * 9 for _ in range(9)]

    def fill() -> bool:
        found = find_mrv_cell(grid)
        if found is None:
            return True
        row, col, options = found
        rng.shuffle(options)
        for value in options:
            grid[row][col] = value
            if fill():
                return True
            grid[row][col] = 0
        return False

    if not fill():
        raise RuntimeError("failed to generate a Sudoku solution")
    return grid


def generate_sudoku(rng: random.Random, target_holes: int) -> tuple[Grid, Grid, int]:
    solution = generate_solution(rng)
    puzzle = [row[:] for row in solution]
    positions = [(r, c) for r in range(9) for c in range(9)]
    rng.shuffle(positions)
    holes = 0

    # Multiple passes make the harder targets much more reliable while every
    # accepted removal is still checked for a unique solution.
    for _ in range(4):
        progressed = False
        for row, col in positions:
            if holes >= target_holes:
                break
            if puzzle[row][col] == 0:
                continue
            saved = puzzle[row][col]
            puzzle[row][col] = 0
            trial = [r[:] for r in puzzle]
            if count_solutions(trial, 2) == 1:
                holes += 1
                progressed = True
            else:
                puzzle[row][col] = saved
        if holes >= target_holes or not progressed:
            break

    check = [row[:] for row in puzzle]
    solutions = count_solutions(check, 2)
    if solutions != 1:
        raise RuntimeError(f"Sudoku uniqueness check failed: {solutions} solutions")
    return puzzle, solution, holes


def generate_maze(rng: random.Random, size: int = 21) -> tuple[list[list[int]], list[tuple[int, int]]]:
    """Return a cell-wall grid (1=wall) and the shortest solution path in cell coordinates."""
    # walls[row][col] is True when the passage east/south etc. is closed; store
    # explicit wall grids for rendering simplicity.
    visited = [[False] * size for _ in range(size)]
    east_wall = [[True] * size for _ in range(size)]
    south_wall = [[True] * size for _ in range(size)]

    stack = [(0, 0)]
    visited[0][0] = True
    while stack:
        row, col = stack[-1]
        neighbors = []
        for dr, dc, direction in ((-1, 0, "N"), (1, 0, "S"), (0, -1, "W"), (0, 1, "E")):
            nr, nc = row + dr, col + dc
            if 0 <= nr < size and 0 <= nc < size and not visited[nr][nc]:
                neighbors.append((nr, nc, direction))
        if not neighbors:
            stack.pop()
            continue
        nr, nc, direction = rng.choice(neighbors)
        if direction == "E":
            east_wall[row][col] = False
        elif direction == "W":
            east_wall[row][nc] = False
        elif direction == "S":
            south_wall[row][col] = False
        else:
            south_wall[nr][nc] = False
        visited[nr][nc] = True
        stack.append((nr, nc))

    # Breadth-first shortest path.
    start, goal = (0, 0), (size - 1, size - 1)
    queue = deque([start])
    parent: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    while queue:
        row, col = queue.popleft()
        if (row, col) == goal:
            break
        moves = []
        if col + 1 < size and not east_wall[row][col]:
            moves.append((row, col + 1))
        if col > 0 and not east_wall[row][col - 1]:
            moves.append((row, col - 1))
        if row + 1 < size and not south_wall[row][col]:
            moves.append((row + 1, col))
        if row > 0 and not south_wall[row - 1][col]:
            moves.append((row - 1, col))
        for nxt in moves:
            if nxt not in parent:
                parent[nxt] = (row, col)
                queue.append(nxt)
    if goal not in parent:
        raise RuntimeError("maze has no solution path")
    path = []
    node: tuple[int, int] | None = goal
    while node is not None:
        path.append(node)
        node = parent[node]
    path.reverse()

    # Encode walls into a compact structure for rendering.
    encoded = [[0] * size for _ in range(size)]
    for r in range(size):
        for c in range(size):
            bits = 0
            if c == size - 1 or east_wall[r][c]:
                bits |= 1
            if r == size - 1 or south_wall[r][c]:
                bits |= 2
            encoded[r][c] = bits
    return encoded, path


def centered_text(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font, fill) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((xy[0] - w / 2, xy[1] - h / 2 - bbox[1]), text, font=font, fill=fill)


def render_sudoku(day: date, puzzle: Grid, solution: Grid, difficulty: str, holes: int, answer: bool) -> Image.Image:
    width, height = 1000, 1150
    image = Image.new("RGB", (width, height), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    title_font = load_font(46, bold=True)
    sub_font = load_font(28)
    number_font = load_font(48, bold=True)
    given_font = load_font(48, bold=True)

    title = "Daily Sudoku Answer" if answer else "Daily Sudoku"
    difficulty_label = {"简单": "Easy", "中等": "Medium", "困难": "Hard"}.get(difficulty, difficulty)
    draw.text((70, 48), title, font=title_font, fill=(25, 34, 48))
    draw.text((70, 112), f"{day.isoformat()}  |  {difficulty_label}  |  {holes} blanks", font=sub_font, fill=(91, 104, 124))

    left, top, cell = 70, 190, 95
    board = cell * 9
    draw.rectangle((left, top, left + board, top + board), fill=(255, 255, 255), outline=(24, 32, 45), width=6)
    for i in range(10):
        pos = left + i * cell
        line_width = 5 if i % 3 == 0 else 2
        draw.line((pos, top, pos, top + board), fill=(24, 32, 45), width=line_width)
        pos_y = top + i * cell
        draw.line((left, pos_y, left + board, pos_y), fill=(24, 32, 45), width=line_width)

    for r in range(9):
        for c in range(9):
            given = puzzle[r][c] != 0
            value = solution[r][c] if answer else puzzle[r][c]
            if value == 0:
                continue
            cx = left + c * cell + cell // 2
            cy = top + r * cell + cell // 2
            if answer and not given:
                draw.ellipse((cx - 34, cy - 34, cx + 34, cy + 34), fill=(221, 242, 228))
                color = (20, 113, 61)
                font = number_font
            else:
                color = (22, 30, 43)
                font = given_font
            centered_text(draw, (cx, cy), str(value), font, color)

    footer = "Green cells are filled in the answer." if answer else "Unique solution verified."
    draw.text((70, 1078), footer, font=sub_font, fill=(91, 104, 124))
    return image


def render_maze(day: date, walls: list[list[int]], path: list[tuple[int, int]], answer: bool) -> Image.Image:
    size = len(walls)
    width, height = 1000, 1150
    image = Image.new("RGB", (width, height), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    title_font = load_font(46, bold=True)
    sub_font = load_font(28)
    label_font = load_font(30, bold=True)

    title = "Daily Maze Answer" if answer else "Daily Maze"
    draw.text((70, 48), title, font=title_font, fill=(25, 34, 48))
    draw.text((70, 112), f"{day.isoformat()}  |  {size} x {size}", font=sub_font, fill=(91, 104, 124))

    left, top, cell = 70, 190, 41
    board = cell * size
    draw.rectangle((left, top, left + board, top + board), fill=(255, 255, 255), outline=(24, 32, 45), width=6)

    if answer:
        points = [
            (left + col * cell + cell // 2, top + row * cell + cell // 2)
            for row, col in path
        ]
        draw.line(points, fill=(238, 91, 64), width=10, joint="curve")
        for x, y in points[:: max(1, len(points) // 18)]:
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(238, 91, 64))

    wall_color = (24, 32, 45)
    # Outer walls are already drawn by the board rectangle; draw internal walls.
    for r in range(size):
        for c in range(size):
            bits = walls[r][c]
            x0 = left + c * cell
            y0 = top + r * cell
            x1 = x0 + cell
            y1 = y0 + cell
            if bits & 1 and c < size - 1:
                draw.line((x1, y0, x1, y1), fill=wall_color, width=4)
            if bits & 2 and r < size - 1:
                draw.line((x0, y1, x1, y1), fill=wall_color, width=4)

    start_center = (left + cell // 2, top + cell // 2)
    goal_center = (left + (size - 1) * cell + cell // 2, top + (size - 1) * cell + cell // 2)
    draw.ellipse((start_center[0] - 14, start_center[1] - 14, start_center[0] + 14, start_center[1] + 14), fill=(34, 139, 74))
    draw.ellipse((goal_center[0] - 14, goal_center[1] - 14, goal_center[0] + 14, goal_center[1] + 14), fill=(220, 53, 69))
    centered_text(draw, start_center, "S", label_font, (255, 255, 255))
    centered_text(draw, goal_center, "G", label_font, (255, 255, 255))

    footer = "Red line is the shortest path." if answer else "Find a path from S to G."
    draw.text((70, 1078), footer, font=sub_font, fill=(91, 104, 124))
    return image



# ---------------- 藏宝图 ----------------

TREASURE_N = 8  # 8x8 坐标格


def _dir_steps(a: tuple[int, int], b: tuple[int, int]) -> str:
    """把 a->b 的曼哈顿位移写成方位步数短语（a、b 为 (col,row)）。"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    parts = []
    if dx > 0:
        parts.append(f"向东走 {dx} 格")
    elif dx < 0:
        parts.append(f"向西走 {-dx} 格")
    if dy > 0:
        parts.append(f"向南走 {dy} 格")
    elif dy < 0:
        parts.append(f"向北走 {-dy} 格")
    return "、再".join(parts) if parts else "原地不动"


def treasure_data(day: date) -> dict:
    """由日期种子确定性生成藏宝图数据（地标、路线、线索、宝藏坐标）。"""
    rng = random.Random(seed_for(day) ^ 0x7EA51)
    cells = [(c, r) for c in range(TREASURE_N) for r in range(TREASURE_N)]
    start = (0, TREASURE_N - 1)  # 小船停在左下角
    pool = [c for c in cells if c != start]
    rng.shuffle(pool)
    lighthouse, tree, treasure = pool[0], pool[1], pool[2]
    hills = pool[3:6]
    river_x = rng.uniform(0.18, 0.82)
    route = [start, lighthouse, tree, treasure]
    clues = [
        f"线索一：从小船出发，{_dir_steps(start, lighthouse)}，来到灯塔下。",
        f"线索二：从灯塔{_dir_steps(lighthouse, tree)}，老树就在眼前。",
        f"线索三：从老树{_dir_steps(tree, treasure)}，宝藏埋在脚下，记下坐标！",
    ]
    coord = f"{chr(ord('A') + treasure[0])}{treasure[1] + 1}"
    return {
        "start": start, "lighthouse": lighthouse, "tree": tree,
        "treasure": treasure, "hills": hills, "river_x": river_x,
        "route": route, "clues": clues, "coord": coord, "rng": rng,
    }


def _cell_center(cell: tuple[int, int], left: int, top: int, size: int) -> tuple[int, int]:
    return left + cell[0] * size + size // 2, top + cell[1] * size + size // 2


def _draw_dashed(draw: ImageDraw.ImageDraw, pts: list[tuple[int, int]], fill, width: int = 5) -> None:
    import math
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        dist = math.hypot(x2 - x1, y2 - y1)
        if dist == 0:
            continue
        steps = int(dist // 16)
        for i in range(steps + 1):
            t0, t1 = i * 16 / dist, min((i * 16 + 9) / dist, 1.0)
            draw.line((x1 + (x2 - x1) * t0, y1 + (y2 - y1) * t0,
                       x1 + (x2 - x1) * t1, y1 + (y2 - y1) * t1), fill=fill, width=width)


def render_treasure(day: date, data: dict, answer: bool) -> Image.Image:
    import math
    width, height = 1000, 1400
    image = Image.new("RGB", (width, height), (243, 231, 196))
    draw = ImageDraw.Draw(image, "RGBA")
    rng = data["rng"]
    # 羊皮纸斑驳
    for _ in range(90):
        x, y = rng.uniform(0, width), rng.uniform(0, height)
        r = rng.uniform(14, 60)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(222, 200, 150, 46))
    brown = (122, 88, 44)
    dark = (74, 52, 28)
    draw.rectangle((24, 24, width - 24, height - 24), outline=brown, width=5)
    draw.rectangle((40, 40, width - 40, height - 40), outline=brown, width=2)

    title_font = load_cjk_font(52, bold=True)
    sub_font = load_cjk_font(28)
    label_font = load_cjk_font(26, bold=True)
    clue_font = load_cjk_font(29)
    title = "藏宝图 · 答案" if answer else "藏宝图"
    draw.text((70, 58), title, font=title_font, fill=dark)
    draw.text((70, 128), f"{day.isoformat()}  |  按线索找宝藏，坐标如 E5", font=sub_font, fill=(120, 92, 52))

    left, top, cell = 110, 200, 100
    board = cell * TREASURE_N
    # 河流
    river_pts = []
    for i in range(41):
        yy = top + board * i / 40
        xx = left + board * data["river_x"] + math.sin(i / 5.2) * 26
        river_pts.append((xx, yy))
    draw.line(river_pts, fill=(96, 140, 170, 200), width=13, joint="curve")
    # 坐标格
    for i in range(TREASURE_N + 1):
        pos = left + i * cell
        _draw_dashed(draw, [(pos, top), (pos, top + board)], fill=(160, 128, 74, 160), width=2)
        pos_y = top + i * cell
        _draw_dashed(draw, [(left, pos_y), (left + board, pos_y)], fill=(160, 128, 74, 160), width=2)
    for i in range(TREASURE_N):
        centered_text(draw, (left + i * cell + cell // 2, top - 26), chr(ord("A") + i), label_font, dark)
        centered_text(draw, (left - 28, top + i * cell + cell // 2), str(i + 1), label_font, dark)
    draw.rectangle((left, top, left + board, top + board), outline=brown, width=4)

    # 山丘
    for hc in data["hills"]:
        cx, cy = _cell_center(hc, left, top, cell)
        draw.polygon([(cx - 34, cy + 22), (cx, cy - 30), (cx + 34, cy + 22)], outline=brown, width=4)
        draw.polygon([(cx - 12, cy - 8), (cx, cy - 30), (cx + 12, cy - 8)], fill=(255, 252, 245))
    # 灯塔
    cx, cy = _cell_center(data["lighthouse"], left, top, cell)
    draw.polygon([(cx - 14, cy + 30), (cx - 8, cy - 24), (cx + 8, cy - 24), (cx + 14, cy + 30)], fill=(250, 246, 236), outline=dark, width=3)
    draw.rectangle((cx - 11, cy - 6, cx + 11, cy + 6), fill=(204, 62, 52))
    draw.ellipse((cx - 7, cy - 36, cx + 7, cy - 22), fill=(250, 205, 66), outline=dark, width=2)
    centered_text(draw, (cx, cy + 50), "灯塔", label_font, dark)
    # 老树
    cx, cy = _cell_center(data["tree"], left, top, cell)
    draw.rectangle((cx - 5, cy + 2, cx + 5, cy + 30), fill=(110, 76, 40))
    for dx, dy, r in ((-18, -12, 20), (18, -12, 20), (0, -26, 24)):
        draw.ellipse((cx + dx - r, cy + dy - r, cx + dx + r, cy + dy + r), fill=(92, 138, 66), outline=(64, 100, 44), width=2)
    centered_text(draw, (cx, cy + 50), "老树", label_font, dark)
    # 小船（起点）
    cx, cy = _cell_center(data["start"], left, top, cell)
    draw.polygon([(cx - 30, cy + 12), (cx + 30, cy + 12), (cx + 18, cy + 28), (cx - 18, cy + 28)], fill=(120, 80, 44), outline=dark, width=3)
    draw.line((cx, cy + 10, cx, cy - 30), fill=dark, width=4)
    draw.polygon([(cx, cy - 30), (cx, cy + 4), (cx + 24, cy + 4)], fill=(250, 246, 236), outline=dark, width=2)
    centered_text(draw, (cx, cy - 52), "小船", label_font, dark)

    # 路线（曼哈顿折线）
    def route_points(cells: list[tuple[int, int]]) -> list[tuple[int, int]]:
        pts = []
        for a, b in zip(cells, cells[1:]):
            ax, ay = _cell_center(a, left, top, cell)
            bx, by = _cell_center(b, left, top, cell)
            if not pts:
                pts.append((ax, ay))
            pts.append((bx, ay))
            pts.append((bx, by))
        return pts

    if answer:
        _draw_dashed(draw, route_points(data["route"]), fill=(178, 44, 36), width=6)
        cx, cy = _cell_center(data["treasure"], left, top, cell)
        draw.line((cx - 26, cy - 26, cx + 26, cy + 26), fill=(204, 32, 28), width=10)
        draw.line((cx - 26, cy + 26, cx + 26, cy - 26), fill=(204, 32, 28), width=10)
        centered_text(draw, (cx, cy + 54), f"宝藏 {data['coord']}", label_font, (178, 32, 28))
    else:
        _draw_dashed(draw, route_points(data["route"][:3]), fill=(96, 64, 30), width=6)
        cx, cy = _cell_center(data["tree"], left, top, cell)
        centered_text(draw, (cx + 40, cy - 44), "？", load_cjk_font(44, bold=True), (178, 44, 36))

    # 指北针
    nx, ny = width - 120, 110
    draw.ellipse((nx - 42, ny - 42, nx + 42, ny + 42), outline=brown, width=3)
    draw.polygon([(nx, ny - 36), (nx - 10, ny + 6), (nx + 10, ny + 6)], fill=(204, 62, 52))
    centered_text(draw, (nx, ny - 58), "北", label_font, dark)

    # 线索
    y = top + board + 44
    for clue in data["clues"]:
        draw.text((70, y), clue, font=clue_font, fill=dark)
        y += 48
    footer = f"宝藏坐标：{data['coord']}，红 X 处即是。" if answer else "答案在下方折叠区，明日谜题页也会公布。"
    draw.text((70, y + 6), footer, font=sub_font, fill=(120, 92, 52))
    return image

def update_readme(day: date, kind: str, difficulty: str | None, holes: int | None, treasure: dict | None = None) -> None:
    readme_path = Path("README.md")
    readme = readme_path.read_text(encoding="utf-8")
    puzzle_rel = f"puzzles/{day:%Y}/{day:%m}/{day.isoformat()}.png"
    answer_rel = f"answers/{day:%Y}/{day:%m}/{day.isoformat()}.png"
    if kind == "sudoku":
        title = "今日数独"
        detail = f"难度：{difficulty} · 空格：{holes} · 已校验唯一解"
        answer_extra = ""
    elif kind == "treasure" and treasure is not None:
        title = "今日藏宝图"
        detail = "按三条线索找宝藏，坐标格式如 E5：\n\n" + "\n".join(f"- {c}" for c in treasure["clues"])
        answer_extra = f"\n宝藏坐标：**{treasure['coord']}**\n"
    else:
        title = "今日迷宫"
        detail = "21×21 迷宫 · 从 S 走到 G"
        answer_extra = ""
    # 昨日若是藏宝图，今日公布昨日答案位置
    yesterday = day - timedelta(days=1)
    if kind_for(yesterday) == "treasure":
        ydata = treasure_data(yesterday)
        detail += f"\n\n昨日藏宝图答案：宝藏坐标 **{ydata['coord']}**（见昨日答案图）。"
    today_block = f"""<!-- TODAY -->
## {title} · {day.isoformat()}

![{title}]({puzzle_rel})

{detail}

<details>
<summary>查看答案</summary>

![{title}答案]({answer_rel})
{answer_extra}
</details>
<!-- /TODAY -->"""
    readme = re.sub(r"<!-- TODAY -->.*?<!-- /TODAY -->", today_block, readme, flags=re.S)

    files = sorted(Path("puzzles").glob("*/*/*.png"), reverse=True)
    archive_lines: list[str] = []
    current_month = None
    for path in files:
        month = f"{path.parts[1]}-{path.parts[2]}"
        if month != current_month:
            archive_lines.append(f"\n### {month}\n")
            current_month = month
        answer_path = Path("answers") / path.parts[1] / path.parts[2] / path.name
        archive_lines.append(f"- [{path.stem} 题目]({path.as_posix()}) · [答案]({answer_path.as_posix()})")
    archive_block = "<!-- ARCHIVE -->" + "\n".join(archive_lines) + "\n<!-- /ARCHIVE -->"
    readme = re.sub(r"<!-- ARCHIVE -->.*?<!-- /ARCHIVE -->", archive_block, readme, flags=re.S)
    readme_path.write_text(readme, encoding="utf-8")



def kind_for(day: date) -> str:
    return ("sudoku", "maze", "treasure")[day.toordinal() % 3]

def main() -> None:
    now = datetime.now(CST)
    day = now.date()
    seed = seed_for(day)
    rng = random.Random(seed)

    puzzle_path = Path("puzzles") / f"{day:%Y}" / f"{day:%m}" / f"{day.isoformat()}.png"
    answer_path = Path("answers") / f"{day:%Y}" / f"{day:%m}" / f"{day.isoformat()}.png"
    puzzle_path.parent.mkdir(parents=True, exist_ok=True)
    answer_path.parent.mkdir(parents=True, exist_ok=True)

    kind = kind_for(day)
    if kind == "sudoku":
        difficulties = [("简单", 40), ("中等", 45), ("困难", 50)]
        difficulty, target_holes = difficulties[seed % len(difficulties)]
        puzzle, solution, holes = generate_sudoku(rng, target_holes)
        render_sudoku(day, puzzle, solution, difficulty, holes, False).save(puzzle_path, format="PNG", optimize=True)
        render_sudoku(day, puzzle, solution, difficulty, holes, True).save(answer_path, format="PNG", optimize=True)
        update_readme(day, "sudoku", difficulty, holes)
        print(f"{day}: sudoku, difficulty={difficulty}, holes={holes}, unique solution verified")
    elif kind == "treasure":
        data = treasure_data(day)
        render_treasure(day, data, False).save(puzzle_path, format="PNG", optimize=True)
        render_treasure(day, data, True).save(answer_path, format="PNG", optimize=True)
        update_readme(day, "treasure", None, None, data)
        print(f"{day}: treasure map, coord={data['coord']}")
    else:
        walls, path = generate_maze(rng, 21)
        render_maze(day, walls, path, False).save(puzzle_path, format="PNG", optimize=True)
        render_maze(day, walls, path, True).save(answer_path, format="PNG", optimize=True)
        update_readme(day, "maze", None, None)
        print(f"{day}: maze 21x21, shortest path={len(path)} cells")


if __name__ == "__main__":
    main()
