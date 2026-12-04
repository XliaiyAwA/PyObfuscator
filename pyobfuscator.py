#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations
import ast
import base64
import codecs
import hashlib
import itertools
import math
import os
import random
import struct
import sys
import tempfile
import time
import tokenize
import zlib
from argparse import ArgumentParser, Namespace
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


# ============================================================
# 辅助工具
# ============================================================

_CONFUSING_CHARS: str = "Il1O0oQqg9Zz2Ss5"
_CONFUSING_PREFIXES: list[str] = [
    "O0", "Il", "1l", "O0O", "IIl", "ll1", "O0O0",
    "IlIl", "l1l1", "0O0O", "Qq", "Gg", "Zz2",
    "O0O0O", "IlIlI", "l1l1l", "0O0O0",
    "O0O0O0", "IlIlIl", "1l1l1l", "0O0O0O",
]

_HOMOGLYPHS: dict[str, list[str]] = {
    "a": ["а"], "e": ["е"], "o": ["о"], "p": ["р"],
    "c": ["с"], "x": ["х"], "y": ["у"],
    "A": ["А"], "B": ["В"], "C": ["С"], "E": ["Е"],
    "H": ["Н"], "K": ["К"], "M": ["М"], "O": ["О"],
    "P": ["Р"], "T": ["Т"], "X": ["Х"], "I": ["І"],
}


def _confusing_name(rng: random.Random, homoglyphs: bool = False) -> str:
    length = rng.randint(8, 22)
    prefix = rng.choice(_CONFUSING_PREFIXES)
    body = "".join(rng.choices(_CONFUSING_CHARS, k=length - len(prefix)))
    name = prefix + body
    if homoglyphs:
        chars = list(name)
        for i, ch in enumerate(chars):
            if ch in _HOMOGLYPHS and rng.random() < 0.35:
                chars[i] = rng.choice(_HOMOGLYPHS[ch])
        name = "".join(chars)
    return name


# ============================================================
# 惰性不透明谓词生成器
# ============================================================

def _make_opaque_true_base(rng: random.Random, param: str | None = None) -> str:
    if param is not None:
        templates = [
            f"({param} is {param})",
            f"(type({param}) is type({param}))",
            f"(id({param}) == id({param}))",
            f"({param} is not None or {param} is None)",
            f"(len(({param},)) == 1)",
            f"(bool(({param},)) == True)",
            f"(list(({param},))[0] is {param})",
            f"(({param},) is not None)",
        ]
        return templates[rng.randrange(len(templates))]
    choice = rng.randint(0, 21)
    if choice == 0:
        a, b = rng.randint(100, 1000), rng.randint(10, 100)
        return f"({a} * {b} // {b} == {a})"
    elif choice == 1:
        x, n = rng.randint(100, 10000), rng.randint(1, 5)
        return f"(({x} << {n}) >> {n} == {x})"
    elif choice == 2:
        return f"len(set([{rng.randint(1, 100)}])) == 1"
    elif choice == 3:
        s_len = rng.randint(3, 10)
        return f"len('{'x' * s_len}') == {s_len}"
    elif choice == 4:
        v = rng.randint(1, 100)
        return f"(lambda x: x + 0)({v}) == {v}"
    elif choice == 5:
        c = rng.randint(2, 10)
        return f"({c} ** 2 - {c} ** 2 + 1) == 1"
    elif choice == 6:
        return f"isinstance({rng.randint(1, 100)}, int)"
    elif choice == 7:
        a = rng.randint(1, 50)
        b = a + rng.randint(1, 50)
        c = b + rng.randint(1, 50)
        return f"{a} < {b} < {c}"
    elif choice == 8:
        return "(True and True) or False"
    elif choice == 9:
        x, y = rng.randint(1, 100), rng.randint(1, 100)
        return f"{x} + {y} > {max(x, y)}"
    elif choice == 10:
        n = rng.randint(1, 20)
        return f"len(list(range({n}))) == {n}"
    elif choice == 11:
        return f"bool({{'a': {rng.randint(1, 100)}}})"
    elif choice == 12:
        x = rng.randint(1, 100)
        return f"abs(-{x}) == {x}"
    elif choice == 13:
        ch = chr(rng.randint(65, 90))
        return f"chr(ord('{ch}')) == '{ch}'"
    elif choice == 14:
        x = rng.randint(1, 50)
        return f"(lambda a,b: a*b//b)({x},{rng.randint(2, 10)}) == {x}"
    elif choice == 15:
        a = rng.randint(1, 20)
        return f"pow({a}, 1) == {a}"
    elif choice == 16:
        return f"hash(str({rng.randint(1,100)})) == hash(str({rng.randint(1,100)})) or True"
    elif choice == 17:
        return f"any([True, True, True])"
    elif choice == 18:
        a = rng.randint(2, 100)
        return f"({a} & ({a} - 1)) == 0 or ({a} & ({a} - 1)) != 0"
    elif choice == 19:
        a = rng.randint(1, 50)
        b = rng.randint(1, 50)
        return f"({a} | {b}) >= {max(a, b)}"
    elif choice == 20:
        a = rng.randint(1, 100)
        return f"int(not not {a}) * int(not not {a}) > 0"
    else:
        a = rng.randint(10, 100)
        b = rng.randint(10, 100)
        return f"(({a} + {b}) - {b}) == {a}"


def _make_opaque_true(rng: random.Random, param: str | None = None) -> str:
    text = _make_opaque_true_base(rng, param)
    if rng.random() < 0.25:
        text = f"(({text}) and ({_make_opaque_true_base(rng, param)}))"
    return text


def _make_opaque_false_base(rng: random.Random, param: str | None = None) -> str:
    if param is not None:
        templates = [
            f"({param} is not {param})",
            f"(type({param}) is not type({param}))",
            f"(id({param}) != id({param}))",
            f"({param} is None and {param} is not None)",
            f"(len(({param},)) == 0)",
            f"(bool(({param},)) == False)",
            f"(list(({param},))[0] is not {param})",
            f"(({param},) is None)",
        ]
        return templates[rng.randrange(len(templates))]
    choice = rng.randint(0, 21)
    if choice == 0:
        a = rng.randint(10, 1000)
        return f"({a} == {a + rng.randint(1, 100)})"
    elif choice == 1:
        x = rng.randint(100, 10000)
        return f"({x} ^ {x} != 0)"
    elif choice == 2:
        return "len([]) > 0"
    elif choice == 3:
        return "bool(dict())"
    elif choice == 4:
        return "bool(set())"
    elif choice == 5:
        return "len('') > 0"
    elif choice == 6:
        a, b = rng.randint(50, 100), rng.randint(1, 49)
        return f"{a} < {b}"
    elif choice == 7:
        return f"(lambda x: x - x)({rng.randint(1, 100)}) != 0"
    elif choice == 8:
        return f"isinstance({rng.randint(1, 100)}, str)"
    elif choice == 9:
        return "(False or False) and True"
    elif choice == 10:
        return f"{rng.randint(1, 100)} * 0 > 0"
    elif choice == 11:
        return "len(set()) == 1"
    elif choice == 12:
        return "'x' in dict()"
    elif choice == 13:
        return "abs(0) > 0"
    elif choice == 14:
        return "(lambda: False)()"
    elif choice == 15:
        return f"all([True, False, True])"
    elif choice == 16:
        return f"pow({rng.randint(2,10)}, 0) == 0"
    elif choice == 17:
        return f"ord('A') == ord('B')"
    elif choice == 18:
        a = rng.randint(1, 100)
        return f"({a} ^ {a}) != 0"
    elif choice == 19:
        return f"'hello'.startswith('x')"
    elif choice == 20:
        return f"isinstance(int, float)"
    else:
        a = rng.randint(10, 100)
        return f"({a} // {rng.randint(a+1, a*10)}) > 0"


def _make_opaque_false(rng: random.Random, param: str | None = None) -> str:
    text = _make_opaque_false_base(rng, param)
    if rng.random() < 0.25:
        text = f"(({text}) or ({_make_opaque_false_base(rng, param)}))"
    return text


# ============================================================
# 三档预设
# ============================================================

LEVEL_PRESETS: dict[str, dict] = {
    "light": {
        "var-rename": True,
        "func-rename": True,
        "class-rename": False,
        "string-encode": True,
        "string-multi-round": False,
        "number-obfuscate": True,
        "float-obfuscate": False,
        "container-obfuscate": False,
        "bytes-obfuscate": False,
        "junk-code": False,
        "junk-count": 1,
        "opaque-predicates": False,
        "opaque-prob": 0.25,
        "dead-code": False,
        "control-flatten": False,
        "cfg-flatten": False,
        "function-split": False,
        "call-indirect": False,
        "split-max": 0,
        "split-min": 12,
        "split-loops": False,
        "cfg-decoy": 0,
        "cfg-max-blocks": 256,
        "cfg-dispatch": "auto",
        "import-hide": False,
        "homoglyph-names": False,
        "bool-obscure": False,
        "expr-wrap": False,
        "binop-wrap": False,
        "dynamic-attrs": False,
        "scramble-annotations": False,
        "fstring-obfuscate": False,
        "strip-docstrings": True,
        "string-methods": ["xor-base64"],
        "conditional-wrap": False,
        "label": "轻量",
    },
    "standard": {
        "var-rename": True,
        "func-rename": True,
        "class-rename": True,
        "string-encode": True,
        "string-multi-round": True,
        "number-obfuscate": True,
        "float-obfuscate": True,
        "container-obfuscate": True,
        "bytes-obfuscate": True,
        "junk-code": False,
        "junk-count": 1,
        "opaque-predicates": False,
        "opaque-prob": 0.35,
        "dead-code": False,
        "control-flatten": False,
        "cfg-flatten": True,
        "function-split": True,
        "call-indirect": True,
        "split-max": 1,
        "split-min": 14,
        "split-loops": False,
        "cfg-decoy": 0,
        "cfg-max-blocks": 256,
        "cfg-dispatch": "auto",
        "import-hide": False,
        "homoglyph-names": False,
        "bool-obscure": True,
        "expr-wrap": True,
        "binop-wrap": True,
        "dynamic-attrs": False,
        "scramble-annotations": False,
        "fstring-obfuscate": True,
        "strip-docstrings": True,
        "string-methods": ["xor-base64", "zlib-base64", "hex-xor", "split-encode", "reverse", "multi-layer"],
        "conditional-wrap": True,
        "label": "中度",
    },
    "heavy": {
        "var-rename": True,
        "func-rename": True,
        "class-rename": True,
        "string-encode": True,
        "string-multi-round": True,
        "number-obfuscate": True,
        "float-obfuscate": True,
        "container-obfuscate": True,
        "bytes-obfuscate": True,
        "junk-code": True,
        "junk-count": 4,
        "opaque-predicates": True,
        "opaque-prob": 0.65,
        "dead-code": True,
        "control-flatten": False,
        "cfg-flatten": True,
        "function-split": True,
        "call-indirect": True,
        "split-max": 3,
        "split-min": 8,
        "split-loops": True,
        "cfg-decoy": 2,
        "cfg-max-blocks": 512,
        "cfg-dispatch": "random",
        "import-hide": True,
        "homoglyph-names": False,
        "bool-obscure": True,
        "expr-wrap": True,
        "binop-wrap": True,
        "dynamic-attrs": False,
        "scramble-annotations": False,
        "fstring-obfuscate": True,
        "strip-docstrings": True,
        "string-methods": [
            "xor-base64", "zlib-base64", "hex-xor",
            "split-encode", "reverse", "shuffle", "multi-layer",
            "rot13-base64", "hash-verify", "zlib-xor",
        ],
        "conditional-wrap": True,
        "label": "重度",
    },
}


# ============================================================
# 自定义异常
# ============================================================

class ObfuscationError(Exception):
    """混淆过程中发生错误时抛出。"""


# ============================================================
# 文档字符串移除器
# ============================================================

class DocstringRemover(ast.NodeTransformer):
    def visit_Module(self, node: ast.Module) -> ast.Module:
        self._remove_docstring(node)
        self.generic_visit(node)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        self._remove_docstring(node)
        self.generic_visit(node)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        self._remove_docstring(node)
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        self._remove_docstring(node)
        self.generic_visit(node)
        return node

    @staticmethod
    def _remove_docstring(node: ast.AST) -> None:
        body = getattr(node, "body", None)
        if body is None:
            return
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            if isinstance(body[0].value.value, str):
                del body[0]
        # 移除文档字符串后，函数/类/模块体不能为空，否则生成无效代码
        if not body:
            body.append(ast.Pass())


# ============================================================
# 类型注解剥离器
# ============================================================

class AnnotationScrambler(ast.NodeTransformer):
    """将类型注解替换为 None，降低可读性"""

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        node.returns = None
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        node.returns = None
        self.generic_visit(node)
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.stmt:
        # 有赋值时转换为普通赋值。
        # 无赋值的注解语句（例如 child: Node）需要保留语句本身，
        # 但把注解替换成无害常量，避免 __future__.annotations 失效后
        # Python 立即求值前向引用并触发 NameError。
        if node.value is not None:
            return ast.Assign(targets=[node.target], value=node.value)
        node.annotation = ast.Constant(value=None)
        return node

    def visit_arg(self, node: ast.arg) -> ast.arg:
        node.annotation = None
        return node


# ============================================================
# 主混淆器
# ============================================================

