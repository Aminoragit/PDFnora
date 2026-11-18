<div align="center">

# sailing_pdf

**按阅读顺序从 PDF 中提取文本、表格和图片的快速本地库**

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](https://github.com/sailingstone-io/sailing_pdf/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[한국어](README.md) · [English](README.en.md) · **简体中文** · [日本語](README.ja.md)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
    <img alt="非公开的 9 份文档（2026 年 10 月，0.2.0）合计用时：文本提取 2.80 秒（PyMuPDF 5.06 秒），文本+表格 18.4 秒（197.5 秒），导出 79.0 秒（288.8 秒）" src="docs/assets/benchmark-light.svg" width="640">
  </picture>
</p>

<p align="center"><sub>非公开文档集：9 份公共文档（9–940 页），2026 年 10 月用 0.2.0 版测得的合计秒数，越短越好（<a href="docs/benchmarks.zh-CN.md">测量方法</a>）。在 12 份公开文档上（<a href="docs/performance-audit-2026-11-17.md">2026-11-17 测量</a>），含表格提取 sailing_pdf 快 6.3 倍，按 PDF 记录顺序的纯文本也快 1.6 倍；若同时按阅读顺序排序，则 PyMuPDF 更快。</sub></p>

## 特点

- ⚡ **快**：在 12 份公开文档上，`extract()` 用时 10.7 秒，PyMuPDF `get_text("blocks")` + `find_tables()` 用时 67.3 秒（6.3 倍；关闭 OCR、单进程，[2026-11-17 测量](docs/performance-audit-2026-11-17.md)）。按 PDF 记录顺序的纯文本，`extract_text()` 用时 1.15 秒，PyMuPDF `get_text()` 为 1.89 秒，12 份全部更快；同时分析阅读顺序的 `analyze_pdf` 为 7.58 秒。
- 📖 **准确的阅读顺序**：按字形坐标判断，双栏、三栏论文、旋转页面和已填写的表单值都在原位置读出。
- 📊 **按单元格还原表格**：支持有线和无线表格，合并单元格以 `row_span` / `column_span` 返回。
- 🛡️ **稳健**：在 678 个文件的 pdf.js 回归语料上无崩溃、无挂起；可在多线程中安全调用。
- 🔒 **仅本地**：不访问网络、外部 API 或 LLM；错误信息不包含文档内容或路径。
- ✏️ **编辑、合并、注释**：添加、删除、移动、旋转页面，合并 PDF，高亮、下划线、图形、便笺注释，插入文本和图像，直接使用提取结果的坐标。
- ⚖️ **Apache-2.0**：与 PyMuPDF（AGPL）不同，可直接用于商业产品。

自带为文本提取打过补丁的 PDF 引擎（基于 PDFium）和 C 版面核心。

## 安装

支持 CPython 3.10–3.15，各版本运行同一套代码和 API（[Python 版本](docs/guide.zh-CN.md#python-版本)）。从 GitHub `main` 安装 0.6.0：

```bash
python -m pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

**pip 同时安装 OCR 引擎及韩语、英语数据。** 安装后使用默认配置即可离线识别。[支持平台](docs/guide.zh-CN.md#安装)。

## 快速开始

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    page = doc[0]
    print(page.get_text())              # 按阅读顺序排列的文本
    print(page.get_text("markdown"))    # 表格输出为 Markdown 表格

    for table in page.find_tables():
        print(table.rows)               # 单元格文本矩阵

    with page.get_pixmap(dpi=144) as pix:
        pix.save("page.png")
```

可以在内存中提取整个文档，或传入文件夹导出为文件：

```python
result = sailing_pdf.extract("document.pdf")              # 只要文本和表格，不创建文件
print(result.markdown)

sailing_pdf.extract("document.pdf", "output", workers=8)  # 大文档并行处理
```

```text
output/
├── document.md          # 阅读顺序正文 + 表格 + 图片链接
├── document.json        # 页面、块、坐标、表格单元格、诊断
├── page-0001.png        # 页面渲染
└── image-<sha256>.png   # 内嵌图片（JPEG 原样保存）
```

也可以在命令行使用：

```bash
sailing-pdf document.pdf                          # Markdown 输出到 stdout
sailing-pdf document.pdf --format json            # 结构化 JSON
sailing-pdf document.pdf -o output --workers 8    # 导出为文件
```

## 主要方法

| 方法 / 属性 | 功能 |
| --- | --- |
| `open(source, settings=...)`, `doc[i]` | 打开文档、访问页面 |
| `extract(source, output_dir=None, ...)` | 提取整个文档，可选导出文件 |
| `extract_isolated(source, ...)` | 独立进程、时间和内存限制 |
| `page.extract()`, `page.get_text(format)` | 结构化块或 text / markdown / dict / words / blocks |
| `extract_text(source)`, `page.get_text("raw")` | 按 PDF 记录顺序的文本：最快的路径，与 PyMuPDF `get_text()` 条件相同 |
| `page.find_tables()`, `page.get_pixmap(dpi=...)` | 表格、单元格和页面图像 |
| `doc.metadata`, `doc.get_toc()` | 元数据和目录 |
| `result.to_dict()`, `result.to_json()` | 序列化提取结果 |
| `block.reading_order`, `.reading_zone_path`, `.rect` | 实际阅读顺序、区域路径和坐标 |
| `doc.insert_pdf(source)`, `new_page()`, `delete_page(s)`, `move_page()`, `page.set_rotation()` | 合并；添加、删除、移动、旋转页面 |
| `page.add_highlight_annot(rects)` 等 `add_*_annot`, `page.annots()`, `delete_annot()` | 高亮、下划线、删除线、波浪线、矩形、圆、墨迹、便笺注释 |
| `page.insert_text(point, text)`, `page.insert_image(rect, ...)` | 插入文本和图像 |
| `doc.save(path)`, `doc.tobytes()` | 保存编辑结果（输入文件不变） |

## True Human Reading 示例

采用实际公开业务 PDF。左图是含小号韩文、脚注和虚线表格的 KRIHS 报告的 native 阅读顺序（PDF 第7页，仅1页，**0.020秒**）；右图是 IRS W-9 的实际 OCR、THR 输出顺序（PDF 第2页，仅1页，**4.435秒**）。编号只合并连续的输出块，并非人眼实测。

| 韩文报告的实际阅读顺序 | W-9 的实际 OCR、THR 顺序 |
| --- | --- |
| <a href="docs/assets/real/korean-order-path.png"><img src="docs/assets/real/korean-order-path.png" width="420" alt="读完韩文报告左栏及脚注，再转到右栏和表格"></a> | <a href="docs/assets/real/w9-thr-path.png"><img src="docs/assets/real/w9-thr-path.png" width="420" alt="W-9 实际 OCR、THR 输出先读完整左栏，再读右栏"></a> |

[韩文正文、局部图像与输出](README.md#real-docs) · [韩文 OCR、THR 路径](docs/assets/real/korean-thr-path.png) · [原始结果和坐标](docs/assets/real/results.json) · [来源及复现](docs/real-document-examples.md)。

0.4.2 从原始图像恢复了韩文 OCR 表格的标题和等级标签，以及打字字母 `forces`、`equation:`。10行 × 3列的整个表格及目标段落全文与参考一致；保留缺失30个单元格、表格及 W-9 说明顺序的修复。[修复前后及局限](docs/ocr-label-repair.md)。这些结果不保证任意文档均无识别错误。

| 文档 / 模式 | 实际处理范围 | 总秒数 | 每处理一页平均秒数 |
| --- | --- | ---: | ---: |
| KRIHS 韩文报告，默认 | **全部13页** | **1.055** | **0.081** |
| IRS W-9，默认 | **全部6页** | **0.084** | **0.014** |
| NBSIR 73-218，默认，含已有 OCR 文本层 | **全部46页** | **2.608** | **0.057** |
| KRIHS，强制 OCR/THR | **仅第7页** | **2.616** | **2.616** |
| W-9，强制 OCR/THR | **仅第2页** | **4.435** | **4.435** |
| NBSIR 73-218，强制 OCR/THR | **仅第7页** | **1.675** | **1.675** |

不代表整份文档完全正确。[测量条件](docs/real-document-examples.md)。

## 编辑、合并与注释

```python
with sailing_pdf.open("report.pdf") as doc:
    page = doc[0]
    blocks = page.extract().blocks
    page.add_highlight_annot(blocks[0].rect, content="确认")   # 直接使用提取坐标
    page.add_rect_annot(blocks[-1].rect, color=(0, 0, 1), width=2)
    page.add_text_annot((545, 60), "请复核数字")
    page.insert_text((60, 450), "Reviewed", fontsize=13)

    doc.insert_pdf("appendix.pdf")       # 合并：把另一个 PDF 的页面追加到末尾
    doc.move_page(-1, 0)
    doc.delete_page(1)
    doc.save("reviewed.pdf")             # 输入文件不会被修改
```

<img src="docs/assets/readme-edit.png" width="520" alt="在 examples/report.pdf 上运行编辑示例并保存的结果：标题高亮、表格边框、便笺图标、插入的文字">

**替换和删除现有文本。** `pages=[0]` 选择第一页。省略 `pages` 即搜索所有页面。

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    doc.replace_text("Quarterly Sales Report", "Quarterly Sales Review", pages=[0])
    doc[0].delete_text("strong ")
    doc.save("revised.pdf")
```

<img src="docs/assets/readme-text-edit.png" width="520" alt="保存后的 revised.pdf 整页。标题改为 Quarterly Sales Review，正文中的 strong 已删除。">

坐标与 `block.rect`、`get_text("words")` 相同，是以显示页面左上角为原点的点（pt），旋转页面也一样。注释连同外观流一起保存，任何阅读器都能显示。插入 Latin-1 以外的文字（如韩文）需用 `fontfile=` 指定 TrueType/OpenType 字体（整个字体会嵌入）。

## 文档

- **[使用指南](docs/guide.zh-CN.md)**：安装选项、API 与坐标、命令行、并发、诊断代码、处理限制
- **[基准测试](docs/benchmarks.zh-CN.md)**：速度与准确性的测量方法和各文档结果
- **[sailing 引擎](pdfium/README.md)**：PDFium 文本提取补丁及其构建
- **[变更记录](CHANGELOG.md)**：各版本的变更

## 局限

- 默认提供本地韩语、英语 OCR，pip 同时安装引擎及两种语言数据，识别可离线运行。支持无可用文本层的扫描及混合页面，并限制像素、线程和执行时间。
- 应用 True Human Reading 的区域、标题、栏中心、分隔线、边框和编号锚定。模糊布局和低质量扫描仍需检查。
- `extract(..., isolated=True)` / `extract_isolated()` 从打开 PDF 开始隔离，默认限制 60 秒、512 MiB；不等同于操作系统权限沙箱。
- 编辑现有文本需要支持文本编辑的内置引擎。原文字样可能仍存在于元数据、书签、注释或结构树中，请使用专用工具涂黑敏感内容。暂不支持表单填写、加密保存和元数据编辑。

配置与实测见 [OCR、THR 和隔离指南](docs/ocr-and-isolation.md)。

## 开发

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## 许可

[Apache-2.0](LICENSE)。内置引擎（PDFium，BSD-3-Clause）及其他组件的声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。未来版本的许可可能变更，但不会追溯撤销已发布版本所授予的权利（[详情](docs/guide.zh-CN.md#许可)）。
