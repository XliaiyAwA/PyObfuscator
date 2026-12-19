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


class FStringTest(unittest.TestCase):
    def test_shadowed_conversions_and_format_specs(self) -> None:
        source = 'f"{x!r}{x!a}{x!s}{x:!>5}{x::>5}{x:}{x:>{width}}"'
        namespace = dict(x="中", width=4, repr=None, ascii=None, str=None)
        expected = eval_expr(ast.parse(source, mode="eval").body, namespace)
        engine = P.Obfuscator(fstring_obfuscate=True, var_rename=False, seed=0)
        result = engine.visit(ast.parse(source, mode="eval").body)
        self.assertIsInstance(result, ast.Call)
        self.assertEqual(eval_expr(result, namespace), expected)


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


def identical_compares(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Compare) and len(node.comparators) == 1:
            if ast.dump(node.left) == ast.dump(node.comparators[0]):
                found.append(ast.dump(node))
    return found


class SideEffectAndPoolTest(unittest.TestCase):
    MBA_SRC = (
        "log = []\n"
        "def grab(value):\n"
        "    log.append(value)\n"
        "    return value\n"
        "print(len(grab([1, 2])) + len(grab([3, 4, 5])))\n"
        "print(log)\n"
    )
    PRED_SRC = (
        "n = 0\n"
        "def tick():\n"
        "    global n\n"
        "    n += 1\n"
        "    return True\n"
        "def choose(flag):\n"
        "    if tick() and flag:\n"
        "        return 1\n"
        "    return 0\n"
        "print(choose(True), choose(False), n)\n"
    )
    FOR_SRC = (
        "n = 0\n"
        "def items():\n"
        "    global n\n"
        "    n += 1\n"
        "    return [1, 2, 3]\n"
        "total = 0\n"
        "for value in items():\n"
        "    total += value\n"
        "print(total, n)\n"
    )
    POOL_SRC = (
        "first = \"hello \\u4e2d\"\n"
        "second = b\"xy\"\n"
        "third = \"tail\"\n"
        "print(third, first, second)\n"
    )
    FLOW_SRC = (
        "def accumulate(limit):\n"
        "    total = 0\n"
        "    for i in range(limit):\n"
        "        if i == 4:\n"
        "            break\n"
        "        if i % 2 == 0:\n"
        "            continue\n"
        "        total += i\n"
        "    return total\n"
        "def signed(value):\n"
        "    if value < 0:\n"
        "        raise ValueError(\"no\")\n"
        "    return value\n"
        "print(accumulate(7))\n"
        "try:\n"
        "    signed(-2)\n"
        "except ValueError:\n"
        "    print(\"raised\")\n"
        "print(signed(3))\n"
    )
    GEN_SRC = (
        "def gen(n):\n"
        "    for i in range(n):\n"
        "        yield i\n"
        "print(list(gen(4)))\n"
    )

    def test_mba_and_control_do_not_repeat_side_effects(self) -> None:
        expected = {
            self.MBA_SRC: "5\n[[1, 2], [3, 4, 5]]\n",
            self.PRED_SRC: "1 0 2\n",
            self.FOR_SRC: "6 1\n",
        }
        for level in ("standard", "heavy"):
            for seed in (1, 4, 9):
                for source, want in expected.items():
                    with self.subTest(level=level, seed=seed, source=source[:12]):
                        engine = P.build_obfuscator(level, seed=seed)
                        self.assertEqual(run_module(engine.obfuscate(source)), want)

    def test_integer_leaves_keep_value(self) -> None:
        engine = P.build_obfuscator("standard", seed=5)
        for value in (0, 1, -4, 17, 1000003):
            node = engine._obfuscate_int_expr(value)
            self.assertEqual(eval_expr(node, {}), value)

    def test_pool_roundtrip_and_signature(self) -> None:
        plain = run_module(self.POOL_SRC)
        for level in ("standard", "heavy"):
            for seed in (1, 7, 42):
                with self.subTest(level=level, seed=seed):
                    first = P.build_obfuscator(level, seed=seed).obfuscate(self.POOL_SRC)
                    second = P.build_obfuscator(level, seed=seed).obfuscate(self.POOL_SRC)
                    self.assertEqual(first, second)
                    self.assertEqual(run_module(first), plain)
                    self.assertNotIn("281474976710655", first)
                    self.assertNotIn("invalid pool state", first)

    def test_exc_flow_preserves_behavior_and_skips_generators(self) -> None:
        expected = run_module(self.FLOW_SRC)
        for seed in (2, 8):
            engine = P.build_obfuscator("heavy", opt="+exc-flow", seed=seed)
            self.assertEqual(run_module(engine.obfuscate(self.FLOW_SRC)), expected)
        generator = P.build_obfuscator("heavy", opt="+exc-flow,-function-split,-call-indirect", seed=3)
        output = generator.obfuscate(self.GEN_SRC)
        self.assertEqual(run_module(output), "[0, 1, 2, 3]\n")
        self.assertEqual(generator.stats.get("cfg.exc_edges", 0), 0)

    def test_predicates_are_not_reflexive(self) -> None:
        source = "def f(x):\n    if x:\n        return x + 1\n    return 0\nprint(f(2))\n"
        output = P.build_obfuscator("standard", seed=11).obfuscate(source)
        self.assertEqual(identical_compares(output), [])
        self.assertEqual(run_module(output), "3\n")


if __name__ == "__main__":
    unittest.main()