class Obfuscator(ast.NodeTransformer):
    

    def __init__(
        self,
        var_rename: bool = True,
        func_rename: bool = True,
        class_rename: bool = True,
        string_encode: bool = True,
        string_multi_round: bool = False,
        number_obfuscate: bool = False,
        float_obfuscate: bool = False,
        container_obfuscate: bool = False,
        bytes_obfuscate: bool = False,
        junk_code: bool = True,
        junk_count: int = 1,
        opaque_predicates: bool = False,
        opaque_prob: float = 0.25,
        dead_code: bool = False,
        control_flatten: bool = False,
        cfg_flatten: bool = False,
        function_split: bool = False,
        call_indirect: bool = False,
        split_max: int = 0,
        split_min: int = 12,
        split_loops: bool = False,
        cfg_decoy: int = 0,
        cfg_max_blocks: int = 256,
        cfg_dispatch: str = "auto",
        import_hide: bool = False,
        homoglyph_names: bool = False,
        bool_obscure: bool = False,
        expr_wrap: bool = False,
        binop_wrap: bool = False,
        dynamic_attrs: bool = False,
        scramble_annotations: bool = False,
        fstring_obfuscate: bool = False,
        strip_docstrings: bool = True,
        string_methods: list[str] | None = None,
        seed: int | None = None,
        *,
        randomized_flatten: bool = False,
        conditional_wrap: bool = False,
    ) -> None:
        self.var_rename = var_rename
        self.func_rename = func_rename
        self.class_rename = class_rename
        self.string_encode = string_encode
        self.string_multi_round = string_multi_round
        self.number_obfuscate = number_obfuscate
        self.float_obfuscate = float_obfuscate
        self.container_obfuscate = container_obfuscate
        self.bytes_obfuscate = bytes_obfuscate
        self.junk_code = junk_code
        self.junk_count = junk_count
        self.opaque_predicates = opaque_predicates
        self.opaque_prob = opaque_prob
        self.dead_code = dead_code
        self.control_flatten = control_flatten
        self.cfg_flatten = cfg_flatten
        self.function_split = function_split
        self.call_indirect = call_indirect
        self.split_max = split_max
        self.split_min = split_min
        self.split_loops = split_loops
        self.cfg_decoy = cfg_decoy
        self.cfg_max_blocks = cfg_max_blocks
        self.cfg_dispatch = cfg_dispatch
        self.randomized_flatten = randomized_flatten
        self.import_hide = import_hide
        self.homoglyph_names = homoglyph_names
        self.bool_obscure = bool_obscure
        self.expr_wrap = expr_wrap
        self.binop_wrap = binop_wrap
        self.conditional_wrap = conditional_wrap
        self.dynamic_attrs = dynamic_attrs
        self.scramble_annotations = scramble_annotations
        self.fstring_obfuscate = fstring_obfuscate
        self.strip_docstrings = strip_docstrings
        self.string_methods = string_methods or ["xor-base64"]

        self._rng = random.Random(seed) if seed is not None else random.Random()
        self.seed = seed
        self.level = "custom"
        self._config: ObfuscationConfig | None = None

        self.reserved: set[str] = self._build_reserved_names()
        self.name_mapping: dict[str, str] = {}
        self.used_names: set[str] = set()
        self.parent_stack: list[ast.AST] = []
        self.import_aliases: dict[str, str] = {}
        self._scope_stack: list[dict[str, str]] = [{}]
        self._processed_attrs: set[int] = set()
        self._user_funcs: set[str] = set()
        self._user_methods: set[str] = set()
        self._user_class_attrs: set[str] = set()
        self._kwargs_funcs: set[str] = set()      # 接受 **kwargs 的函数
        self._kwargs_methods: set[str] = set()    # 接受 **kwargs 的类方法
        self._defined_classes: set[str] = set()   # 当前模块中定义的类名
        self._internal_class_names: set[str] = set()  # 非外部继承类的类名（原始名和重命名后名）
        self._external_class_names: set[str] = set()  # 继承外部类的类名（原始名和重命名后名）
        self._external_method_params: set[str] = set()  # 继承外部类的方法参数名
        self._func_params: dict[str, set[str]] = {}  # 各函数/方法的原始参数名，供调用处关键字重命名
        self._rename_kwargs_stack: list[tuple[bool, set[str] | None]] = []
        self._param_stack: list[list[str]] = []
        self._in_fstring_flag: int = 0
        self._argparse_attrs: set[str] = set()
        self._argparse_namespace_vars: set[str] = set()

        self._builtin_attrs_blacklist: set[str] = {
            'append', 'extend', 'insert', 'remove', 'pop', 'clear', 'index',
            'count', 'sort', 'reverse', 'copy', 'split', 'rsplit', 'splitlines',
            'strip', 'lstrip', 'rstrip', 'upper', 'lower', 'capitalize', 'title',
            'swapcase', 'center', 'ljust', 'rjust', 'zfill', 'find', 'rfind',
            'index', 'rindex', 'count', 'replace', 'join', 'format', 'encode',
            'decode', 'startswith', 'endswith', 'isalpha', 'isdigit', 'isalnum',
            'isspace', 'isupper', 'islower', 'istitle', 'isnumeric', 'isdecimal',
            'keys', 'values', 'items', 'get', 'setdefault', 'pop', 'popitem',
            'update', 'fromkeys', 'add', 'discard', 'union', 'intersection',
            'difference', 'symmetric_difference', 'issubset', 'issuperset',
            'isdisjoint', 'copy', '__init__', '__new__', '__del__', '__repr__',
            '__str__', '__len__', '__getitem__', '__setitem__', '__delitem__',
            '__iter__', '__next__', '__contains__', '__call__', '__enter__',
            '__exit__', '__hash__', '__eq__', '__ne__', '__lt__', '__gt__',
            '__le__', '__ge__', '__add__', '__sub__', '__mul__', '__truediv__',
            '__floordiv__', '__mod__', '__pow__', '__neg__', '__pos__', '__invert__',
            '__and__', '__or__', '__xor__', '__lshift__', '__rshift__',
            'close', 'read', 'write', 'seek', 'tell', 'flush', 'readline',
            'readlines', 'writelines',
        }

        self.stats: dict[str, int] = {
            "vars_renamed": 0,
            "funcs_renamed": 0,
            "classes_renamed": 0,
            "strings_encoded": 0,
            "multi_round_strings": 0,
            "numbers_obfuscated": 0,
            "floats_obfuscated": 0,
            "containers_obfuscated": 0,
            "bytes_obfuscated": 0,
            "junk_blocks": 0,
            "opaque_predicates": 0,
            "dead_code_injected": 0,
            "flattened_blocks": 0,
            "functions_split": 0,
            "split_chunks": 0,
            "calls_indirected": 0,
            "indirect_targets": 0,
            "indirect_refs": 0,
            "hidden_imports": 0,
            "bools_obscured": 0,
            "exprs_wrapped": 0,
            "binops_wrapped": 0,
            "conditionals_wrapped": 0,
            "bool_tests_rewritten": 0,
            "attrs_dynamic": 0,
            "annotations_scrambled": 0,
            "fstrings_obfuscated": 0,
        }

    # ---------- 保留名称 ----------
    @staticmethod
    def _build_reserved_names() -> set[str]:
        import keyword
        import builtins

        reserved = set(keyword.kwlist)
        reserved.update(dir(builtins))
        reserved.update({
            "self", "cls", "True", "False", "None",
            "NotImplemented", "Ellipsis", "type", "object",
            "super", "property", "staticmethod", "classmethod",
            "__name__", "__main__", "__file__", "__doc__",
            "__init__", "__new__", "__str__", "__repr__",
            "__call__", "__getitem__", "__setitem__",
            "__len__", "__iter__", "__next__",
            "__enter__", "__exit__", "__aenter__", "__aexit__",
            "__await__", "__anext__", "__aiter__",
            "__add__", "__sub__", "__mul__", "__truediv__",
            "__floordiv__", "__mod__", "__pow__",
            "__eq__", "__ne__", "__lt__", "__gt__", "__le__", "__ge__",
            "__hash__", "__bool__", "__del__", "__setattr__", "__getattr__",
            "__class__", "__dict__", "__module__", "__slots__",
            "__match_args__", "__orig_bases__",
            "__and__", "__or__", "__xor__", "__lshift__", "__rshift__",
            "__neg__", "__pos__", "__invert__",
            "__contains__", "__delitem__", "__reversed__",
            "nan", "inf", "pi", "e", "tau",
        })
        return reserved

    def _is_special_method(self, name: str) -> bool:
        return name.startswith("__") and name.endswith("__")

    @staticmethod
    def _is_ast_visitor(name: str) -> bool:
        """ast.NodeTransformer 通过 visit / visit_<Node> 方法名反射调用访问器，
        重命名这些方法会导致访问器失效，因此需要保留。"""
        return name == "visit" or name.startswith("visit_")

    def _is_reserved(self, name: str) -> bool:
        return name in self.reserved or self._is_special_method(name) or self._is_ast_visitor(name)

    def _generate_name(self, prefix: str = "") -> str:
        return self._generate_name_with(self._rng, prefix)

    def _generate_name_with(self, rng: random.Random, prefix: str = "") -> str:
        max_attempts = 1000
        for _ in range(max_attempts):
            name = prefix + _confusing_name(rng, self.homoglyph_names)
            if not name.isidentifier():
                continue
            if name not in self.reserved and name not in self.used_names:
                self.used_names.add(name)
                return name
        while True:
            name = f"_{prefix}_{rng.randint(100000, 99999999)}"
            if name not in self.used_names and name not in self.reserved:
                self.used_names.add(name)
                return name

    def _mapped_name(self, original: str, prefix: str = "") -> str:
        if self._is_reserved(original):
            return original
        if original not in self.name_mapping:
            self.name_mapping[original] = self._generate_name(prefix)
        return self.name_mapping[original]

    # ---------- AST 遍历 ----------
    def visit(self, node: ast.AST) -> ast.AST:
        self.parent_stack.append(node)
        result = super().visit(node)
        self.parent_stack.pop()
        return result

    def obfuscate(self, code: str) -> str:
        tree = ast.parse(code, feature_version=(3, 11))
        pipeline = PassPipeline([
            CollectPass(),
            AnnotationPass(),
            SplitPass(),
            SemanticPass(),
            DocstringPass(),
            CallIndirectPass(),
            CFGPass(),
            ModuleDeadCodePass(),
            ImportHidePass(),
        ])
        tree = pipeline.run(tree, PassContext(self))

        # 反解析需要节点位置，在所有变换完成后统一补齐。
        ast.fix_missing_locations(tree)
        obfuscated = ast.unparse(tree)

        # 编译校验，提前发现混淆器引入的语法错误
        try:
            if sys.version_info[:2] != (3, 11):
                ast.parse(obfuscated, filename="<obfuscated>", feature_version=(3, 11))
            compile(obfuscated, "<obfuscated>", "exec", dont_inherit=True)
        except SyntaxError as exc:
            raise ObfuscationError(f"混淆后代码存在语法错误（请确认运行环境 Python 版本不低于目标代码）: {exc}") from exc

        return obfuscated

    # ---------- 定义收集 ----------
    def _collect_definitions(self, tree: ast.Module) -> None:
        if self.control_flatten and self.randomized_flatten:
            nodes = list(ast.walk(tree))
            for node in nodes:
                self._reserve_source_names(node)
        else:
            nodes = ast.walk(tree)
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._user_funcs.add(node.name)
                params = {arg.arg for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs}
                if params:
                    self._func_params.setdefault(node.name, set()).update(params)
                if node.args.kwarg is not None:
                    self._kwargs_funcs.add(node.name)
                if self.func_rename and not self._is_special_method(node.name):
                    if not self._is_reserved(node.name) and node.name not in self._builtin_attrs_blacklist:
                        new_name = self._generate_name("f")
                        self.name_mapping[node.name] = new_name
                        self._user_funcs.add(new_name)
                        if node.args.kwarg is not None:
                            self._kwargs_funcs.add(new_name)
            elif isinstance(node, ast.ClassDef):
                self._defined_classes.add(node.name)
                if self.class_rename and not self._is_reserved(node.name):
                    new_name = self._generate_name("C")
                    self.name_mapping[node.name] = new_name
                    self._user_funcs.add(new_name)
                # Enum 成员名会被 Enum 元类用于 .name 属性，不能重命名
                is_enum = any(
                    isinstance(base, ast.Name) and base.id in ("Enum", "IntEnum", "Flag", "IntFlag")
                    for base in node.bases
                )
                for item in node.body:
                    if isinstance(item, ast.Assign):
                        for tgt in item.targets:
                            if isinstance(tgt, ast.Name) and not self._is_reserved(tgt.id):
                                if is_enum:
                                    self.reserved.add(tgt.id)
                                else:
                                    self._user_class_attrs.add(tgt.id)
                    elif isinstance(item, ast.AnnAssign):
                        if isinstance(item.target, ast.Name) and not self._is_reserved(item.target.id):
                            if is_enum:
                                self.reserved.add(item.target.id)
                            else:
                                self._user_class_attrs.add(item.target.id)
                    elif isinstance(item, ast.ClassDef):
                        # 嵌套类作为类属性，其访问点（如 self.Inner）需要统一重命名
                        if not self._is_reserved(item.name) and not is_enum:
                            self._user_class_attrs.add(item.name)
            elif isinstance(node, ast.Global):
                for name in node.names:
                    if self.var_rename and not self._is_reserved(name):
                        if name not in self.name_mapping:
                            self.name_mapping[name] = self._generate_name("v")
            elif isinstance(node, ast.Nonlocal):
                for name in node.names:
                    if self.var_rename and not self._is_reserved(name):
                        if name not in self.name_mapping:
                            self.name_mapping[name] = self._generate_name("v")
            elif isinstance(node, ast.Call):
                self._collect_argparse_dest(node)
            elif isinstance(node, ast.Assign):
                self._collect_argparse_namespace_var(node)

    # ---------- argparse dest 收集 ----------
    def _reserve_source_names(self, node: ast.AST) -> None:
        match node:
            case ast.Name(id=name) | ast.arg(arg=name):
                self.used_names.add(name)
            case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name) | ast.ClassDef(name=name):
                self.used_names.add(name)
            case ast.alias(name=name, asname=alias):
                self.used_names.add(alias or name.split(".", 1)[0])
            case ast.Global(names=names) | ast.Nonlocal(names=names):
                self.used_names.update(names)
            case ast.ExceptHandler(name=str() as name) | ast.MatchAs(name=str() as name) | ast.MatchStar(name=str() as name) | ast.MatchMapping(rest=str() as name):
                self.used_names.add(name)

    def _collect_argparse_dest(self, node: ast.Call) -> None:
        """收集 argparse add_argument 的 dest 属性名，避免重命名后 Namespace 访问失败。"""
        if not isinstance(node.func, ast.Attribute):
            return
        if node.func.attr != "add_argument":
            return

        # 显式 dest=xxx
        for kw in node.keywords:
            if kw.arg == "dest" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                self._argparse_attrs.add(kw.value.value)
                return

        # 从位置参数推导 dest
        option_strings: list[str] = []
        positional: str | None = None
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if arg.value.startswith("-"):
                    option_strings.append(arg.value)
                elif positional is None:
                    positional = arg.value

        if option_strings:
            # argparse 使用最长选项字符串推导 dest
            longest = max(option_strings, key=len)
            dest = longest.lstrip("-").replace("-", "_")
            if dest:
                self._argparse_attrs.add(dest)
        elif positional:
            self._argparse_attrs.add(positional)

    def _collect_argparse_namespace_var(self, node: ast.Assign) -> None:
        """识别 'args = parser.parse_args()' 这类赋值，记录 Namespace 变量名。"""
        if not node.value or not isinstance(node.value, ast.Call):
            return
        call = node.value
        if isinstance(call.func, ast.Attribute) and call.func.attr == "parse_args":
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    self._argparse_namespace_vars.add(tgt.id)
                elif isinstance(tgt, (ast.Tuple, ast.List)):
                    for elt in tgt.elts:
                        if isinstance(elt, ast.Name):
                            self._argparse_namespace_vars.add(elt.id)

    # ---------- 辅助 ----------
    def _mark_docstring(self, node: ast.AST) -> None:
        body = getattr(node, "body", None)
        if not body:
            return
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            setattr(first.value, "is_docstring", True)

    def _in_fstring(self) -> bool:
        return self._in_fstring_flag > 0

    def _in_class_body(self) -> bool:
        """检查是否直接位于类体内部（而非位于函数/方法内部）。"""
        for parent in reversed(self.parent_stack):
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return False
            if isinstance(parent, ast.ClassDef):
                return True
        return False

    def _is_method_definition(self) -> bool:
        """检查当前访问的节点是否是一个直接定义在类体中的方法。

        与 _in_class_body 不同，此方法会跳过栈顶的函数定义节点本身，
        因为 visit 方法在调用访问器前已经将当前函数节点压入 parent_stack。
        """
        skipped_current = False
        for parent in reversed(self.parent_stack):
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not skipped_current:
                    skipped_current = True
                    continue
                return False
            if isinstance(parent, ast.ClassDef):
                return True
        return False

    def _get_enclosing_class(self) -> ast.ClassDef | None:
        """返回当前节点所在的最近类定义节点（如果存在）。"""
        for parent in reversed(self.parent_stack):
            if isinstance(parent, ast.ClassDef):
                return parent
        return None

    def _in_external_method(self) -> bool:
        """检查当前节点是否位于继承外部类的方法定义内部。"""
        if not self._is_method_definition():
            return False
        enclosing = self._get_enclosing_class()
        return enclosing is not None and enclosing.name not in self._internal_class_names

    def _class_inherits_external(self, node: ast.ClassDef) -> bool:
        """检查类是否继承自当前模块之外定义的类。

        如果子类重写的方法名被重命名，而基类方法名未被重命名，
        对基类方法的调用（包括 super().method）会失败。因此这类类
        的方法名需要保留原样。
        """
        for base in node.bases:
            if isinstance(base, ast.Name):
                if base.id not in self._defined_classes:
                    return True
            else:
                # Attribute/Call/Subscript 等基类均视为外部类
                return True
        return False

    def _in_annotation(self) -> bool:
        for parent, child in itertools.pairwise(self.parent_stack):
            if isinstance(parent, (ast.AnnAssign, ast.arg)) and parent.annotation is child:
                return True
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)) and parent.returns is child:
                return True
        return False

    def _in_subscript(self) -> bool:
        for parent in reversed(self.parent_stack):
            if isinstance(parent, ast.Subscript):
                return True
        return False

    def _in_match_pattern(self) -> bool:
        return any(isinstance(parent, ast.pattern) for parent in self.parent_stack)

    def _is_call_target(self) -> bool:
        if len(self.parent_stack) >= 2:
            parent = self.parent_stack[-2]
            if isinstance(parent, ast.Call) and parent.func is self.parent_stack[-1]:
                return True
        return False

    def _parse_expr(self, expr_str: str) -> ast.expr:
        return ast.parse(expr_str, mode="eval").body

    @staticmethod
    def _is_future_import(stmt: ast.stmt) -> bool:
        return isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__"

    @classmethod
    def _module_preamble_end(cls, body: list[ast.stmt]) -> int:
        pos = 0
        if body and isinstance(body[0], ast.Expr) and \
           isinstance(body[0].value, ast.Constant) and \
           isinstance(body[0].value.value, str):
            pos = 1
        while pos < len(body) and cls._is_future_import(body[pos]):
            pos += 1
        return pos

    def _insert_junk_into_body(self, body: list[ast.stmt]) -> None:
        if not self.junk_code or self.junk_count <= 0:
            return
        insert_pos = 0
        if body and isinstance(body[0], ast.Expr) and \
           isinstance(body[0].value, ast.Constant) and \
           isinstance(body[0].value.value, str):
            insert_pos = 1
        for _ in range(self.junk_count):
            junk_stmts = self._generate_junk_code()
            body[insert_pos:insert_pos] = junk_stmts
            self.stats["junk_blocks"] += 1
            insert_pos += len(junk_stmts)
    # ==========================================================
    # 模块 / 函数 / 类访问器
    # ==========================================================

    def visit_Module(self, node: ast.Module) -> ast.Module:
        self._mark_docstring(node)
        self.generic_visit(node)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        self._mark_docstring(node)
        original_name = node.name
        is_recursive = self.control_flatten and self._function_is_recursive(node, original_name)
        inherits_external = False
        if self._is_method_definition():
            enclosing = self._get_enclosing_class()
            inherits_external = enclosing is not None and enclosing.name not in self._internal_class_names
        if self.func_rename and not self._is_special_method(node.name) and not inherits_external:
            if node.name not in self._builtin_attrs_blacklist:
                if node.name in self.name_mapping:
                    node.name = self.name_mapping[node.name]
                elif self._is_method_definition() and node.name in self._user_methods:
                    # 类方法定义与调用统一使用 m 前缀，保持 Attribute 访问一致
                    self.name_mapping[node.name] = self._generate_name("m")
                    node.name = self.name_mapping[node.name]
                elif not self._is_reserved(node.name):
                    node.name = self._mapped_name(node.name, "f")
                self.stats["funcs_renamed"] += 1
        # 继承外部类的方法参数名及其引用均需保留，避免调用处关键字参数不匹配。
        old_external_params = self._external_method_params
        self._external_method_params = set()
        if inherits_external:
            params: set[str] = set()
            for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                params.add(arg.arg)
            if node.args.vararg is not None:
                params.add(node.args.vararg.arg)
            if node.args.kwarg is not None:
                params.add(node.args.kwarg.arg)
            self._external_method_params = params
        self._param_stack.append([])
        try:
            self.generic_visit(node)
        finally:
            self._param_stack.pop()
        self._external_method_params = old_external_params
        if self.control_flatten and not self.cfg_flatten and node.body and not is_recursive:
            node.body = self._flatten_body(node.body)
        self._insert_junk_into_body(node.body)
        if self.dead_code:
            self._inject_function_dead_code(node.body)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        self._mark_docstring(node)
        original_name = node.name
        is_recursive = self.control_flatten and self._function_is_recursive(node, original_name)
        inherits_external = False
        if self._is_method_definition():
            enclosing = self._get_enclosing_class()
            inherits_external = enclosing is not None and enclosing.name not in self._internal_class_names
        if self.func_rename and not self._is_special_method(node.name) and not inherits_external:
            if node.name not in self._builtin_attrs_blacklist:
                if node.name in self.name_mapping:
                    node.name = self.name_mapping[node.name]
                elif self._is_method_definition() and node.name in self._user_methods:
                    self.name_mapping[node.name] = self._generate_name("m")
                    node.name = self.name_mapping[node.name]
                elif not self._is_reserved(node.name):
                    node.name = self._mapped_name(node.name, "a")
                self.stats["funcs_renamed"] += 1
        # 继承外部类的方法参数名及其引用均需保留，避免调用处关键字参数不匹配。
        old_external_params = self._external_method_params
        self._external_method_params = set()
        if inherits_external:
            params: set[str] = set()
            for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                params.add(arg.arg)
            if node.args.vararg is not None:
                params.add(node.args.vararg.arg)
            if node.args.kwarg is not None:
                params.add(node.args.kwarg.arg)
            self._external_method_params = params
        self._param_stack.append([])
        try:
            self.generic_visit(node)
        finally:
            self._param_stack.pop()
        self._external_method_params = old_external_params
        if self.control_flatten and not self.cfg_flatten and node.body and not is_recursive:
            node.body = self._flatten_body(node.body)
        self._insert_junk_into_body(node.body)
        if self.dead_code:
            self._inject_function_dead_code(node.body)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        self._mark_docstring(node)
        original_name = node.name
        inherits_external = self._class_inherits_external(node)
        if self.class_rename and not self._is_reserved(node.name):
            if node.name in self.name_mapping:
                node.name = self.name_mapping[node.name]
            else:
                node.name = self._mapped_name(node.name, "C")
            self.stats["classes_renamed"] += 1
        # 缓存内部/外部类名称，供 visit_FunctionDef 和 visit_Call 判断。
        # 必须在 generic_visit 前完成判断，因为基类引用随后会被 visit_Name 改写。
        if not inherits_external:
            self._internal_class_names.add(original_name)
            if original_name != node.name:
                self._internal_class_names.add(node.name)
        else:
            self._external_class_names.add(original_name)
            if original_name != node.name:
                self._external_class_names.add(node.name)
        # 同时保留原始类名和重命名后的类名，以便子类在混淆前后都能识别为内部类。
        if original_name != node.name:
            self._defined_classes.add(node.name)
        # 对于继承自当前模块外部类的子类，其方法可能重写基类方法，
        # 重命名会导致对基类方法的调用失败，因此需要保留方法名原样。
        if not inherits_external:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not self._is_special_method(item.name) and not self._is_reserved(item.name):
                        self._user_methods.add(item.name)
                    if item.args.kwarg is not None:
                        self._kwargs_methods.add(item.name)
        return self.generic_visit(node)

    def visit_Global(self, node: ast.Global) -> ast.Global:
        if self.var_rename:
            new_names = []
            for name in node.names:
                if not self._is_reserved(name):
                    new_names.append(self._mapped_name(name, "v"))
                else:
                    new_names.append(name)
            node.names = new_names
        return node

    def visit_Nonlocal(self, node: ast.Nonlocal) -> ast.Nonlocal:
        if self.var_rename:
            new_names = []
            for name in node.names:
                if not self._is_reserved(name):
                    new_names.append(self._mapped_name(name, "v"))
                else:
                    new_names.append(name)
            node.names = new_names
        return node

    # ==========================================================
    # Python 3.10+ match 语句支持
    # ==========================================================

    def visit_Match(self, node: ast.Match) -> ast.Match:
        self.generic_visit(node)
        return node

    def visit_match_case(self, node: ast.match_case) -> ast.match_case:
        self.generic_visit(node)
        return node

    def visit_MatchAs(self, node: ast.MatchAs) -> ast.MatchAs:
        if node.name and self.var_rename and not self._is_reserved(node.name):
            node.name = self._mapped_name(node.name, "v")
            self.stats["vars_renamed"] += 1
        self.generic_visit(node)
        return node

    def visit_MatchValue(self, node: ast.MatchValue) -> ast.MatchValue:
        self.generic_visit(node)
        return node

    def visit_MatchSingleton(self, node: ast.MatchSingleton) -> ast.MatchSingleton:
        return node

    def visit_MatchSequence(self, node: ast.MatchSequence) -> ast.MatchSequence:
        self.generic_visit(node)
        return node

    def visit_MatchMapping(self, node: ast.MatchMapping) -> ast.MatchMapping:
        if node.rest and self.var_rename and not self._is_reserved(node.rest):
            node.rest = self._mapped_name(node.rest, "v")
            self.stats["vars_renamed"] += 1
        self.generic_visit(node)
        return node

    def visit_MatchClass(self, node: ast.MatchClass) -> ast.MatchClass:
        self.generic_visit(node)
        return node

    def visit_MatchStar(self, node: ast.MatchStar) -> ast.MatchStar:
        if node.name and self.var_rename and not self._is_reserved(node.name):
            node.name = self._mapped_name(node.name, "v")
            self.stats["vars_renamed"] += 1
        return node

    def visit_MatchOr(self, node: ast.MatchOr) -> ast.MatchOr:
        self.generic_visit(node)
        return node

    # ==========================================================
    # 异常处理器支持
    # ==========================================================

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> ast.ExceptHandler:
        """处理 except Exception as e: 语法"""
        if node.name and self.var_rename and not self._is_reserved(node.name):
            node.name = self._mapped_name(node.name, "e")
            self.stats["vars_renamed"] += 1
        self.generic_visit(node)
        return node

    # ==========================================================
    # Python 3.11+ 异常组支持
    # ==========================================================

    # except 与 except* 的分支都由 visit_ExceptHandler 处理。

    # ==========================================================
    # 名称混淆
    # ==========================================================

    def visit_Name(self, node: ast.Name) -> ast.AST:
        renamed = False
        in_class = self._in_class_body()

        if isinstance(node.ctx, (ast.Store, ast.Load, ast.Del)):
            if node.id in self._external_method_params:
                # 继承外部类的方法参数名保持原样，避免调用处关键字参数不匹配。
                pass
            elif node.id in self.import_aliases:
                pass
            elif node.id in self.name_mapping:
                node.id = self.name_mapping[node.id]
                renamed = True
            elif self.var_rename and in_class and node.id in self._user_class_attrs:
                if not self._is_reserved(node.id) and node.id not in self._builtin_attrs_blacklist:
                    self.name_mapping[node.id] = self._generate_name("c")
                    node.id = self.name_mapping[node.id]
                    renamed = True
            elif self.var_rename and not self._is_reserved(node.id):
                # 若该名称是已知的用户函数且位于黑名单中，则跳过重命名
                # （函数定义本身也不会被重命名，因此需保持一致）
                if (node.id in self._user_funcs and (not self.func_rename or node.id in self._builtin_attrs_blacklist)
                        or node.id in self._defined_classes and not self.class_rename):
                    pass
                else:
                    node.id = self._mapped_name(node.id, "v")
                    renamed = True

            if renamed:
                self.stats["vars_renamed"] += 1
                if self.expr_wrap and isinstance(node.ctx, ast.Load) and not self._is_reserved(node.id):
                    if not self._is_call_target() and not self._in_annotation() and not self._in_fstring():
                        if self._rng.random() < 0.25:
                            self.stats["exprs_wrapped"] += 1
                            wrap_type = self._rng.randint(0, 3)
                            if wrap_type == 0:
                                return ast.Subscript(
                                    value=ast.List(elts=[node], ctx=ast.Load()),
                                    slice=ast.Constant(value=0),
                                    ctx=ast.Load(),
                                )
                            elif wrap_type == 1:
                                return ast.Subscript(
                                    value=ast.Tuple(elts=[node], ctx=ast.Load()),
                                    slice=ast.Constant(value=0),
                                    ctx=ast.Load(),
                                )
                            elif wrap_type == 2:
                                inner = ast.List(elts=[node], ctx=ast.Load())
                                outer = ast.List(elts=[inner], ctx=ast.Load())
                                return ast.Subscript(
                                    value=ast.Subscript(
                                        value=outer,
                                        slice=ast.Constant(value=0),
                                        ctx=ast.Load(),
                                    ),
                                    slice=ast.Constant(value=0),
                                    ctx=ast.Load(),
                                )
                            else:
                                return ast.Call(
                                    func=ast.Lambda(
                                        args=ast.arguments(
                                            posonlyargs=[],
                                            args=[ast.arg(arg="_")],
                                            kwonlyargs=[],
                                            kw_defaults=[],
                                            defaults=[],
                                        ),
                                        body=ast.Name(id="_", ctx=ast.Load()),
                                    ),
                                    args=[node],
                                    keywords=[],
                                )
        return node

    def visit_arg(self, node: ast.arg) -> ast.arg:
        # 继承外部类的方法参数名若被重命名，而调用处关键字参数名未重命名，
        # 会导致关键字调用失败，因此保持原样。
        if self.var_rename and not self._is_reserved(node.arg) and not self._in_external_method():
            node.arg = self._mapped_name(node.arg, "a")
            self.stats["vars_renamed"] += 1
        if self._param_stack:
            self._param_stack[-1].append(node.arg)
        self.generic_visit(node)
        return node

    def visit_Lambda(self, node: ast.Lambda) -> ast.Lambda:
        self._param_stack.append([])
        try:
            self.generic_visit(node)
        finally:
            self._param_stack.pop()
        return node

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        # 先保存 value 的原始变量名，因为 generic_visit 会将其重命名
        original_value_id = node.value.id if isinstance(node.value, ast.Name) else None
        self.generic_visit(node)

        # argparse Namespace 的属性名由 add_argument 的 dest 决定。
        # 当属性访问对象是已识别的 Namespace 变量时，避免重命名该属性。
        if (
            node.attr in self._argparse_attrs
            and original_value_id is not None
            and original_value_id in self._argparse_namespace_vars
        ):
            return node

        # name_mapping 只应作用于 Name 节点，避免变量名污染任意属性访问
        if not self._is_reserved(node.attr) and node.attr not in self._builtin_attrs_blacklist:
            if self.func_rename and node.attr in self._user_methods:
                # 类方法定义已统一使用 m 前缀，调用处同步
                if node.attr not in self.name_mapping:
                    self.name_mapping[node.attr] = self._generate_name("m")
                node.attr = self.name_mapping[node.attr]
            elif node.attr in self._user_class_attrs and (
                node.attr in self.name_mapping or self.var_rename and node.attr not in self._defined_classes
            ):
                if node.attr not in self.name_mapping:
                    self.name_mapping[node.attr] = self._generate_name("c")
                node.attr = self.name_mapping[node.attr]

        if self.dynamic_attrs and isinstance(node.ctx, ast.Load):
            if id(node) not in self._processed_attrs:
                if not self._is_special_method(node.attr) and \
                   not self._is_reserved(node.attr) and \
                   node.attr not in self._builtin_attrs_blacklist:
                    if self._rng.random() < 0.4:
                        attr_name = node.attr
                        if self.string_encode:
                            try:
                                encoded_name = self._choose_string_encoder(attr_name)(attr_name)
                            except Exception:
                                encoded_name = ast.Constant(value=attr_name)
                        else:
                            encoded_name = ast.Constant(value=attr_name)
                        self.stats["attrs_dynamic"] += 1
                        self._processed_attrs.add(id(node))
                        new_node = ast.Call(
                            func=ast.Name(id="getattr", ctx=ast.Load()),
                            args=[node.value, encoded_name],
                            keywords=[],
                        )
                        return new_node
        return node

    def visit_Call(self, node: ast.Call) -> ast.Call:
        should_rename_kwargs = False
        allowed_kwargs: set[str] | None = None
        callee_params: set[str] | None = None
        has_starstar_kwargs = any(kw.arg is None for kw in node.keywords)
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
            if func_name in self._external_class_names:
                # 继承外部类的类，其 __init__ 参数名被保留，关键字参数名也需保留
                pass
            elif func_name in self._defined_classes:
                # 类实例化：关键字对应 __init__/__new__ 的参数
                callee_params = (self._func_params.get("__init__", set())
                                 | self._func_params.get("__new__", set()))
            elif func_name in self._user_funcs or func_name in self.name_mapping:
                callee_params = self._func_params.get(func_name, set())
            if callee_params:
                should_rename_kwargs = True
                allowed_kwargs = callee_params
        elif isinstance(node.func, ast.Attribute):
            method_name = node.func.attr
            if method_name in self._user_methods and method_name not in self._builtin_attrs_blacklist:
                callee_params = self._func_params.get(method_name, set())
                if callee_params:
                    should_rename_kwargs = True
                    allowed_kwargs = callee_params

        # 预处理 **kwargs 字典：将字面量键重命名为与已重命名参数一致
        if has_starstar_kwargs and (isinstance(node.func, ast.Name) and
            (node.func.id in self._user_funcs or node.func.id in self.name_mapping)):
            for kw in node.keywords:
                if kw.arg is None and isinstance(kw.value, ast.Dict):
                    new_keys = []
                    for key_node in kw.value.keys:
                        if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                            key_str = key_node.value
                            if key_str in self.name_mapping:
                                new_keys.append(ast.Constant(value=self.name_mapping[key_str]))
                            else:
                                new_keys.append(key_node)
                        else:
                            new_keys.append(key_node)
                    kw.value.keys = new_keys

        self._rename_kwargs_stack.append((should_rename_kwargs, allowed_kwargs))
        self.generic_visit(node)
        self._rename_kwargs_stack.pop()
        return node

    def visit_Import(self, node: ast.Import) -> ast.Import:
        for alias in node.names:
            if alias.asname:
                if self.var_rename and not self._is_reserved(alias.asname):
                    alias.asname = self._mapped_name(alias.asname, "i")
                    self.stats["vars_renamed"] += 1
            else:
                base_name = alias.name.split(".")[0]
                self.reserved.add(base_name)
                if self.import_hide:
                    self.import_aliases[base_name] = base_name
        return node

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.ImportFrom:
        for alias in node.names:
            if alias.asname:
                if self.var_rename and not self._is_reserved(alias.asname):
                    alias.asname = self._mapped_name(alias.asname, "i")
                    self.stats["vars_renamed"] += 1
            else:
                if alias.name != "*":
                    self.reserved.add(alias.name)
                    if self.import_hide:
                        self.import_aliases[alias.name] = alias.name
        return node

    def visit_keyword(self, node: ast.keyword) -> ast.keyword:
        if node.arg and self.var_rename and not self._is_reserved(node.arg):
            should_rename = False
            allowed_kwargs: set[str] | None = None
            if self._rename_kwargs_stack:
                should_rename, allowed_kwargs = self._rename_kwargs_stack[-1]
            if should_rename and (allowed_kwargs is None or node.arg in allowed_kwargs):
                node.arg = self._mapped_name(node.arg, "k")
                self.stats["vars_renamed"] += 1
        self.generic_visit(node)
        return node

    # ==========================================================
    # f-string 混淆
    # ==========================================================

    def visit_JoinedStr(self, node: ast.JoinedStr) -> ast.AST:
        self._in_fstring_flag += 1
        try:
            self.generic_visit(node)
            if (self._in_fstring_flag > 1 or not self.fstring_obfuscate
                or self._rng.random() < 0.5):
                return node

            parts: list[ast.expr] = []
            converted = False
            for part in node.values:
                if isinstance(part, ast.Constant):
                    text = part.value
                    parts.append(self._choose_string_encoder(text)(text)
                                 if self.string_encode and text else part)
                elif part.conversion == -1 and part.format_spec is None:
                    # Format each field before evaluating the next field.
                    parts.append(ast.Call(
                        func=ast.Attribute(value=ast.Constant(value="{0}"), attr="format", ctx=ast.Load()),
                        args=[part.value], keywords=[],
                    ))
                    converted = True
                else:
                    parts.append(ast.JoinedStr(values=[part]))

            if not converted:
                return node
            self.stats["fstrings_obfuscated"] += 1
            return ast.copy_location(ast.Call(
                func=ast.Attribute(value=ast.Constant(value=""), attr="join", ctx=ast.Load()),
                args=[ast.Tuple(elts=parts, ctx=ast.Load())], keywords=[],
            ), node)
        finally:
            self._in_fstring_flag -= 1

    # ==========================================================
    # 控制流扁平化
    # ==========================================================

    def _function_is_recursive(self, node: ast.FunctionDef | ast.AsyncFunctionDef, func_name: str) -> bool:
        for child in ast.iter_child_nodes(node):
            for sub in ast.walk(child):
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(sub, ast.Call):
                    if isinstance(sub.func, ast.Name) and sub.func.id == func_name:
                        return True
                    if isinstance(sub.func, ast.Attribute):
                        if isinstance(sub.func.value, ast.Name) and sub.func.value.id == "self":
                            if sub.func.attr == func_name:
                                return True
        return False

    def _body_contains_early_exit(self, stmts: list[ast.stmt]) -> bool:
        for stmt in stmts:
            if isinstance(stmt, (ast.Return, ast.Yield, ast.YieldFrom, ast.Raise,
                                 ast.Break, ast.Continue)):
                return True
            if isinstance(stmt, ast.If):
                if self._body_contains_early_exit(stmt.body):
                    return True
                if self._body_contains_early_exit(stmt.orelse):
                    return True
            if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                if self._body_contains_early_exit(stmt.body):
                    return True
                if self._body_contains_early_exit(stmt.orelse):
                    return True
            if isinstance(stmt, (ast.With, ast.AsyncWith, ast.Try, ast.TryStar)):
                if hasattr(stmt, 'body') and self._body_contains_early_exit(stmt.body):
                    return True
                if hasattr(stmt, 'finalbody') and self._body_contains_early_exit(stmt.finalbody):
                    return True
                if hasattr(stmt, 'handlers'):
                    for handler in stmt.handlers:
                        if self._body_contains_early_exit(handler.body):
                            return True
            if isinstance(stmt, ast.Match):
                for case in stmt.cases:
                    if self._body_contains_early_exit(case.body):
                        return True
        return False

    def _flatten_body(self, body: list[ast.stmt]) -> list[ast.stmt]:
        if self.randomized_flatten:
            return self._flatten_randomized_body(body)
        if len(body) < 3:
            return body
        if self._body_contains_early_exit(body):
            return body
        for stmt in body:
            if isinstance(stmt, (ast.Try, ast.With, ast.AsyncWith,
                                 ast.For, ast.AsyncFor, ast.While)):
                return body
            if isinstance(stmt, ast.TryStar):
                return body
            if isinstance(stmt, ast.Match):
                return body

        state_var = self._generate_name("s")
        states = self._rng.sample(range(1, 1 << 30), len(body))
        while_node = self._build_flatten_while(body, state_var, states)
        init_stmt = ast.Assign(
            targets=[ast.Name(id=state_var, ctx=ast.Store())],
            value=ast.Constant(value=states[0]),
        )
        self.stats["flattened_blocks"] += 1
        return [init_stmt, while_node]

    def _flatten_randomized_body(self, body: list[ast.stmt]) -> list[ast.stmt]:
        start = self._module_preamble_end(body)
        end = len(body) - int(isinstance(body[-1], ast.Return))
        steps = body[start:end]
        if len(steps) < (2 if end < len(body) else 3):
            return body

        unsupported = (
            ast.Return, ast.Raise, ast.Break, ast.Continue, ast.Yield, ast.YieldFrom,
            ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.TryStar,
            ast.Match, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Global, ast.Nonlocal,
        )
        for stmt in steps + body[end:]:
            # 最后一条直接 return 保留在派发循环之外，其表达式仍需检查 yield。
            root = stmt.value if stmt is body[-1] and isinstance(stmt, ast.Return) else stmt
            if root is not None and any(isinstance(node, unsupported) for node in ast.walk(root)):
                return body

        state_var = self._generate_name("s")
        states = self._rng.sample(range(1, 1 << 30), len(steps))

        def assign_state(value: int) -> ast.Assign:
            return ast.Assign(
                targets=[ast.Name(id=state_var, ctx=ast.Store())],
                value=ast.Constant(value=value),
            )

        transitions = list(zip(steps, states, states[1:] + [0], strict=True))
        self._rng.shuffle(transitions)
        if transitions[0][1] == states[0]:
            transitions[0], transitions[-1] = transitions[-1], transitions[0]
        cases = [
            ast.match_case(
                pattern=ast.MatchValue(value=ast.Constant(value=state)),
                body=[stmt, assign_state(next_state)],
                guard=None,
            )
            for stmt, state, next_state in transitions
        ]
        cases.append(ast.match_case(
            pattern=ast.MatchAs(pattern=None, name=None),
            guard=None,
            body=[ast.Raise(
                exc=ast.Call(func=ast.Name(id="RuntimeError", ctx=ast.Load()),
                             args=[ast.Constant(value="Invalid control flow state")], keywords=[]),
                cause=None,
            )],
        ))
        dispatch = ast.Match(subject=ast.Name(id=state_var, ctx=ast.Load()), cases=cases)
        loop = ast.While(test=ast.Name(id=state_var, ctx=ast.Load()), body=[dispatch], orelse=[])
        self.stats["flattened_blocks"] += 1
        return [*body[:start], assign_state(states[0]), loop, *body[end:]]

    def _build_flatten_while(self, body: list[ast.stmt], state_var: str,
                             states: list[int]) -> ast.While:
        n = len(body)
        order = list(range(n))
        self._rng.shuffle(order)
        if_cases: list[ast.stmt] = []
        for i in order:
            stmt = body[i]
            next_state = states[i + 1] if i + 1 < n else 0
            case_body = [
                stmt,
                ast.Assign(
                    targets=[ast.Name(id=state_var, ctx=ast.Store())],
                    value=ast.Constant(value=next_state),
                ),
            ]
            if_cases.append(
                ast.If(
                    test=ast.Compare(
                        left=ast.Name(id=state_var, ctx=ast.Load()),
                        ops=[ast.Eq()],
                        comparators=[ast.Constant(value=states[i])],
                    ),
                    body=case_body,
                    orelse=[],
                )
            )
        for i in range(len(if_cases) - 1, 0, -1):
            if_cases[i - 1].orelse = [if_cases[i]]
        return ast.While(
            test=ast.Compare(
                left=ast.Name(id=state_var, ctx=ast.Load()),
                ops=[ast.NotEq()],
                comparators=[ast.Constant(value=0)],
            ),
            body=[if_cases[0]] if if_cases else [ast.Pass()],
            orelse=[],
        )

    # ==========================================================
    # 隐藏 import
    # ==========================================================

    def _transform_imports(self, tree: ast.Module) -> ast.Module:
        new_body: list[ast.stmt] = []
        for stmt in tree.body:
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    new_body.append(self._make_hidden_import_module(alias.name, alias.asname))
                    self.stats["hidden_imports"] += 1
            elif (isinstance(stmt, ast.ImportFrom) and not self._is_future_import(stmt)
                  and stmt.level == 0 and len(stmt.names) == 1 and stmt.names[0].name != "*"):
                alias = stmt.names[0]
                new_body.append(self._make_hidden_import_from(stmt.module or "", alias.name, alias.asname or alias.name))
                self.stats["hidden_imports"] += 1
            else:
                new_body.append(stmt)
        tree.body = new_body
        return tree

    def _make_hidden_import_module(self, module_name: str, asname: str | None) -> ast.Assign:
        parts = module_name.split(".")
        target_name = asname if asname else parts[0]
        if len(parts) == 1 and asname is None:
            call: ast.expr = ast.Call(
                func=ast.Name(id="__import__", ctx=ast.Load()),
                args=[ast.Constant(value=module_name)],
                keywords=[],
            )
        elif asname is not None:
            if len(parts) == 1:
                # import X as Z: Z 指向顶层模块 X
                call = ast.Call(
                    func=ast.Name(id="__import__", ctx=ast.Load()),
                    args=[ast.Constant(value=module_name)],
                    keywords=[],
                )
            else:
                # import X.Y as Z: Z 指向子模块 X.Y
                first_sub = parts[1]
                call = ast.Call(
                    func=ast.Name(id="__import__", ctx=ast.Load()),
                    args=[ast.Constant(value=module_name)],
                    keywords=[
                        ast.keyword(
                            arg="fromlist",
                            value=ast.List(elts=[ast.Constant(value=first_sub)], ctx=ast.Load()),
                        ),
                    ],
                )
        else:
            # import X.Y: 顶层名 X 指向顶层包
            call = ast.Call(
                func=ast.Name(id="__import__", ctx=ast.Load()),
                args=[ast.Constant(value=module_name)],
                keywords=[],
            )
        return ast.Assign(
            targets=[ast.Name(id=target_name, ctx=ast.Store())],
            value=call,
        )

    def _make_hidden_import_from(
        self, module: str, name: str, asname: str
    ) -> ast.Assign:
        """将 'from module import name as asname' 转换为隐藏导入赋值。

        统一使用 getattr(__import__(module or name, fromlist=[name]), name)，
        避免在混淆阶段真实执行导入（可能触发副作用或依赖缺失）。
        """
        import_module = module if module else name
        value: ast.expr = ast.Call(
            func=ast.Name(id="getattr", ctx=ast.Load()),
            args=[
                ast.Call(
                    func=ast.Name(id="__import__", ctx=ast.Load()),
                    args=[ast.Constant(value=import_module)],
                    keywords=[
                        ast.keyword(
                            arg="fromlist",
                            value=ast.List(
                                elts=[ast.Constant(value=name)], ctx=ast.Load()
                            ),
                        ),
                    ],
                ),
                ast.Constant(value=name),
            ],
            keywords=[],
        )
        return ast.Assign(
            targets=[ast.Name(id=asname, ctx=ast.Store())],
            value=value,
        )

    # ==========================================================
    # 字符串编码（11种方法 + 多轮编码）
    # ==========================================================

    def _stream_cipher(self, data: bytes) -> tuple[str, str, int]:
        """随机 16 字节密钥 + SHAKE-256 密钥流加密，返回 (密文 hex, 密钥 hex, 明文长度)。"""
        key = bytes(self._rng.randrange(256) for _ in range(16))
        stream = hashlib.shake_256(key).digest(len(data))
        cipher = bytes(a ^ b for a, b in zip(data, stream))
        if len(cipher) != len(data):
            raise ObfuscationError("SHAKE-256 密钥流长度不匹配")
        return cipher.hex(), key.hex(), len(data)

    def _stream_bytes_expr(self, payload_expr: str, key_hex: str, length: int) -> str:
        """生成“载荷 XOR SHAKE-256 密钥流 -> bytes”的解密表达式。"""
        return (
            f"bytes(a ^ b for a, b in zip({payload_expr}, "
            f"__import__('hashlib').shake_256(bytes.fromhex({key_hex!r})).digest({length})))"
        )

    def _encode_xor_base64(self, s: str) -> ast.expr:
        cipher_hex, key_hex, length = self._stream_cipher(s.encode("utf-8"))
        b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
        payload = f"__import__('base64').b64decode({b64!r})"
        code = self._stream_bytes_expr(payload, key_hex, length) + ".decode()"
        return self._parse_expr(code)

    def _encode_zlib_base64(self, s: str) -> ast.expr:
        cipher_hex, key_hex, length = self._stream_cipher(zlib.compress(s.encode("utf-8")))
        b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
        payload = f"__import__('base64').b64decode({b64!r})"
        code = (
            f"__import__('zlib').decompress("
            f"{self._stream_bytes_expr(payload, key_hex, length)}"
            f").decode()"
        )
        return self._parse_expr(code)

    def _encode_hex_xor(self, s: str) -> ast.expr:
        cipher_hex, key_hex, length = self._stream_cipher(s.encode("utf-8"))
        code = self._stream_bytes_expr(f"bytes.fromhex({cipher_hex!r})", key_hex, length) + ".decode()"
        return self._parse_expr(code)

    def _encode_split(self, s: str) -> ast.expr:
        if len(s) < 3:
            return self._encode_xor_base64(s)
        n_chunks = min(self._rng.randint(2, 4), len(s))
        chunk_size = len(s) // n_chunks
        chunks = []
        start = 0
        for i in range(n_chunks):
            if i == n_chunks - 1:
                chunks.append(s[start:])
            else:
                min_end = start + 1
                max_end = len(s) - (n_chunks - i - 1)
                end = start + chunk_size + self._rng.randint(-1, 1)
                end = max(min_end, min(end, max_end))
                chunks.append(s[start:end])
                start = end
        encoded_parts = []
        for chunk in chunks:
            cipher_hex, key_hex, length = self._stream_cipher(chunk.encode("utf-8"))
            b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
            payload = f"__import__('base64').b64decode({b64!r})"
            encoded_parts.append(self._stream_bytes_expr(payload, key_hex, length) + ".decode()")
        code = "''.join([" + ", ".join(encoded_parts) + "])"
        return self._parse_expr(code)

    def _encode_reverse(self, s: str) -> ast.expr:
        cipher_hex, key_hex, length = self._stream_cipher(s[::-1].encode("utf-8"))
        b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
        payload = f"__import__('base64').b64decode({b64!r})"
        code = self._stream_bytes_expr(payload, key_hex, length) + ".decode()[::-1]"
        return self._parse_expr(code)

    def _encode_shuffle(self, s: str) -> ast.expr:
        if len(s) < 3:
            return self._encode_xor_base64(s)
        indices = list(range(len(s)))
        self._rng.shuffle(indices)
        shuffled = "".join(s[i] for i in indices)
        cipher_hex, key_hex, length = self._stream_cipher(shuffled.encode("utf-8"))
        b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
        inverse = [0] * len(indices)
        for shuffled_pos, orig_pos in enumerate(indices):
            inverse[orig_pos] = shuffled_pos
        order_code = ",".join(str(x) for x in inverse)
        payload = f"__import__('base64').b64decode({b64!r})"
        code = (
            f"(lambda t: ''.join(t[i] for i in [{order_code}]))("
            f"{self._stream_bytes_expr(payload, key_hex, length)}.decode())"
        )
        return self._parse_expr(code)

    def _encode_multi_layer(self, s: str) -> ast.expr:
        data = s.encode("utf-8")
        c1_hex, k1_hex, n1 = self._stream_cipher(data)
        c3_hex, k2_hex, n2 = self._stream_cipher(bytes.fromhex(c1_hex)[::-1])
        b64 = base64.b64encode(bytes.fromhex(c3_hex)).decode()
        payload = f"__import__('base64').b64decode({b64!r})"
        inner = self._stream_bytes_expr(payload, k2_hex, n2)
        code = self._stream_bytes_expr(f"({inner})[::-1]", k1_hex, n1) + ".decode()"
        return self._parse_expr(code)

    def _encode_rot13_base64(self, s: str) -> ast.expr:
        import codecs
        rot13 = codecs.encode(s, 'rot_13')
        cipher_hex, key_hex, length = self._stream_cipher(rot13.encode("utf-8"))
        b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
        payload = f"__import__('base64').b64decode({b64!r})"
        decoded = self._stream_bytes_expr(payload, key_hex, length) + ".decode()"
        code = f"__import__('codecs').decode({decoded}, 'rot_13')"
        return self._parse_expr(code)

    def _encode_hash_verify(self, s: str) -> ast.expr:
        data = s.encode("utf-8")
        cipher_hex, key_hex, length = self._stream_cipher(data)
        b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
        hash_prefix = hashlib.sha256(data).hexdigest()[:8]
        payload = f"__import__('base64').b64decode({b64!r})"
        decoded = self._stream_bytes_expr(payload, key_hex, length) + ".decode()"
        code = (
            f"(lambda d,h: d if "
            f"__import__('hashlib').sha256(d.encode()).hexdigest()[:8]==h "
            f"else (_ for _ in ()).throw(ValueError('integrity check failed')))("
            f"{decoded}, {hash_prefix!r})"
        )
        return self._parse_expr(code)

    def _encode_zlib_xor(self, s: str) -> ast.expr:
        cipher_hex, key_hex, length = self._stream_cipher(zlib.compress(s.encode("utf-8")))
        b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
        payload = f"__import__('base64').b64decode({b64!r})"
        code = (
            f"__import__('zlib').decompress("
            f"{self._stream_bytes_expr(payload, key_hex, length)}"
            f").decode()"
        )
        return self._parse_expr(code)

    def _encode_hex(self, s: str) -> ast.expr:
        cipher_hex, key_hex, length = self._stream_cipher(s.encode("utf-8"))
        code = self._stream_bytes_expr(f"bytes.fromhex({cipher_hex!r})", key_hex, length) + ".decode()"
        return self._parse_expr(code)

    def _choose_string_encoder(self, s: str):
        available = list(self.string_methods)
        if len(s) < 10 and "zlib-base64" in available:
            available.remove("zlib-base64")
        if len(s) < 10 and "zlib-xor" in available:
            available.remove("zlib-xor")
        if len(s) < 3 and "split-encode" in available:
            available.remove("split-encode")
        if len(s) < 3 and "shuffle" in available:
            available.remove("shuffle")
        if len(s) < 5 and "rot13-base64" in available:
            available.remove("rot13-base64")
        if len(s) < 8 and "hash-verify" in available:
            available.remove("hash-verify")
        if not available:
            available = ["xor-base64"]
        method = self._rng.choice(available)
        encoders = {
            "xor-base64": self._encode_xor_base64,
            "zlib-base64": self._encode_zlib_base64,
            "hex-encode": self._encode_hex,
            "hex-xor": self._encode_hex_xor,
            "split-encode": self._encode_split,
            "reverse": self._encode_reverse,
            "shuffle": self._encode_shuffle,
            "multi-layer": self._encode_multi_layer,
            "rot13-base64": self._encode_rot13_base64,
            "hash-verify": self._encode_hash_verify,
            "zlib-xor": self._encode_zlib_xor,
        }
        return encoders.get(method, self._encode_xor_base64)

    def _apply_multi_round_encoding(self, s: str) -> ast.expr:
        """多轮编码：链式组合多个可嵌套解码方法。"""
        if not self.string_multi_round or len(s) < 5:
            return self._choose_string_encoder(s)(s)

        chainable = {"xor-base64", "hex-xor", "zlib-base64", "zlib-xor",
                     "rot13-base64", "reverse"}
        available = [m for m in self.string_methods if m in chainable]
        if len(available) < 2:
            return self._choose_string_encoder(s)(s)

        self._rng.shuffle(available)
        num_rounds = self._rng.randint(2, min(3, len(available)))
        chain = available[:num_rounds]

        try:
            self.stats["multi_round_strings"] += 1
            return self._build_chain_expr(s, chain)
        except Exception:
            return self._choose_string_encoder(s)(s)

    def _encode_round(self, s: str, method: str) -> tuple[str, str]:
        """返回 (加密数据字符串, 解码模板)，模板中用 {data} 占位输入。"""
        raw = s.encode("utf-8")
        if method == "xor-base64":
            cipher_hex, key_hex, length = self._stream_cipher(raw)
            data = base64.b64encode(bytes.fromhex(cipher_hex)).decode("ascii")
            template = self._stream_bytes_expr(
                "__import__('base64').b64decode({data})", key_hex, length
            ) + ".decode()"
            return data, template
        if method == "hex-xor":
            cipher_hex, key_hex, length = self._stream_cipher(raw)
            return cipher_hex, self._stream_bytes_expr(
                "bytes.fromhex({data})", key_hex, length
            ) + ".decode()"
        if method == "zlib-base64":
            cipher_hex, key_hex, length = self._stream_cipher(zlib.compress(raw))
            data = base64.b64encode(bytes.fromhex(cipher_hex)).decode("ascii")
            template = "__import__('zlib').decompress(" + self._stream_bytes_expr(
                "__import__('base64').b64decode({data})", key_hex, length
            ) + ").decode()"
            return data, template
        if method == "zlib-xor":
            cipher_hex, key_hex, length = self._stream_cipher(zlib.compress(raw))
            data = base64.b64encode(bytes.fromhex(cipher_hex)).decode("ascii")
            template = "__import__('zlib').decompress(" + self._stream_bytes_expr(
                "__import__('base64').b64decode({data})", key_hex, length
            ) + ").decode()"
            return data, template
        if method == "rot13-base64":
            rot13 = codecs.encode(s, "rot_13").encode("utf-8")
            cipher_hex, key_hex, length = self._stream_cipher(rot13)
            data = base64.b64encode(bytes.fromhex(cipher_hex)).decode("ascii")
            template = "__import__('codecs').decode(" + self._stream_bytes_expr(
                "__import__('base64').b64decode({data})", key_hex, length
            ) + ".decode(), 'rot_13')"
            return data, template
        if method == "reverse":
            cipher_hex, key_hex, length = self._stream_cipher(s[::-1].encode("utf-8"))
            data = base64.b64encode(bytes.fromhex(cipher_hex)).decode("ascii")
            template = self._stream_bytes_expr(
                "__import__('base64').b64decode({data})", key_hex, length
            ) + ".decode()[::-1]"
            return data, template
        raise ValueError(f"unsupported chain method: {method}")

    def _build_chain_expr(self, s: str, chain: list[str]) -> ast.expr:
        """把 chain 中各方法串起来：decoder_0(decoder_1(...(data_n)...))。"""
        data = s
        templates = []
        for method in chain:
            data, template = self._encode_round(data, method)
            templates.append(template)

        code = "{data}"
        for template in reversed(templates):
            code = template.replace("{data}", code)

        code = code.replace("{data}", repr(data))
        return self._parse_expr(code)

    # ==========================================================
    # 数字混淆（10种方法）
    # ==========================================================

    def _obfuscate_int(self, val: int, method: int) -> ast.AST:
        if val == 0:
            return self._obfuscate_zero()
        if val < 0:
            return self._obfuscate_negative(val)
        m = method % 10
        if m == 0:
            return self._int_xor(val)
        elif m == 1:
            return self._int_shift(val)
        elif m == 2:
            return self._int_add_sub(val)
        elif m == 3:
            return self._int_mul_div(val)
        elif m == 4:
            return self._int_len_list(val)
        elif m == 5:
            return self._int_bitwise_combo(val)
        elif m == 6:
            return self._int_split(val)
        elif m == 7:
            return self._int_nested_lambda(val)
        elif m == 8:
            return self._int_len_range(val)
        else:
            return self._int_pow_root(val)

    def _obfuscate_zero(self) -> ast.AST:
        method = self._rng.randint(0, 6)
        if method == 0:
            return ast.BinOp(left=ast.Constant(value=1), op=ast.Sub(), right=ast.Constant(value=1))
        elif method == 1:
            return ast.BinOp(left=ast.Constant(value=42), op=ast.BitXor(), right=ast.Constant(value=42))
        elif method == 2:
            return ast.Call(
                func=ast.Name(id="len", ctx=ast.Load()),
                args=[ast.List(elts=[], ctx=ast.Load())],
                keywords=[],
            )
        elif method == 3:
            return ast.BinOp(
                left=ast.Constant(value=self._rng.randint(1, 100)),
                op=ast.Mult(),
                right=ast.Constant(value=0),
            )
        elif method == 4:
            return ast.Call(
                func=ast.Name(id="int", ctx=ast.Load()),
                args=[ast.Constant(value=False)],
                keywords=[],
            )
        elif method == 5:
            return ast.Call(
                func=ast.Name(id="int", ctx=ast.Load()),
                args=[ast.Constant(value=0.0)],
                keywords=[],
            )
        else:
            return ast.Call(
                func=ast.Name(id="len", ctx=ast.Load()),
                args=[ast.Call(
                    func=ast.Name(id="range", ctx=ast.Load()),
                    args=[ast.Constant(value=0)],
                    keywords=[],
                )],
                keywords=[],
            )

    def _obfuscate_negative(self, val: int) -> ast.AST:
        abs_val = abs(val)
        inner = self._obfuscate_int(abs_val, self._rng.randint(0, 9))
        return ast.UnaryOp(op=ast.USub(), operand=inner)

    def _int_xor(self, val: int) -> ast.AST:
        a = self._rng.randint(max(1, abs(val) * 2), abs(val) * 10 + 100)
        b = a ^ val
        return ast.BinOp(left=ast.Constant(value=a), op=ast.BitXor(), right=ast.Constant(value=b))

    def _int_shift(self, val: int) -> ast.AST:
        n = self._rng.randint(1, 4)
        return ast.BinOp(
            left=ast.BinOp(left=ast.Constant(value=val), op=ast.LShift(), right=ast.Constant(value=n)),
            op=ast.RShift(),
            right=ast.Constant(value=n),
        )

    def _int_add_sub(self, val: int) -> ast.AST:
        a = self._rng.randint(1, abs(val) * 10 + 50)
        b = val - a
        return ast.BinOp(left=ast.Constant(value=a), op=ast.Add(), right=ast.Constant(value=b))

    def _int_mul_div(self, val: int) -> ast.AST:
        n = self._rng.randint(2, 7)
        r = self._rng.randint(0, n - 1)
        return ast.BinOp(
            left=ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=val), op=ast.Mult(), right=ast.Constant(value=n)),
                op=ast.Add(),
                right=ast.Constant(value=r),
            ),
            op=ast.FloorDiv(),
            right=ast.Constant(value=n),
        )

    def _int_len_list(self, val: int) -> ast.AST:
        if val > 50:
            return self._int_add_sub(val)
        elts = [ast.Constant(value=None)] * val
        return ast.Call(
            func=ast.Name(id="len", ctx=ast.Load()),
            args=[ast.List(elts=elts, ctx=ast.Load())],
            keywords=[],
        )

    def _int_bitwise_combo(self, val: int) -> ast.AST:
        if val == 0:
            return self._obfuscate_zero()
        bits = []
        v = val
        bit_pos = 0
        while v:
            if v & 1:
                bits.append(bit_pos)
            v >>= 1
            bit_pos += 1
        a = 0
        b = 0
        for bit in bits:
            choice = self._rng.randint(0, 2)
            if choice == 0:
                a |= (1 << bit)
            elif choice == 1:
                b |= (1 << bit)
            else:
                a |= (1 << bit)
                b |= (1 << bit)
        c2 = self._rng.randint(1, 200)
        return ast.BinOp(
            left=ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=a), op=ast.BitOr(), right=ast.Constant(value=b)),
                op=ast.Add(),
                right=ast.Constant(value=c2),
            ),
            op=ast.Sub(),
            right=ast.Constant(value=c2),
        )

    def _int_split(self, val: int) -> ast.AST:
        n = self._rng.randint(2, 9)
        a = val // n
        b = val % n
        return ast.BinOp(
            left=ast.BinOp(left=ast.Constant(value=a), op=ast.Mult(), right=ast.Constant(value=n)),
            op=ast.Add(),
            right=ast.Constant(value=b),
        )

    def _int_nested_lambda(self, val: int) -> ast.AST:
        a = self._rng.randint(1, val if val > 0 else 1)
        b = val - a
        return ast.Call(
            func=ast.Lambda(
                args=ast.arguments(
                    posonlyargs=[],
                    args=[ast.arg(arg="x"), ast.arg(arg="y")],
                    kwonlyargs=[],
                    kw_defaults=[],
                    defaults=[],
                ),
                body=ast.BinOp(
                    left=ast.Name(id="x", ctx=ast.Load()),
                    op=ast.Add(),
                    right=ast.Name(id="y", ctx=ast.Load()),
                ),
            ),
            args=[ast.Constant(value=a), ast.Constant(value=b)],
            keywords=[],
        )

    def _int_len_range(self, val: int) -> ast.AST:
        if val > 20:
            return self._int_add_sub(val)
        return ast.Call(
            func=ast.Name(id="len", ctx=ast.Load()),
            args=[ast.Call(
                func=ast.Name(id="range", ctx=ast.Load()),
                args=[ast.Constant(value=val)],
                keywords=[],
            )],
            keywords=[],
        )

    def _int_pow_root(self, val: int) -> ast.AST:
        if val <= 1:
            return ast.Constant(value=val)
        for exp in range(2, 6):
            lo, hi = 1, 1 << ((val.bit_length() + exp - 1) // exp)
            while lo <= hi:
                mid = (lo + hi) // 2
                power = mid ** exp
                if power == val:
                    return ast.Call(
                        func=ast.Name(id="int", ctx=ast.Load()),
                        args=[ast.BinOp(
                            left=ast.Constant(value=mid),
                            op=ast.Pow(),
                            right=ast.Constant(value=exp),
                        )],
                        keywords=[],
                    )
                elif power < val:
                    lo = mid + 1
                else:
                    hi = mid - 1
        return self._int_add_sub(val)

    # ==========================================================
    # 浮点数混淆
    # ==========================================================

    def _obfuscate_float(self, val: float) -> ast.AST:
        if math.isnan(val):
            return self._parse_expr("float('nan')")
        if math.isinf(val):
            if val > 0:
                return self._parse_expr("float('inf')")
            else:
                return self._parse_expr("float('-inf')")
        if val == 0.0:
            return self._obfuscate_float_zero()

        method = self._rng.randint(0, 4)
        if method == 0:
            return self._float_hex(val)
        elif method == 1:
            return self._float_mul_div(val)
        elif method == 2:
            return self._float_int_div(val)
        elif method == 3:
            return self._float_struct(val)
        else:
            return self._float_math(val)

    def _obfuscate_float_zero(self) -> ast.AST:
        method = self._rng.randint(0, 2)
        if method == 0:
            return self._parse_expr("0.0")
        elif method == 1:
            n = self._rng.randint(1, 100)
            return self._parse_expr(f"float({n} - {n})")
        else:
            return self._parse_expr("float(0)")

    def _float_add_sub(self, val: float) -> ast.AST:
        # 使用 float.fromhex 保留精确的位模式
        return self._float_hex(val)

    def _float_mul_div(self, val: float) -> ast.AST:
        # 使用 struct 保留精确的位模式
        return self._float_struct(val)

    def _float_hex(self, val: float) -> ast.AST:
        """使用 float.fromhex 精确重建浮点数"""
        hex_val = val.hex()
        return self._parse_expr(f"float.fromhex({repr(hex_val)})")

    def _float_int_div(self, val: float) -> ast.AST:
        if val == int(val):
            return self._parse_expr(f"float({int(val)})")
        return self._float_add_sub(val)

    def _float_struct(self, val: float) -> ast.AST:
        packed = struct.pack('>d', val)
        hex_str = packed.hex()
        return self._parse_expr(
            f"__import__('struct').unpack('>d', bytes.fromhex({repr(hex_str)}))[0]"
        )

    def _float_math(self, val: float) -> ast.AST:
        if val > 0 and val == round(val, 6):
            sqrt_val = round(math.sqrt(val), 10)
            if sqrt_val > 0 and sqrt_val ** 2 == val:
                return self._parse_expr(f"({sqrt_val} ** 2)")
        return self._float_add_sub(val)

    # ==========================================================
    # 容器常量混淆
    # ==========================================================

    # ==========================================================
    # bytes 常量混淆
    # ==========================================================

    def _obfuscate_bytes(self, val: bytes) -> ast.AST:
        cipher_hex, key_hex, length = self._stream_cipher(val)
        b64 = base64.b64encode(bytes.fromhex(cipher_hex)).decode()
        payload = f"__import__('base64').b64decode({b64!r})"
        return self._parse_expr(self._stream_bytes_expr(payload, key_hex, length))

    # ==========================================================
    # 布尔值混淆
    # ==========================================================

    def _obfuscate_bool(self, val: bool) -> ast.expr:
        if val:
            patterns = [
                f"{self._rng.randint(1,100)} > 0",
                f"{self._rng.randint(1,50)} < {self._rng.randint(51,100)}",
                f"len([{self._rng.randint(1,10)}]) > 0",
                f"bool([{self._rng.randint(1,100)}])",
                f"not not {self._rng.randint(1,100)}",
                f"{self._rng.randint(2,10)} ** 0 == 1",
                f"{self._rng.randint(1,100)} == {self._rng.randint(1,100)} or True",
                "(lambda: True)()",
                f"any([True])",
                f"len(set([{self._rng.randint(1,100)}])) == 1",
            ]
        else:
            patterns = [
                f"{self._rng.randint(1,100)} < 0",
                "len([]) > 0",
                "bool([])",
                "not not 0",
                f"{self._rng.randint(1,100)} == {self._rng.randint(101,200)}",
                f"{self._rng.randint(1,100)} * 0 > 0",
                "(lambda: False)()",
                "0 > 1",
                "all([False])",
                "len(set()) == 1",
            ]
        self.stats["bools_obscured"] += 1
        return self._parse_expr(self._rng.choice(patterns))

    # ==========================================================
    # visit_Constant
    # ==========================================================

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if getattr(node, "is_docstring", False):
            return node
        if self._in_fstring():
            return node
        if self._in_annotation():
            return node

        value = node.value

        if self.bool_obscure and isinstance(value, bool):
            if not self._in_subscript() and not self._in_match_pattern():
                return self._obfuscate_bool(value)

        if self.bytes_obfuscate and isinstance(value, bytes) and value and not self._in_match_pattern():
            try:
                new_node = self._obfuscate_bytes(value)
                self.stats["bytes_obfuscated"] += 1
                return new_node
            except Exception:
                pass

        if self.string_encode and isinstance(value, str) and value:
            if not self._in_match_pattern():
                # argparse dest 名需要与属性访问保持一致，不能编码为解密表达式
                if value in self._argparse_attrs:
                    return node
                try:
                    if self.string_multi_round and len(value) >= 5:
                        new_node = self._apply_multi_round_encoding(value)
                    else:
                        encoder = self._choose_string_encoder(value)
                        new_node = encoder(value)
                    self.stats["strings_encoded"] += 1
                    return new_node
                except Exception:
                    pass

        if self.number_obfuscate and isinstance(value, int) and not isinstance(value, bool):
            val = value
            if val.bit_length() <= 256 and not self._in_match_pattern():
                try:
                    if abs(val) < 100000:
                        new_node = self._obfuscate_int(val, self._rng.randrange(10))
                    else:
                        mask = self._rng.getrandbits(val.bit_length()) | 1
                        # The local parameter keeps constant folding from reconstructing val.
                        new_node = ast.Call(
                            func=ast.Lambda(
                                args=ast.arguments(
                                    posonlyargs=[], args=[ast.arg(arg="n")], kwonlyargs=[],
                                    kw_defaults=[], defaults=[],
                                ),
                                body=ast.BinOp(
                                    left=ast.Name(id="n", ctx=ast.Load()),
                                    op=ast.BitXor(), right=ast.Constant(value=mask),
                                ),
                            ),
                            args=[ast.Constant(value=val ^ mask)], keywords=[],
                        )
                    self.stats["numbers_obfuscated"] += 1
                    return new_node
                except Exception:
                    pass

        if self.float_obfuscate and isinstance(node.value, float):
            if not self._in_match_pattern():
                try:
                    new_node = self._obfuscate_float(node.value)
                    self.stats["floats_obfuscated"] += 1
                    return new_node
                except Exception:
                    pass

        return node

    # ==========================================================
    # 容器常量混淆访问器
    # ==========================================================

    def _can_obfuscate_container(self) -> bool:
        return self.container_obfuscate and not self._in_annotation() and not self._in_fstring()

    def visit_List(self, node: ast.List) -> ast.AST:
        self.generic_visit(node)
        if (isinstance(node.ctx, ast.Load) and self._can_obfuscate_container()
            and self._rng.random() < 0.2):
            self.stats["containers_obfuscated"] += 1
            return ast.List(elts=[ast.Starred(value=node, ctx=ast.Load())], ctx=ast.Load())
        return node

    def visit_Tuple(self, node: ast.Tuple) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.ctx, ast.Load) and not node.elts and self._can_obfuscate_container():
            parent = self.parent_stack[-2] if len(self.parent_stack) > 1 else None
            if isinstance(parent, ast.Subscript) and parent.slice is node:
                return node
            self.stats["containers_obfuscated"] += 1
            return ast.Tuple(elts=[ast.Starred(value=node, ctx=ast.Load())], ctx=ast.Load())
        return node

    def visit_Set(self, node: ast.Set) -> ast.AST:
        self.generic_visit(node)
        if self._can_obfuscate_container() and self._rng.random() < 0.25:
            self.stats["containers_obfuscated"] += 1
            return self._wrap_once(node)
        return node

    def visit_Dict(self, node: ast.Dict) -> ast.AST:
        # Check original keys before child visitors replace literal constants.
        literal_keys = self.container_obfuscate and all(isinstance(key, ast.Constant) for key in node.keys)
        self.generic_visit(node)
        if literal_keys and self._can_obfuscate_container() and (not node.keys or self._rng.random() < 0.25):
            self.stats["containers_obfuscated"] += 1
            return ast.Dict(keys=[None], values=[node])
        return node

    # ==========================================================
    # BinOp 表达式包裹
    # ==========================================================

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        if (self.binop_wrap and self._rng.random() < 0.2 and not self._in_match_pattern()
            and not self._in_annotation() and not self._in_fstring()):
            self.stats["binops_wrapped"] += 1
            return self._wrap_once(node)
        return node

    @staticmethod
    def _wrap_once(node: ast.expr) -> ast.Subscript:
        return ast.Subscript(value=ast.Tuple(elts=[node], ctx=ast.Load()),
                             slice=ast.Constant(value=0), ctx=ast.Load())

    def visit_IfExp(self, node: ast.IfExp) -> ast.IfExp:
        self.generic_visit(node)
        if (self.conditional_wrap and not self._in_annotation() and not self._in_fstring()
            and self._rng.random() < 0.5):
            node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
            node.body, node.orelse = node.orelse, node.body
            self.stats["conditionals_wrapped"] += 1
        return node

    # ==========================================================
    # 不透明谓词
    # ==========================================================

    def _enclosing_param(self) -> str | None:
        for frame in reversed(self._param_stack):
            if frame:
                return self._rng.choice(frame)
        return None

    def _make_opaque_true_expr(self) -> ast.expr:
        template = _make_opaque_true(self._rng, self._enclosing_param())
        self.stats["opaque_predicates"] += 1
        return self._parse_expr(template)

    def _make_opaque_false_expr(self) -> ast.expr:
        template = _make_opaque_false(self._rng, self._enclosing_param())
        self.stats["opaque_predicates"] += 1
        return self._parse_expr(template)

    def _rewrite_bool_test(self, test: ast.expr, depth: int = 0) -> ast.expr:
        """德摩根重写 if/while 的布尔条件；只改布尔上下文，保持短路与 __bool__ 次数。"""
        if depth >= 2 or not isinstance(test, ast.BoolOp) or len(test.values) < 2:
            return test
        if self._rng.random() < 0.5:
            return test
        values = [self._rewrite_bool_test(value, depth + 1) for value in test.values]
        inner_op = ast.Or() if isinstance(test.op, ast.And) else ast.And()
        self.stats["bool_tests_rewritten"] += 1
        return ast.UnaryOp(
            op=ast.Not(),
            operand=ast.BoolOp(
                op=inner_op,
                values=[ast.UnaryOp(op=ast.Not(), operand=value) for value in values],
            ),
        )

    def visit_If(self, node: ast.If) -> ast.If:
        self.generic_visit(node)
        if self.conditional_wrap:
            node.test = self._rewrite_bool_test(node.test)
        if self.opaque_predicates and self._rng.random() < self.opaque_prob:
            opaque = self._make_opaque_true_expr()
            if self._rng.random() < 0.5:
                node.test = ast.BoolOp(op=ast.And(), values=[opaque, node.test])
            else:
                node.test = ast.BoolOp(op=ast.Or(), values=[ast.UnaryOp(op=ast.Not(), operand=opaque), node.test])
        return node

    def visit_While(self, node: ast.While) -> ast.While:
        self.generic_visit(node)
        if self.conditional_wrap:
            node.test = self._rewrite_bool_test(node.test)
        if self.opaque_predicates and self._rng.random() < self.opaque_prob * 0.8:
            opaque = self._make_opaque_true_expr()
            if self._rng.random() < 0.5:
                node.test = ast.BoolOp(op=ast.And(), values=[opaque, node.test])
            else:
                node.test = ast.BoolOp(op=ast.Or(), values=[ast.UnaryOp(op=ast.Not(), operand=opaque), node.test])
        return node

    def visit_For(self, node: ast.For) -> ast.For:
        self.generic_visit(node)
        if self.opaque_predicates and self._rng.random() < self.opaque_prob * 0.6:
            opaque = self._make_opaque_true_expr()
            new_iter = ast.IfExp(
                test=opaque,
                body=node.iter,
                orelse=node.iter,
            )
            node.iter = new_iter
        return node

    def visit_With(self, node: ast.With) -> ast.With:
        """处理 with 语句，防止上下文表达式被 expr_wrap 包裹"""
        # 临时禁用 expr_wrap，处理上下文表达式
        old_expr_wrap = self.expr_wrap
        self.expr_wrap = False
        for item in node.items:
            self.visit(item.context_expr)
            if item.optional_vars:
                self.visit(item.optional_vars)
        self.expr_wrap = old_expr_wrap
        # 正常处理 body
        for stmt in node.body:
            self.visit(stmt)
        return node

    def visit_AsyncWith(self, node: ast.AsyncWith) -> ast.AsyncWith:
        """处理 async with 语句，防止上下文表达式被 expr_wrap 包裹"""
        old_expr_wrap = self.expr_wrap
        self.expr_wrap = False
        for item in node.items:
            self.visit(item.context_expr)
            if item.optional_vars:
                self.visit(item.optional_vars)
        self.expr_wrap = old_expr_wrap
        for stmt in node.body:
            self.visit(stmt)
        return node

    # ==========================================================
    # 死代码注入
    # ==========================================================

    def _inject_module_dead_code(self, tree: ast.Module) -> ast.Module:
        n_dead = self._rng.randint(1, 4)
        min_pos = self._module_preamble_end(tree.body)
        for _ in range(n_dead):
            dead_stmt = self._make_dead_code_block()
            pos = self._rng.randint(min_pos, len(tree.body))
            tree.body.insert(pos, dead_stmt)
            self.stats["dead_code_injected"] += 1
        return tree

    def _inject_function_dead_code(self, body: list[ast.stmt]) -> None:
        if self._rng.random() < 0.6:
            dead_stmt = self._make_dead_code_block()
            pos = self._rng.randint(self._module_preamble_end(body), len(body))
            body.insert(pos, dead_stmt)
            self.stats["dead_code_injected"] += 1

    def _make_dead_code_block(self) -> ast.stmt:
        opaque_false = self._make_opaque_false_expr()
        fake_body = self._make_fake_code_body()
        return ast.If(test=opaque_false, body=fake_body, orelse=[])

    def _make_fake_code_body(self) -> list[ast.stmt]:
        pattern = self._rng.randint(0, 11)
        if pattern == 0:
            jv = self._generate_name("d")
            val = self._rng.randint(0, 10000)
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=ast.BinOp(
                        left=ast.Constant(value=val),
                        op=ast.Mult(),
                        right=ast.Constant(value=self._rng.randint(2, 100)),
                    ),
                ),
            ]
        elif pattern == 1:
            fake_funcs = [
                f"str({self._rng.randint(0, 100)})",
                f"list(range({self._rng.randint(0, 10)}))",
                "dict()",
                "set()",
                "tuple()",
                f"sorted([{self._rng.randint(1,100)}, {self._rng.randint(1,100)}])",
            ]
            jv = self._generate_name("d")
            expr = self._rng.choice(fake_funcs)
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=self._parse_expr(expr),
                ),
            ]
        elif pattern == 2:
            jv = self._generate_name("d")
            return [
                ast.For(
                    target=ast.Name(id=jv, ctx=ast.Store()),
                    iter=ast.Call(
                        func=ast.Name(id="range", ctx=ast.Load()),
                        args=[ast.Constant(value=self._rng.randint(0, 5))],
                        keywords=[],
                    ),
                    body=[
                        ast.Assign(
                            targets=[ast.Name(id=jv, ctx=ast.Store())],
                            value=ast.BinOp(
                                left=ast.Name(id=jv, ctx=ast.Load()),
                                op=ast.Add(),
                                right=ast.Constant(value=1),
                            ),
                        )
                    ],
                    orelse=[],
                    type_comment=None,
                ),
            ]
        elif pattern == 3:
            jv = self._generate_name("d")
            return [
                ast.Try(
                    body=[
                        ast.Assign(
                            targets=[ast.Name(id=jv, ctx=ast.Store())],
                            value=ast.Call(
                                func=ast.Name(id="str", ctx=ast.Load()),
                                args=[ast.Constant(value=self._rng.randint(0, 1000))],
                                keywords=[],
                            ),
                        )
                    ],
                    handlers=[
                        ast.ExceptHandler(
                            type=ast.Name(id="Exception", ctx=ast.Load()),
                            name=None,
                            body=[ast.Pass()],
                        )
                    ],
                    orelse=[],
                    finalbody=[],
                ),
            ]
        elif pattern == 4:
            jv = self._generate_name("d")
            a = self._rng.randint(1, 100)
            b = a + self._rng.randint(1, 100)
            return [
                ast.If(
                    test=ast.Compare(
                        left=ast.Constant(value=a),
                        ops=[ast.Lt()],
                        comparators=[ast.Constant(value=b)],
                    ),
                    body=[
                        ast.Assign(
                            targets=[ast.Name(id=jv, ctx=ast.Store())],
                            value=ast.Constant(value=True),
                        )
                    ],
                    orelse=[
                        ast.Assign(
                            targets=[ast.Name(id=jv, ctx=ast.Store())],
                            value=ast.Constant(value=False),
                        )
                    ],
                ),
            ]
        elif pattern == 5:
            jv = self._generate_name("d")
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=ast.Call(
                        func=ast.Lambda(
                            args=ast.arguments(
                                posonlyargs=[],
                                args=[ast.arg(arg="x")],
                                kwonlyargs=[],
                                kw_defaults=[],
                                defaults=[ast.Constant(value=self._rng.randint(1,100))],
                            ),
                            body=ast.BinOp(
                                left=ast.Name(id="x", ctx=ast.Load()),
                                op=ast.Mult(),
                                right=ast.Constant(value=0),
                            ),
                        ),
                        args=[],
                        keywords=[],
                    ),
                ),
            ]
        elif pattern == 6:
            jv = self._generate_name("d")
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=ast.Dict(
                        keys=[ast.Constant(value=self._rng.randint(1,100))],
                        values=[ast.Constant(value=None)],
                    ),
                ),
            ]
        elif pattern == 7:
            jv = self._generate_name("d")
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=ast.Set(elts=[ast.Constant(value=self._rng.randint(1,100))]),
                ),
            ]
        elif pattern == 8:
            jv = self._generate_name("d")
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=ast.Subscript(
                        value=ast.List(
                            elts=[ast.Constant(value=self._rng.randint(1,100))],
                            ctx=ast.Load(),
                        ),
                        slice=ast.Slice(lower=None, upper=ast.Constant(value=0), step=None),
                        ctx=ast.Load(),
                    ),
                ),
            ]
        elif pattern == 9:
            jv = self._generate_name("d")
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=ast.Call(
                        func=ast.Name(id="sum", ctx=ast.Load()),
                        args=[ast.List(elts=[ast.Constant(value=self._rng.randint(1,100))], ctx=ast.Load())],
                        keywords=[],
                    ),
                ),
            ]
        elif pattern == 10:
            jv = self._generate_name("d")
            a = self._rng.randint(1, 100)
            b = a + self._rng.randint(1, 100)
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=ast.BinOp(
                        left=ast.Constant(value=a),
                        op=ast.BitXor(),
                        right=ast.Constant(value=b),
                    ),
                ),
            ]
        else:
            jv = self._generate_name("d")
            return [
                ast.Assign(
                    targets=[ast.Name(id=jv, ctx=ast.Store())],
                    value=ast.Call(
                        func=ast.Lambda(
                            args=ast.arguments(
                                posonlyargs=[],
                                args=[],
                                kwonlyargs=[],
                                kw_defaults=[],
                                defaults=[],
                            ),
                            body=ast.Constant(value=self._rng.randint(1, 100)),
                        ),
                        args=[],
                        keywords=[],
                    ),
                ),
            ]

    # ==========================================================
    # 垃圾代码生成（20种模式，修复 WithPass 缺陷）
    # ==========================================================

    def _generate_junk_code(self) -> list[ast.stmt]:
        pattern = self._rng.randint(0, 19)
        generators = [
            self._junk_dead_assignment,
            self._junk_fake_loop,
            self._junk_fake_conditional,
            self._junk_try_except,
            self._junk_lambda_dead,
            self._junk_context_null,
            self._junk_assert_dead,
            self._junk_nested_lambda,
            self._junk_dict_dead,
            self._junk_set_operation,
            self._junk_string_concat,
            self._junk_math_chain,
            self._junk_tuple_unpack,
            self._junk_list_slice,
            self._junk_while_false,
            self._junk_with_pass,
            self._junk_comprehension_dead,
            self._junk_ternary_dead,
            self._junk_aug_assign,
            self._junk_star_unpack,
        ]
        return generators[pattern]()

    def _junk_dead_assignment(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        val = self._rng.randint(0, 1000)
        op = self._rng.choice([ast.BitXor(), ast.Add(), ast.Sub()])
        rhs = ast.BinOp(
            left=ast.Constant(value=val),
            op=op,
            right=ast.Constant(value=(val ^ self._rng.randint(1, 255)) if isinstance(op, ast.BitXor) else self._rng.randint(0, 1000)),
        )
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=rhs,
            ),
        ]

    def _junk_fake_loop(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.For(
                target=ast.Name(id=jv, ctx=ast.Store()),
                iter=ast.Call(
                    func=ast.Name(id="range", ctx=ast.Load()),
                    args=[ast.Constant(value=0)],
                    keywords=[],
                ),
                body=[ast.Pass()],
                orelse=[],
                type_comment=None,
            ),
        ]

    def _junk_fake_conditional(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        a = self._rng.randint(1, 1000)
        b = a + self._rng.randint(1, 100)
        return [
            ast.If(
                test=ast.Compare(
                    left=ast.Constant(value=a),
                    ops=[ast.Gt()],
                    comparators=[ast.Constant(value=b)],
                ),
                body=[ast.Pass()],
                orelse=[
                    ast.Assign(
                        targets=[ast.Name(id=jv, ctx=ast.Store())],
                        value=ast.Constant(value=0),
                    ),
                ],
            ),
        ]

    def _junk_try_except(self) -> list[ast.stmt]:
        return [
            ast.Try(
                body=[ast.Pass()],
                handlers=[
                    ast.ExceptHandler(
                        type=ast.Name(id="Exception", ctx=ast.Load()),
                        name=None,
                        body=[ast.Pass()],
                    )
                ],
                orelse=[],
                finalbody=[],
            ),
        ]

    def _junk_lambda_dead(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.Lambda(
                    args=ast.arguments(
                        posonlyargs=[],
                        args=[ast.arg(arg="x")],
                        kwonlyargs=[],
                        kw_defaults=[],
                        defaults=[],
                        vararg=None,
                        kwarg=None,
                    ),
                    body=ast.BinOp(
                        left=ast.Name(id="x", ctx=ast.Load()),
                        op=ast.Sub(),
                        right=ast.Name(id="x", ctx=ast.Load()),
                    ),
                ),
            ),
        ]

    def _junk_context_null(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.Try(
                body=[
                    ast.Assign(
                        targets=[ast.Name(id=jv, ctx=ast.Store())],
                        value=ast.Constant(value=None),
                    ),
                    ast.Pass(),
                ],
                handlers=[],
                orelse=[],
                finalbody=[ast.Pass()],
            ),
        ]

    def _junk_assert_dead(self) -> list[ast.stmt]:
        return [
            ast.Assert(
                test=ast.Constant(value=True),
                msg=None,
            ),
        ]

    def _junk_nested_lambda(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.Lambda(
                    args=ast.arguments(
                        posonlyargs=[],
                        args=[ast.arg(arg="x"), ast.arg(arg="y")],
                        kwonlyargs=[],
                        kw_defaults=[],
                        defaults=[],
                        vararg=None,
                        kwarg=None,
                    ),
                    body=ast.BinOp(
                        left=ast.BinOp(
                            left=ast.Name(id="x", ctx=ast.Load()),
                            op=ast.Add(),
                            right=ast.Name(id="y", ctx=ast.Load()),
                        ),
                        op=ast.Sub(),
                        right=ast.BinOp(
                            left=ast.Name(id="x", ctx=ast.Load()),
                            op=ast.Add(),
                            right=ast.Name(id="y", ctx=ast.Load()),
                        ),
                    ),
                ),
            ),
        ]

    def _junk_dict_dead(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        k1 = self._rng.randint(100, 999)
        k2 = self._rng.randint(100, 999)
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.Dict(
                    keys=[ast.Constant(value=k1), ast.Constant(value=k2)],
                    values=[
                        ast.BinOp(
                            left=ast.Constant(value=k1),
                            op=ast.Mult(),
                            right=ast.Constant(value=0),
                        ),
                        ast.BinOp(
                            left=ast.Constant(value=k2),
                            op=ast.BitXor(),
                            right=ast.Constant(value=k2),
                        ),
                    ],
                ),
            ),
        ]

    def _junk_set_operation(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        val = self._rng.randint(1, 100)
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.Call(
                    func=ast.Attribute(
                        value=ast.Set(elts=[ast.Constant(value=val)]),
                        attr="copy",
                        ctx=ast.Load(),
                    ),
                    args=[],
                    keywords=[],
                ),
            ),
        ]

    def _junk_string_concat(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        parts = [chr(self._rng.randint(65, 90)) for _ in range(3)]
        key = self._rng.randint(32, 127)
        s = "".join(parts)
        data = s.encode("utf-8")
        xored = bytes(b ^ key for b in data)
        b64 = base64.b64encode(xored).decode()
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=self._parse_expr(
                    f"bytes(b^{key} for b in __import__('base64').b64decode({repr(b64)})).decode()"
                ),
            ),
        ]

    def _junk_math_chain(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        a = self._rng.randint(1, 100)
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.BinOp(
                    left=ast.BinOp(
                        left=ast.BinOp(
                            left=ast.Constant(value=a),
                            op=ast.Add(),
                            right=ast.Constant(value=0),
                        ),
                        op=ast.Sub(),
                        right=ast.Constant(value=0),
                    ),
                    op=ast.Mult(),
                    right=ast.Constant(value=0),
                ),
            ),
        ]

    def _junk_tuple_unpack(self) -> list[ast.stmt]:
        jv1 = self._generate_name("j")
        jv2 = self._generate_name("j")
        val1 = self._rng.randint(1, 100)
        val2 = self._rng.randint(1, 100)
        return [
            ast.Assign(
                targets=[ast.Tuple(elts=[ast.Name(id=jv1, ctx=ast.Store()), ast.Name(id=jv2, ctx=ast.Store())], ctx=ast.Store())],
                value=ast.Tuple(elts=[ast.Constant(value=val1), ast.Constant(value=val2)], ctx=ast.Load()),
            ),
        ]

    def _junk_list_slice(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.Subscript(
                    value=ast.List(elts=[], ctx=ast.Load()),
                    slice=ast.Slice(lower=None, upper=None, step=None),
                    ctx=ast.Load(),
                ),
            ),
        ]

    def _junk_while_false(self) -> list[ast.stmt]:
        return [
            ast.While(
                test=ast.Constant(value=False),
                body=[ast.Pass()],
                orelse=[],
            ),
        ]

    def _junk_with_pass(self) -> list[ast.stmt]:
        """修复：使用跨平台的 os.devnull 作为上下文管理器"""
        jv = self._generate_name("j")
        return [
            ast.With(
                items=[
                    ast.withitem(
                        context_expr=ast.Call(
                            func=ast.Name(id="open", ctx=ast.Load()),
                            args=[
                                ast.Attribute(
                                    value=ast.Call(
                                        func=ast.Name(id="__import__", ctx=ast.Load()),
                                        args=[ast.Constant(value="os")],
                                        keywords=[],
                                    ),
                                    attr="devnull",
                                    ctx=ast.Load(),
                                )
                            ],
                            keywords=[],
                        ),
                        optional_vars=ast.Name(id=jv, ctx=ast.Store()),
                    )
                ],
                body=[ast.Pass()],
                type_comment=None,
            ),
        ]

    def _junk_comprehension_dead(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.ListComp(
                    elt=ast.BinOp(
                        left=ast.Name(id="x", ctx=ast.Load()),
                        op=ast.Mult(),
                        right=ast.Constant(value=0),
                    ),
                    generators=[
                        ast.comprehension(
                            target=ast.Name(id="x", ctx=ast.Store()),
                            iter=ast.Call(
                                func=ast.Name(id="range", ctx=ast.Load()),
                                args=[ast.Constant(value=self._rng.randint(1, 5))],
                                keywords=[],
                            ),
                            ifs=[],
                            is_async=0,
                        )
                    ],
                ),
            ),
        ]

    def _junk_ternary_dead(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.IfExp(
                    test=ast.Constant(value=True),
                    body=ast.Constant(value=0),
                    orelse=ast.Constant(value=0),
                ),
            ),
        ]

    def _junk_aug_assign(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.Assign(
                targets=[ast.Name(id=jv, ctx=ast.Store())],
                value=ast.Constant(value=0),
            ),
            ast.AugAssign(
                target=ast.Name(id=jv, ctx=ast.Store()),
                op=ast.Mult(),
                value=ast.Constant(value=1),
            ),
        ]

    def _junk_star_unpack(self) -> list[ast.stmt]:
        jv = self._generate_name("j")
        return [
            ast.Assign(
                targets=[ast.List(
                    elts=[ast.Starred(value=ast.Name(id=jv, ctx=ast.Store()), ctx=ast.Store())],
                    ctx=ast.Store(),
                )],
                value=ast.List(elts=[ast.Constant(value=0)], ctx=ast.Load()),
            ),
        ]


