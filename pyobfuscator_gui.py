
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
from time import perf_counter
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from pyobfuscator import (
    LEVEL_PRESETS,
    build_obfuscator,
    default_output_path,
    obfuscate_file,
    same_file,
)


OPTIONS = {
    "var-rename": "变量重命名", "func-rename": "函数重命名", "class-rename": "类名重命名",
    "string-encode": "字符串编码", "string-multi-round": "多轮字符串编码", "bytes-obfuscate": "字节串混淆",
    "number-obfuscate": "整数混淆", "float-obfuscate": "浮点数混淆", "container-obfuscate": "容器混淆",
    "junk-code": "垃圾代码", "dead-code": "死代码注入", "opaque-predicates": "不透明谓词",
    "control-flatten": "旧版控制流扁平化", "cfg-flatten": "通用CFG状态机",
    "function-split": "函数拆分", "call-indirect": "调用间接化",
    "import-hide": "导入隐藏", "homoglyph-names": "同形字命名",
    "bool-obscure": "布尔值混淆", "expr-wrap": "表达式包裹", "binop-wrap": "二元运算包裹",
    "conditional-wrap": "条件表达式重排",
    "dynamic-attrs": "动态属性", "scramble-annotations": "类型注解剥离", "fstring-obfuscate": "f-string 混淆",
    "string-pool": "字符串常量池", "key-split": "密钥拆分", "literal-sweep": "字面量收尾扫描",
    "pool-chain": "池记忆链", "mba": "MBA 表达式混淆", "cfg-state-encode": "状态号编码", "exc-flow": "异常驱动跳转",
}


@dataclass(frozen=True, slots=True)
class Job:
    source: Path
    target: Path
    level: str
    options: str
    keep_doc: bool
    seed: int | None


@dataclass(frozen=True, slots=True)
class Result:
    elapsed: float
    source_bytes: int
    output_bytes: int


def run_job(job: Job, results: SimpleQueue[Result | Exception]) -> None:
    started = perf_counter()
    try:
        engine = build_obfuscator(job.level, opt=job.options, keep_doc=job.keep_doc, seed=job.seed)
        source, output = obfuscate_file(job.source, job.target, engine)
        results.put(Result(perf_counter() - started, len(source.encode("utf-8")), len(output.encode("utf-8"))))
    except Exception as exc:
        results.put(exc)


class ObfuscatorWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.results: SimpleQueue[Result | Exception] = SimpleQueue()
        self.job: Job | None = None
        self.closing = False
        self.automatic_output = True
        self.setting_output = False
        self.controls: list[ttk.Widget] = []
        self.source = tk.StringVar(root)
        self.target = tk.StringVar(root)
        self.level = tk.StringVar(root, "standard")
        self.seed = tk.StringVar(root)
        self.keep_doc = tk.BooleanVar(root)
        self.options = {key: tk.BooleanVar(root) for key in OPTIONS}
        self.run_status = tk.StringVar(root, "请选择 Python 源文件")
        self.result_path = tk.StringVar(root)
        self.result_detail = tk.StringVar(root)

        root.title("PyObfuscator · Python 3.11")
        root.geometry("910x780")
        root.minsize(720, 740)
        root.configure(background="#eef2f7")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.configure_styles()
        self.build()
        self.apply_preset()
        self.source.trace_add("write", self.update_default_output)
        self.target.trace_add("write", self.track_output)

    def configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Page.TFrame", background="#eef2f7")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("Header.TFrame", background="#172843")
        style.configure("Title.TLabel", background="#172843", foreground="#ffffff", font=("Segoe UI", 22, "bold"))
        style.configure("Version.TLabel", background="#172843", foreground="#c1d5f1", font=("Segoe UI", 10))
        style.configure("TLabel", background="#ffffff", foreground="#18283e", font=("TkDefaultFont", 10))
        style.configure("Heading.TLabel", font=("TkDefaultFont", 11, "bold"))
        style.configure("Detail.TLabel", foreground="#4e6079")
        style.configure("TCheckbutton", background="#ffffff", padding=(0, 3))
        style.configure("TRadiobutton", background="#ffffff")
        style.configure("TButton", padding=(10, 5))
        style.configure("Run.TButton", background="#2056c5", foreground="#ffffff", font=("TkDefaultFont", 10, "bold"))
        style.map("Run.TButton", background=[("disabled", "#d8e0eb"), ("active", "#1745a6")],
                  foreground=[("disabled", "#4e6079")])
        style.configure("Horizontal.TProgressbar", background="#2056c5", troughcolor="#e5ecf6", thickness=5)

    def build(self) -> None:
        header = ttk.Frame(self.root, style="Header.TFrame", padding=(25, 13))
        header.pack(fill="x")
        ttk.Label(header, text="PyObfuscator", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="Python 3.11", style="Version.TLabel").pack(side="right")

        page = ttk.Frame(self.root, style="Page.TFrame", padding=(20, 14))
        page.pack(fill="both", expand=True)
        files = ttk.Frame(page, style="Card.TFrame", padding=(16, 10))
        files.pack(fill="x", pady=(0, 9))
        files.columnconfigure(1, weight=1)
        ttk.Label(files, text="文件", style="Heading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.path_row(files, 1, "源文件", self.source, self.choose_source)
        self.path_row(files, 2, "输出文件", self.target, self.choose_target)

        settings = ttk.Frame(page, style="Card.TFrame", padding=(16, 10))
        settings.pack(fill="x", pady=(0, 9))
        labels = ttk.Frame(settings, style="Card.TFrame")
        labels.pack(fill="x")
        ttk.Label(labels, text="混淆设置", style="Heading.TLabel").pack(side="left")
        self.advanced_button = ttk.Button(labels, text="展开高级选项", command=self.toggle_advanced)
        self.advanced_button.pack(side="right")
        row = ttk.Frame(settings, style="Card.TFrame")
        row.pack(fill="x", pady=(5, 0))
        for level, preset in LEVEL_PRESETS.items():
            widget = ttk.Radiobutton(row, text=preset["label"], value=level, variable=self.level, command=self.apply_preset)
            widget.pack(side="left", padx=(0, 16))
            self.controls.append(widget)
        keep_doc = ttk.Checkbutton(row, text="保留文档字符串", variable=self.keep_doc)
        keep_doc.pack(side="right")
        self.controls.append(keep_doc)
        seed_row = ttk.Frame(settings, style="Card.TFrame")
        seed_row.pack(fill="x", pady=(5, 0))
        ttk.Label(seed_row, text="随机种子").pack(side="left", padx=(0, 8))
        seed = ttk.Entry(seed_row, textvariable=self.seed, width=14)
        seed.pack(side="left", padx=(0, 8))
        self.controls.append(seed)
        ttk.Label(seed_row, text="可选。相同设置和种子可重现结果。", style="Detail.TLabel").pack(side="left")
        self.advanced = ttk.Frame(settings, style="Card.TFrame")
        for column in range(3):
            self.advanced.columnconfigure(column, weight=1)
        for index, (key, label) in enumerate(OPTIONS.items()):
            widget = ttk.Checkbutton(self.advanced, text=label, variable=self.options[key])
            widget.grid(row=index // 3, column=index % 3, sticky="w")
            self.controls.append(widget)

        summary = ttk.Frame(page, style="Card.TFrame", padding=(16, 10))
        summary.pack(fill="x")
        actions = ttk.Frame(summary, style="Card.TFrame")
        actions.pack(fill="x")
        ttk.Label(actions, textvariable=self.run_status, style="Heading.TLabel").pack(side="left")
        self.run_button = ttk.Button(actions, text="开始混淆", style="Run.TButton", command=self.start)
        self.run_button.pack(side="right")
        self.controls.append(self.run_button)
        self.progress = ttk.Progressbar(summary, mode="indeterminate")
        self.progress.pack(fill="x", pady=(5, 0))
        self.path_label = ttk.Label(summary, textvariable=self.result_path, style="Detail.TLabel", wraplength=630)
        self.path_label.pack(anchor="w", pady=(4, 0))
        ttk.Label(summary, textvariable=self.result_detail, style="Detail.TLabel").pack(anchor="w")
        summary.bind("<Configure>", self.wrap_result_path)

    def wrap_result_path(self, event: tk.Event) -> None:
        self.path_label.configure(wraplength=max(280, event.width - 32))

    def path_row(self, parent: ttk.Frame, row: int, label: str, variable: tk.StringVar, command) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 14), pady=2)
        entry = ttk.Entry(parent, textvariable=variable)
        entry.grid(row=row, column=1, sticky="ew", pady=2)
        button = ttk.Button(parent, text="浏览…", command=command)
        button.grid(row=row, column=2, padx=(8, 0), pady=2)
        self.controls.extend((entry, button))

    def choose_source(self) -> None:
        path = filedialog.askopenfilename(parent=self.root, title="选择源文件", filetypes=[("Python 源文件", "*.py"), ("所有文件", "*")])
        if path:
            self.source.set(path)

    def choose_target(self) -> None:
        current = Path(self.target.get()) if self.target.get() else None
        path = filedialog.asksaveasfilename(
            parent=self.root, title="选择输出文件", defaultextension=".py", confirmoverwrite=False,
            filetypes=[("Python 源文件", "*.py"), ("所有文件", "*")],
            initialdir=str(current.parent) if current else None, initialfile=current.name if current else None,
        )
        if path:
            self.target.set(path)

    def update_default_output(self, *_: str) -> None:
        if self.automatic_output:
            source = self.source.get().strip()
            self.setting_output = True
            try:
                self.target.set(str(default_output_path(source)) if source else "")
            finally:
                self.setting_output = False

    def track_output(self, *_: str) -> None:
        if not self.setting_output:
            self.automatic_output = not self.target.get().strip()

    def apply_preset(self) -> None:
        preset = LEVEL_PRESETS[self.level.get()]
        for key, value in self.options.items():
            value.set(preset[key])
        self.keep_doc.set(not preset["strip-docstrings"])

    def toggle_advanced(self) -> None:
        if self.advanced.winfo_manager():
            self.advanced.pack_forget()
            self.advanced_button.configure(text="展开高级选项")
        else:
            self.advanced.pack(fill="x", pady=(6, 0))
            self.advanced_button.configure(text="收起高级选项")

    def start(self) -> None:
        if self.job is not None:
            return
        source_text = self.source.get().strip()
        source = Path(source_text)
        if not source_text or not source.is_file():
            messagebox.showerror("源文件无效", "请选择可读取的 Python 源文件。", parent=self.root)
            return
        target_text = self.target.get().strip()
        target = Path(target_text) if target_text else default_output_path(source)
        if same_file(source, target) or target.is_dir() or not target.parent.is_dir():
            messagebox.showerror("输出路径无效", "请选择源文件之外的文件，输出目录须已存在。", parent=self.root)
            return
        seed_text = self.seed.get().strip()
        try:
            seed = int(seed_text) if seed_text else None
        except ValueError:
            messagebox.showerror("随机种子无效", "请输入整数，或留空。", parent=self.root)
            return
        if (target.exists() or target.is_symlink()) and not messagebox.askyesno(
            "确认覆盖", f"要覆盖这个文件吗？\n\n{target}", parent=self.root,
        ):
            return

        level = self.level.get()
        preset = LEVEL_PRESETS[level]
        options = ",".join(
            ("+" if value.get() else "-") + key
            for key, value in self.options.items() if value.get() != preset[key]
        )
        self.job = Job(source, target, level, options, self.keep_doc.get(), seed)
        self.run_status.set("正在混淆…")
        self.result_path.set("")
        self.result_detail.set("")
        for widget in self.controls:
            widget.state(["disabled"])
        self.progress.start(12)
        Thread(target=run_job, args=(self.job, self.results)).start()
        self.root.after(40, self.poll_result)

    def poll_result(self) -> None:
        try:
            result = self.results.get_nowait()
        except Empty:
            self.root.after(40, self.poll_result)
            return

        job, self.job = self.job, None
        self.progress.stop()
        if self.closing:
            self.root.destroy()
            return
        for widget in self.controls:
            widget.state(["!disabled"])
        if isinstance(result, Exception):
            self.run_status.set("混淆失败")
            self.result_path.set(str(result))
            return
        self.run_status.set("混淆完成")
        if job is not None:
            self.result_path.set(str(job.target.absolute()))
        self.result_detail.set(
            f"{result.elapsed:.2f} 秒   ·   输入 {result.source_bytes:,} 字节   ·   输出 {result.output_bytes:,} 字节"
        )

    def close(self) -> None:
        if self.job is None:
            self.root.destroy()
        else:
            self.closing = True
            self.run_status.set("当前任务结束后关闭…")


def main() -> None:
    root = tk.Tk()
    ObfuscatorWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
