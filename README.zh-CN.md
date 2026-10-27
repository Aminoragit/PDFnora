<div align="center">

# sailing_pdf

**按阅读顺序从 PDF 中提取文本、表格和图片的快速本地库**

[![CI](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml/badge.svg)](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](https://github.com/Aminoragit/sailing_pdf/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[한국어](README.md) · [English](README.en.md) · **简体中文** · [日本語](README.ja.md)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
    <img alt="9 份真实文档合计用时：文本提取 2.80 秒（PyMuPDF 5.06 秒），文本+表格 18.4 秒（197.5 秒），导出 79.0 秒（288.8 秒）" src="docs/assets/benchmark-light.svg" width="640">
  </picture>
</p>

<p align="center"><sub>9 份真实公共文档（9–940 页）的合计秒数，越短越好。<a href="docs/benchmarks.zh-CN.md">测量方法与各文档结果 →</a></sub></p>

## 特点

- ⚡ **快**：纯文本提取比 PyMuPDF 快 1.8 倍，含表格时快 10.7 倍（`workers=8` 时 23 倍）。
- 📖 **准确的阅读顺序**：按字形坐标判断，双栏、三栏论文、旋转页面和已填写的表单值都在原位置读出。
- 📊 **按单元格还原表格**：支持有线和无线表格，合并单元格以 `row_span` / `column_span` 返回。
- 🛡️ **稳健**：在 678 个文件的 pdf.js 回归语料上无崩溃、无挂起；可在多线程中安全调用。
- 🔒 **仅本地**：不访问网络、外部 API 或 LLM；错误信息不包含文档内容或路径。
- ⚖️ **Apache-2.0**：与 PyMuPDF（AGPL）不同，可直接用于商业产品。

自带为文本提取打过补丁的 PDF 引擎（基于 PDFium）和 C 版面核心。

## 安装

需要 Python 3.10+。从 GitHub `main` 安装 0.4.0：

```bash
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

源码安装使用 Pillow 和 pypdfium2，有编译器时会构建可选 C 核心。现有 [wheel](https://github.com/Aminoragit/sailing_pdf/releases) 和[安装说明](docs/guide.zh-CN.md#安装)也可参考。OCR 需另行安装 Tesseract 程序和语言数据。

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
| `page.find_tables()`, `page.get_pixmap(dpi=...)` | 表格、单元格和页面图像 |
| `doc.metadata`, `doc.get_toc()` | 元数据和目录 |
| `result.to_dict()`, `result.to_json()` | 序列化提取结果 |
| `block.reading_order`, `.reading_zone_path`, `.rect` | 实际阅读顺序、区域路径和坐标 |

## True Human Reading 示例

读完一个面板再移动到下一个。编号与箭头由实际 OCR、THR 的输出顺序及块坐标生成，用于展示阅读路径，并非对人眼的实测。

| 原 PDF 局部图像 | 实际 THR 阅读顺序 |
| --- | --- |
| <img src="docs/assets/examples/thr-panels.png" width="420" alt="由水平分隔线划分的四个面板"> | <img src="docs/assets/examples/thr-eye-path.png" width="420" alt="左上1–3、右上4–6、左下7–9、右下10–12的阅读路径"> |

[局部图像与提取结果对比](README.md#원본-일부와-실제-추출-결과) · [结果与坐标](docs/assets/examples/results.json) · [重新生成脚本](tools/readme_examples.py)。29 份合成 PDF 各运行3次，正文均匹配；这不保证任意文档的识别准确率达到100%。[测试条件](docs/ocr-quality.md)。

## 文档

- **[使用指南](docs/guide.zh-CN.md)**：安装选项、API 与坐标、命令行、并发、诊断代码、处理限制
- **[基准测试](docs/benchmarks.zh-CN.md)**：速度与准确性的测量方法和各文档结果
- **[sailing 引擎](pdfium/README.md)**：PDFium 文本提取补丁及其构建
- **[变更记录](CHANGELOG.md)**：各版本的变更

## 局限

- 可选本地 Tesseract OCR 处理没有可用文本层的扫描内容，也支持原生标题与扫描正文混合的页面，并限制像素、线程和执行时间。需单独安装程序和语言数据；缺失时返回 `ocr_unavailable`。
- 应用 True Human Reading 的区域、标题、栏中心、分隔线、边框和编号锚定。模糊布局和低质量扫描仍需检查。
- `extract(..., isolated=True)` / `extract_isolated()` 从打开 PDF 开始隔离，默认限制 60 秒、512 MiB；不等同于操作系统权限沙箱。

配置与实测见 [OCR、THR 和隔离指南](docs/ocr-and-isolation.md)。

## 开发

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## 许可

[Apache-2.0](LICENSE)。内置引擎（PDFium，BSD-3-Clause）及其他组件的声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。未来版本的许可可能变更，但不会追溯撤销已发布版本所授予的权利（[详情](docs/guide.zh-CN.md#许可)）。