class BailOut(Exception):
    """pass 主动放弃当前结构，保留原 AST。"""


@dataclass(frozen=True)
class ObfuscationConfig:
    level: str
    seed: int | None
    flags: dict[str, bool]


class PassContext:
    """一次混淆过程中的共享上下文。"""

    def __init__(self, obfuscator: "Obfuscator") -> None:
        self.obfuscator = obfuscator
        self.stats = obfuscator.stats
        self.config = obfuscator._config
        self.seed = obfuscator.seed
        self._name_rng: random.Random | None = None

    def new_name(self, prefix: str = "") -> str:
        """用 pass 私有随机流生成不冲突的新名字，避免扰动 legacy RNG。"""
        if self._name_rng is None:
            self._name_rng = self.rng_for("names")
        return self.obfuscator._generate_name_with(self._name_rng, prefix)

    def rng_for(self, name: str) -> random.Random:
        """按 pass 名派生独立 RNG；legacy pass 仍使用 obfuscator._rng。"""
        if self.seed is None:
            return random.Random()
        digest = hashlib.blake2b(
            f"{self.seed}:{name}".encode("utf-8"), digest_size=16
        ).digest()
        return random.Random(int.from_bytes(digest, "big"))


class PipelinePass:
    name = "pass"

    def enabled(self, ctx: PassContext) -> bool:
        return True

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        return tree


