

一款基于 AST 的 Python 代码混淆工具，输入和输出采用 Python 3.11 语法，提供三档混淆预设和 25 项可配置选项。

---

## 环境需求

- **Python 3.11**。在较新版本的解释器上运行时，工具仍按 Python 3.11 语法验证输入和输出。
- 无第三方依赖，仅使用 Python 标准库（`ast`、`base64`、`hashlib`、`zlib`、`struct` 等）

---

## 桌面界面

```bash
python pyobfuscator_gui.py
```

桌面界面需要标准库 `tkinter`。选择源文件后会带出默认输出路径。可以切换预设、展开高级选项、填写随机种子，再点击「开始混淆」。任务在后台运行，完成后显示输出路径、耗时和体积。

在 Windows 上可用已安装 PyInstaller 的 Python 3.11 直接打包桌面程序。

```bash
py -3.11 -m PyInstaller --noconfirm --windowed pyobfuscator_gui.py
```

生成的程序位于 `dist/pyobfuscator_gui/`。

## 快速开始

```bash
# 基本用法（默认中度档位）
python pyobfuscator.py input.py

# 指定输出文件
python pyobfuscator.py input.py -o output.py

# 使用轻量档位
python pyobfuscator.py input.py -l light

# 使用重度档位
python pyobfuscator.py input.py -l heavy

# 在中度档位基础上开启同形字命名和动态属性
python pyobfuscator.py input.py -O "+homoglyph-names,+dynamic-attrs"

# 在重度档位基础上关闭导入隐藏
python pyobfuscator.py input.py -l heavy -O "-import-hide"

# 关闭默认开启的通用 CFG 状态机
python pyobfuscator.py input.py -O "-cfg-flatten"

# 在轻量档位单独开启函数拆分
python pyobfuscator.py input.py -l light -O "+function-split"

# 关闭本轮新增的三个结构变换，回到更保守的输出
python pyobfuscator.py input.py -O "-cfg-flatten,-function-split,-call-indirect"

# 保留文档字符串
python pyobfuscator.py input.py --keep-doc

# 指定随机种子（可重现混淆结果）
python pyobfuscator.py input.py --seed 42

# 静默模式，只输出一行结果摘要
python pyobfuscator.py input.py -q
```

---

## 命令行参数

