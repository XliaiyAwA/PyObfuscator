"""回归测试：覆盖已修复的等价性问题。

1. 容器切分混淆（list/tuple）对元素表达式只求值一次。
2. -0.0 及其他浮点数混淆前后位模式一致。
3. 相同种子可复现、最小端到端等价。
"""
from __future__ import annotations

import ast
import contextlib
import io
import math
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pyobfuscator as P


def run_module(source: str) -> str:
    namespace = {"__name__": "__main__"}
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        exec(compile(source, "<obfuscated>", "exec"), namespace)
    return buffer.getvalue()


def eval_expr(node: ast.AST, namespace: dict) -> object:
    tree = ast.Expression(body=node)
    ast.fix_missing_locations(tree)
    return eval(compile(tree, "<expr>", "eval"), namespace)


SIDE_EFFECT_SRC = """
side_log = []


def take(value):
    side_log.append(value)
    return value


def build_list():
    return [take(1), take(2), take(3), take(4)]


def build_tuple():
    return (take(5), take(6), take(7))


def build_nested():
    return [[take(8)], (take(9),), take(10)]


print(build_list())
print(build_tuple())
print(build_nested())
print(side_log)
"""

SIDE_EFFECT_EXPECTED = (
    "[1, 2, 3, 4]\n"
    "(5, 6, 7)\n"
    "[[8], (9,), 10]\n"
    "[1, 2, 3, 4, 5, 6, 7, 8, 9, 10]\n"
)

SIGNED_ZERO_SRC = """
import math

negative = -0.0
positive = 0.0
print(math.copysign(1.0, negative), math.copysign(1.0, positive), negative == positive)
"""

SIGNED_ZERO_EXPECTED = "-1.0 1.0 True\n"


class ContainerSingleEvaluationTest(unittest.TestCase):
    """容器切分必须只求值一次（回归：deepcopy 双份元素导致副作用执行两次）。"""

    def test_split_helper_evaluates_display_once(self) -> None:
        engine = P.build_obfuscator("heavy", seed=3)
        calls: list[int] = []

        def take(value: int) -> int:
            calls.append(value)
            return value

        for is_tuple in (False, True):
            calls.clear()
            elts = [
                ast.Call(
                    func=ast.Name(id="take", ctx=ast.Load()),
                    args=[ast.Constant(value=index)], keywords=[],
                )
                for index in range(1, 5)
            ]
            node = ast.Tuple(elts=elts, ctx=ast.Load()) if is_tuple else ast.List(elts=elts, ctx=ast.Load())
            wrapped = engine._split_container_display(node, 2, is_tuple=is_tuple)
            result = eval_expr(wrapped, {"take": take})
            self.assertEqual(calls, [1, 2, 3, 4], "元素表达式被求值了多次或顺序改变")
            self.assertEqual(result, (1, 2, 3, 4) if is_tuple else [1, 2, 3, 4])

    def test_random_obfuscation_keeps_side_effect_order(self) -> None:
        for level in ("standard", "heavy"):
            for seed in range(1, 6):
                with self.subTest(level=level, seed=seed):
                    engine = P.build_obfuscator(level, seed=seed)
                    self.assertEqual(run_module(engine.obfuscate(SIDE_EFFECT_SRC)), SIDE_EFFECT_EXPECTED)


class FloatEquivalenceTest(unittest.TestCase):
    """浮点混淆必须保持 double 位模式（含 -0.0 的符号位）。"""

    SAMPLES = (
        0.0,
        -0.0,
        1.0,
        -1.5,
        3.141592653589793,
        -2.718281828459045,
        1e308,
        -1e308,
        5e-324,
        float("inf"),
        float("-inf"),
    )

    def test_bit_patterns_preserved(self) -> None:
        for level in ("light", "standard", "heavy"):
            for seed in range(1, 11):
                engine = P.build_obfuscator(level, seed=seed)
                with self.subTest(level=level, seed=seed):
                    for value in self.SAMPLES:
                        result = eval_expr(engine._obfuscate_float(value), {})
                        self.assertEqual(
                            struct.pack("<d", result),
                            struct.pack("<d", value),
                            f"{value!r} 的位模式被改变",
                        )
                        if value == 0.0:
                            self.assertEqual(math.copysign(1.0, result), math.copysign(1.0, value))

    def test_negative_zero_end_to_end(self) -> None:
        for level in ("light", "standard", "heavy"):
            for seed in (1, 7, 42):
                with self.subTest(level=level, seed=seed):
                    engine = P.build_obfuscator(level, seed=seed)
                    self.assertEqual(run_module(engine.obfuscate(SIGNED_ZERO_SRC)), SIGNED_ZERO_EXPECTED)


class ReproducibilityTest(unittest.TestCase):
    """同一版本、相同选项与种子应产生完全一致的结果。"""

    SRC = "def add(a, b):\n    return a + b\n\n\nprint(add(2, 3))\n"

    def test_same_seed_same_output(self) -> None:
        first = P.build_obfuscator("standard", seed=123).obfuscate(self.SRC)
        second = P.build_obfuscator("standard", seed=123).obfuscate(self.SRC)
        different = P.build_obfuscator("standard", seed=124).obfuscate(self.SRC)
        self.assertEqual(first, second)
        self.assertNotEqual(first, different)
        self.assertEqual(run_module(first), "5\n")


if __name__ == "__main__":
    unittest.main()