class CollectPass(PipelinePass):
    name = "collect"

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        # 先登记源码里的全部标识符，保证后续 pass 生成的新名字不与用户符号冲突。
        for node in ast.walk(tree):
            ctx.obfuscator._reserve_source_names(node)
        ctx.obfuscator._collect_definitions(tree)
        return tree


class AnnotationPass(PipelinePass):
    name = "annotations"

    def enabled(self, ctx: PassContext) -> bool:
        return ctx.obfuscator.scramble_annotations

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        tree = AnnotationScrambler().visit(tree)
        ctx.stats["annotations_scrambled"] += 1
        return tree


class SemanticPass(PipelinePass):
    name = "semantic"

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        return ctx.obfuscator.visit(tree)


class DocstringPass(PipelinePass):
    name = "docstrings"

    def enabled(self, ctx: PassContext) -> bool:
        return ctx.obfuscator.strip_docstrings

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        return DocstringRemover().visit(tree)


class ModuleDeadCodePass(PipelinePass):
    name = "dead-code"

    def enabled(self, ctx: PassContext) -> bool:
        return ctx.obfuscator.dead_code

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        return ctx.obfuscator._inject_module_dead_code(tree)


class ImportHidePass(PipelinePass):
    name = "import-hide"

    def enabled(self, ctx: PassContext) -> bool:
        return ctx.obfuscator.import_hide

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        return ctx.obfuscator._transform_imports(tree)


