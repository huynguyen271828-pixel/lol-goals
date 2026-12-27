"""Hledá na snímku minimapy ikony soupeřů: kroužky s červeným okrajem."""
from __future__ import annotations

import math

R_MIN, R_MAX = 0.035, 0.060  # poloměr ikony vůči straně minimapy
ANGLES = [(math.cos(i * math.tau / 32), math.sin(i * math.tau / 32)) for i in range(32)]
RING_MIN = 0.70  # jaká část okraje musí být červená
FILL_MAX = 0.60  # plné červené skvrny nejsou ikony šampionů


def red_mask(rgb: bytes) -> bytearray:
    return bytearray(
        r > 120 and r > 1.8 * g and r > 1.8 * b
        for r, g, b in zip(rgb[0::3], rgb[1::3], rgb[2::3])
    )


def find_enemies(rgb: bytes, size: int) -> list[tuple[int, int, int]]:
    """rgb je čtverec size×size. Vrací [(x, y, poloměr)]."""
    mask = red_mask(rgb)
    points = [(i % size, i // size) for i, on in enumerate(mask) if on]
    if len(points) > size * size * 0.35:  # červená obrazovka, ne minimapa
        return []

    def red(x, y):
        return 0 <= x < size and 0 <= y < size and mask[y * size + x]

    candidates = []
    for r in range(max(4, round(size * R_MIN)), round(size * R_MAX) + 1):
        shifts = {(round(r * c), round(r * s)) for c, s in ANGLES}
        votes: dict[int, int] = {}
        for px, py in points:
            for dx, dy in shifts:
                x, y = px + dx, py + dy
                if 0 <= x < size and 0 <= y < size:
                    k = y * size + x
                    votes[k] = votes.get(k, 0) + 1
        for k, v in votes.items():
            if v < len(shifts) * 0.5:
                continue
            x, y = k % size, k // size
            ring = sum(
                any(red(round(x + q * c), round(y + q * s)) for q in (r - 1, r, r + 1)) for c, s in ANGLES
            ) / len(ANGLES)
            if ring < RING_MIN:
                continue
            inner = [red(round(x + q * c), round(y + q * s)) for q in (r * 0.3, r * 0.6) for c, s in ANGLES[::2]]
            if sum(inner) / len(inner) <= FILL_MAX:
                candidates.append((ring, v / len(shifts), x, y, r))

    found: list[tuple[int, int, int]] = []
    for _, _, x, y, r in sorted(candidates, reverse=True):
        if all(math.hypot(x - fx, y - fy) > 0.9 * fr for fx, fy, fr in found):
            found.append((x, y, r))
    return found


def find_camera(rgb: bytes, size: int) -> list[float] | None:
    """Střed bílého rámečku kamery jako [x, y] v podílech strany. Kde se díváš, tam obvykle stojíš."""
    white = bytearray(r > 215 and g > 215 and b > 215 for r, g, b in zip(rgb[0::3], rgb[1::3], rgb[2::3]))
    min_run = max(8, round(size * 0.10))
    runs = []  # vodorovné bílé čáry: (y, x0, x1)
    for y in range(size):
        row, x = white[y * size:(y + 1) * size], 0
        while x < size:
            if not row[x]:
                x += 1
                continue
            x0 = x
            while x < size and row[x]:
                x += 1
            if x - x0 >= min_run:
                runs.append((y, x0, x - 1))
    best = None
    for i, (y0, a0, b0) in enumerate(runs):
        for y1, a1, b1 in runs[i + 1:]:
            height, left, right = y1 - y0, min(a0, a1), max(b0, b1)
            if not size * 0.06 <= height <= size * 0.40 or min(b0, b1) - max(a0, a1) < 0.7 * (right - left):
                continue
            mid = white[((y0 + y1) // 2) * size:((y0 + y1) // 2 + 1) * size]
            inside = mid[left + 4:right - 3]
            sides = any(mid[max(0, left - 2):max(a0, a1) + 3]) and any(mid[min(b0, b1) - 2:right + 3])
            if not sides or sum(inside) > 0.3 * max(1, len(inside)):  # plná bílá plocha není rámeček
                continue
            area = (right - left) * height
            if best is None or area > best[0]:
                best = (area, [round((left + right) / 2 / size, 4), round((y0 + y1) / 2 / size, 4)])
    return best and best[1]