| 参数 | 说明 |
|------|------|
| `input` | 输入文件路径（必填） |
| `-o`, `--output` | 输出文件路径（默认：`<输入文件名>_obfuscated.py`） |
| `-l`, `--level` | 混淆强度档位：`light`（轻量）、`standard`（中度，默认）、`heavy`（重度） |
| `-O`, `--opt` | 功能开关微调，详见下方 [功能开关详解](#功能开关详解) |
| `--keep-doc` | 保留文档字符串（默认删除） |
| `--seed` | 设置随机种子，用于可重现的混淆输出 |
| `-q`, `--quiet` | 静默模式，只输出一行结果摘要 |

### 功能开关详解

`-O` / `--opt` 用于在当前档位预设的基础上，精细调整单个混淆选项的开关状态。多个选项用逗号分隔，每个选项支持三种写法：

| 写法 | 含义 | 示例 |
|------|------|------|
| `+选项名` | 强制**开启**该选项 | `+homoglyph-names` |
| `-选项名` | 强制**关闭**该选项 | `-dead-code` |
| `选项名`（无前缀） | **取反**该选项（开变关、关变开） | `junk-code` |

可用的选项名见下方代码块（共 25 个）；`strip-docstrings` 不受 `-O` 控制，只能通过 `--keep-doc` 切换。

```
var-rename, func-rename, class-rename, string-encode,
string-multi-round, number-obfuscate, float-obfuscate,
container-obfuscate, bytes-obfuscate, junk-code,
opaque-predicates, dead-code, control-flatten, cfg-flatten,
function-split, call-indirect, import-hide, homoglyph-names, bool-obscure,
expr-wrap, binop-wrap, conditional-wrap, dynamic-attrs,
scramble-annotations, fstring-obfuscate
```

**使用示例：**

```bash
# 在中度档位基础上，额外开启同形字命名和动态属性
python pyobfuscator.py input.py -O "+homoglyph-names,+dynamic-attrs"

# 在重度档位基础上，关闭死代码注入和导入隐藏
python pyobfuscator.py input.py -l heavy -O "-dead-code,-import-hide"

# 在轻量档位基础上，开启数字混淆和浮点混淆
python pyobfuscator.py input.py -l light -O "+number-obfuscate,+float-obfuscate"

# 在重度档位基础上，关闭默认开启的垃圾代码
python pyobfuscator.py input.py -l heavy -O "junk-code"

# 同时开启多个选项
python pyobfuscator.py input.py -l light -O "+number-obfuscate,+float-obfuscate,+bool-obscure,+opaque-predicates"

# 在重度档位基础上关闭导入隐藏，同时开启同形字命名
python pyobfuscator.py input.py -l heavy -O "-import-hide,+homoglyph-names"
```

> **提示**：`-O` 的修改是在档位预设之上叠加的。先加载预设的所有默认值，再按 `-O` 中的指令逐一调整。因此可以用轻量档位 + 手动开启选项的方式，自定义出任意组合。

---

## 三档预设

| 选项 | 轻量 (light) | 中度 (standard) | 重度 (heavy) |
|------|:---:|:---:|:---:|
| 变量重命名 | ✅ | ✅ | ✅ |
| 函数重命名 | ✅ | ✅ | ✅ |
| 类名重命名 | — | ✅ | ✅ |
| 字符串编码 | ✅ | ✅ | ✅ |
| 多轮字符串编码 | — | ✅ | ✅ |
| 数字混淆 | ✅ | ✅ | ✅ |
| 浮点数混淆 | — | ✅ | ✅ |
| 容器混淆 | — | ✅ | ✅ |
| 字节串混淆 | — | ✅ | ✅ |
| 垃圾代码 | — | — | ✅ (4块) |
| 不透明谓词 | — | — | ✅ (65%) |
| 死代码注入 | — | — | ✅ |
| 控制流扁平化 | — | — | — |
| 通用 CFG 状态机 | — | ✅ | ✅ |
| 函数拆分 | — | ✅（1 块） | ✅（3 块 + 循环体） |
| 调用间接化 | — | ✅ | ✅ |
| 导入隐藏 | — | — | ✅ |
| 布尔值混淆 | — | ✅ | ✅ |
| 表达式包裹 | — | ✅ | ✅ |
| 二元运算包裹 | — | ✅ | ✅ |
| 条件表达式重排 | — | ✅ | ✅ |
| 类型注解剥离 | — | — | — |
| f-string 混淆 | — | ✅ | ✅ |
| 同形字命名 | — | — | — |
| 动态属性 | — | — | — |
| 文档字符串移除 | ✅ | ✅ | ✅ |

> 同形字命名 (`homoglyph-names`) 和动态属性 (`dynamic-attrs`) 在所有预设中默认关闭，需通过 `-O` 手动开启。
> 通用 CFG 状态机 (`cfg-flatten`)、函数拆分 (`function-split`)、调用间接化 (`call-indirect`) 在轻量档默认关闭，中度/重度默认开启；重度档的控制流由通用 CFG 承担，不再叠加旧的控制流扁平化。重度档的函数拆分还会把顶层循环体整体外提（`split-loops`），中度/轻量不启用。

---

## 🛡️选项详解

### 名称混淆

| 选项 | 说明 |
|------|------|
| `var-rename` | 重命名变量为视觉混淆名称（如 `O0Il1l...`），支持 `global`/`nonlocal` 语句 |
| `func-rename` | 重命名用户定义的函数和异步函数（保留魔术方法如 `__init__`） |
| `class-rename` | 重命名用户定义的类 |
| `homoglyph-names` | 使用 Unicode 同形字（西里尔字母替代拉丁字母）进一步混淆标识符，使名称在视觉上几乎相同但编码不同 |

### 字符串与常量混淆

| 选项 | 说明 |
|------|------|
| `string-encode` | 对字符串常量进行编码，内置 11 个编码器：xor-base64、zlib-base64、hex-xor、split-encode、reverse、shuffle、multi-layer、rot13-base64、hash-verify、zlib-xor、hex-encode。所有编码器都用 16 字节随机密钥的 SHAKE-256 密钥流做逐字节 XOR，再叠加 Base64/hex/分段/反转/乱序/多层等包装。其中 `hex-encode` 未在任何预设中启用，预设实际启用 1/6/10 个 |
| `string-multi-round` | 多轮链式字符串编码，组合多种编码方法叠加处理，大幅增加解码难度 |
| `number-obfuscate` | 对整数常量进行混淆，小整数使用 10 种变换，100000 起至 256 位使用带随机掩码的 XOR 拆分 |
| `float-obfuscate` | 对浮点数常量进行混淆，支持 4 种有效方法：hex 表示、struct 二进制打包、整数除法、数学变换；另有「乘除」分支，实际复用 struct 打包。精确保持位模式不变 |
| `container-obfuscate` | 用字面量展开或单次求值包裹混淆容器，避免依赖 `list`、`tuple`、`set`、`dict` 的全局绑定 |
| `bytes-obfuscate` | 对 bytes 常量用 SHAKE-256 密钥流逐字节 XOR，再以 hex 字面量还原为 bytes |
| `bool-obscure` | 将 `True`/`False` 替换为等价的复杂表达式（如 `1 > 0`、`len([]) > 0`、`(lambda: True)()` 等） |

### 控制流混淆

| 选项 | 说明 |
|------|------|
| `control-flatten` | 旧版控制流扁平化：显式开启时对顺序函数体使用 `while` + 乱序 `if/elif` 或 `match` 派发。与 `cfg-flatten` 同时开启时自动让位给通用 CFG，避免重复降级。 |
| `cfg-flatten` | 通用 CFG 状态机：把 `if`/`while`/`for`/`async for`（含 `else`、`break`、`continue`、`return`、`raise`）降级为随机状态号 + 乱序派发，支持嵌套控制流、`yield`/`yield from` 与生成器。循环体里的 `try`/`with`/`match` 含 `break`/`continue` 时，该循环整体保留为原子块、其余代码继续降级（不再整函数跳过）。`locals()`/`vars()`/`eval()`/`exec()`/`super()`、`__class__`、块数超限或语句过少时按函数局部跳过。中度/重度默认开启；重度额外加入诱饵块、二叉判定树派发、真值/不透明循环守卫与更大块数上限。 |
| `function-split` | 块级函数拆分：把函数体前段按语句块外提为嵌套辅助函数。只读变量靠闭包读取；"先读后写/条件写"的变量作为参数传入（仅限调用点必然已绑定的局部名），写入变量作为返回值写回。重度还会把顶层循环体整体外提为辅助函数（`split-loops`）。只拆 `return`/`yield` 之前的前缀；含 `global`/`nonlocal`、导入、嵌套定义、`del`、裸 `break/continue`、自省调用无法处理时跳过。中度最多 1 块，重度最多 3 块 + 循环体。 |
| `call-indirect` | 调用间接化：把模块级函数的**调用与引用**（装饰器、回调、作为值传递）改写为"随机整数键 → 名字表 → `globals()` 取函数"的 getter 调用。只处理模块级函数；参数、局部变量、推导式目标等遮蔽同名函数时自动跳过；模块顶部先捕获 `globals()`，保持运行期重绑定语义。 |
| `opaque-predicates` | 在 `if`/`while`/`for` 条件中插入不透明谓词（22 种常量 + 8 种参数化，共 30 种基础模式；约 25% 概率做两层组合），使静态分析无法确定分支走向 |
| `dead-code` | 注入永远不会执行的死代码块（由不透明永假谓词保护），包含 12 种伪造代码模式（赋值、循环、异常处理、条件分支等） |

### 代码注入与结构变换

| 选项 | 说明 |
|------|------|
| `junk-code` | 在函数体中插入垃圾代码块，支持 **20 种模式**：死赋值、空循环、假条件、try-except、lambda 死代码、上下文管理器、断言、字典操作、集合操作、字符串拼接、数学链、元组解包、列表切片、while-false、with-pass、推导式、三元表达式、增强赋值、星号解包等 |
| `import-hide` | 将 `import X` / `from X import Y` 转换为 `__import__()` 动态调用，隐藏模块依赖关系。仅转换单名称的绝对 `from X import Y`；多名称、`import *` 与相对导入保持原样。保留 `__future__` 导入不变 |
| `dynamic-attrs` | 将属性访问 `obj.attr` 随机转换为 `getattr(obj, <encoded_name>)` 动态调用，属性名字符串经过编码处理 |

### 表达式变换

| 选项 | 说明 |
|------|------|
| `expr-wrap` | 对变量引用表达式进行包裹，如 `[x][0]`、`(x,)[0]`、`[[x]][0][0]`、`(lambda _: _)(x)` |
| `binop-wrap` | 将二元运算包在单元素元组索引中，保持原运算只求值一次 |
| `conditional-wrap` | 反转条件判断并交换两个分支，保持短路与单分支求值；同时按 50% 概率对 `if`/`while` 的布尔条件做德摩根重写（如 `a and b` → `not (not a or not b)`），保持短路与 `__bool__` 调用次数 |
| `fstring-obfuscate` | 将简单字段转换为独立的 `.format()` 调用，按原顺序求值并连接，保留带转换或格式说明符的字段 |

### 其他

| 选项 | 说明 |
|------|------|
| `scramble-annotations` | 剥离类型注解：函数返回类型注解置空，变量类型注解转为普通赋值或替换为 `None`，参数注解移除 |
| `strip-docstrings` | 移除模块、类、函数、异步函数的文档字符串（默认开启，可通过 `--keep-doc` 关闭） |

---

## 功能特性总览

- **三档强度预设**：轻量 / 中度 / 重度，一键切换，也支持通过 `-O` 精细调控每个选项
- **25 个混淆选项**：每项可独立开关，`+` 开启 / `-` 关闭 / 无前缀取反
- **11 个字符串编码器**：XOR+Base64、zlib+Base64、hex+XOR、分段编码、反转、乱序、多层、ROT13+Base64、哈希校验、zlib+XOR、纯 hex；全部基于 SHAKE-256 密钥流 XOR；预设按档位启用 1/6/10 个（`hex-encode` 未启用）
- **10 种整数混淆方法**：XOR、位移、加减、乘除、列表长度、位运算组合、拆分、嵌套 lambda、range 长度、幂运算
- **4 种有效浮点混淆方法**：hex 精确表示、struct 二进制打包、整数除法、数学变换（「乘除」分支复用 struct 打包）
- **30 种不透明谓词基础模式**：22 种常量 + 8 种参数化（真/假各半），可两层组合，用于条件注入和死代码保护
- **20 种垃圾代码模式**：涵盖赋值、循环、条件、异常、lambda、推导式等多种代码结构
- **12 种死代码伪造模式**：在不透明永假谓词保护下注入逼真的伪代码块
- **控制流扁平化**：旧版顺序函数体降级；与通用 CFG 同开时自动让位，避免双重降级
- **通用 CFG 状态机**：把 `if`/`while`/`for`/`async for` 及 `else`/`break`/`continue`/`return` 降级为随机状态机，支持 `yield`/`yield from`；`try`/`with`/`match` 原子保留，循环内带 `break/continue` 时该循环整体保留；中度/重度默认开启，重度加入诱饵块、二叉派发、不透明守卫与更大块数
- **函数拆分**：把函数体前段外提为嵌套辅助函数，支持参数化（先读后写/条件写）与重度循环体外提，块级数据流校验不通过即局部跳过
- **调用间接化**：模块级函数的调用与引用都改为经随机键与 `globals()` 名字表的间接调用，作用域遮蔽时跳过
- **布尔条件重写**：`conditional-wrap` 开启时对 `if`/`while` 条件做德摩根重写，并在统计中报告「布尔条件重写」次数
- **Python 3.11 语法**：支持 `match/case`、异常组 `except*`、f-string 等语法。
- **智能保护机制**：保留关键字、内建名称、魔术方法、标准库属性名不被误改
- **导入隐藏**：将静态 import 转换为 `__import__()` 动态调用（仅单名称绝对 from-import；多名称、`import *`、相对导入保持原样）
- **f-string 混淆**：按原顺序独立求值和格式化各字段，开启字符串编码时也编码非空文本段
- **类型注解剥离**：移除所有类型注解降低代码可读性
- **可重现输出**：通过 `--seed` 参数设置随机种子
- **详细统计报告**：混淆完成后输出各项操作的执行次数

---

## 输出示例

```
混淆完成!
  输入文件:    example.py
  输出文件:    example_obfuscated.py
  混淆档位:    中度 (standard)
  原始大小:    744.0 B (38 行)
  混淆后大小:  5.0 KB (32 行)
  膨胀率:      +586.0%
  耗时:        19 ms
  -----------------------------
  变量重命名: 35
  函数重命名: 3
  类名重命名: 1
  字符串编码: 8
  多轮字符串编码: 6
  数字混淆: 7
  浮点数混淆: 4
  容器混淆: 1
  字节串混淆: 1
  布尔值混淆: 2
  表达式包裹: 4
  布尔条件重写: 1
  f-string混淆: 1
  函数拆分: 2
  间接调用: 5
  间接引用: 3
  -----------------------------
```

---

## ⚠️ 注意事项

1. 混淆后的代码体积会显著膨胀，膨胀率取决于源文件大小和所选档位
2. `homoglyph-names`（同形字命名）可能导致在某些编辑器或终端中显示异常，所有预设中默认关闭
3. `dynamic-attrs`（动态属性）会增加运行时开销，所有预设中默认关闭
4. 通用 CFG 会按函数局部回退：含 `locals()`/`vars()`/`eval()`/`exec()`/`super()`、`__class__`、块数超限或语句过少时保持原样；循环体里的 `try`/`with`/`match` 含 `break`/`continue` 时只把该循环保留为原子块，其余代码继续降级。旧版控制流扁平化会跳过递归函数。同一版本、相同设置和种子可重现结果。
5. 函数拆分与调用间接化会改变 traceback、`__qualname__` 与调用栈形态；被混淆代码若依赖运行期自省（`locals()`、`inspect`、`globals()` 时序）可能表现不同，建议这类代码关闭对应选项。间接化只保证"调用时按模块全局名解析"的语义，模块级调用未定义函数时异常类型可能由 `NameError` 变为 `KeyError`。函数拆分的参数只取"调用点必然已绑定"的局部名，不会提前触发未绑定错误；重度循环体外提会让每次迭代多一次函数调用开销。
6. 混淆器会自动保留 Python 关键字、内建函数名、魔术方法（`__xxx__`）以及常见标准库属性名
7. 输入文件必须是合法的 Python 源代码
8. 本工具做的是源码级混淆，不包含反调试、外部密钥或机器绑定；面对有决心的逆向分析，建议再配合许可证校验、服务端逻辑等手段。

---

## 📄 许可证&免责声明

本项目采用 [Apache License 2.0](LICENSE)。

本项目仅供学习、研究及合法用途。使用本工具产生的任何后果由使用者自行承担。
>⚠️ 免责声明：本工具旨在帮助开发者保护自己的代码知识产权，禁止用于任何恶意目的或违反软件许可协议的行为。使用者应遵守当地法律法规。

> （注：文档部分内容可能由 AI 生成）
