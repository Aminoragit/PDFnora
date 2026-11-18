<div align="center">

# sailing_pdf

**PDF からテキスト・表・画像を読み順どおりに取り出す高速なローカルライブラリ**

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](https://github.com/sailingstone-io/sailing_pdf/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[한국어](README.md) · [English](README.en.md) · [简体中文](README.zh-CN.md) · **日本語**

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
    <img alt="非公開の 9 文書（2026 年 10 月、0.2.0）の合計時間: テキスト抽出 2.80 秒（PyMuPDF 5.06 秒）、テキスト+表 18.4 秒（197.5 秒）、エクスポート 79.0 秒（288.8 秒）" src="docs/assets/benchmark-light.svg" width="640">
  </picture>
</p>

<p align="center"><sub>非公開の文書セット: 公共文書 9 件（9–940 ページ）を 2026 年 10 月にバージョン 0.2.0 で計測した合計秒数で、短いほど良い結果です（<a href="docs/benchmarks.ja.md">計測方法</a>）。公開文書 12 件（<a href="docs/performance-audit-2026-11-17.md">2026-11-17 の計測</a>）では、表を含む抽出は sailing_pdf が 6.3 倍、PDF の記録順のテキストのみでも 1.6 倍速でした。読み順への並べ替えまで行う場合は PyMuPDF が速くなります。</sub></p>

## 特長

- ⚡ **高速**: 公開文書 12 件で `extract()` は 10.7 秒、PyMuPDF の `get_text("blocks")` + `find_tables()` は 67.3 秒でした（6.3 倍。OCR オフ・1 プロセス、[2026-11-17 の計測](docs/performance-audit-2026-11-17.md)）。PDF の記録順のテキストのみなら `extract_text()` が 1.15 秒で、PyMuPDF `get_text()` の 1.89 秒より 12 件すべてで速くなります。読み順も解析する `analyze_pdf` は 7.58 秒です。
- 📖 **正確な読み順**: グリフ座標で判定し、2 段・3 段の論文、回転ページ、入力済みのフォーム値もその場所で読みます。
- 📊 **表をセル単位で復元**: 罫線あり・なしの表に対応し、結合セルは `row_span`・`column_span` で返します。
- 🛡️ **堅牢**: 678 件の pdf.js 回帰コーパスでクラッシュ・ハングは 0 件。スレッドから呼んでも安全です。
- 🔒 **ローカルのみ**: ネットワーク・外部 API・LLM を呼び出さず、エラーに文書内容やパスを含めません。
- ✏️ **編集・結合・注釈**: ページの追加・削除・移動・回転、PDF の結合、ハイライト・下線・図形・メモ注釈、テキスト・画像の挿入。抽出結果の座標をそのまま使えます。
- ⚖️ **Apache-2.0**: PyMuPDF（AGPL）と異なり、商用製品にもそのまま使えます。

テキスト抽出向けにパッチを当てた独自の PDF エンジン（PDFium ベース）と C のレイアウトコアを同梱しています。

## インストール

CPython 3.10–3.15 に対応し、どのバージョンでも同じコードと API で動作します（[Python のバージョン](docs/guide.ja.md#python-のバージョン)）。GitHub `main` の 0.5.0 をインストールします。

```bash
python -m pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

**pip で OCR エンジンと韓国語・英語データもインストールします。** 標準設定のままオフラインで認識できます。[対応環境](docs/guide.ja.md#インストール)。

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

## 主なメソッド

| メソッド・属性 | 機能 |
| --- | --- |
| `open(source, settings=...)`, `doc[i]` | 文書とページにアクセス |
| `extract(source, output_dir=None, ...)` | 文書全体の抽出と任意のファイル出力 |
| `extract_isolated(source, ...)` | 別プロセス・時間・メモリ制限付き抽出 |
| `page.extract()`, `page.get_text(format)` | ブロック、text / markdown / dict / words / blocks |
| `extract_text(source)`, `page.get_text("raw")` | PDF の記録順のテキスト。最速の経路で、PyMuPDF `get_text()` と同じ条件 |
| `page.find_tables()`, `page.get_pixmap(dpi=...)` | 表・セルとページ画像 |
| `doc.metadata`, `doc.get_toc()` | メタデータと目次 |
| `result.to_dict()`, `result.to_json()` | 結果のシリアライズ |
| `block.reading_order`, `.reading_zone_path`, `.rect` | 読み順・領域パス・座標 |
| `doc.insert_pdf(source)`, `new_page()`, `delete_page(s)`, `move_page()`, `page.set_rotation()` | 結合、ページの追加・削除・移動・回転 |
| `page.add_highlight_annot(rects)` などの `add_*_annot`, `page.annots()`, `delete_annot()` | ハイライト・下線・取り消し線・波線・矩形・円・インク・メモ注釈 |
| `page.insert_text(point, text)`, `page.insert_image(rect, ...)` | テキスト・画像の挿入 |
| `doc.save(path)`, `doc.tobytes()` | 編集結果の保存（入力は変更しない） |

## True Human Reading の例

実際の公開業務 PDF を使います。左は小さい韓国語・脚注・点線表を含む KRIHS 報告書の native 読み順（PDF 7ページの1ページ、**0.020秒**）、右は IRS W-9 の実際の OCR・THR 出力順（PDF 2ページの1ページ、**4.435秒**）です。番号は連続する出力ブロックをまとめたもので、人の視線計測ではありません。

| 韓国語報告書の実際の読み順 | W-9 の実際の OCR・THR 読み順 |
| --- | --- |
| <a href="docs/assets/real/korean-order-path.png"><img src="docs/assets/real/korean-order-path.png" width="420" alt="韓国語の左列と脚注を読み終えてから右列と表へ移動"></a> | <a href="docs/assets/real/w9-thr-path.png"><img src="docs/assets/real/w9-thr-path.png" width="420" alt="W-9 の左列を完了して右列へ移動する OCR・THR 出力順"></a> |

[韓国語本文・部分画像と出力](README.md#real-docs) · [韓国語 OCR・THR 図](docs/assets/real/korean-thr-path.png) · [生の結果と座標](docs/assets/real/results.json) · [出典・再現](docs/real-document-examples.md)。

0.4.2 は元の画像から韓国語 OCR 表の見出し・等級ラベルとタイプ文字の `forces`、`equation:` を復元しました。表全体の10行 × 3列と対象段落全体が参照に一致します。30セルの欠落、表と W-9 説明の順序の修正も維持します。[修正前後と制限](docs/ocr-label-repair.md)。任意文書での無誤認識を保証する結果ではありません。

| 文書・方式 | 実際に処理した範囲 | 合計秒 | 処理1ページ平均秒 |
| --- | --- | ---: | ---: |
| KRIHS 韓国語報告書・既定 | **全13ページ** | **1.055** | **0.081** |
| IRS W-9・既定 | **全6ページ** | **0.084** | **0.014** |
| NBSIR 73-218・既存 OCR 層を含む既定 | **全46ページ** | **2.608** | **0.057** |
| KRIHS・強制 OCR/THR | **7ページ目だけ** | **2.616** | **2.616** |
| W-9・強制 OCR/THR | **2ページ目だけ** | **4.435** | **4.435** |
| NBSIR 73-218・強制 OCR/THR | **7ページ目だけ** | **1.675** | **1.675** |

文書全体の完全一致を意味しません。[測定条件](docs/real-document-examples.md)。

## 編集・結合・注釈

**既存テキストの置換と削除**。 `pages=[0]` は最初のページを選択します。`pages` を省略すると全ページを検索します。

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    doc.replace_text("Quarterly Sales Report", "Quarterly Sales Review", pages=[0])
    doc[0].delete_text("strong ")
    doc.save("revised.pdf")
```

<img src="docs/assets/readme-text-edit.png" width="520" alt="保存した revised.pdf の全ページ。見出しは Quarterly Sales Review となり、本文の strong が削除されています。">

```python
with sailing_pdf.open("report.pdf") as doc:
    page = doc[0]
    blocks = page.extract().blocks
    page.add_highlight_annot(blocks[0].rect, content="確認")   # 抽出座標をそのまま
    page.add_rect_annot(blocks[-1].rect, color=(0, 0, 1), width=2)
    page.add_text_annot((545, 60), "数値を再確認")
    page.insert_text((60, 450), "Reviewed", fontsize=13)

    doc.insert_pdf("appendix.pdf")       # 結合: 別の PDF のページを末尾に追加
    doc.move_page(-1, 0)
    doc.delete_page(1)
    doc.save("reviewed.pdf")             # 入力ファイルは変更されません
```

<img src="docs/assets/readme-edit.png" width="520" alt="編集例を examples/report.pdf に実行して保存した結果: タイトルのハイライト、表の枠、メモアイコン、挿入した文">

座標は `block.rect`・`get_text("words")` と同じ表示上の左上原点ポイントで、回転ページでも同じです。注釈は外観ストリームと一緒に保存するため、どのビューアでも表示されます。Latin-1 以外の文字（韓国語など）を挿入するには `fontfile=` に TrueType/OpenType フォントを指定します（フォント全体を埋め込みます）。

## ドキュメント

- **[利用ガイド](docs/guide.ja.md)**: インストールの選択肢、API と座標系、CLI、並行性、診断コード、処理上限
- **[ベンチマーク](docs/benchmarks.ja.md)**: 速度・精度の計測方法と文書ごとの結果
- **[sailing エンジン](pdfium/README.md)**: PDFium のテキスト抽出パッチとビルド
- **[変更履歴](CHANGELOG.md)**: バージョンごとの変更

## 制限事項

- 韓国語・英語 OCR を標準搭載し、有効なテキスト層がないスキャンを認識します。pip でエンジン・言語データも導入し、オフラインで動作します。混在ページに対応し、ピクセル・スレッド・時間を制限します。
- True Human Reading の階層領域、見出し、列中心、区切り線、パネル境界、番号の接続を適用します。曖昧な配置や低品質スキャンは確認が必要です。
- `extract(..., isolated=True)` / `extract_isolated()` は PDF を開く段階から分離し、既定で 60 秒・512 MiB に制限します。OS の権限サンドボックスとは異なります。
- 既存テキストの編集には、テキスト編集対応の同梱エンジンが必要です。元の文言がメタデータ、しおり、注釈、構造ツリーに残る場合があるため、機密情報の墨消しには専用ツールを使用してください。フォーム入力、暗号化保存、メタデータ編集は未対応です。

設定と実測は [OCR・THR・分離ガイド](docs/ocr-and-isolation.md)を参照してください。

## 開発

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## ライセンス

[Apache-2.0](LICENSE)。同梱エンジン（PDFium、BSD-3-Clause）とその他の構成要素の告知は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) にあります。将来のバージョンでライセンスが変わる可能性はありますが、配布済みのバージョンで付与した権利を遡って取り消すことはありません（[詳細](docs/guide.ja.md#ライセンス)）。
