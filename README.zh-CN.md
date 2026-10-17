# sailing_pdf

[한국어（默认）](README.md) · [English](README.en.md) · **简体中文** · [日本語](README.ja.md)

基于 PDFium 的快速本地 PDF 提取库。提取文本、表格和图片，渲染页面，并**逐页修正双栏论文和旋转页面的阅读顺序**。运行时依赖只有 `pypdfium2` 和 `Pillow`，项目自有代码采用 Apache-2.0。

- **快**：9 份真实文档合计，含表格的提取比 PyMuPDF 的 `get_text()` + `find_tables()` 快 7.1 倍（`workers=8` 时 20 倍），导出页面 PNG 和图片快 3.6 倍（13 倍）。纯文本提取使用原生核心时为 PyMuPDF 用时的 1.3 倍，配合打补丁的 PDFium（[pdfium/](pdfium/README.md)）则比 PyMuPDF 更快（0.56 倍）。见[性能](#性能)。
- **基于几何的阅读顺序**：按字形坐标而非内容流顺序判断分栏。在绘制顺序被打乱的合成页面上得分 1.00（PyMuPDF 0.23，`sort=True` 0.55）。双栏、三栏及以上正文、`/Rotate` 页面和已填写的表单值都在原位置读出。见[准确性](#准确性)。
- **稳健**：在 678 个文件的 pdf.js 回归语料上无崩溃、无挂起。损坏的 xref 按 PDFium 修复后的结果处理；无法加载的页面或单张超大图片只跳过该项并给出警告；多线程调用不会使进程崩溃（PDFium 调用被串行化）；超出文档级限制时失败而不截断；导出失败只删除本次调用创建的文件。
- **宽松许可**：与 PyMuPDF（AGPL-3.0 或商业许可）不同，本项目为 Apache-2.0，依赖为 Apache/BSD/MIT-CMU 系。这不是法律意见，再分发义务见[许可](#许可)。
- **仅本地**：不访问网络、外部 API 或 LLM；错误信息不包含文档内容、路径或密码。

提供熟悉的 `open()` / `get_text()` / `get_pixmap()` 接口，但**不是 PyMuPDF 的完整替代**（不支持编辑、注释、OCR）。见[从 PyMuPDF 迁移](#从-pymupdf-迁移)。

## 安装

需要 Python **3.10+**。尚未发布到 PyPI，请下载仓库并在根目录安装。

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install .
```

依赖：`pypdfium2>=5.0,<6`、`Pillow>=10.0`。常见操作系统和 Python 组合的 pypdfium2 wheel 自带 PDFium 二进制文件。有 C 编译器时，安装会同时构建可选的版面原生核心（`sailing_pdf._native`）；没有时运行结果相同的纯 Python 代码（可用 `SAILING_PDF_PURE_PYTHON=1` 强制）。

## 快速开始

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    print(doc.page_count, doc.metadata.get("title"))
    page = doc[0]                      # 从 0 开始
    print(page.get_text())             # 按阅读顺序排列的文本
    print(page.get_text("markdown"))   # 表格输出为 Markdown 表格
    words = page.get_text("words")     # (x0, y0, x1, y1, 词, 块, 行, 词序号)
    for table in page.find_tables():
        print(table.rows)
    with page.get_pixmap(dpi=144) as pixmap:
        pixmap.save("page.png")        # 按扩展名决定格式，不覆盖已有文件
```

在内存中提取整个文档，或导出到目录：

```python
result = sailing_pdf.extract("document.pdf")              # 文本和表格，不创建文件
print(result.markdown)

result = sailing_pdf.extract("document.pdf", "output", workers=8)   # 大文档并行处理
```

```text
output/
  document.md          # 阅读顺序文本、表格、相对图片链接
  document.json        # 页面、块、坐标、表格单元格、诊断
  page-0001.png        # 页面预览（render_pages=False / --no-render 跳过）
  image-<sha256>.jpg   # 内嵌 JPEG 原样保存
  image-<sha256>.png   # 其他内嵌图片（extract_images=False / --no-images 跳过）
```

`output` 必须是新目录或空目录（不存在的上级目录会自动创建），从不覆盖已有文件。相同图片在文档内只保存一次。除路径外也接受 `bytes` 和二进制流：`sailing_pdf.open(data)`、`sailing_pdf.open(stream=data, filetype="pdf")`、`sailing_pdf.extract(data)`。

## 从 PyMuPDF 迁移

| PyMuPDF | sailing_pdf | 说明 |
| --- | --- | --- |
| `fitz.open(path)` / `fitz.open(stream=data, filetype="pdf")` | `sailing_pdf.open(path)` / `sailing_pdf.open(stream=data, filetype="pdf")` | 只读 |
| `len(doc)`、`doc.page_count`、`doc[i]`、`doc.load_page(i)` | 相同 | 支持负索引 |
| `doc.metadata`、`doc.get_toc()` | 相同 | 键名相同（无 `format`/`encryption`/`trapped`），目录为 `[level, title, page]` |
| `page.get_text()` | 相同 | **按阅读顺序排序**，表格区域输出表格文本 |
| `page.get_text("blocks")`、`page.get_text("words")` | 相同的元组结构 | 坐标为可见页面左上角起的 point |
| `page.get_text("dict")` | `page.get_text("dict")` | **结构不同**（`PageResult`） |
| `page.find_tables().tables[i].extract()` | `page.find_tables()[i].rows` | 另有 `Table.markdown`、`Table.bbox` |
| `page.get_pixmap(dpi=...)`、`pix.save()`、`pix.tobytes("png")` | 相同 | `save()` 不覆盖文件 |
| `page.rect`、`page.rotation` | 相同 | `rect` 为 `Box(x0, y0, x1, y1)` |
| 编辑、注释、表单、签名、OCR、其他格式 | 不支持 | |

## 性能

在 9 份不同的真实公共文档（非公开，9–940 页）上测得的秒数。环境：Windows 11、Python 3.15、16 逻辑核心、pypdfium2 5.14.0（PDFium 156.0.8076.0）、PyMuPDF 1.28.2。这台电脑同时运行其他任务，数据有噪声；每份文档两种引擎连续测量，不含 import 时间。

- **+表格**：PyMuPDF `get_text("blocks")` + `find_tables()` / sailing_pdf `extract()`（0.2.0 测量，实际耗时）
- **导出**：在上面基础上写出 96 DPI 页面 PNG 和内嵌图片 / sailing_pdf `extract(output_dir)`
- **×8**：`workers=8`

| 文档 | +表格 PyMuPDF | +表格 sailing | +表格 sailing ×8 | 导出 PyMuPDF | 导出 sailing | 导出 sailing ×8 |
|---|---:|---:|---:|---:|---:|---:|
| 940 页，全部 `/Rotate` | 39.82 | 9.12 | **2.80** | 142.22 | 59.94 | 13.06 |
| 651 页，大量点线 | 130.31 | 19.99 | **4.63** | 180.58 | 34.06 | 8.77 |
| 213 页 | 8.36 | 1.65 | **1.08** | 16.02 | 3.56 | 1.81 |
| 87 页，双栏、表格 | 70.12 | 4.55 | **1.47** | 46.73 | 8.63 | 2.15 |
| 29 页，大量矢量 | 22.66 | 2.56 | 2.39 | 17.09 | 3.98 | **1.32** |
| 22 页，HWP | 10.65 | **1.07** | 1.20 | 14.62 | 2.08 | 1.31 |
| 19 页 | 0.51 | **0.31** | **0.31** | 2.01 | 1.30 | 1.12 |
| 17 页，幻灯片 | 0.62 | **0.32** | **0.32** | 1.77 | 1.84 | 1.34 |
| 9 页 | 0.23 | **0.14** | 0.15 | 0.94 | 0.94 | 1.00 |
| **合计** | **283.3** | **39.7** | **14.4** | **422.0** | **116.3** | **31.9** |

- 合计来看，含表格的提取快 **7.1 倍**（`workers=8` 时 **19.7 倍**），导出快 **3.6 倍**（**13.2 倍**）。矢量线越多差距越大。此表为 0.2.0 的测量值，未包含之后的文本路径优化。
- 曾超过 120 秒限制的 29 页文档，含表格提取 2.6 秒，导出 4.0 秒（`workers=8` 为 1.3 秒），PyMuPDF 为 22.7 秒 / 17.1 秒。

### 纯文本提取

单进程、单 worker 下 PyMuPDF `get_text()` 与 sailing_pdf `analyze_pdf()`（含阅读顺序分析）的 CPU 秒数；每份文档在新进程中交替运行 5 次，取最快的一次。

| 文档 | PyMuPDF | sailing 纯 Python | sailing 原生核心 | sailing 原生核心 + 打补丁的 PDFium |
|---|---:|---:|---:|---:|
| 940 页，全部 `/Rotate` | 1.03 | 4.34 | 1.78 | **0.86** |
| 651 页，大量点线 | 2.83 | 6.34 | 3.50 | **1.30** |
| 213 页 | 0.27 | 0.69 | 0.39 | **0.14** |
| 87 页，双栏、表格 | 0.33 | 0.78 | 0.42 | **0.23** |
| 29 页，大量矢量 | 0.30 | 0.47 | 0.33 | **0.12** |
| 22 页，HWP | 0.17 | 0.23 | 0.19 | **0.08** |
| 19 页 | 0.06 | 0.09 | 0.06 | **0.03** |
| 17 页，幻灯片 | 0.06 | 0.08 | 0.05 | **0.02** |
| 9 页 | **0.02** | 0.03 | **0.02** | **0.02** |
| **合计** | **5.06** | **13.06** | **6.73** | **2.80** |

- **原生核心**（平台 wheel 自带的可选 C 扩展 `sailing_pdf._native`）：合计为 PyMuPDF 用时的 **1.3 倍**，纯 Python 为 2.6 倍，结果逐字节一致。没有编译器的安装或设置 `SAILING_PDF_PURE_PYTHON=1` 时使用纯 Python。
- 使用**打补丁的 PDFium**（文本专用解析、字体缓存和更精简的文本串处理，见 [pdfium/](pdfium/README.md)）时合计 **0.55 倍**（各次运行中位数 0.56 倍），9 份文档**均不慢于 PyMuPDF**。940 页文档 0.86 秒对 1.03 秒，651 页文档 1.30 秒对 2.83 秒。pypdfium2 自带的二进制不含此补丁；存在时会被自动检测，并只用于纯文本调用。
- 原版 PDFium 仅加载页面和构建文本页（C++）就需要 PyMuPDF 全部用时的 1.14 倍，补丁后为 0.40 倍（内存输入，中位数）。小文档上两者相差约 0.1 秒以内。

复现：`python benchmarks/speed.py file.pdf --workers 8`（如已安装 PyMuPDF 会一并测量，只输出耗时）。

## 准确性

- **阅读顺序**：`python benchmarks/reading_order.py` 生成已知正确顺序的合成页面（双栏、通栏标题、窄栏距、三栏、单栏），并用两种方式绘制。按栏顺序绘制时 PyMuPDF `get_text()` 得分 0.997，sailing_pdf 1.000；打乱绘制顺序时 PyMuPDF `get_text()` 0.230、`get_text(sort=True)` 0.549，sailing_pdf 1.000（LCS 比例）。合成页面不能保证所有真实文档的准确性。
- **表格**：在 9 份不同的真实文档（1,987 页）上，pdfplumber 0.11.9 找到的 461 个表格中有 459 个被 sailing_pdf 以相同区域和网格找到，单元格文本 99.05% 相同。差异主要是 sailing_pdf 丢弃的私用区（PUA）符号字形，排除后约 99.9%。
- **字形守恒**：上述语料加上 9 份公开文档（arXiv 论文、IRS 表单与说明、美国人口普查局报告、Apple 10-K 等）共 18 份中，经过布局分析的全部 2,343 页在包含表格时都满足“PDFium 字形 = 正文 + 表格单元格”（无丢失、无重复）。其余页面因文字方向保留 PDFium 内容顺序。PUA 图标字形被有意丢弃。可用 `python benchmarks/conservation.py file.pdf` 自行检查。
- **稳健性**：在 mozilla/pdf.js 测试语料（2MB 以下 678 个文件：损坏 xref、Type3 字体、旋转、阿拉伯文、表单、注释等）上无崩溃、无挂起，成功 665 个，与 PDFium 原始路径相同。所有含文本的文件都输出 PDFium 原始文本的 90% 以上，含表单或注释的 58 个文件多读出 3,202 个字符。

直接与 PyMuPDF 比较字数可能产生误导：HWP 文档中以 19 次微小偏移叠画的阴影标题，PyMuPDF 会提取 19 次，PDFium 只提取可见的一次。

## 命令行

```bash
sailing-pdf document.pdf                         # Markdown 输出到 stdout
sailing-pdf document.pdf --format text           # 纯文本
sailing-pdf document.pdf --format json           # 结构化 JSON
sailing-pdf document.pdf -o output --dpi 144     # Markdown + JSON + PNG/图片
sailing-pdf big.pdf -o output --workers 8        # 多进程处理
sailing-pdf big.pdf --format text --no-tables --workers 8   # 最快的纯文本
sailing-pdf protected.pdf --ask-password
```

自动化场景可用 `--password-stdin` 读取一行 UTF-8 密码；密码不作为命令行参数。退出码：成功 `0`，提取失败 `1`，用法错误 `2`。失败时 stderr 只输出 `{"ok": false, "error": {"code": "..."}}`，不含文档内容、密码或路径。导出成功时 stdout 为 `{"ok": true, "pages": N}`。

## API 与坐标

| API | 行为 |
| --- | --- |
| `open(source, *, password="", settings=None)` | 从路径、bytes 或流打开只读 `Document`，建议使用 `with` |
| `doc.metadata`、`doc.get_toc()`、`doc.name` | 文档信息、书签、路径（内存输入为空字符串） |
| `page.get_text("text" / "markdown" / "dict" / "blocks" / "words")` | 去除表格重复后的阅读顺序文本与结构 |
| `page.find_tables()` | `Table` 元组：`rows` / `content` / `markdown` / `bbox` |
| `page.get_pixmap(dpi=96)` | `Pixmap`：`save()` / `tobytes(output)` / `to_pil()` / `close()` |
| `page.extract(dpi=96)` | `PageResult` |
| `extract(source, output_dir=None, *, dpi=96, workers=1, tables=True, ...)` | `DocumentResult`：`text` / `markdown` / `pages` / `to_dict()` / `to_json()` |
| `analyze_pdf(source, settings=None, password="")` | 仅文本布局分析（`LayoutResult`） |

`Page.number` 从 0 开始，`PageResult.number` 从 1 开始。JSON `schema_version` 为 `1`。`blocks[].bbox` 的 `{x, y, w, h}` 是**所选 DPI 下以可见页面左上角为原点的像素**；`blocks[].rect`、`page.rect`、`Table.bbox`、`get_text("words"/"blocks")`、`LayoutResult` 和 `diagnostics.split_x` 是**以可见页面左上角为原点的 point**（`pixel = point × dpi / 72`）。已考虑 CropBox、`/Rotate` 和 Form XObject 变换。

**并发**：即使是不同文档，PDFium 也不是线程安全的。sailing_pdf 用进程级锁串行化所有 PDFium 调用，因此线程池（FastAPI 等）不会使其崩溃，但多线程不会提速。需要吞吐量时请用 `workers=N`。工作进程以普通 Python 子进程（而非 multiprocessing）启动，因此无需 `if __name__ == "__main__":` 保护；页数较少时会自动顺序处理以避免启动开销。同一进程中直接调用 pypdfium2 的代码不受此锁保护。

## 阅读顺序与诊断

- 由每个字形的 PDFium 坐标构建行、行片段和段落；根据栏距两侧重复出现的行判断双栏。通栏标题和行把页面分成若干区段，每个区段按**左栏自上而下、右栏自上而下、再到通栏行**的顺序阅读。段落在垂直间距、编号标题和字号变化（标题、图注、脚注）处分开。
- 每页独立判断；后面的表单或表格页不会改变前面的论文页。
- `/Rotate` 页面只要文字在屏幕上从左向右阅读，就按同样方式处理。以竖排、侧放或从右向左文字为主的页面保留 PDFium 的内容顺序。
- 横排页面中的旋转字形（arXiv 页边印记、图表的竖排坐标轴标题、示意图的竖排标签）不混入横排行，而是作为完整段落放在页面文本之后；若位于表格单元格内则归入该单元格。逐字旋转但基线水平的文字（如某些软件的斜体）保留在正文中。
- 三栏及以上的正文页面（IRS 说明、统计报告等）判定为 `multi_column`：通栏标题下的每个区段按栏从左到右阅读。由短单元格排列成的表格页保持行顺序。
- 已填写的表单值和文本注释在原位置读出（如 "Applicant name: Jane Q Example"）。PDFium 在同一文件的第二个副本中扁平化注释，只有原页面的字符全部保留时才使用扁平化结果。原文件不会改变。
- 有线表格来自 PDFium 矢量路径；无线表格仅在短单元格至少对齐 3 行 3 列时识别。表格区域从正文中移除，表格和图片在不破坏分栏顺序的前提下插入。幻灯片边框和单格文本框不视为表格。

诊断 `kind`：`two_column`、`single_column`、`blank`、`multi_column`、`unsupported_layout`、`unsupported_rotation`、`unsupported_text_direction`、`unreadable`。
警告：`no_text_layer`、`low_column_confidence`、`more_than_two_columns`、`rotation_not_supported`、`text_direction_not_supported`、`rotated_tables_not_extracted`、`text_direction_tables_not_extracted`、`partially_clipped_table_not_extracted`、`table_detection_failed`、`vector_graphics_too_complex_for_tables`、`table_only_page`、`page_load_failed`、`page_not_rendered`、`image_skipped_pixel_limit`、`image_extraction_failed`。

## 局限与处理限制

- PDFium 无法打开的损坏文件以 `pdf_open_failed` 失败：pdf.js 回归语料 678 个文件中有 8 个。其中 PyMuPDF 能恢复内容的只有 1 个（Brotli 压缩，PDF 2.0 新滤镜）。
- **不提供 OCR。** 没有文本层的扫描页可以渲染，但正文为空并返回 `no_text_layer`。
- 混有图表标签的多栏页面、重叠文字、不规则杂志版式、跨栏的复杂图表布局不保证阅读顺序。
- 表格第一行作为 Markdown 表头。合并单元格以含空单元格的矩形矩阵表示，不重建 rowspan/colspan。被 CropBox 截断的表格会跳过并给出警告。
- 带 SMask 的 JPEG 原样导出，不含透明度（与 PyMuPDF 的 `extract_image()` 相同）。
- 默认限制：PDF 1 GiB、10,000 页、每页 40 万字符、页面 PNG 或解码图片各 4000 万像素、导出累计 100 亿像素和 10 万张图片、正文+Markdown 累计 6400 万字符、JSON 256 MiB、DPI 36–300。超出文档级限制时失败而不截断。单个页面或单张图片的问题（无法加载、超出渲染或解码预算、没有可渲染区域）只跳过该项，并给出页面警告。

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

这些限制不是执行时间限制或解析器沙箱。服务器处理不可信 PDF 时请另加进程隔离和超时。

## 开发

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # 可选：原生核心
python -m pytest
python benchmarks/reading_order.py
python benchmarks/conservation.py your.pdf   # no lost or repeated text
```

测试只使用合成 PDF。韩文测试在 Windows 上自动使用 Malgun Gothic，其他系统请设置 `SAILING_PDF_TEST_FONT`（否则跳过该测试）。`tests/test_native.py` 检查原生核心与纯 Python 的结果完全一致。变更记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可

**sailing_pdf 自有源代码目前以 Apache License 2.0 发布。** 全文见 [LICENSE](LICENSE)，来源见 [NOTICE](NOTICE)，依赖信息见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

**未来版本中自有代码的许可可能变更。** 变更会在相应版本中注明，不会追溯撤销已以 Apache-2.0 发布版本所授予的权利，且仅限于版权持有人有权重新许可的代码。外部贡献和第三方依赖保留各自的权利与许可。

| 组件 | 作用 | 许可 |
| --- | --- | --- |
| sailing_pdf（含内部 paper_columnfix、tables） | API、布局、表格检测 | Apache-2.0 |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | PDFium Python 绑定 | Apache-2.0 OR BSD-3-Clause |
| [PDFium](https://pdfium.googlesource.com/pdfium/) | 原生 PDF 引擎 | BSD 风格及构建内第三方条款 |
| [Pillow](https://github.com/python-pillow/Pillow) | 图像缓冲与编码 | MIT-CMU（HPND 系） |

表格检测在 PDFium 上重新实现了 pdfplumber（MIT）记载的方法，pdfplumber 不是依赖（声明见 THIRD_PARTY_NOTICES.md）。以二进制、wheel、可执行文件或容器再分发时，请保留所用确切构建的 LICENSE/NOTICE 及 PDFium 的第三方声明。[pypdfium2 许可说明](https://github.com/pypdfium2-team/pypdfium2#licensing)
