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

Python 3.10 以上が必要です。GitHub `main` の 0.4.1 をインストールします。

```bash
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

ソース版は Pillow・pypdfium2 を使い、コンパイラがあれば C コアもビルドします。既存の [wheel](https://github.com/Aminoragit/sailing_pdf/releases) と[インストール案内](docs/guide.ja.md#インストール)も参照できます。OCR には Tesseract 実行ファイルと言語データが別途必要です。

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
| `page.find_tables()`, `page.get_pixmap(dpi=...)` | 表・セルとページ画像 |
| `doc.metadata`, `doc.get_toc()` | メタデータと目次 |
| `result.to_dict()`, `result.to_json()` | 結果のシリアライズ |
| `block.reading_order`, `.reading_zone_path`, `.rect` | 読み順・領域パス・座標 |

## True Human Reading の例

実際の公開業務 PDF を使います。左は小さい韓国語・脚注・点線表を含む KRIHS 報告書の native 読み順（PDF 7ページの1ページ、**0.021秒**）、右は IRS W-9 の実際の OCR・THR 出力順（PDF 2ページの1ページ、**5.301秒**）です。番号は連続する出力ブロックをまとめたもので、人の視線計測ではありません。

| 韓国語報告書の実際の読み順 | W-9 の実際の OCR・THR 読み順 |
| --- | --- |
| <a href="docs/assets/real/korean-order-path.png"><img src="docs/assets/real/korean-order-path.png" width="420" alt="韓国語の左列と脚注を読み終えてから右列と表へ移動"></a> | <a href="docs/assets/real/w9-thr-path.png"><img src="docs/assets/real/w9-thr-path.png" width="420" alt="W-9 の左列を完了して右列へ移動する OCR・THR 出力順"></a> |

[韓国語本文・部分画像と出力](README.md#실제-pdf-부분-이미지와-추출-결과) · [韓国語 OCR・THR 図](docs/assets/real/korean-thr-path.png) · [生の結果と座標](docs/assets/real/results.json) · [出典・再現](docs/real-document-examples.md)。

0.4.1 は韓国語の表5個で欠けていた外側の30セルを復元し、全5表の行列が参照と一致しました。画像から `2,338` と最初の `(Random Sampling)` を復元し、OCR の表全体を次の見出しより先に出力します。W-9 の TIN 説明に隣の入力欄ラベルが割り込む問題も修正しました。一部の韓国語ラベルと劣化したタイプ文字の誤認識は残ります。[修正前後と制限](docs/real-document-fixes.md)。

| 文書・方式 | 実際に処理した範囲 | 合計秒 | 処理1ページ平均秒 |
| --- | --- | ---: | ---: |
| KRIHS 韓国語報告書・既定 | **全13ページ** | **1.203** | **0.093** |
| IRS W-9・既定 | **全6ページ** | **0.092** | **0.015** |
| NBSIR 73-218・既存 OCR 層を含む既定 | **全46ページ** | **3.168** | **0.069** |
| KRIHS・強制 OCR/THR | **7ページ目だけ** | **2.672** | **2.672** |
| W-9・強制 OCR/THR | **2ページ目だけ** | **5.301** | **5.301** |
| NBSIR 73-218・強制 OCR/THR | **7ページ目だけ** | **1.519** | **1.519** |

2026-10-28、Windows x64・Python 3.15・Tesseract 5.4.0、各3回の中央値。PDF を開いて抽出する時間に、OCR 内部レンダリング・起動・補正・読み順処理を含みます。import・ダウンロード・README画像の生成は除外。文書全体の完全一致を意味しません。[測定条件](docs/real-document-examples.md)。

## ドキュメント

- **[利用ガイド](docs/guide.ja.md)**: インストールの選択肢、API と座標系、CLI、並行性、診断コード、処理上限
- **[ベンチマーク](docs/benchmarks.ja.md)**: 速度・精度の計測方法と文書ごとの結果
- **[sailing エンジン](pdfium/README.md)**: PDFium のテキスト抽出パッチとビルド
- **[変更履歴](CHANGELOG.md)**: バージョンごとの変更

## 制限事項

- 任意のローカル Tesseract OCR で、有効なテキスト層がないスキャンを認識します。長い見出しとスキャン本文が混在するページにも対応し、ピクセル・スレッド・時間を制限します。エンジンがない場合は `ocr_unavailable` を返します。
- True Human Reading の階層領域、見出し、列中心、区切り線、パネル境界、番号の接続を適用します。曖昧な配置や低品質スキャンは確認が必要です。
- `extract(..., isolated=True)` / `extract_isolated()` は PDF を開く段階から分離し、既定で 60 秒・512 MiB に制限します。OS の権限サンドボックスとは異なります。

設定と実測は [OCR・THR・分離ガイド](docs/ocr-and-isolation.md)を参照してください。

## 開発

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## ライセンス

[Apache-2.0](LICENSE)。同梱エンジン（PDFium、BSD-3-Clause）とその他の構成要素の告知は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) にあります。将来のバージョンでライセンスが変わる可能性はありますが、配布済みのバージョンで付与した権利を遡って取り消すことはありません（[詳細](docs/guide.ja.md#ライセンス)）。
