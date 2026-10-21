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

需要 Python 3.10+。尚未发布到 PyPI，请从 [Releases](https://github.com/Aminoragit/sailing_pdf/releases) 下载与平台对应的 wheel 安装。

```bash
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

每个平台只有一个 wheel，唯一依赖是 Pillow。自动挑选匹配 wheel 的脚本和源码安装见[安装说明](docs/guide.zh-CN.md#安装)。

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

## 从 PyMuPDF 迁移

`open()` / `get_text()` / `find_tables()` / `get_pixmap()` 的用法与 PyMuPDF 相同。

```diff
- import fitz
- doc = fitz.open("document.pdf")
- rows = doc[0].find_tables().tables[0].extract()
+ import sailing_pdf
+ doc = sailing_pdf.open("document.pdf")
+ rows = doc[0].find_tables()[0].rows
```

它是只读的，不是 PyMuPDF 的完整替代：不支持编辑、注释和 OCR，`get_text("dict")` 的结构也不同。完整对照表见[使用指南](docs/guide.zh-CN.md#pymupdf-对照表)。

## 文档

- **[使用指南](docs/guide.zh-CN.md)**：安装选项、API 与坐标、命令行、并发、诊断代码、处理限制
- **[基准测试](docs/benchmarks.zh-CN.md)**：速度与准确性的测量方法和各文档结果
- **[sailing 引擎](pdfium/README.md)**：PDFium 文本提取补丁及其构建
- **[变更记录](CHANGELOG.md)**：各版本的变更

## 局限

- **不提供 OCR。** 没有文本层的扫描页可以渲染，但正文为空。
- 不规则的杂志版式和重叠文字不保证阅读顺序。
- 服务器处理不可信 PDF 时，请另加进程隔离和超时。

## 开发

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## 许可

[Apache-2.0](LICENSE)。内置引擎（PDFium，BSD-3-Clause）及其他组件的声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。未来版本的许可可能变更，但不会追溯撤销已发布版本所授予的权利（[详情](docs/guide.zh-CN.md#许可)）。
