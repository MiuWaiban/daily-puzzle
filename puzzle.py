#!/usr/bin/env python3
"""每日谜题：按日期种子在数独与迷宫之间轮换，并生成题目图和答案图。"""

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


def update_readme(day: date, kind: str, difficulty: str | None, holes: int | None) -> None:
    readme_path = Path("README.md")
    readme = readme_path.read_text(encoding="utf-8")
    puzzle_rel = f"puzzles/{day:%Y}/{day:%m}/{day.isoformat()}.png"
    answer_rel = f"answers/{day:%Y}/{day:%m}/{day.isoformat()}.png"
    if kind == "sudoku":
        title = "今日数独"
        detail = f"难度：{difficulty} · 空格：{holes} · 已校验唯一解"
    else:
        title = "今日迷宫"
        detail = "21×21 迷宫 · 从 S 走到 G"
    today_block = f"""<!-- TODAY -->
## {title} · {day.isoformat()}

![{title}]({puzzle_rel})

{detail}

<details>
<summary>查看答案</summary>

![{title}答案]({answer_rel})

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


def main() -> None:
    now = datetime.now(CST)
    day = now.date()
    seed = seed_for(day)
    rng = random.Random(seed)

    puzzle_path = Path("puzzles") / f"{day:%Y}" / f"{day:%m}" / f"{day.isoformat()}.png"
    answer_path = Path("answers") / f"{day:%Y}" / f"{day:%m}" / f"{day.isoformat()}.png"
    puzzle_path.parent.mkdir(parents=True, exist_ok=True)
    answer_path.parent.mkdir(parents=True, exist_ok=True)

    # Alternate by calendar-day parity so the rotation is stable and obvious.
    if day.toordinal() % 2 == 0:
        difficulties = [("简单", 40), ("中等", 45), ("困难", 50)]
        difficulty, target_holes = difficulties[seed % len(difficulties)]
        puzzle, solution, holes = generate_sudoku(rng, target_holes)
        render_sudoku(day, puzzle, solution, difficulty, holes, False).save(puzzle_path, format="PNG", optimize=True)
        render_sudoku(day, puzzle, solution, difficulty, holes, True).save(answer_path, format="PNG", optimize=True)
        update_readme(day, "sudoku", difficulty, holes)
        print(f"{day}: sudoku, difficulty={difficulty}, holes={holes}, unique solution verified")
    else:
        walls, path = generate_maze(rng, 21)
        render_maze(day, walls, path, False).save(puzzle_path, format="PNG", optimize=True)
        render_maze(day, walls, path, True).save(answer_path, format="PNG", optimize=True)
        update_readme(day, "maze", None, None)
        print(f"{day}: maze 21x21, shortest path={len(path)} cells")


if __name__ == "__main__":
    main()
