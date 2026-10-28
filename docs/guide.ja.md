# 利用ガイド

[← README](../README.ja.md) · [ベンチマーク](benchmarks.ja.md) · [한국어](guide.md) · [English](guide.en.md) · [简体中文](guide.zh-CN.md) · **日本語**

- [インストール](#インストール)
- [エクスポート結果](#エクスポート結果)
- [API](#api)
- [CLI](#cli)
- [並行性と workers](#並行性と-workers)
- [読み順](#読み順)
- [診断と警告](#診断と警告)
- [制限事項と処理上限](#制限事項と処理上限)
- [開発](#開発)
- [ライセンス](#ライセンス)

## インストール

CPython **3.10–3.15**。PyPI には未公開です。

**0.5.0** は次の1コマンドでインストールします。OCR エンジンと韓国語・英語データも含み、標準設定でオフライン認識できます。

```bash
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

自動インストール対応: Windows x64、Linux x86_64・aarch64（glibc 2.27 以上）、macOS 15 以上（Intel・Apple silicon）。OCR 依存のビルド済み wheel に基づきます。Windows ARM64・32ビット・古い OS は対象外です。以下の `0.3.4` ファイル名とタグは以前のリリースの例です。

### リリース wheel

[GitHub リリース](https://github.com/Aminoragit/sailing_pdf/releases)からプラットフォームに合う wheel を取得してインストールします（SHA-256 はリリースページにあります）。wheel はリポジトリに置きません。

| プラットフォーム | ファイル名に含まれるタグ |
| --- | --- |
| Windows x64 | `win_amd64` |
| Linux x86_64 · aarch64（glibc 2.17 以上） | `manylinux_…_x86_64` · `manylinux_…_aarch64` |
| macOS Apple シリコン · Intel | `macosx_…_arm64` · `macosx_…_x86_64` |

0.3.3 からはプラットフォームごとに wheel が 1 つ（`cp310-abi3`）で、CPython 3.10 以降のすべてのバージョンで動きます（3.10–3.15 で試験）。0.3.2 までは Python のバージョンごとに分かれています（`cp312-cp312` は 3.12 専用）。

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

### 必要な wheel だけ取得: `tools/install_wheel.py`

実行した Python のバージョン・OS・CPU（Linux は glibc、macOS は OS バージョンも）を読み取り、合う wheel を**1つだけ**取得してインストールします。標準ライブラリだけを使うので何も入っていない Python でもそのまま動き、取得したファイルは GitHub が示す SHA-256 と照合します。リポジトリは private なので、読み取り権限のあるトークンを環境変数 `GH_TOKEN` に入れます（トークンは表示せず、ダウンロードのリダイレクト先のストレージには送りません）。インストール先の Python（仮想環境の python など）で実行します。

```bash
python tools/install_wheel.py                          # 最新リリースから合う wheel を1つだけ取得してインストール
python tools/install_wheel.py --version 0.3.4 --download-only --dest wheels-cache
python tools/install_wheel.py --source wheels-cache    # オフライン: フォルダから合うものを1つ選んでインストール
python tools/install_wheel.py --show                   # この Python が必要とする条件（バージョン・OS・CPU）を表示
```

### ソースから

リポジトリを取得し、ルートで `python -m pip install .` を実行します。

### エンジン

現在の依存は `Pillow>=10.0` と `tesserocr==2.12.0` です。pip が Tesseract・Leptonica 入りの OCR wheel を導入し、sailing_pdf は韓国語・英語モデルを同梱します。実行ファイルの別途インストールやデータ取得は不要です。

- エンジンが入っていないインストール（ソースからのインストール、その他のプラットフォーム）には `pypdfium2`（>=5.0,<6）が依存として入り、その PDFium を代替エンジンとして使います。結果は同じで、テキストのみの抽出だけが遅くなります。
- 使用中のエンジンは `sailing_pdf.engine_info()`（バージョン、エンジン、内蔵エンジン・ネイティブコア・テキスト専用パーサーの有無）と結果の `engine_version` に表れ、`SAILING_PDF_ENGINE=bundled|pypdfium2` で選べます。
- C コンパイラがあればインストール時にレイアウト計算用の任意のネイティブコア（`sailing_pdf._native`）もビルドされ、なければ同じ結果の純 Python コードで動きます（`SAILING_PDF_PURE_PYTHON=1` で強制）。

エンジンのビルド、パッチ、エンジンを同梱する wheel は [pdfium/README.md](../pdfium/README.md) を参照してください。

## エクスポート結果

```python
result = sailing_pdf.extract("document.pdf", "output", workers=8)
```

```text
output/
  document.md          # 読み順のテキスト、表、相対画像リンク
  document.json        # ページ、ブロック、座標、表のセル、診断
  page-0001.png        # ページプレビュー（render_pages=False / --no-render で省略）
  image-<sha256>.jpg   # 埋め込み JPEG は元のバイトのまま
  image-<sha256>.png   # その他の埋め込み画像（extract_images=False / --no-images で省略）
```

- `output` は新規または空のディレクトリである必要があり（存在しない親ディレクトリは作成します）、既存ファイルは上書きしません。同じ画像は文書内で 1 回だけ保存します。
- パスのほか `bytes` やバイナリストリームも受け付けます: `sailing_pdf.open(data)`、`sailing_pdf.open(stream=data, filetype="pdf")`、`sailing_pdf.extract(data)`。
- `document_files=False` を渡すと `document.json`・`document.md` を書きません。返された結果を直接使い、画像ファイルだけが必要な場合（サービスへの組み込みなど）に使います。
- ブロックの順序は `dpi` に依存せず、`dpi` が変えるのはピクセル座標とページ画像のサイズだけです。
- `document.json` はページ単位で書き進めるため、JSON 全体をメモリに作りません（940 ページの文書で JSON 書き出しの最大メモリ 69 MiB → 1 MiB、出力はバイト単位で同じ）。上限を超えるとすぐに止め、書きかけのファイルを削除します。文字列を返す `to_json()` は文字列全体の分のメモリを使います。

## API

| API | 動作 |
| --- | --- |
| `open(source, *, password="", settings=None)` | パス・bytes・ストリームから読み取り専用 `Document` を開く、`with` 推奨 |
| `doc.metadata`、`doc.get_toc()`、`doc.name` | 文書情報、しおり、パス（メモリ入力では空文字列） |
| `page.get_text("text" / "markdown" / "dict" / "blocks" / "words")` | 表の重複を除いた読み順のテキストと構造 |
| `page.find_tables(strict=False)` | `TableList`（`Table` のタプル + `warnings`）: `rows` / `cells` / `content` / `markdown` / `bbox`。警告がなく空なら表のないページで、`strict=True` なら一部を抽出できなかったページで最初の警告を持つ `ValueError` を送出します |
| `page.get_pixmap(dpi=96)` | `Pixmap`: `save()` / `tobytes(output)` / `to_pil()` / `close()` |
| `page.extract(dpi=96)` | `PageResult` |
| `extract(source, output_dir=None, *, dpi=96, workers=1, tables=True, ...)` | `DocumentResult`: `text` / `markdown` / `pages` / `to_dict()` / `to_json()` |
| `analyze_pdf(source, settings=None, password="")` | テキストレイアウトのみ（`LayoutResult`） |

同じ `Page` オブジェクトで呼ぶメソッドはグリフ・行・表の計算を共有します。呼び出し順に関係なく結果は同じで、各ページで `words`・`text`・`find_tables()`・`markdown` を順に呼ぶと 9 件の文書で 0.3.3 の 0.38 倍の時間です。

表の `rows` と Markdown は結合セルを空の位置を含む長方形の行列で表し（結合セルの文字は先頭の位置に）、結合範囲は `Table.cells` と JSON の `blocks[].cells` の `row_span`・`column_span` にあります。

```python
for table in page.find_tables():
    for cell in table.cells:
        print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
```

### PyMuPDF 対応表

| PyMuPDF | sailing_pdf | 備考 |
| --- | --- | --- |
| `fitz.open(path)` / `fitz.open(stream=data, filetype="pdf")` | `sailing_pdf.open(path)` / `sailing_pdf.open(stream=data, filetype="pdf")` | 読み取り専用 |
| `len(doc)`、`doc.page_count`、`doc[i]`、`doc.load_page(i)` | 同じ | 負のインデックス対応 |
| `doc.metadata`、`doc.get_toc()` | 同じ | 同じキー名（`format`/`encryption`/`trapped` なし）、目次は `[level, title, page]` |
| `page.get_text()` | 同じ | **読み順に整列**、表の領域は表のテキストとして |
| `page.get_text("blocks")`、`page.get_text("words")` | 同じタプル形式 | 座標は表示ページ左上原点の point |
| `page.get_text("dict")` | `page.get_text("dict")` | **スキーマが異なる**（`PageResult`） |
| `page.find_tables().tables[i].extract()` | `page.find_tables()[i].rows` | `Table.cells`（結合セル）、`Table.markdown`、`Table.bbox` もあり |
| `page.get_pixmap(dpi=...)`、`pix.save()`、`pix.tobytes("png")` | 同じ | `save()` は上書きしない |
| `page.rect`、`page.rotation` | 同じ | `rect` は `Box(x0, y0, x1, y1)` |
| スキャン OCR | 標準搭載の韓国語・英語 OCR | [OCR/THR/分離ガイド](ocr-and-isolation.md) |
| 編集、注釈、フォーム、署名、他形式 | 非対応 | |

### 座標と番号

- `Page.number` は 0 始まり、`PageResult.number` は 1 始まりです。
- JSON の `schema_version` は `1` です（0.3.4 で表ブロックに `cells` を追加）。
- `blocks[].bbox` の `{x, y, w, h}` は**指定 DPI での表示ページ左上原点のピクセル**です。
- `blocks[].rect`、`page.rect`、`Table.bbox`、`TableCell.bbox`、`get_text("words"/"blocks")`、`LayoutResult`、`diagnostics.split_x` は**表示ページ左上原点の point** です（`pixel = point × dpi / 72`）。
- CropBox、`/Rotate`、Form XObject の変換を反映します。

## CLI

```bash
sailing-pdf document.pdf                         # Markdown を stdout へ
sailing-pdf document.pdf --format text           # プレーンテキスト
sailing-pdf document.pdf --format json           # 構造化 JSON
sailing-pdf document.pdf -o output --dpi 144     # Markdown + JSON + PNG/画像
sailing-pdf big.pdf -o output --workers 8        # 複数プロセスで処理
sailing-pdf big.pdf --format text --no-tables --workers 8   # 最速のテキストのみ
sailing-pdf protected.pdf --ask-password
```

- 自動化では `--password-stdin` で UTF-8 のパスワードを 1 行渡せます。パスワードはコマンドライン引数では受け取りません。
- 終了コードは成功 `0`、抽出失敗 `1`、使い方の誤り `2` です。
- 失敗時の stderr は `{"ok": false, "error": {"code": "..."}}` のみで、文書内容・パスワード・パスは含みません。エクスポート成功時の stdout は `{"ok": true, "pages": N}` です。

## 並行性と workers

- PDFium は文書が違ってもスレッドセーフではありません。sailing_pdf はすべての PDFium 呼び出しをプロセス全体のロックで直列化するため、スレッドプール（FastAPI など）から呼んでもクラッシュしませんが、スレッドで速くはなりません。スループットが必要なら `workers=N` を使ってください。
- ワーカーは multiprocessing ではなく通常の Python サブプロセスとして起動するので、`if __name__ == "__main__":` ガードは不要です。ページ数が少ない場合は起動コストを避けるため自動的に逐次処理します。
- 同じプロセスで pypdfium2 を直接呼ぶコードはこのロックの外にあります。
- `workers` が 2 以上のときは `Settings(worker_timeout=秒)` で worker プロセス全体の制限時間を設けられます（既定は制限なし）。超えると worker を止め、この呼び出しが作ったファイル（worker がすでに書いたものを含む）を削除して `TimeoutError("worker_timeout")` を送出します。実行中の中断（Ctrl+C）も同じように片付けます。
- worker が送る結果は合計で `max_json_bytes` を超えられず、超えると worker を止めて `output_limit_exceeded` を送出します。結果は JSON の半分ほどの大きさで渡るため、JSON の上限内の結果はすべて通ります。
- worker の結果は sailing_pdf の結果型だけに復元するため、worker 側のパーサーが乗っ取られても呼び出し側のプロセスでコードは実行されません。

## 読み順

- グリフごとの PDFium 座標から行・行片・段落を作り、段間の両側に繰り返し現れる行から 2 段組みを判定します。全幅の見出しや行でページを区間に分け、各区間を**左段の上から下、右段の上から下、その後に全幅の行**の順に読みます。段落は縦の間隔、番号付き見出し、文字サイズの変化（見出し、キャプション、脚注）で区切ります。
- 判定はページごとに独立しています。後ろのフォームや表のページが前の論文ページに影響しません。
- `/Rotate` ページも、画面上で文字が左から右へ読める場合は同様に処理します。縦書き、横倒し、右から左の文字が主なページは PDFium のコンテンツ順を保ちます。
- 横書きページ内の回転した文字（arXiv の余白スタンプ、グラフの縦軸タイトル、図の縦ラベル）は横の行に混ぜず、ページのテキストの後にまとまった段落として置きます。表のセル内にあればそのセルに入ります。1 文字ずつ回転して描かれていても基準線が水平な文字（一部ソフトの斜体など）は本文に残します。
- 3 段以上の本文ページ（IRS の説明書、統計報告書など）は `multi_column` と判定し、全幅見出しの下の区間ごとに左の段から読みます。短いセルが並ぶ表のページは行順を保ちます。
- 入力済みのフォーム値とテキスト注釈はその場所で読みます（例: "Applicant name: Jane Q Example"）。PDFium による注釈の平坦化は同じファイルを開いた 2 つ目のコピーで行い、元のページの文字が 1 つでも失われる場合は使いません。元のファイルは変わりません。
- 罫線のある表は PDFium のベクターパスから、罫線のない表は短いセルが 3 行 3 列以上そろっている場合にだけ検出します。罫線のセルがあるページでは、その上・下・間の帯で罫線のない表を探し、縦の罫線が中を通る候補（図の枠）や格子の 40% 未満しか埋まらない候補（散らばったラベル、短く切れた文章）は表とみなしません。表の領域は本文から除き、表と画像は段組みの順序を崩さずに挿入します。スライドの枠や 1 セルの囲みは表とみなしません。

## 診断と警告

診断 `kind`: `two_column`、`single_column`、`blank`、`multi_column`、`unsupported_layout`、`unsupported_rotation`、`unsupported_text_direction`、`unreadable`。

警告: `no_text_layer`、`low_column_confidence`、`more_than_two_columns`、`rotation_not_supported`、`text_direction_not_supported`、`rotated_tables_not_extracted`、`text_direction_tables_not_extracted`、`partially_clipped_table_not_extracted`、`table_detection_failed`、`vector_graphics_too_complex_for_tables`、`text_too_complex_for_tables`、`table_only_page`、`page_load_failed`、`page_not_rendered`、`image_skipped_pixel_limit`、`image_extraction_failed`。

## 制限事項と処理上限

- PDFium が開けない破損ファイルは `pdf_open_failed` で失敗します。pdf.js 回帰コーパス 678 件中 8 件が該当し、PyMuPDF が内容を復元できるのはそのうち 1 件（Brotli 圧縮、PDF 2.0 の新フィルター）です。
- 標準搭載の韓国語・英語 OCR と THR で、テキスト層のないスキャンや混在ページを読みます。pip にエンジンと言語データを含み、実行時のモデル取得は行いません（[設定](ocr-and-isolation.md)）。
- 領域ごとの列変更、重なった OCR ボックス、パネル、番号片を処理します。曖昧な自由配置と低品質スキャンは確認が必要です。
- 表の 1 行目を Markdown のヘッダーにします。本当に空のセルは文字が "" のセルで、どのセルも覆わない位置（L 字形の表の空いた角など）にはセルがありません。描かれた罫線が重なるとセルも重なることがあります。CropBox で切れた表は除外して警告します。
- SMask 付きの JPEG は元のバイトのまま書き出すため透明度が失われます（PyMuPDF の `extract_image()` と同じ動作）。

### 既定の上限

| 項目 | 既定値 |
| --- | --- |
| PDF サイズ · ページ数 | 1 GiB · 10,000 ページ |
| 1 ページの文字数 | 40 万 |
| ページ PNG · デコード画像 | それぞれ 4,000 万ピクセル |
| エクスポート累計 | 100 億ピクセル · 10 万画像 |
| 本文 + Markdown 累計 | 6,400 万文字 |
| JSON | 256 MiB |
| DPI | 36–300 |

- 文書全体の上限を超えると切り捨てずに失敗します。1 ページや 1 画像の問題（読み込めない、レンダリングやデコードの上限を超える、描画できる領域がない）はその項目だけを飛ばし、ページの警告で知らせます。
- 表の検出はページごとにパスの線分 25 万本、罫線の交点 10 万個、段階ごと（交点の検査・セルの探索・文字の割り当て）400 万ステップまでです。超えるとそのページの罫線表は探さず、`vector_graphics_too_complex_for_tables`（罫線のない表は `text_too_complex_for_tables`）を警告し、文字は本文に残ります。数 KB の細かい格子 1 ページが数十秒・数 GB を使わないための上限で、実際の文書が必要とする量の 8 倍以上あります。

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

信頼できない PDF には `extract(..., isolated=True)` / `extract_isolated()` を使用してください。PDF を開く段階から分離し、既定で 60 秒・512 MiB を制限して子プロセスツリーを終了します。OS 権限サンドボックスとは異なります（[詳細](ocr-and-isolation.md)）。

## 開発

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # 任意: ネイティブコア（エンジンバイナリがあれば一緒に配置）
python -m pytest
SAILING_PDF_ENGINE=pypdfium2 python -m pytest   # 代替エンジンの経路
python benchmarks/reading_order.py
python benchmarks/tables.py                  # 表の検出・構造・セルの採点（--labels フォルダ: 自分の文書）
python benchmarks/conservation.py your.pdf   # 文字の欠落・重複を検査
python tools/vendor_pdfium.py   # エンジンのバインディングを再生成（pypdfium2 5.14.0 ベース）
```

- テストは合成 PDF だけを使います。韓国語テストは Windows では Malgun Gothic を自動で使い、他の OS では `SAILING_PDF_TEST_FONT` を指定します（未指定ならそのテストだけスキップ）。
- `tests/test_native.py` はネイティブコアと純 Python の結果が同一であることを確認します。
- テストは上のコマンドでローカル実行します。GitHub Actions は手動実行のみで、push・PR・定期実行では起動しません。各環境のエンジン・wheel が必要なときに `release.yml` を実行し、`v*` タグを指定して手動実行するとリリースに添付します。

## ライセンス

**sailing_pdf 独自のソースコードは Apache License 2.0 で配布しています**（Copyright 2026 Aminoragit）。全文は [LICENSE](../LICENSE)、出典は [NOTICE](../NOTICE)、サードパーティ構成要素は [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) を参照してください。法的助言ではないため、配布形態ごとの義務はご自身で確認してください。

**将来のバージョンでは独自コードのライセンスが変わる可能性があります。** 変更は該当バージョンで明示し、Apache-2.0 で配布済みのバージョンで付与した権利を遡って取り消すものではありません。変更できる範囲は、著作権者が再ライセンスする権利を持つコードに限られます。外部からの貢献とサードパーティの依存は、それぞれの権利とライセンスに従います。

| コンポーネント | 役割 | ライセンス |
| --- | --- | --- |
| sailing_pdf（内部 paper_columnfix、tables を含む） | API、レイアウト、表検出 | Apache-2.0 |
| sailing エンジン: [PDFium](https://pdfium.googlesource.com/pdfium/) + [テキスト抽出パッチ](../pdfium/README.md) | 同梱 PDF エンジン（`sailing_pdf/_pdfium`、リリース wheel） | BSD-3-Clause およびビルドに含まれるサードパーティ条項（`sailing_pdf/_pdfium/licenses/pdfium`） |
| エンジンのバインディングとヘルパー（[pypdfium2](https://github.com/pypdfium2-team/pypdfium2) から取り込み、パッケージ名のみ変更） | `sailing_pdf/_pdfium` | Apache-2.0 OR BSD-3-Clause（`sailing_pdf/_pdfium/licenses/pypdfium2`） |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 同梱エンジンがないインストールの代替エンジン | Apache-2.0 OR BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | 画像バッファとエンコード | MIT-CMU（HPND 系） |

表検出は pdfplumber（MIT）が文書化した手法を PDFium 上で再実装したもので、pdfplumber は依存ではありません（告知は THIRD_PARTY_NOTICES.md）。バイナリ、wheel、実行ファイル、コンテナで再配布する場合は、LICENSE/NOTICE と `sailing_pdf/_pdfium/licenses` のエンジン告知を保持してください。[pypdfium2 のライセンス案内](https://github.com/pypdfium2-team/pypdfium2#licensing)