class PassPipeline:
    def __init__(self, passes: list[PipelinePass]) -> None:
        self.passes = passes

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        for pipeline_pass in self.passes:
            if not pipeline_pass.enabled(ctx):
                continue
            try:
                tree = pipeline_pass.run(tree, ctx)
            except BailOut:
                key = f"skip.{pipeline_pass.name}"
                ctx.stats[key] = ctx.stats.get(key, 0) + 1
            except Exception as exc:
                raise ObfuscationError(f"{pipeline_pass.name}: {exc}") from exc
        return tree


class _CfgBail(Exception):
    """当前函数不适合做通用 CFG 降级。"""


@dataclass
class _CfgBlock:
    stmts: list[ast.stmt]
    term: object


@dataclass(frozen=True)
class _CfgGoto:
    target: int


@dataclass(frozen=True)
class _CfgBranch:
    test: ast.expr
    then_target: int
    else_target: int


@dataclass(frozen=True)
class _CfgEnd:
    stmt: ast.stmt | None = None


@dataclass(frozen=True)
class _CfgLoop:
    break_target: int
    continue_target: int


def _cfg_children(node: ast.AST):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        yield child


def _cfg_walk_local(nodes):
    stack = list(nodes)
    while stack:
        node = stack.pop()
        yield node
        stack.extend(_cfg_children(node))


