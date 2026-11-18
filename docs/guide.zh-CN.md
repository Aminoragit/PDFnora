# 使用指南

[← README](../README.zh-CN.md) · [基准测试](benchmarks.zh-CN.md) · [한국어](guide.md) · [English](guide.en.md) · **简体中文** · [日本語](guide.ja.md)

- [安装](#安装)
- [导出结果](#导出结果)
- [API](#api)
- [命令行](#命令行)
- [并发与 workers](#并发与-workers)
- [阅读顺序](#阅读顺序)
- [诊断与警告](#诊断与警告)
- [局限与处理限制](#局限与处理限制)
- [开发](#开发)
- [许可](#许可)

## 安装

支持 CPython **3.10–3.15**。尚未发布到 PyPI。

**0.5.0** 使用以下单条命令安装，同时包含 OCR 引擎及韩语、英语数据，默认配置即可离线识别。

```bash
python -m pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

自动安装支持 Windows x64、Linux x86_64/aarch64（glibc 2.27+）、macOS 15+（Intel/Apple 芯片），以 OCR 依赖的预编译 wheel 为准。Windows ARM64、32位及更旧系统不在自动安装支持范围内。下文 `0.3.4` 文件名与平台标签是旧发布版的示例。

### 发布版 wheel

从 [GitHub Releases](https://github.com/sailingstone-io/sailing_pdf/releases) 下载与平台对应的 wheel 并安装（SHA-256 见发布页）。wheel 不放在仓库中。

| 平台 | 文件名中的标签 |
| --- | --- |
| Windows x64 | `win_amd64` |
| Linux x86_64 · aarch64（glibc 2.17+） | `manylinux_…_x86_64` · `manylinux_…_aarch64` |
| macOS Apple 芯片 · Intel | `macosx_…_arm64` · `macosx_…_x86_64` |

从 0.3.3 起每个平台只有一个 wheel（`cp310-abi3`），适用于 CPython 3.10 及之后的所有版本（已在 3.10–3.15 上测试）；0.3.2 及以前每个 Python 版本各有一个（`cp312-cp312` 只适用于 3.12）。

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

### 只下载需要的 wheel：`tools/install_wheel.py`

读取所运行 Python 的版本、操作系统和 CPU（Linux 还有 glibc，macOS 还有系统版本），**只下载并安装匹配的那一个** wheel。它只用标准库，在什么都没装的 Python 上也能直接运行，并用 GitHub 给出的 SHA-256 校验下载文件。仓库是私有的，请把有读取权限的令牌放进环境变量 `GH_TOKEN`（令牌不会被打印，也不会转发给下载重定向到的存储服务器）。请用要安装 sailing_pdf 的 Python（例如虚拟环境中的 python）运行。

```bash
python tools/install_wheel.py                          # 从最新发布版只下载并安装匹配的 wheel
python tools/install_wheel.py --version 0.3.4 --download-only --dest wheels-cache
python tools/install_wheel.py --source wheels-cache    # 离线：从文件夹中只挑选匹配的一个
python tools/install_wheel.py --show                   # 只打印此 Python 需要的条件（版本、系统、CPU）
```

### 从源码安装

下载仓库，在根目录运行 `python -m pip install .`。

### 引擎

当前依赖为 `Pillow>=10.0` 和 `tesserocr==2.12.0`。pip 安装包含 Tesseract、Leptonica 的 OCR wheel，sailing_pdf 自带韩语、英语模型，无需另行安装程序或下载数据。

- 没有内置引擎的安装（源码安装、其他平台）会把 `pypdfium2`（>=5.0,<6）作为依赖一并安装，并以其中的 PDFium 作为备用引擎。结果相同，只有纯文本提取更慢。
- 当前引擎见 `sailing_pdf.engine_info()`（版本、引擎，以及是否使用内置引擎、原生核心和纯文本解析器）和结果中的 `engine_version`，可用 `SAILING_PDF_ENGINE=bundled|pypdfium2` 选择。
- 有 C 编译器时，安装会同时构建可选的版面原生核心（`sailing_pdf._native`）；没有时运行结果相同的纯 Python 代码（可用 `SAILING_PDF_PURE_PYTHON=1` 强制）。

引擎的构建、补丁以及内置引擎的 wheel 见 [pdfium/README.md](../pdfium/README.md)。

### Python 版本

CPython 3.10–3.15 运行同一套代码和 API，无需按版本配置。发布版 wheel 每个平台只有一个 `cp310-abi3`（C 核心使用稳定 ABI），可安装到所有版本。

- import 时选择引擎（内置引擎，没有则用 pypdfium2）并加载 C 核心；C 核心无法加载时，运行结果相同的纯 Python 代码。结果见 `sailing_pdf.engine_info()` 的 `engine`、`bundled_engine`、`text_only_parsing`、`native_core`。
- OCR 运行时在首次 OCR 时选择：在单独进程中使用 pip 安装的 tesserocr；无法加载时改用已安装的 `tesseract` 可执行文件，并记录 `ocr_runtime_fallback` 警告。`engine_info()` 不显示 OCR 运行时。
- `ocr_noise_words_removed` 表示页面排除了经装饰条纹、字符形状或与原有文本遮罩的重叠判定为噪声的 OCR 词项。
- free-threaded 构建（3.13t 及以后）不接受 abi3 wheel，也不加载 abi3 C 核心：从源码安装并使用 pypdfium2 引擎，由纯 Python 路径在关闭 GIL 的情况下给出相同结果。有编译器时，源码安装会为该构建编译 C 核心；结果相同，但导入时会重新启用 GIL（RuntimeWarning）。
- 以下环境没有 tesserocr 2.12.0 的 wheel：Windows ARM64、macOS 14 及更早版本、glibc 低于 2.27、musllinux aarch64、free-threaded 3.13t。在这些环境中 pip 会从源码构建 tesserocr，缺少 Tesseract、Leptonica 开发文件和编译器时安装失败。
- 六个版本的结果相同（2026-11-11 比较的文档逐字节一致，[检查记录](python-versions-2026-11-11.md)）。设计上保留的差异：晚于解释器 Unicode 版本才分配的字符被视为不可打印而丢弃；OCR 文本取决于 Tesseract 构建。

`tools/check_python_versions.py` 在每个解释器上以 C 核心、纯 Python 和 pypdfium2 三种模式运行相同的提取，并逐字节比较结果（有差异时退出码为 1）：

```bash
python tools/check_python_versions.py        # Windows 用 py -0p，其他系统用 python3.10 … python3.15
python tools/check_python_versions.py --python venv310/Scripts/python.exe --pdf "document.pdf:1-3"
python tools/check_python_versions.py --installed --python venv/bin/python   # 检查已安装的包
```

## 导出结果

```python
result = sailing_pdf.extract("document.pdf", "output", workers=8)
```

```text
output/
  document.md          # 阅读顺序文本、表格、相对图片链接
  document.json        # 页面、块、坐标、表格单元格、诊断
  page-0001.png        # 页面预览（render_pages=False / --no-render 跳过）
  image-<sha256>.jpg   # 正向轴对齐且不透明的JPEG保留原始字节
  image-<sha256>.png   # 其他内嵌图片（extract_images=False / --no-images 跳过）
```

- `output` 必须是新目录或空目录（不存在的上级目录会自动创建），从不覆盖已有文件。相同图片在文档内只保存一次。
- 除路径外也接受 `bytes` 和二进制流：`sailing_pdf.open(data)`、`sailing_pdf.open(stream=data, filetype="pdf")`、`sailing_pdf.extract(data)`。
- 传入 `document_files=False` 时不写 `document.json` 和 `document.md`，适用于直接使用返回结果、只需要图片文件的调用方（例如服务）。
- 块的顺序与 `dpi` 无关，`dpi` 只改变像素坐标和页面图像尺寸。
- `document.json` 按页依次写出，不在内存中构建整个 JSON（940 页文档写出 JSON 的峰值内存 69 MiB → 1 MiB，输出逐字节相同）。超过上限时立即停止并删除写了一半的文件。返回字符串的 `to_json()` 需要容纳整个字符串的内存。

## API

| API | 行为 |
| --- | --- |
| `open(source, *, password="", settings=None)` | 从路径、bytes 或流打开只读 `Document`，建议使用 `with` |
| `doc.metadata`、`doc.get_toc()`、`doc.name` | 文档信息、书签、路径（内存输入为空字符串） |
| `page.get_text("text" / "markdown" / "dict" / "blocks" / "words")` | 去除表格重复后的阅读顺序文本与结构 |
| `page.find_tables(strict=False)` | `TableList`（`Table` 元组加 `warnings`）：`rows` / `cells` / `content` / `markdown` / `bbox`。无警告且为空表示该页没有表格；`strict=True` 时，部分表格未能提取的页面会以第一个警告抛出 `ValueError` |
| `page.get_pixmap(dpi=96)` | `Pixmap`：`save()` / `tobytes(output)` / `to_pil()` / `close()` |
| `page.extract(dpi=96)` | `PageResult` |
| `extract(source, output_dir=None, *, dpi=96, workers=1, tables=True, ...)` | `DocumentResult`：`text` / `markdown` / `pages` / `to_dict()` / `to_json()` |
| `analyze_pdf(source, settings=None, password="")` | 仅文本布局分析（`LayoutResult`） |

同一个 `Page` 对象上的方法共享字形、行和表格计算。开发版 `words` 也复用最终正文和单元格的行，因此首次调用可能包含表格检测；后续 `text`、`find_tables()` 和 `markdown` 复用结果。无需表格检测的原生正文可使用 `analyze_pdf()` 或 `extract(..., tables=False)`。

开发版 `analyze_pdf()` 和 `analyze_page()` 也检查被覆盖的原生文字，并应用分区的最终阅读顺序。`analyze_pdf()` 和关闭表格的提取仅为文字稀少、覆盖或重复面板候选页面重新加载矢量几何；普通正文保留纯文本解析。原生分析 API 无论 `Settings.ocr` 取何值都不运行 OCR，扫描件和基于 OCR 的字符映射修复请使用 `extract()`。[原始文档 706 页验证](web-real-native-reading-2026-10-29.md)记录了范围和限制。

遇到图表线或其他标签重叠的覆盖候选时，会在内存中临时停用源文本对象并比较像素。只有停用时该字符区域不变，且恢复后的渲染与初始渲染完全一致，才排除该字符。基础检查与差分检查共用每页 64 次渲染、100 万像素和 2 秒的预算；不执行 OCR，也不保存 PDF。API 不可用时保留不确定字符。参见[原始文档像素对照与故障恢复验证](web-real-differential-2026-10-29.md)。

表格的 `rows` 保持矩形矩阵，合并单元格文字位于首格，合并范围保留在 `Table.cells` 和 JSON `blocks[].cells` 中。开发版文本输出不再重复被合并单元格覆盖的位置。合并关系明确时，Markdown 使用带 `rowspan`、`colspan` 的 HTML `table`。保留真正的空单元格；合并重叠且关系不明确时保留原来的矩形输出。

```python
for table in page.find_tables():
    for cell in table.cells:
        print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
```

### 编辑现有文本

| API | 行为 |
| --- | --- |
| `page.search_for(text, *, match_case=False, whole_word=False)` | 每个匹配行返回一个可见页面坐标的 `Box` |
| `page.replace_text(old, new, *, count=None, match_case=True, whole_word=False, area=None, fit="squeeze", align="start", fontfile=None)` | 替换当前页的匹配文本并返回 `Replacement` 列表 |
| `page.delete_text(target, *, match_case=True, whole_word=False)` | 删除匹配字符串或 `Box` 内的字符并返回删除数量 |
| `doc.replace_text(old, new, *, pages=None, **options)` | 编辑所有页或按从 0 开始的索引指定页面。返回结果以已修改的页索引为键 |

需要 `engine_info()["text_editing"]` 为真的内置引擎。`count` 是每页的上限，`area` 要包含整个匹配区域。`fit="squeeze"` 最多横向压缩 25%，`error` 在超宽时返回错误，`overflow` 保持原宽度。`align` 可选 `start`、`center` 或 `end`。

原字体缺少所需字形时，可以用 `fontfile` 指定字体文件，文件会完整嵌入。表单 XObject、`/ActualText`、竖排文本和跨行匹配暂不支持。由于原文可能仍存在于元数据、书签、注释或结构树中，请使用专用工具涂黑敏感信息。

### PyMuPDF 对照表

| PyMuPDF | sailing_pdf | 说明 |
| --- | --- | --- |
| `fitz.open(path)` / `fitz.open(stream=data, filetype="pdf")` | `sailing_pdf.open(path)` / `sailing_pdf.open(stream=data, filetype="pdf")` | 只读 |
| `len(doc)`、`doc.page_count`、`doc[i]`、`doc.load_page(i)` | 相同 | 支持负索引 |
| `doc.metadata`、`doc.get_toc()` | 相同 | 键名相同（无 `format`/`encryption`/`trapped`），目录为 `[level, title, page]` |
| `page.get_text()` | 相同 | **按阅读顺序排序**，表格区域输出表格文本 |
| `page.get_text("blocks")`、`page.get_text("words")` | 相同的元组结构 | 坐标为可见页面左上角起的 point |
| `page.get_text("dict")` | `page.get_text("dict")` | **结构不同**（`PageResult`） |
| `page.find_tables().tables[i].extract()` | `page.find_tables()[i].rows` | 另有 `Table.cells`（合并单元格）、`Table.markdown`、`Table.bbox` |
| `page.get_pixmap(dpi=...)`、`pix.save()`、`pix.tobytes("png")` | 相同 | `save()` 不覆盖文件 |
| `page.rect`、`page.rotation` | 相同 | `rect` 为 `Box(x0, y0, x1, y1)` |
| 扫描 OCR | 默认内置韩语、英语 OCR | [OCR/THR/隔离指南](ocr-and-isolation.md) |
| [`page.add_redact_annot(text=...)` 和 `page.apply_redactions()`](https://pymupdf.readthedocs.io/en/latest/page.html#redactions) | `page.replace_text`、`page.delete_text` | PyMuPDF 应用涂黑注释。sailing_pdf 编辑文本绘制操作符。 |
| 表单填写、签名、其他格式 | 不支持 | |

### 坐标与编号

- `Page.number` 从 0 开始，`PageResult.number` 从 1 开始。
- JSON `schema_version` 为 `1`（0.3.4 为表格块新增 `cells`）。
- `blocks[].bbox` 的 `{x, y, w, h}` 是**所选 DPI 下以可见页面左上角为原点的像素**。
- `blocks[].rect`、`page.rect`、`Table.bbox`、`TableCell.bbox`、`get_text("words"/"blocks")`、`LayoutResult` 和 `diagnostics.split_x` 是**以可见页面左上角为原点的 point**（`pixel = point × dpi / 72`）。
- 已考虑 CropBox、`/Rotate` 和 Form XObject 变换。

## 命令行

```bash
sailing-pdf document.pdf                         # Markdown 输出到 stdout
sailing-pdf document.pdf --format text           # 纯文本
sailing-pdf document.pdf --format json           # 结构化 JSON
sailing-pdf document.pdf -o output --dpi 144     # Markdown + JSON + PNG/图片
sailing-pdf big.pdf -o output --workers 8        # 多进程处理
sailing-pdf big.pdf --format text --no-tables --workers 8   # 最快的纯文本
sailing-pdf protected.pdf --ask-password
sailing-pdf upload.pdf --timeout 30 --memory-mb 1024   # 在隔离进程树中把整个文档限制为 30 秒、1 GiB
```

- 自动化场景可用 `--password-stdin` 读取一行 UTF-8 密码；密码不作为命令行参数。
- `--isolated` 从打开 PDF 开始，在一次性进程树中运行整个提取，超过期限即终止整棵进程树（默认 60 秒、512 MiB）。这是对崩溃、时间和内存的隔离，不是文件系统或网络沙箱。
- `--timeout 秒`（整个文档的期限）和 `--memory-mb MiB`（Windows 为整棵进程树合计，POSIX 为每个进程）由该隔离进程树执行，因此只指定其中之一也会启用 `--isolated`。不可信的上传文件需要可靠的处理时间上限时，请使用这一方式。
- `--worker-timeout 秒` 是 `--workers` 为 2 及以上时 worker 进程的时间限制（`Settings.worker_timeout`，默认不限时）：从 worker 启动开始计时，超时即以 `worker_timeout` 失败。页数较少、不使用 worker 的文档不受其限制，它也不会启用隔离。
- `--timeout`、`--worker-timeout` 的 0 及以下值、`inf`、`nan`，以及 `--memory-mb` 的 0 及以下值，会以 `invalid_settings`（退出码 `1`）失败。
- 退出码：成功 `0`，提取失败 `1`，用法错误 `2`。
- 失败时 stderr 只输出 `{"ok": false, "error": {"code": "..."}}`，不含文档内容、密码或路径。导出成功时 stdout 为 `{"ok": true, "pages": N}`。

## 并发与 workers

- 即使是不同文档，PDFium 也不是线程安全的。sailing_pdf 用进程级锁串行化所有 PDFium 调用，因此线程池（FastAPI 等）不会使其崩溃，但多线程不会提速。需要吞吐量时请用 `workers=N`。
- 工作进程以普通 Python 子进程（而非 multiprocessing）启动，因此无需 `if __name__ == "__main__":` 保护；页数较少时会自动顺序处理以避免启动开销。
- 同一进程中直接调用 pypdfium2 的代码不受此锁保护。
- `workers` 为 2 及以上时，可用 `Settings(worker_timeout=秒)`（命令行：`--worker-timeout`）限制 worker 进程的总时间（默认不限时）：超时后停止 worker，删除本次调用创建的文件（包括 worker 已写出的文件），并抛出 `TimeoutError("worker_timeout")`。运行中被中断（Ctrl+C）时同样清理。它只计算 worker 阶段；需要整个文档的期限时请使用隔离方式。
- worker 返回的结果合计不得超过 `max_json_bytes`，超过时停止 worker 并抛出 `output_limit_exceeded`。结果传输时约为其 JSON 大小的一半，因此 JSON 上限内的结果都能通过。
- worker 的结果只还原为 sailing_pdf 的结果类型，因此即使 worker 中的解析器被攻破，也不能在调用进程中执行代码。

## 阅读顺序

- 由每个字形的 PDFium 坐标构建行、行片段和段落；根据栏距两侧重复出现的行判断双栏。通栏标题和行把页面分成若干区段，每个区段按**左栏自上而下、右栏自上而下、再到通栏行**的顺序阅读。段落在垂直间距、编号标题和字号变化（标题、图注、脚注）处分开。
- 每页独立判断；后面的表单或表格页不会改变前面的论文页。
- `/Rotate` 页面只要文字在屏幕上从左向右阅读，就按同样方式处理。开发版可恢复直立 CJK 字形组成的重复竖列：先上方分段，再从右列向左逐列向下读（`native_vertical_cjk`）。短横排页眉和页码也保留。边界不明确或工作预算不足时保留原内容顺序。竖排表格、注音及任意混合排版仍未支持（[原件验证](web-real-cjk-vertical-2026-10-30.md)）。其他未支持方向保持 PDFium 内容顺序。
- 横排页面中的旋转字形（arXiv 页边印记、图表的竖排坐标轴标题、示意图的竖排标签）不混入横排行，而是作为完整段落放在页面文本之后；若位于表格单元格内则归入该单元格。逐字旋转但基线水平的文字（如某些软件的斜体）保留在正文中。
- 三栏及以上的正文页面（IRS 说明、统计报告等）判定为 `multi_column`：通栏标题下的每个区段按栏从左到右阅读。由短单元格排列成的表格页保持行顺序。
- 已填写的表单值和文本注释在原位置读出（如 "Applicant name: Jane Q Example"）。PDFium 在同一文件的第二个副本中扁平化注释，只有原页面的字符全部保留时才使用扁平化结果。原文件不会改变。
- 有线表格来自 PDFium 矢量路径；无线表格仅在短单元格至少对齐 3 行 3 列时识别。在有框线单元格的页面上，只在其上方、下方和之间的区域查找无线表格；内部有竖线穿过的候选（示意图的方框）或网格填充不足 40% 的候选（零散标签、被切成短段的句子）不视为表格。表格区域从正文中移除，表格和图片在不破坏分栏顺序的前提下插入。幻灯片边框和单格文本框不视为表格。

## 诊断与警告

开发版可在竖直分隔线的上下端点反复对齐、至少三列都有短文本时，恢复横排比较表
（`native_vertical_rule_table`）。纯数字刻度、长句多栏和跨越分隔线的文字被排除。
这不是通用竖排表格支持（[原件验证](web-real-open-columns-2026-10-30.md)）。

开发版可在位置和原始字符槽同时确认时，把单个汉字上方的小假名保留在完整正文行之后
（`native_ruby_reading_order`）。不会删除注音或添加原文没有的括号。对应关系不明确或
预算耗尽时保持原结果。此功能不是 HTML ruby 标签或通用竖排注音恢复（[原件验证](web-real-cjk-ruby-2026-10-30.md)）。

白色背景上连续的细图表线使用分散标签 OCR，并依据像素确认的重复坐标轴，将各图的刻度按行排列。短图例代码的字母→数字修复要求重复格式、两幅放大图识别一致且置信度提高；已有数字保持不变。与区域重读共享时间、64 帧和像素预算。[原始图表验证](web-real-chart-2026-10-29.md)也记录了未解决的纵轴标签。

诊断 `kind`：`two_column`、`single_column`、`blank`、`multi_column`、`regional`、`native_panels`、`rotated_text`、`ocr`、`hybrid_ocr`、`unsupported_layout`、`unsupported_rotation`、`unsupported_text_direction`、`unsupported_xfa`、`unreadable`。`native_panels` 和 `native_panel_order` 表示将重复矢量面板内的标题与对应正文组合后的结果。`rotated_text` 根据字形角度和文字前进方向，无需 OCR 即可恢复统一旋转正文的阅读顺序。坐标仍以原始可见页面为准。

完整 XFA 表单返回 `unsupported_xfa` 和 `xfa_dynamic_content_not_extracted`。
文本、页数和图像可能仅为静态备用画面，不代表已提取动态表单正文。
不执行 XML/脚本表单布局，即使 `ocr='force'` 也跳过备用画面的重复识别。
保留静态文本，`find_tables(strict=True)` 会抛出上述警告。
带静态 PDF 页面的 XFAF 仍可提取，但不验证动态计算或字段含义。
请查看 JSON 的 `diagnostics`；纯文本输出本身不传递警告。

图像导出按页共享100,000个对象和15层遍历预算，包含被过滤的文本、路径与Form对象。超限时记录`image_object_limit_exceeded`并停止该页剩余图像的遍历，保留已提取的正文和图像。

保持原始宽高比的正向非JPEG图像按原始像素尺寸渲染，避免浮点误差导致的放大与重采样，同时保留蒙版和裁剪。[真实原件像素验证](web-real-original-image-pixels-2026-10-30.md)。

已正确展开为Unicode字符的`ff`、`fi`等连字无需OCR即可保留。删除重叠字符前检查所属文本对象与原点；无法判断的共享字符组合会保留并提示重叠。[连字保留验证](web-real-native-text-clusters-2026-10-31.md)。

警告：`no_text_layer`、`low_column_confidence`、`more_than_two_columns`、`text_orientation_corrected`、`rotation_not_supported`、`text_direction_not_supported`、`rotated_tables_not_extracted`、`text_direction_tables_not_extracted`、`partially_clipped_table_not_extracted`、`table_detection_failed`、`vector_graphics_too_complex_for_tables`、`text_too_complex_for_tables`、`table_only_page`、`page_load_failed`、`page_not_rendered`、`image_skipped_pixel_limit`、`image_object_limit_exceeded`、`image_extraction_failed`。

父Form及页面变换对轴旋转、镜像使用精确像素转置，对一般角度、斜切、不均匀缩放使用预算内逆变换，转换后的JPEG保存为PNG。解码前检查最终尺寸；超大输出以`image_skipped_pixel_limit`跳过，奇异或无法表示的变换以`image_external_transform_not_applied`跳过。[验证范围](web-real-image-affine-2026-10-31.md)。

仅对已确认的DeviceRGB、DeviceGray保留原始JPEG字节。CMYK、ICC等复杂或无法读取的色空间使用现有PDF渲染结果保存为PNG。不保证特殊Decode、EXIF及所有配置文件的颜色完全一致。[真实色彩验证](web-real-jpeg-color-2026-10-31.md)。

## 局限与处理限制

- `text_scale_normalized` 表示已规范化极小或大型文字的内部布局单位。正文、单词和表格单元格仍返回原始可见页面坐标。字形角度足以确认方向时，统一旋转 90、180 或 270 度的原生表格也可无需 OCR 恢复。
- PDFium 无法打开的损坏文件以 `pdf_open_failed` 失败：pdf.js 回归语料 678 个文件中有 8 个。其中 PyMuPDF 能恢复内容的只有 1 个（Brotli 压缩，PDF 2.0 新滤镜）。
- 默认内置韩语、英语 OCR 和 THR，处理无可用文本层的扫描及混合页面。pip 包含引擎和语言数据，运行时不下载模型（[配置](ocr-and-isolation.md)）。
- 支持区域间栏数变化、重叠 OCR 框、面板和编号片段；模糊的自由布局和低质量扫描仍需检查。
- 普通矩形表格的第一行作为 Markdown 表头。合并单元格的 HTML 表格不会擅自指定表头。真正的空单元格是文字为 "" 的单元格；没有任何单元格覆盖的位置（如 L 形表格空出的角）没有单元格。绘制的框线重叠时，单元格也可能重叠。被 CropBox 截断的表格会跳过并给出警告。
- JPEG也会在像素预算内渲染以检查透明度。对象矩阵为正向轴对齐且不透明时保留原始JPEG字节；旋转、镜像、斜切或蒙版等产生透明度时保存渲染后的PNG。JPEG同样受`max_image_pixels`及解码前总像素上限约束，比之前不解码的直接复制增加了处理成本。[蒙版验证](web-real-jpeg-masks-2026-10-31.md)、[原件方向验证](web-real-jpeg-orientation-2026-10-31.md)。

### 默认限制

| 项目 | 默认值 |
| --- | --- |
| PDF 大小 · 页数 | 1 GiB · 10,000 页 |
| 每页字符 | 40 万 |
| 页面 PNG · 解码图片 | 各 4000 万像素 |
| 导出累计 | 100 亿像素 · 10 万张图片 |
| 正文 + Markdown 累计 | 6400 万字符 |
| JSON | 256 MiB |
| DPI | 36–300 |

- 超出文档级限制时失败而不截断。单个页面或单张图片的问题（无法加载、超出渲染或解码预算、没有可渲染区域）只跳过该项，并给出页面警告。
- 表格检测每页限制为遍历页面/Form 对象 10 万个、嵌套深度 15、路径线段 25 万条、交点 10 万个、各阶段（交点检查、单元格搜索、字符分配）400 万步。文字、图像、空 Form 和空句柄均计入共享对象预算，在获取子对象前扣除。超限或对象数为负时丢弃部分线条，给出 `vector_graphics_too_complex_for_tables`（无框线表格为 `text_too_complex_for_tables`）警告，文字保留在正文中。部分原本的观测余量不代表对所有 PDF 的保证。

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

不可信 PDF 可使用 `extract(..., isolated=True)` / `extract_isolated()`（命令行：`--isolated`、`--timeout`、`--memory-mb`）：从打开 PDF 开始隔离，默认限制 60 秒、512 MiB，并终止子进程树。限制整个文档处理时间的设置只有这一方式的 `isolation_timeout`（`worker_timeout` 只限制 worker 阶段）。这不是操作系统权限沙箱（[详情](ocr-and-isolation.md)）。

## 开发

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # 可选：原生核心（有引擎二进制时一并放置）
python -m pytest
SAILING_PDF_ENGINE=pypdfium2 python -m pytest   # 备用引擎路径
python benchmarks/reading_order.py
python benchmarks/tables.py                  # 表格检测、结构与单元格评测（--labels 文件夹：自己的文档）
python benchmarks/conservation.py your.pdf   # 检查文字有无丢失或重复
python tools/vendor_pdfium.py   # 重新生成引擎绑定（基于 pypdfium2 5.14.0）
```

- 除现有合成 PDF 回归测试外，`tests/test_web_real.py` 会校验 SHA-256 并直接测试官方发布的未修改 PDF。运行 `python benchmarks/web_corpus.py --download` 准备原件缓存；缺少原件时跳过相应测试。新的真实文档精度和性能验证不生成 PDF 输入。韩文测试在 Windows 使用 Malgun Gothic，其他系统请设置 `SAILING_PDF_TEST_FONT`。
- `tests/test_native.py` 检查原生核心与纯 Python 的结果完全一致。
- 使用上述命令在本地运行测试。GitHub Actions 仅手动运行，不在 push、PR 或定时计划时触发。需要各平台引擎和 wheel 时手动运行 `release.yml`；手动指定 `v*` 标签运行时附加到发布版。

## 许可

**sailing_pdf 自有源代码以 Apache License 2.0 发布**（Copyright 2026 Aminoragit）。全文见 [LICENSE](../LICENSE)，来源见 [NOTICE](../NOTICE)，第三方组件见 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)。这不是法律意见，各种再分发形式的义务请自行确认。

**未来版本中自有代码的许可可能变更。** 变更会在相应版本中注明，不会追溯撤销已以 Apache-2.0 发布版本所授予的权利，且仅限于版权持有人有权重新许可的代码。外部贡献和第三方依赖保留各自的权利与许可。

| 组件 | 作用 | 许可 |
| --- | --- | --- |
| sailing_pdf（含内部 paper_columnfix、tables） | API、布局、表格检测 | Apache-2.0 |
| sailing 引擎：[PDFium](https://pdfium.googlesource.com/pdfium/) + [文本提取补丁](../pdfium/README.md) | 内置 PDF 引擎（`sailing_pdf/_pdfium`，发布版 wheel） | BSD-3-Clause 及其构建包含的第三方条款（`sailing_pdf/_pdfium/licenses/pdfium`） |
| 引擎绑定与辅助代码（取自 [pypdfium2](https://github.com/pypdfium2-team/pypdfium2)，仅更改包名） | `sailing_pdf/_pdfium` | Apache-2.0 OR BSD-3-Clause（`sailing_pdf/_pdfium/licenses/pypdfium2`） |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 没有内置引擎时的备用引擎 | Apache-2.0 OR BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | 图像缓冲与编码 | MIT-CMU（HPND 系） |

表格检测在 PDFium 上重新实现了 pdfplumber（MIT）记载的方法，pdfplumber 不是依赖（声明见 THIRD_PARTY_NOTICES.md）。以二进制、wheel、可执行文件或容器再分发时，请保留 LICENSE/NOTICE 以及 `sailing_pdf/_pdfium/licenses` 中的引擎声明。[pypdfium2 许可说明](https://github.com/pypdfium2-team/pypdfium2#licensing)
