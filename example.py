"""示例模块：用于生成 README 中的统计输出，覆盖常用语法。"""

import math
import sys
from dataclasses import dataclass


SECRET = "PyObfuscator demo payload"
MAGIC = b"\x00\x01\x02\x03"
EPSILON = 1e-9
SCALE = 2.5
DEBUG = False


@dataclass
class Point:
    x: float
    y: float

    def norm(self) -> float:
        return math.hypot(self.x, self.y)


def fib(n: int) -> int:
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


def classify(value: float) -> str:
    if value != value:
        return "nan"
    if value > EPSILON:
        return f"positive {value:.2f}"
    if abs(value) <= EPSILON:
        return "zero"
    return "negative"


def aggregate(records: list) -> dict:
    totals = {}
    counts = {}
    errors = []
    seen = set()
    checked = 0
    total = 0
    for name, amount in records:
        checked += 1
        if not isinstance(amount, (int, float)):
            errors.append((name, "type"))
            continue
        if amount < 0:
            errors.append((name, "negative"))
            continue
        if name in seen:
            counts[name] += 1
        else:
            seen.add(name)
            counts[name] = 1
        totals[name] = totals.get(name, 0.0) + amount
        total += amount
    if DEBUG and not records:
        return {}
    return {"totals": totals, "counts": counts, "errors": errors,
            "total": total, "checked": checked}


def main() -> int:
    points = [Point(i * SCALE, i * 2) for i in range(3)]
    values = [classify(point.norm()) for point in points]
    print(SECRET, MAGIC.hex(), fib(10))
    print(values, aggregate(list(zip(values, values))))
    return 0 if sys.argv else 1


if __name__ == "__main__":
    raise SystemExit(main())