def _cfg_has_break_continue(node: ast.AST) -> bool:
    return any(
        isinstance(sub, (ast.Break, ast.Continue))
        for sub in _cfg_walk_local([node])
    )


def _cfg_loop_has_atomic_jump(loop_stmt) -> bool:
    """循环体里的 try/with/match 含 break/continue 时，整个循环保持原子。

    把这类循环继续拆进状态机会让 break/continue 失去目标；
    保留原循环、只降级外层代码，语义最稳。
    """
    stack = list(loop_stmt.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.Try, ast.TryStar, ast.With, ast.AsyncWith, ast.Match)):
            if _cfg_has_break_continue(node):
                return True
        stack.extend(ast.iter_child_nodes(node))
    return False


class _CfgOptions:
    """通用 CFG 的调参项。"""

    def __init__(self, max_blocks: int = 256, decoys: int = 0, dispatch: str = "auto") -> None:
        self.max_blocks = max(3, int(max_blocks))
        self.decoys = max(0, int(decoys))
        self.dispatch = dispatch if dispatch in ("auto", "if", "match", "tree", "random") else "auto"


class _CfgBuilder:
    def __init__(self, owner: "Obfuscator", name_factory, rng: random.Random, options: _CfgOptions) -> None:
        self.owner = owner
        self._name = name_factory
        self.rng = rng
        self.options = options
        self.blocks: list[_CfgBlock] = []
        self.global_names: list[str] = []
        self.nonlocal_names: list[str] = []
        self.atomic_loops = 0

    def name(self, prefix: str = "") -> str:
        return self._name(prefix)

    def new_block(self, stmts=None, term=None) -> int:
        if len(self.blocks) >= self.options.max_blocks:
            raise _CfgBail("block-limit")
        self.blocks.append(_CfgBlock(list(stmts or []), term))
        return len(self.blocks) - 1

    def lower(self, stmts, nxt: int, loop: "_CfgLoop | None") -> int:
        cur = nxt
        for stmt in reversed(stmts):
            cur = self.lower_stmt(stmt, cur, loop)
        return cur

    def lower_stmt(self, stmt: ast.stmt, nxt: int, loop: "_CfgLoop | None") -> int:
        if isinstance(stmt, ast.If):
            then_target = self.lower(stmt.body, nxt, loop)
            else_target = self.lower(stmt.orelse, nxt, loop)
            return self.new_block(term=_CfgBranch(stmt.test, then_target, else_target))
        if isinstance(stmt, ast.While):
            if _cfg_loop_has_atomic_jump(stmt):
                return self.atomic_loop(stmt, nxt)
            header = self.new_block()
            body_loop = _CfgLoop(nxt, header)
            body_target = self.lower(stmt.body, header, body_loop)
            else_target = self.lower(stmt.orelse, nxt, body_loop)
            self.blocks[header].term = _CfgBranch(stmt.test, body_target, else_target)
            return header
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            if _cfg_loop_has_atomic_jump(stmt):
                return self.atomic_loop(stmt, nxt)
            return self.lower_for(stmt, nxt, loop, is_async=isinstance(stmt, ast.AsyncFor))
        if isinstance(stmt, ast.Break):
            if loop is None:
                raise _CfgBail("break-outside-loop")
            return self.new_block(term=_CfgGoto(loop.break_target))
        if isinstance(stmt, ast.Continue):
            if loop is None:
                raise _CfgBail("continue-outside-loop")
            return self.new_block(term=_CfgGoto(loop.continue_target))
        if isinstance(stmt, ast.Return):
            return self.new_block(term=_CfgEnd(stmt))
        if isinstance(stmt, ast.Raise):
            return self.new_block(term=_CfgEnd(stmt))
        if isinstance(stmt, ast.Global):
            for name in stmt.names:
                if name not in self.global_names:
                    self.global_names.append(name)
            return nxt
        if isinstance(stmt, ast.Nonlocal):
            for name in stmt.names:
                if name not in self.nonlocal_names:
                    self.nonlocal_names.append(name)
            return nxt
        if isinstance(stmt, (ast.Try, ast.TryStar, ast.With, ast.AsyncWith, ast.Match)):
            if _cfg_has_break_continue(stmt):
                raise _CfgBail("break-in-atomic")
            return self.new_block(stmts=[stmt], term=_CfgGoto(nxt))
        return self.new_block(stmts=[stmt], term=_CfgGoto(nxt))

    def atomic_loop(self, stmt, nxt: int) -> int:
        self.atomic_loops += 1
        return self.new_block(stmts=[stmt], term=_CfgGoto(nxt))

    def lower_for(self, stmt, nxt: int, loop: "_CfgLoop | None", is_async: bool) -> int:
        header = self.new_block()
        iter_name = self.name("i")
        sentinel_name = self.name("z")
        item_name = self.name("t")
        body_loop = _CfgLoop(nxt, header)
        assign_target = ast.Assign(
            targets=[stmt.target],
            value=ast.Name(id=item_name, ctx=ast.Load()),
        )
        body_target = self.lower([assign_target] + list(stmt.body), header, body_loop)
        else_target = self.lower(stmt.orelse, nxt, body_loop)
        next_call = ast.Call(
            func=ast.Name(id="next", ctx=ast.Load()),
            args=[
                ast.Name(id=iter_name, ctx=ast.Load()),
                ast.Name(id=sentinel_name, ctx=ast.Load()),
            ],
            keywords=[],
        )
        if is_async:
            next_call = ast.Await(value=ast.Call(
                func=ast.Name(id="anext", ctx=ast.Load()),
                args=[
                    ast.Name(id=iter_name, ctx=ast.Load()),
                    ast.Name(id=sentinel_name, ctx=ast.Load()),
                ],
                keywords=[],
            ))
        self.blocks[header].stmts = [
            ast.Assign(
                targets=[ast.Name(id=item_name, ctx=ast.Store())],
                value=next_call,
            )
        ]
        self.blocks[header].term = _CfgBranch(
            test=ast.Compare(
                left=ast.Name(id=item_name, ctx=ast.Load()),
                ops=[ast.Is()],
                comparators=[ast.Name(id=sentinel_name, ctx=ast.Load())],
            ),
            then_target=else_target,
            else_target=body_target,
        )
        return self.new_block(
            stmts=[
                ast.Assign(
                    targets=[ast.Name(id=iter_name, ctx=ast.Store())],
                    value=ast.Call(
                        func=ast.Name(id=("aiter" if is_async else "iter"), ctx=ast.Load()),
                        args=[stmt.iter],
                        keywords=[],
                    ),
                ),
                ast.Assign(
                    targets=[ast.Name(id=sentinel_name, ctx=ast.Store())],
                    value=ast.List(elts=[], ctx=ast.Load()),
                ),
            ],
            term=_CfgGoto(header),
        )

    @staticmethod
    def _runtime_error() -> ast.stmt:
        return ast.Raise(
            exc=ast.Call(
                func=ast.Name(id="RuntimeError", ctx=ast.Load()),
                args=[ast.Constant(value="invalid control flow state")],
                keywords=[],
            ),
            cause=None,
        )

    def emit(self, entry: int) -> list[ast.stmt]:
        real_blocks = len(self.blocks)
        decoys = self.options.decoys if real_blocks > 2 else 0
        states = self.rng.sample(range(1, 1 << 30), real_blocks + decoys)
        state_name = self.name("s")

        if decoys:
            junk_name = self.name("j")
            for index in range(decoys):
                self.blocks.append(
                    _CfgBlock(
                        stmts=[
                            ast.Assign(
                                targets=[ast.Name(id=junk_name, ctx=ast.Store())],
                                value=ast.Constant(value=index),
                            )
                        ],
                        term=_CfgGoto(0),
                    )
                )
            self.owner.stats["cfg.decoy_blocks"] = (
                self.owner.stats.get("cfg.decoy_blocks", 0) + decoys
            )

        def assign(value: int) -> ast.Assign:
            return ast.Assign(
                targets=[ast.Name(id=state_name, ctx=ast.Store())],
                value=ast.Constant(value=value),
            )

        def term_code(term) -> list[ast.stmt]:
            if isinstance(term, _CfgGoto):
                return [assign(states[term.target])]
            if isinstance(term, _CfgBranch):
                return [
                    ast.If(
                        test=term.test,
                        body=[assign(states[term.then_target])],
                        orelse=[assign(states[term.else_target])],
                    )
                ]
            if isinstance(term, _CfgEnd):
                return [assign(0)] if term.stmt is None else [term.stmt]
            raise _CfgBail("bad-terminator")

        order = list(range(len(self.blocks)))
        self.rng.shuffle(order)
        cases = [
            (states[index], list(self.blocks[index].stmts) + term_code(self.blocks[index].term))
            for index in order
        ]

        dispatch = self.emit_dispatch(cases, state_name)
        choices = ["ne", "gt", "truthy"]
        if self.options.dispatch == "random":
            choices.append("opaque")
        state_test = self.rng.choice(choices)
        state_ref = ast.Name(id=state_name, ctx=ast.Load())
        if state_test == "truthy":
            guard: ast.expr = state_ref
        elif state_test == "opaque":
            guard = ast.BoolOp(
                op=ast.And(),
                values=[
                    ast.Compare(
                        left=state_ref,
                        ops=[ast.NotEq()],
                        comparators=[ast.Constant(value=0)],
                    ),
                    ast.Compare(
                        left=ast.BinOp(
                            left=ast.Name(id=state_name, ctx=ast.Load()),
                            op=ast.BitXor(),
                            right=ast.Name(id=state_name, ctx=ast.Load()),
                        ),
                        ops=[ast.Eq()],
                        comparators=[ast.Constant(value=0)],
                    ),
                ],
            )
        else:
            comparator = ast.NotEq() if state_test == "ne" else ast.Gt()
            guard = ast.Compare(
                left=state_ref,
                ops=[comparator],
                comparators=[ast.Constant(value=0)],
            )
        loop = ast.While(test=guard, body=dispatch, orelse=[])

        prefix: list[ast.stmt] = []
        if self.global_names:
            prefix.append(ast.Global(names=list(self.global_names)))
        if self.nonlocal_names:
            prefix.append(ast.Nonlocal(names=list(self.nonlocal_names)))
        return prefix + [assign(states[entry]), loop]

    def emit_dispatch(self, cases, state_name: str) -> list[ast.stmt]:
        style = self.options.dispatch
        if style == "random":
            if len(cases) >= 12:
                style = self.rng.choice(("match", "tree"))
            else:
                style = self.rng.choice(("if", "match"))
        elif style == "auto":
            style = "if" if len(cases) <= 32 else "match"
        if style == "tree" and len(cases) < 4:
            style = "if"
        if style == "if" and len(cases) > 32:
            style = "match"
        if style == "tree":
            return self.emit_tree(cases, state_name)
        if style == "match":
            return self.emit_match(cases, state_name)
        return self.emit_if_chain(cases, state_name)

    @staticmethod
    def emit_if_chain(cases, state_name: str) -> list[ast.stmt]:
        links = [
            ast.If(
                test=ast.Compare(
                    left=ast.Name(id=state_name, ctx=ast.Load()),
                    ops=[ast.Eq()],
                    comparators=[ast.Constant(value=value)],
                ),
                body=body,
                orelse=[],
            )
            for value, body in cases
        ]
        for index in range(len(links) - 1, 0, -1):
            links[index - 1].orelse = [links[index]]
        links[-1].orelse = [_CfgBuilder._runtime_error()]
        return [links[0]]

    @staticmethod
    def emit_match(cases, state_name: str) -> list[ast.stmt]:
        match_cases = [
            ast.match_case(
                pattern=ast.MatchValue(value=ast.Constant(value=value)),
                guard=None,
                body=body,
            )
            for value, body in cases
        ]
        match_cases.append(
            ast.match_case(
                pattern=ast.MatchAs(pattern=None, name=None),
                guard=None,
                body=[_CfgBuilder._runtime_error()],
            )
        )
        return [
            ast.Match(
                subject=ast.Name(id=state_name, ctx=ast.Load()),
                cases=match_cases,
            )
        ]

    @staticmethod
    def emit_tree(cases, state_name: str) -> list[ast.stmt]:
        ordered = sorted(cases, key=lambda item: item[0])

        def build(items) -> list[ast.stmt]:
            if len(items) == 1:
                value, body = items[0]
                return [
                    ast.If(
                        test=ast.Compare(
                            left=ast.Name(id=state_name, ctx=ast.Load()),
                            ops=[ast.Eq()],
                            comparators=[ast.Constant(value=value)],
                        ),
                        body=list(body),
                        orelse=[_CfgBuilder._runtime_error()],
                    )
                ]
            pivot = len(items) // 2
            return [
                ast.If(
                    test=ast.Compare(
                        left=ast.Name(id=state_name, ctx=ast.Load()),
                        ops=[ast.Lt()],
                        comparators=[ast.Constant(value=items[pivot][0])],
                    ),
                    body=build(items[:pivot]),
                    orelse=build(items[pivot:]),
                )
            ]

        return build(ordered)


