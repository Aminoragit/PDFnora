<div align="center">

# sailing_pdf

**PDF からテキスト・表・画像を読み順どおりに取り出す高速なローカルライブラリ**

[![CI](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml/badge.svg)](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](https://github.com/Aminoragit/sailing_pdf/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[한국어](README.md) · [English](README.en.md) · [简体中文](README.zh-CN.md) · **日本語**

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
    <img alt="実文書 9 件の合計時間: テキスト抽出 2.80 秒（PyMuPDF 5.06 秒）、テキスト+表 18.4 秒（197.5 秒）、エクスポート 79.0 秒（288.8 秒）" src="docs/assets/benchmark-light.svg" width="640">
  </picture>
</p>

<p align="center"><sub>実際の公共文書 9 件（9–940 ページ）の合計秒数、短いほど良い結果です。<a href="docs/benchmarks.ja.md">計測方法と文書ごとの結果 →</a></sub></p>

## 特長

- ⚡ **高速**: テキストのみなら PyMuPDF より 1.8 倍、表を含めると 10.7 倍（`workers=8` で 23 倍）速いです。
- 📖 **正確な読み順**: グリフ座標で判定し、2 段・3 段の論文、回転ページ、入力済みのフォーム値もその場所で読みます。
- 📊 **表をセル単位で復元**: 罫線あり・なしの表に対応し、結合セルは `row_span`・`column_span` で返します。
- 🛡️ **堅牢**: 678 件の pdf.js 回帰コーパスでクラッシュ・ハングは 0 件。スレッドから呼んでも安全です。
- 🔒 **ローカルのみ**: ネットワーク・外部 API・LLM を呼び出さず、エラーに文書内容やパスを含めません。
- ⚖️ **Apache-2.0**: PyMuPDF（AGPL）と異なり、商用製品にもそのまま使えます。

テキスト抽出向けにパッチを当てた独自の PDF エンジン（PDFium ベース）と C のレイアウトコアを同梱しています。

## インストール

Python 3.10 以上が必要です。PyPI には未公開なので、[リリース](https://github.com/Aminoragit/sailing_pdf/releases)からプラットフォームに合う wheel を取得してインストールします。

```bash
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

wheel はプラットフォームごとに 1 つで、依存は Pillow だけです。合う wheel を自動で選ぶスクリプトとソースからのインストールは[インストール案内](docs/guide.ja.md#インストール)を参照してください。

## クイックスタート

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    page = doc[0]
    print(page.get_text())              # 読み順に並べたテキスト
    print(page.get_text("markdown"))    # 表は Markdown の表として

    for table in page.find_tables():
        print(table.rows)               # セルのテキストの行列

    with page.get_pixmap(dpi=144) as pix:
        pix.save("page.png")
```

文書全体をメモリ上で抽出するか、フォルダを渡してファイルに書き出します。

```python
result = sailing_pdf.extract("document.pdf")              # テキストと表のみ、ファイルは作らない
print(result.markdown)

sailing_pdf.extract("document.pdf", "output", workers=8)  # 大きな文書は並列で
```

```text
output/
├── document.md          # 読み順の本文 + 表 + 画像リンク
├── document.json        # ページ・ブロック・座標・表のセル・診断
├── page-0001.png        # ページのレンダリング
└── image-<sha256>.png   # 埋め込み画像（JPEG は元のまま）
```

コマンドラインからも使えます。

```bash
sailing-pdf document.pdf                          # Markdown を stdout へ
sailing-pdf document.pdf --format json            # 構造化 JSON
sailing-pdf document.pdf -o output --workers 8    # ファイルに書き出し
```

## PyMuPDF からの移行

`open()` / `get_text()` / `find_tables()` / `get_pixmap()` を PyMuPDF と同じ形で使えます。

```diff
- import fitz
- doc = fitz.open("document.pdf")
- rows = doc[0].find_tables().tables[0].extract()
+ import sailing_pdf
+ doc = sailing_pdf.open("document.pdf")
+ rows = doc[0].find_tables()[0].rows
```

読み取り専用で、PyMuPDF の完全な代替ではありません。編集・注釈・OCR は非対応で、`get_text("dict")` はスキーマが異なります。対応表の全体は[利用ガイド](docs/guide.ja.md#pymupdf-対応表)にあります。

## ドキュメント

- **[利用ガイド](docs/guide.ja.md)**: インストールの選択肢、API と座標系、CLI、並行性、診断コード、処理上限
- **[ベンチマーク](docs/benchmarks.ja.md)**: 速度・精度の計測方法と文書ごとの結果
- **[sailing エンジン](pdfium/README.md)**: PDFium のテキスト抽出パッチとビルド
- **[変更履歴](CHANGELOG.md)**: バージョンごとの変更

## 制限事項

- **OCR はありません。** テキスト層のないスキャンページはレンダリングできますが、本文は空です。
- 不規則な雑誌レイアウトや重なったテキストでは読み順を保証しません。
- サーバーで信頼できない PDF を処理する場合は、プロセス分離とタイムアウトを併用してください。

## 開発

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## ライセンス

[Apache-2.0](LICENSE)。同梱エンジン（PDFium、BSD-3-Clause）とその他の構成要素の告知は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) にあります。将来のバージョンでライセンスが変わる可能性はありますが、配布済みのバージョンで付与した権利を遡って取り消すことはありません（[詳細](docs/guide.ja.md#ライセンス)）。
