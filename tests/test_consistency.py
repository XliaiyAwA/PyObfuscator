"""一致性测试：代码、CLI、GUI 与 README 保持同步，且全部源码满足 3.11 语法。"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pyobfuscator as P

README = ROOT / "README.md"
ALL_OPTIONS = set(P._ALL_OPTIONS)
FENCE = chr(96) * 3


def readme_text() -> str:
    return README.read_text(encoding="utf-8")


def readme_option_names() -> list[str]:
    text = readme_text()
    marker = "可用的选项名见下方代码块"
    start = text.index(marker)
    start = text.index(FENCE, start) + len(FENCE)
    end = text.index(FENCE, start)
    return re.findall(r"[a-z][a-z0-9-]*", text[start:end])


class OptionSetTest(unittest.TestCase):
    def test_option_count(self) -> None:
        self.assertEqual(len(ALL_OPTIONS), 32)
        self.assertEqual(len(readme_option_names()), 32)

    def test_readme_option_block_matches_code(self) -> None:
        self.assertEqual(set(readme_option_names()), ALL_OPTIONS)

    def test_presets_cover_every_option(self) -> None:
        self.assertEqual(set(P.LEVEL_PRESETS), {"light", "standard", "heavy"})
        for level, preset in P.LEVEL_PRESETS.items():
            missing = ALL_OPTIONS - set(preset)
            self.assertFalse(missing, f"{level} 预设缺少选项: {sorted(missing)}")

    def test_every_option_accepts_three_prefix_forms(self) -> None:
        for name in sorted(ALL_OPTIONS):
            for token in (name, "+" + name, "-" + name):
                with self.subTest(token=token):
                    result = P._apply_option_string(P.LEVEL_PRESETS["standard"].copy(), token)
                    self.assertIn(name, result)
                    self.assertIsInstance(result[name], bool)

    def test_unknown_option_raises(self) -> None:
        with self.assertRaises(ValueError):
            P._apply_option_string(P.LEVEL_PRESETS["standard"].copy(), "+not-a-real-option")


class CliHelpTest(unittest.TestCase):
    def test_help_lists_every_option(self) -> None:
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        completed = subprocess.run(
            [sys.executable, str(ROOT / "pyobfuscator.py"), "--help"],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=120, env=env,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        for name in sorted(ALL_OPTIONS):
            self.assertIn(name, completed.stdout, f"--help 未列出选项 {name}")
        self.assertIn("pool-chain", completed.stdout)


class GuiConsistencyTest(unittest.TestCase):
    def test_gui_options_match_engine(self) -> None:
        try:
            import pyobfuscator_gui as G
        except Exception as exc:  # tkinter 不可用时跳过
            self.skipTest(f"无法导入 GUI 模块: {exc!r}")
        self.assertEqual(set(G.OPTIONS), ALL_OPTIONS)


class ReadmeClaimTest(unittest.TestCase):
    """README 中的数量描述与实现审计结果保持一致。"""

    CLAIMS = (
        "真/假各 25 种模板",
        "19 个字符串编码器",
        "13 种可链式方法",
        "14 种整数混淆方法",
        "5 种有效浮点混淆方法",
        "锚点混合不透明谓词",
        "30 种垃圾代码模式",
        "17 种死代码伪造模式",
        "28 条混合布尔-算术恒等式",
        "锚点混合守卫",
        "32 个混淆选项",
    )

    def test_claims_present(self) -> None:
        text = readme_text()
        for claim in self.CLAIMS:
            self.assertIn(claim, text)


class Python311SyntaxTest(unittest.TestCase):
    def test_all_sources_parse_as_311(self) -> None:
        skipped = {".git", "__pycache__", "build", "dist"}
        files = [
            path for path in ROOT.rglob("*.py")
            if not skipped.intersection(path.parts)
        ]
        self.assertTrue(files)
        for path in files:
            with self.subTest(path=str(path.relative_to(ROOT))):
                source = path.read_text(encoding="utf-8")
                ast.parse(source, filename=str(path), feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