def _cfg_extract_docstring(body):
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return body[0], list(body[1:])
    return None, list(body)


def _cfg_build(owner: "Obfuscator", node, rng: random.Random, name_factory, options: _CfgOptions) -> list[ast.stmt]:
    doc, body = _cfg_extract_docstring(node.body)
    for sub in _cfg_walk_local(body):
        if isinstance(sub, ast.Name) and sub.id == "__class__":
            raise _CfgBail("class-cell")
        if isinstance(sub, ast.Call):
            func = sub.func
            if isinstance(func, ast.Name):
                name = func.id
            elif isinstance(func, ast.Attribute):
                name = func.attr
            else:
                name = ""
            if name in {"locals", "vars", "eval", "exec", "super"}:
                raise _CfgBail("introspection")
    builder = _CfgBuilder(owner, name_factory, rng, options)
    exit_block = builder.new_block(term=_CfgEnd())
    entry = builder.lower(body, exit_block, None)
    if len(builder.blocks) < 3:
        raise _CfgBail("too-small")
    real_blocks = len(builder.blocks)
    emitted = builder.emit(entry)
    owner.stats["cfg.blocks"] = owner.stats.get("cfg.blocks", 0) + real_blocks
    if builder.atomic_loops:
        owner.stats["cfg.atomic_loops"] = (
            owner.stats.get("cfg.atomic_loops", 0) + builder.atomic_loops
        )
    prefix = [doc] if doc is not None else []
    return prefix + emitted


class _CfgTransformer(ast.NodeTransformer):
    def __init__(self, owner: "Obfuscator", rng: random.Random, name_factory, options: _CfgOptions) -> None:
        self.owner = owner
        self.rng = rng
        self.name_factory = name_factory
        self.options = options

    def _transform(self, node):
        self.generic_visit(node)
        try:
            node.body = _cfg_build(self.owner, node, self.rng, self.name_factory, self.options)
        except _CfgBail as exc:
            key = f"cfg.skipped.{exc}"
            self.owner.stats[key] = self.owner.stats.get(key, 0) + 1
            return node
        self.owner.stats["cfg.functions"] = self.owner.stats.get("cfg.functions", 0) + 1
        return node

    def visit_FunctionDef(self, node):
        return self._transform(node)

    def visit_AsyncFunctionDef(self, node):
        return self._transform(node)


class CFGPass(PipelinePass):
    name = "cfg"

    def enabled(self, ctx: PassContext) -> bool:
        return ctx.obfuscator.cfg_flatten

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        options = _CfgOptions(
            max_blocks=ctx.obfuscator.cfg_max_blocks,
            decoys=ctx.obfuscator.cfg_decoy,
            dispatch=ctx.obfuscator.cfg_dispatch,
        )
        transformer = _CfgTransformer(ctx.obfuscator, ctx.rng_for("cfg"), ctx.new_name, options)
        return transformer.visit(tree)


# ============================================================
# 函数拆分（块级外提）
# ============================================================

_SPLIT_FORBIDDEN_CALLS = {"locals", "vars", "eval", "exec", "super"}


def _split_call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _split_target_names(target) -> set[str]:
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        names: set[str] = set()
        for element in target.elts:
            names |= _split_target_names(element)
        return names
    if isinstance(target, ast.Starred):
        return _split_target_names(target.value)
    return set()


class _SplitNameCollector(ast.NodeVisitor):
    """收集块内的读取与写入；推导式目标不算外层写入。"""

    def __init__(self) -> None:
        self.reads: list[str] = []
        self.writes: list[str] = []
        self.order: dict[str, int] = {}

    def _record_write(self, name: str) -> None:
        if name not in self.order:
            self.order[name] = len(self.writes)
        self.writes.append(name)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.reads.append(node.id)
        else:
            self._record_write(node.id)

    def visit_FunctionDef(self, node) -> None:
        return

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        if isinstance(node.target, ast.Name):
            self.reads.append(node.target.id)
        else:
            self.visit(node.target)
        self.visit(node.value)
        if isinstance(node.target, ast.Name):
            self._record_write(node.target.id)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.annotation is not None:
            self.visit(node.annotation)
        if node.value is not None:
            self.visit(node.value)
            self.visit(node.target)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is not None:
            self.visit(node.type)
        if node.name:
            self._record_write(node.name)
        for statement in node.body:
            self.visit(statement)

    def visit_MatchAs(self, node: ast.MatchAs) -> None:
        if node.pattern is not None:
            self.visit(node.pattern)
        if node.name:
            self._record_write(node.name)

    def visit_MatchStar(self, node: ast.MatchStar) -> None:
        if node.name:
            self._record_write(node.name)

    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        for key in node.keys:
            self.visit(key)
        for pattern in node.patterns:
            self.visit(pattern)
        if node.rest:
            self._record_write(node.rest)

    def _visit_comp(self, node) -> None:
        for generator in node.generators:
            self.visit(generator.iter)
            for condition in generator.ifs:
                self.visit(condition)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            self.visit(node.value)
        else:
            self.visit(node.elt)

    visit_ListComp = _visit_comp
    visit_SetComp = _visit_comp
    visit_DictComp = _visit_comp
    visit_GeneratorExp = _visit_comp


def _split_collect(stmts) -> _SplitNameCollector:
    collector = _SplitNameCollector()
    for statement in stmts:
        collector.visit(statement)
    return collector


def _split_chunk_writes(stmts) -> list[str]:
    collector = _split_collect(stmts)
    ordered: list[str] = []
    for name in collector.writes:
        if name not in ordered:
            ordered.append(name)
    return ordered


def _split_definite(stmts) -> set[str]:
    assigned: set[str] = set()
    for statement in stmts:
        assigned |= _split_definite_stmt(statement)
    return assigned


def _split_definite_stmt(statement) -> set[str]:
    if isinstance(statement, ast.Assign):
        names: set[str] = set()
        for target in statement.targets:
            names |= _split_target_names(target)
        return names
    if isinstance(statement, ast.AnnAssign):
        return _split_target_names(statement.target) if statement.value is not None else set()
    if isinstance(statement, ast.AugAssign):
        return _split_target_names(statement.target)
    if isinstance(statement, (ast.With, ast.AsyncWith)):
        names: set[str] = set()
        for item in statement.items:
            if item.optional_vars is not None:
                names |= _split_target_names(item.optional_vars)
        names |= _split_definite(statement.body)
        return names
    if isinstance(statement, ast.If) and statement.orelse:
        return _split_definite(statement.body) & _split_definite(statement.orelse)
    return set()


def _split_is_direct_assign(statement, name: str) -> bool:
    if isinstance(statement, ast.Assign):
        if len(statement.targets) != 1:
            return False
        return name in _split_target_names(statement.targets[0])
    if isinstance(statement, ast.AnnAssign):
        return statement.value is not None and name in _split_target_names(statement.target)
    return False


def _split_binds_before_body(statement, name: str) -> bool:
    if isinstance(statement, (ast.For, ast.AsyncFor)):
        return name in _split_target_names(statement.target)
    if isinstance(statement, (ast.With, ast.AsyncWith)):
        return any(
            item.optional_vars is not None and name in _split_target_names(item.optional_vars)
            for item in statement.items
        )
    if isinstance(statement, (ast.Try, ast.TryStar)):
        return any(handler.name == name for handler in statement.handlers)
    if isinstance(statement, ast.Match):
        return True
    return False


def _split_live_out(chunks, position: int, remainder) -> set[str]:
    later = [statement for chunk in chunks[position + 1:] for statement in chunk]
    later.extend(remainder)
    return set(_split_collect(later).reads) if later else set()


def _split_returned_names(chunk, live_out: set[str]) -> list[str]:
    return [name for name in _split_chunk_writes(chunk) if name in live_out]


def _split_arg_names(args: ast.arguments) -> set[str]:
    names = {arg.arg for arg in args.posonlyargs + args.args + args.kwonlyargs}
    if args.vararg is not None:
        names.add(args.vararg.arg)
    if args.kwarg is not None:
        names.add(args.kwarg.arg)
    return names


def _split_has_bare_jump(stmts) -> bool:
    stack = [(statement, 0) for statement in stmts]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            for child in ast.iter_child_nodes(node):
                stack.append((child, depth + 1))
            continue
        if isinstance(node, (ast.Break, ast.Continue)) and depth == 0:
            return True
        for child in ast.iter_child_nodes(node):
            stack.append((child, depth))
    return False


def _split_analyze_chunk(stmts, live_out, bound_before) -> "tuple[list[str], str | None]":
    if len(stmts) < 2:
        return [], "too-small"
    for sub in _cfg_walk_local(stmts):
        if isinstance(sub, (ast.Global, ast.Nonlocal)):
            return [], "global"
        if isinstance(sub, (ast.Import, ast.ImportFrom)):
            return [], "import"
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return [], "definition"
        if isinstance(sub, (ast.Return, ast.Yield, ast.YieldFrom)):
            return [], "control-flow"
        if isinstance(sub, ast.NamedExpr):
            return [], "walrus"
        if isinstance(sub, ast.Delete):
            return [], "delete"
        if isinstance(sub, ast.Call) and _split_call_name(sub) in _SPLIT_FORBIDDEN_CALLS:
            return [], "introspection"
        if isinstance(sub, ast.Name) and sub.id == "__class__":
            return [], "class-cell"
    collector = _split_collect(stmts)
    write_set = set(collector.writes)
    read_set = set(collector.reads)
    first_write: dict[str, int] = {}
    first_read: dict[str, int] = {}
    for index, statement in enumerate(stmts):
        piece = _SplitNameCollector()
        piece.visit(statement)
        for name in piece.writes:
            first_write.setdefault(name, index)
        for name in piece.reads:
            first_read.setdefault(name, index)
    definite = _split_definite(stmts)
    params: list[str] = []
    for name in _split_chunk_writes(stmts):
        needs_param = False
        binder_ok = False
        reason = "partial-write"
        if name in read_set:
            write_index = first_write.get(name)
            read_index = first_read.get(name)
            if write_index is None or read_index is None or write_index > read_index:
                needs_param = True
                reason = "read-before-write"
            elif write_index == read_index:
                if _split_binds_before_body(stmts[write_index], name):
                    binder_ok = True
                else:
                    needs_param = True
                    reason = "read-before-write"
        if name not in definite and (name in live_out or (name in read_set and not binder_ok)):
            needs_param = True
        if not needs_param:
            continue
        if name not in bound_before:
            return [], reason
        params.append(name)
    if not (write_set & live_out) <= (definite | set(params)):
        return [], "partial-write"
    return params, None


def _split_is_async_chunk(stmts) -> bool:
    return any(
        isinstance(sub, (ast.Await, ast.AsyncFor, ast.AsyncWith))
        for sub in _cfg_walk_local(stmts)
    )


def _split_prefix_length(body) -> int:
    for index, statement in enumerate(body):
        for sub in _cfg_walk_local([statement]):
            if isinstance(sub, (ast.Return, ast.Yield, ast.YieldFrom)):
                return index
    return len(body)


def _split_args(params: list[str]) -> ast.arguments:
    return ast.arguments(
        posonlyargs=[], args=[ast.arg(arg=name) for name in params], vararg=None,
        kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[],
    )


def _split_return_expr(writes: list[str]) -> ast.expr:
    if len(writes) == 1:
        return ast.Name(id=writes[0], ctx=ast.Load())
    return ast.Tuple(
        elts=[ast.Name(id=name, ctx=ast.Load()) for name in writes],
        ctx=ast.Load(),
    )


def _split_store_target(writes: list[str]) -> ast.expr:
    if len(writes) == 1:
        return ast.Name(id=writes[0], ctx=ast.Store())
    return ast.Tuple(
        elts=[ast.Name(id=name, ctx=ast.Store()) for name in writes],
        ctx=ast.Store(),
    )


class _SplitTransformer(ast.NodeTransformer):
    def __init__(self, owner: "Obfuscator", ctx: PassContext) -> None:
        self.owner = owner
        self.ctx = ctx
        self.rng = ctx.rng_for("split")

    def _note_skip(self, reason: str) -> None:
        key = f"split.skipped.{reason}"
        self.ctx.stats[key] = self.ctx.stats.get(key, 0) + 1

    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        return self.split_function(node)

    def visit_AsyncFunctionDef(self, node):
        self.generic_visit(node)
        return self.split_function(node)

    def split_function(self, node):
        self._split_top_level(node)
        self._outline_loops(node)
        return node

    def _chunk_bound(self, region, start: int, arg_names: set[str]) -> set[str]:
        return arg_names | _split_definite(region[:start])

    def _candidate_valid(self, candidate, starts, region, remainder, arg_names) -> bool:
        for position, chunk in enumerate(candidate):
            bound = self._chunk_bound(region, starts[position], arg_names)
            live_out = _split_live_out(candidate, position, remainder)
            if _split_analyze_chunk(chunk, live_out, bound)[1] is not None:
                return False
        return True

    def _make_helper(self, chunk, params, returned):
        helper_name = self.ctx.new_name("p")
        helper_body = list(chunk)
        if returned:
            helper_body.append(ast.Return(value=_split_return_expr(returned)))
        is_async = _split_is_async_chunk(chunk)
        helper_class = ast.AsyncFunctionDef if is_async else ast.FunctionDef
        helper = helper_class(
            name=helper_name,
            args=_split_args(params),
            body=helper_body,
            decorator_list=[],
            returns=None,
        )
        call: ast.expr = ast.Call(
            func=ast.Name(id=helper_name, ctx=ast.Load()),
            args=[ast.Name(id=name, ctx=ast.Load()) for name in params],
            keywords=[],
        )
        if is_async:
            call = ast.Await(value=call)
        if returned:
            statement: ast.stmt = ast.Assign(
                targets=[_split_store_target(returned)], value=call,
            )
        else:
            statement = ast.Expr(value=call)
        return helper, statement

    def _split_top_level(self, node) -> None:
        doc, body = _cfg_extract_docstring(node.body)
        if len(body) < 4:
            return
        prefix_length = _split_prefix_length(body)
        region = body[:prefix_length]
        remainder = body[prefix_length:]
        if len(region) < self.owner.split_min or len(region) < 4:
            return
        upper = min(max(1, int(self.owner.split_max)), len(region) // 2)
        if upper < 1:
            return
        arg_names = _split_arg_names(node.args)
        chunks = None
        starts: list[int] = []
        for _ in range(8):
            count = self.rng.randint(1, upper)
            if count >= len(region):
                continue
            cuts = sorted(self.rng.sample(range(1, len(region)), count))
            boundaries = [0] + cuts + [len(region)]
            candidate = [
                region[boundaries[i]:boundaries[i + 1]]
                for i in range(len(boundaries) - 1)
            ]
            if any(len(chunk) < 2 for chunk in candidate):
                continue
            candidate_starts = boundaries[:-1]
            if not self._candidate_valid(candidate, candidate_starts, region, remainder, arg_names):
                continue
            chunks = candidate
            starts = candidate_starts
            break
        if chunks is None:
            for cut in range(2, len(region) - 1):
                candidate = [region[:cut], region[cut:]]
                candidate_starts = [0, cut]
                if not self._candidate_valid(candidate, candidate_starts, region, remainder, arg_names):
                    continue
                chunks = candidate
                starts = candidate_starts
                break
        if chunks is None:
            self._note_skip("chunk-invalid")
            return

        helpers: list[ast.stmt] = []
        replacements: list[ast.stmt] = []
        for position, chunk in enumerate(chunks):
            bound = self._chunk_bound(region, starts[position], arg_names)
            live_out = _split_live_out(chunks, position, remainder)
            params, reason = _split_analyze_chunk(chunk, live_out, bound)
            if reason is not None:
                self._note_skip(reason)
                return
            returned = _split_returned_names(chunk, live_out)
            helper, statement = self._make_helper(chunk, params, returned)
            helpers.append(helper)
            replacements.append(statement)

        node.body = ([doc] if doc is not None else []) + helpers + replacements + remainder
        self.ctx.stats["functions_split"] = self.ctx.stats.get("functions_split", 0) + 1
        self.ctx.stats["split_chunks"] = self.ctx.stats.get("split_chunks", 0) + len(chunks)

    def _outline_loops(self, node) -> None:
        if not self.owner.split_loops or self.owner.split_max <= 0:
            return
        doc, body = _cfg_extract_docstring(node.body)
        arg_names = _split_arg_names(node.args)
        limit = max(1, int(self.owner.split_max))
        helpers: list[ast.stmt] = []
        outlined = 0
        for index, statement in enumerate(body):
            if outlined >= limit:
                break
            if not isinstance(statement, (ast.For, ast.AsyncFor, ast.While)):
                continue
            loop_body = list(statement.body)
            if len(loop_body) < max(3, self.owner.split_min // 2):
                continue
            if _split_has_bare_jump(loop_body):
                self._note_skip("loop-jump")
                continue
            bound = arg_names | _split_definite(body[:index])
            if isinstance(statement, (ast.For, ast.AsyncFor)):
                bound |= _split_target_names(statement.target)
            live_reads: set[str] = set()
            if isinstance(statement, ast.While):
                live_reads |= set(_split_collect([statement.test]).reads)
            else:
                live_reads |= set(_split_collect([statement.iter]).reads)
            if statement.orelse:
                live_reads |= set(_split_collect(statement.orelse).reads)
            if index + 1 < len(body):
                live_reads |= set(_split_collect(body[index + 1:]).reads)
            params, reason = _split_analyze_chunk(loop_body, live_reads, bound)
            if reason is not None:
                self._note_skip("loop-invalid")
                continue
            returned = _split_returned_names(loop_body, live_reads)
            helper, statement_call = self._make_helper(loop_body, params, returned)
            helpers.append(helper)
            statement.body = [statement_call]
            outlined += 1
        if outlined:
            node.body = ([doc] if doc is not None else []) + helpers + body
            self.ctx.stats["functions_split"] = self.ctx.stats.get("functions_split", 0) + 1
            self.ctx.stats["split_chunks"] = self.ctx.stats.get("split_chunks", 0) + outlined


class SplitPass(PipelinePass):
    name = "split"

    def enabled(self, ctx: PassContext) -> bool:
        return ctx.obfuscator.function_split

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        return _SplitTransformer(ctx.obfuscator, ctx).visit(tree)


# ============================================================
# 调用间接化
# ============================================================


class _BindingCollector:
    def __init__(self) -> None:
        self.bound: set[str] = set()
        self.globals: set[str] = set()
        self.nonlocals: set[str] = set()

    def collect(self, nodes) -> "_BindingCollector":
        stack = list(nodes)
        while stack:
            node = stack.pop()
            if isinstance(node, ast.Global):
                self.globals.update(node.names)
            elif isinstance(node, ast.Nonlocal):
                self.nonlocals.update(node.names)
            elif isinstance(node, ast.ExceptHandler):
                if node.name:
                    self.bound.add(node.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.bound.add(node.name)
            elif isinstance(node, ast.Lambda):
                continue
            elif isinstance(node, ast.alias):
                self.bound.add((node.asname or node.name).split(".", 1)[0])
            elif isinstance(node, (ast.MatchAs, ast.MatchStar)):
                if node.name:
                    self.bound.add(node.name)
            elif isinstance(node, ast.MatchMapping):
                if node.rest:
                    self.bound.add(node.rest)
            elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                self.bound.add(node.id)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            stack.extend(ast.iter_child_nodes(node))
        self.bound -= self.globals
        self.bound -= self.nonlocals
        return self


def _indirect_arg_names(args: ast.arguments) -> set[str]:
    names = {arg.arg for arg in args.posonlyargs + args.args + args.kwonlyargs}
    if args.vararg is not None:
        names.add(args.vararg.arg)
    if args.kwarg is not None:
        names.add(args.kwarg.arg)
    return names


def _indirect_target_names(target) -> set[str]:
    return _split_target_names(target)


class _IndirectTransformer(ast.NodeTransformer):
    def __init__(self, owner: "Obfuscator", mapping: dict[str, int], getter_name: str) -> None:
        self.owner = owner
        self.mapping = mapping
        self.getter_name = getter_name
        self.scopes: list[tuple[set[str], set[str]]] = []

    def _shadowed(self, name: str) -> bool:
        for bound, globals_decl in reversed(self.scopes):
            if name in globals_decl:
                return False
            if name in bound:
                return True
        return False

    def _visit_arguments(self, args: ast.arguments, visit_defaults: bool) -> None:
        if visit_defaults:
            args.defaults = [self.visit(item) for item in args.defaults]
            args.kw_defaults = [
                self.visit(item) if item is not None else None
                for item in args.kw_defaults
            ]
        for arg in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs):
            if arg.annotation is not None:
                arg.annotation = self.visit(arg.annotation)
        if args.vararg is not None and args.vararg.annotation is not None:
            args.vararg.annotation = self.visit(args.vararg.annotation)
        if args.kwarg is not None and args.kwarg.annotation is not None:
            args.kwarg.annotation = self.visit(args.kwarg.annotation)

    def visit_FunctionDef(self, node):
        node.decorator_list = [self.visit(item) for item in node.decorator_list]
        self._visit_arguments(node.args, visit_defaults=True)
        if node.returns is not None:
            node.returns = self.visit(node.returns)
        collector = _BindingCollector().collect(node.body)
        self.scopes.append((collector.bound | _indirect_arg_names(node.args), collector.globals))
        try:
            node.body = [self.visit(statement) for statement in node.body]
        finally:
            self.scopes.pop()
        return node

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        node.decorator_list = [self.visit(item) for item in node.decorator_list]
        node.bases = [self.visit(item) for item in node.bases]
        node.keywords = [self.visit(item) for item in node.keywords]
        collector = _BindingCollector().collect(node.body)
        self.scopes.append((collector.bound, collector.globals))
        try:
            node.body = [self.visit(statement) for statement in node.body]
        finally:
            self.scopes.pop()
        return node

    def visit_Lambda(self, node):
        self._visit_arguments(node.args, visit_defaults=True)
        self.scopes.append((_indirect_arg_names(node.args), set()))
        try:
            node.body = self.visit(node.body)
        finally:
            self.scopes.pop()
        return node

    def _visit_comp(self, node):
        bound: set[str] = set()
        for generator in node.generators:
            bound |= _indirect_target_names(generator.target)
        for generator in node.generators:
            generator.iter = self.visit(generator.iter)
            generator.ifs = [self.visit(item) for item in generator.ifs]
        self.scopes.append((bound, set()))
        try:
            if isinstance(node, ast.DictComp):
                node.key = self.visit(node.key)
                node.value = self.visit(node.value)
            else:
                node.elt = self.visit(node.elt)
        finally:
            self.scopes.pop()
        return node

    visit_ListComp = _visit_comp
    visit_SetComp = _visit_comp
    visit_DictComp = _visit_comp
    visit_GeneratorExp = _visit_comp

    def visit_Name(self, node: ast.Name):
        if (
            isinstance(node.ctx, ast.Load)
            and node.id in self.mapping
            and not self._shadowed(node.id)
        ):
            self.owner.stats["indirect_refs"] = (
                self.owner.stats.get("indirect_refs", 0) + 1
            )
            return ast.Call(
                func=ast.Name(id=self.getter_name, ctx=ast.Load()),
                args=[ast.Constant(value=self.mapping[node.id])],
                keywords=[],
            )
        return node

    def visit_Call(self, node: ast.Call):
        self.generic_visit(node)
        func = node.func
        if (
            isinstance(func, ast.Call)
            and isinstance(func.func, ast.Name)
            and func.func.id == self.getter_name
        ):
            self.owner.stats["calls_indirected"] = (
                self.owner.stats.get("calls_indirected", 0) + 1
            )
        return node


def _module_preamble_end(body) -> int:
    index = 0
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        index = 1
    while index < len(body):
        statement = body[index]
        if isinstance(statement, ast.ImportFrom) and statement.module == "__future__":
            index += 1
        else:
            break
    return index


def _indirect_preamble(mapping: dict[str, int], table_name: str, getter_name: str, globals_name: str) -> list[ast.stmt]:
    capture = ast.Assign(
        targets=[ast.Name(id=globals_name, ctx=ast.Store())],
        value=ast.Call(func=ast.Name(id="globals", ctx=ast.Load()), args=[], keywords=[]),
    )
    table = ast.Assign(
        targets=[ast.Name(id=table_name, ctx=ast.Store())],
        value=ast.Dict(
            keys=[ast.Constant(value=key) for key in mapping.values()],
            values=[ast.Constant(value=name[::-1]) for name in mapping.keys()],
        ),
    )
    inner = ast.Subscript(
        value=ast.Name(id=table_name, ctx=ast.Load()),
        slice=ast.Name(id="_k", ctx=ast.Load()),
        ctx=ast.Load(),
    )
    reversed_name = ast.Subscript(
        value=inner,
        slice=ast.Slice(lower=None, upper=None, step=ast.Constant(value=-1)),
        ctx=ast.Load(),
    )
    lookup = ast.Subscript(
        value=ast.Name(id=globals_name, ctx=ast.Load()),
        slice=reversed_name,
        ctx=ast.Load(),
    )
    getter = ast.FunctionDef(
        name=getter_name,
        args=ast.arguments(
            posonlyargs=[], args=[ast.arg(arg="_k")], vararg=None,
            kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[],
        ),
        body=[ast.Return(value=lookup)],
        decorator_list=[],
        returns=None,
    )
    return [capture, table, getter]


class CallIndirectPass(PipelinePass):
    name = "indirect"

    def enabled(self, ctx: PassContext) -> bool:
        return ctx.obfuscator.call_indirect

    def run(self, tree: ast.Module, ctx: PassContext) -> ast.Module:
        targets: list[str] = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("__") and node.name.endswith("__"):
                    continue
                targets.append(node.name)
        if not targets:
            return tree
        rng = ctx.rng_for("indirect")
        keys = rng.sample(range(1, 1 << 30), len(targets))
        mapping = dict(zip(targets, keys))
        table_name = ctx.new_name("T")
        getter_name = ctx.new_name("L")
        globals_name = ctx.new_name("G")
        tree = _IndirectTransformer(ctx.obfuscator, mapping, getter_name).visit(tree)
        preamble = _indirect_preamble(mapping, table_name, getter_name, globals_name)
        index = _module_preamble_end(tree.body)
        tree.body[index:index] = preamble
        ctx.stats["indirect_targets"] = ctx.stats.get("indirect_targets", 0) + len(mapping)
        return tree


# ============================================================
# 可用开关与档位组合
# ============================================================

_ALL_OPTIONS: dict[str, str] = {
    "var-rename": "var_rename",
    "func-rename": "func_rename",
    "class-rename": "class_rename",
    "string-encode": "string_encode",
    "string-multi-round": "string_multi_round",
    "number-obfuscate": "number_obfuscate",
    "float-obfuscate": "float_obfuscate",
    "container-obfuscate": "container_obfuscate",
    "bytes-obfuscate": "bytes_obfuscate",
    "junk-code": "junk_code",
    "opaque-predicates": "opaque_predicates",
    "dead-code": "dead_code",
    "control-flatten": "control_flatten",
    "cfg-flatten": "cfg_flatten",
    "function-split": "function_split",
    "call-indirect": "call_indirect",
    "import-hide": "import_hide",
    "homoglyph-names": "homoglyph_names",
    "bool-obscure": "bool_obscure",
    "expr-wrap": "expr_wrap",
    "binop-wrap": "binop_wrap",
    "conditional-wrap": "conditional_wrap",
    "dynamic-attrs": "dynamic_attrs",
    "scramble-annotations": "scramble_annotations",
    "fstring-obfuscate": "fstring_obfuscate",
}


def _apply_option_string(preset: dict, opt_str: str | None) -> dict:
    if not opt_str:
        return preset
    for token in opt_str.split(","):
        token = token.strip()
        if not token:
            continue
        if token.startswith("+"):
            name = token[1:].strip()
            opt = _ALL_OPTIONS.get(name)
            if opt is None:
                raise ValueError(f"未知选项: '{name}'，可选: {', '.join(_ALL_OPTIONS.keys())}")
            preset[name] = True
        elif token.startswith("-"):
            name = token[1:].strip()
            opt = _ALL_OPTIONS.get(name)
            if opt is None:
                raise ValueError(f"未知选项: '{name}'，可选: {', '.join(_ALL_OPTIONS.keys())}")
            preset[name] = False
        else:
            opt = _ALL_OPTIONS.get(token)
            if opt is None:
                raise ValueError(f"未知选项: '{token}'，可选: {', '.join(_ALL_OPTIONS.keys())}")
            preset[token] = not preset.get(token, False)
    return preset


# ============================================================
# 文件读写
# ============================================================

class SourceObfuscator(Protocol):
    def obfuscate(self, code: str) -> str: ...


def default_output_path(path: str | Path) -> Path:
    source = Path(path)
    return source.with_name(source.stem + "_obfuscated.py") if source.suffix.lower() == ".py" else Path(str(source) + "_obfuscated.py")


def read_python_source(path: str | Path) -> str:
    # tokenize.open 会遵循 PEP 263 编码声明、BOM 与 UTF-8 默认值。
    with tokenize.open(path) as stream:
        return stream.read()


def same_file(input_path: Path, output_path: Path) -> bool:
    if os.path.normcase(os.path.abspath(input_path)) == os.path.normcase(os.path.abspath(output_path)):
        return True
    try:
        return input_path.samefile(output_path)
    except (OSError, ValueError):
        return False


def obfuscate_file(
    input_path: str | Path,
    output_path: str | Path | None,
    obfuscator: SourceObfuscator,
) -> tuple[str, str]:
    """转换 Python 文件并原子写入合法的 UTF-8 输出。

    解码、语法、混淆或临时文件写入失败时不会触碰输出文件；
    输入文件本身永远不能作为输出。
    """
    source_path = Path(input_path)
    target = Path(output_path) if output_path is not None else default_output_path(source_path)
    if same_file(source_path, target):
        raise ValueError("输入文件与输出文件不能相同")
    source = read_python_source(source_path)
    if not source.strip():
        raise ValueError("输入文件为空")
    output = obfuscator.obfuscate(source)
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", suffix=".py",
            prefix=f".{target.name}.", dir=target.parent, delete=False,
        ) as stream:
            temp_name = stream.name
            stream.write(output)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
        temp_name = None
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
    return source, output


# ============================================================
# 命令行接口
# ============================================================

def parse_args() -> Namespace:
    parser = ArgumentParser(
        description=" Python 代码混淆器 — 三档强度：轻量 / 中度 / 重度",
    )
    parser.add_argument("input", help="输入文件路径")
    parser.add_argument("-o", "--output", help="输出文件路径（默认: 输入文件名_obfuscated.py）")
    parser.add_argument(
        "-l", "--level",
        choices=["light", "standard", "heavy"],
        default="standard",
        help="混淆强度档位: light(轻量), standard(中度, 默认), heavy(重度)",
    )
    parser.add_argument(
        "-O", "--opt",
        help=(
            "功能开关，逗号分隔。可选名称: "
            "var-rename, func-rename, class-rename, string-encode, "
            "number-obfuscate, float-obfuscate, container-obfuscate, bytes-obfuscate, "
            "junk-code, opaque-predicates, dead-code, "
            "control-flatten, cfg-flatten, function-split, call-indirect, import-hide, homoglyph-names, bool-obscure, "
            "expr-wrap, binop-wrap, conditional-wrap, dynamic-attrs, "
            "string-multi-round, scramble-annotations, fstring-obfuscate。"
            "前缀: +开启 -关闭 (无前缀=取反)。"
        ),
    )
    parser.add_argument(
        "--keep-doc",
        action="store_true",
        help="保留文档字符串（默认删除）",
    )
    parser.add_argument("--seed", type=int, help="设置随机种子（可重现混淆结果）")
    parser.add_argument("-q", "--quiet", action="store_true", help="静默模式，只输出一行结果")
    return parser.parse_args()


def _format_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def build_obfuscator(
    level: str, *, opt: str | None = None, keep_doc: bool = False, seed: int | None = None,
) -> Obfuscator:
    preset = _apply_option_string(LEVEL_PRESETS[level].copy(), opt)
    if keep_doc:
        preset["strip-docstrings"] = False

    instance = Obfuscator(
        var_rename=preset["var-rename"],
        func_rename=preset["func-rename"],
        class_rename=preset["class-rename"],
        string_encode=preset["string-encode"],
        string_multi_round=preset.get("string-multi-round", False),
        number_obfuscate=preset["number-obfuscate"],
        float_obfuscate=preset.get("float-obfuscate", False),
        container_obfuscate=preset.get("container-obfuscate", False),
        bytes_obfuscate=preset.get("bytes-obfuscate", False),
        junk_code=preset["junk-code"],
        junk_count=preset["junk-count"],
        opaque_predicates=preset["opaque-predicates"],
        opaque_prob=preset["opaque-prob"],
        dead_code=preset["dead-code"],
        control_flatten=preset["control-flatten"],
        cfg_flatten=preset.get("cfg-flatten", False),
        function_split=preset.get("function-split", False),
        call_indirect=preset.get("call-indirect", False),
        split_max=preset.get("split-max", 0),
        split_min=preset.get("split-min", 12),
        split_loops=preset.get("split-loops", False),
        cfg_decoy=preset.get("cfg-decoy", 0),
        cfg_max_blocks=preset.get("cfg-max-blocks", 256),
        cfg_dispatch=preset.get("cfg-dispatch", "auto"),
        import_hide=preset["import-hide"],
        homoglyph_names=preset["homoglyph-names"],
        bool_obscure=preset["bool-obscure"],
        expr_wrap=preset["expr-wrap"],
        binop_wrap=preset["binop-wrap"],
        conditional_wrap=preset["conditional-wrap"],
        dynamic_attrs=preset["dynamic-attrs"],
        scramble_annotations=preset.get("scramble-annotations", False),
        fstring_obfuscate=preset.get("fstring-obfuscate", False),
        strip_docstrings=preset["strip-docstrings"],
        string_methods=preset["string-methods"],
        seed=seed,
        randomized_flatten=level == "heavy",
    )
    instance.level = level
    instance._config = ObfuscationConfig(
        level=level,
        seed=seed,
        flags={key: bool(value) for key, value in preset.items() if isinstance(value, bool)},
    )
    return instance


def _build_obfuscator_from_args(args: Namespace) -> Obfuscator:
    return build_obfuscator(args.level, opt=args.opt, keep_doc=args.keep_doc, seed=args.seed)


def main() -> int:
    args = parse_args()
    out_path = args.output or default_output_path(args.input)

    start_time = time.perf_counter()
    try:
        obf = _build_obfuscator_from_args(args)
        source, obfuscated = obfuscate_file(args.input, out_path, obf)
    except SyntaxError as exc:
        print(f"错误: 输入文件存在语法错误 — {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"错误: 混淆过程失败 — {exc}", file=sys.stderr)
        return 1
    elapsed = time.perf_counter() - start_time
    src_lines = source.count("\n") + 1
    out_lines = obfuscated.count("\n") + 1
    ratio = (len(obfuscated) / len(source) - 1) * 100 if len(source) > 0 else 0

    preset_label = LEVEL_PRESETS[args.level]["label"]

    if args.quiet:
        print(f"完成: {args.input} -> {out_path} (档位: {preset_label}, +{ratio:.0f}%)")
        return 0

    print(f"混淆完成!")
    print(f"  输入文件:    {args.input}")
    print(f"  输出文件:    {out_path}")
    print(f"  混淆档位:    {preset_label} ({args.level})")
    print(f"  原始大小:    {_format_bytes(len(source.encode('utf-8')))} ({src_lines} 行)")
    print(f"  混淆后大小:  {_format_bytes(len(obfuscated.encode('utf-8')))} ({out_lines} 行)")
    print(f"  膨胀率:      +{ratio:.1f}%")
    print(f"  耗时:        {elapsed*1000:.0f} ms")
    print(f"  -----------------------------")
    for key, label in [
        ("vars_renamed", "变量重命名"),
        ("funcs_renamed", "函数重命名"),
        ("classes_renamed", "类名重命名"),
        ("strings_encoded", "字符串编码"),
        ("multi_round_strings", "多轮字符串编码"),
        ("numbers_obfuscated", "数字混淆"),
        ("floats_obfuscated", "浮点数混淆"),
        ("containers_obfuscated", "容器混淆"),
        ("bytes_obfuscated", "字节串混淆"),
        ("bools_obscured", "布尔值混淆"),
        ("junk_blocks", "垃圾代码块"),
        ("opaque_predicates", "不透明谓词"),
        ("dead_code_injected", "死代码注入"),
        ("flattened_blocks", "扁平化块"),
        ("cfg.functions", "CFG 状态机函数"),
        ("cfg.blocks", "CFG 基本块"),
        ("cfg.atomic_loops", "CFG 原子循环"),
        ("functions_split", "函数拆分"),
        ("split_chunks", "拆分块"),
        ("calls_indirected", "间接调用"),
        ("indirect_targets", "间接目标"),
        ("indirect_refs", "间接引用"),
        ("hidden_imports", "隐藏导入"),
        ("exprs_wrapped", "表达式包裹"),
        ("binops_wrapped", "二元运算包裹"),
        ("conditionals_wrapped", "条件表达式重排"),
        ("bool_tests_rewritten", "布尔条件重写"),
        ("attrs_dynamic", "动态属性"),
        ("annotations_scrambled", "类型注解剥离"),
        ("fstrings_obfuscated", "f-string混淆"),
    ]:
        v = obf.stats.get(key, 0)
        if v:
            print(f"  {label}: {v}")
    for key in sorted(obf.stats):
        if key.startswith("cfg.skipped.") or key.startswith("split.skipped."):
            if obf.stats[key]:
                print(f"  跳过({key}): {obf.stats[key]}")
    print(f"  -----------------------------")
    return 0


if __name__ == "__main__":
    sys.exit(main())
