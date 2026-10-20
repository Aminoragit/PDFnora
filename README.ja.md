# sailing_pdf

[한국어（デフォルト）](README.md) · [English](README.en.md) · [简体中文](README.zh-CN.md) · **日本語**

sailing_pdf は、PDF からテキスト・表・画像を**読み順どおりに**抽出する高速なローカルライブラリです。2 段組の論文や回転ページの読み順をページごとに補正し、罫線表をセル単位で復元し、ページをレンダリングします。テキスト抽出向けに改良した**独自の PDF エンジン**（PDFium ベースの sailing エンジン）と C のレイアウトコアを同梱し、コードは Apache-2.0 です。

- **高速**: 実文書 9 件の合計で、テキストのみの抽出は PyMuPDF `get_text()` の **0.56 倍**の時間（約 1.8 倍高速）、表を含む抽出は PyMuPDF の `get_text()` + `find_tables()` より **10.7 倍**（`workers=8` で 23 倍）、ページ PNG と画像のエクスポートは **3.7 倍**（10.5 倍）速いです。[性能](#性能)
- **座標に基づく読み順**: コンテンツストリームの順序ではなくグリフ座標で段組みを判定します。描画順をシャッフルした合成ページで 1.00（PyMuPDF 0.23、`sort=True` 0.55）。2 段だけでなく 3 段以上の本文、`/Rotate` ページ、入力済みのフォーム値もその場所で読みます。[精度](#精度)
- **堅牢**: 678 件の pdf.js 回帰コーパスでクラッシュ・ハングは 0 件。壊れた xref も PDFium が修復した結果どおりに処理し、読み込めないページや巨大な画像 1 枚は警告付きでその項目だけを飛ばし、スレッドから呼んでもプロセスが落ちず（PDFium 呼び出しを直列化）、文書全体の上限を超えると切り捨てずに失敗し、失敗したエクスポートはその呼び出しが作成したファイルだけを削除します。
- **寛容なライセンス**: Apache-2.0 です。同梱エンジン（PDFium）とそのバインディングは BSD-3-Clause・Apache-2.0 系で、告知文も同梱します。PyMuPDF（AGPL-3.0 または商用ライセンス）と異なり、商用製品にもそのまま使えます。法的助言ではありません。再配布時の義務は[ライセンス](#ライセンス)を参照してください。
- **ローカルのみ**: ネットワーク・外部 API・LLM を呼び出さず、エラーメッセージに文書内容・パス・パスワードを含めません。

`open()` / `get_text()` / `get_pixmap()` といった馴染みのあるインターフェースを提供しますが、**PyMuPDF の完全な代替ではありません**（編集・注釈・OCR は非対応）。[PyMuPDF からの移行](#pymupdf-からの移行)

## インストール

Python **3.10 以上**。PyPI には未公開です。

**リリース wheel（推奨）**: [GitHub リリース](https://github.com/Aminoragit/sailing_pdf/releases)からプラットフォームに合う wheel を取得してインストールします（SHA-256 はリリースページにあります）。ファイル名で選びます。たとえば Windows x64 は `win_amd64`、Linux x86_64 は `manylinux_…_x86_64`、Apple シリコンの Mac は `macosx_…_arm64` を含むファイルです。0.3.3 からはプラットフォームごとに wheel が 1 つ（`cp310-abi3`）で、CPython 3.10 以降のすべてのバージョンで動きます。0.3.2 までは Python のバージョンごとに分かれています（`cp312-cp312` は 3.12 専用）。wheel はリポジトリに置きません。

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

**必要な wheel だけ取得**: `tools/install_wheel.py` は実行した Python のバージョン・OS・CPU（Linux は glibc、macOS は OS バージョンも）を読み取り、合う wheel を**1つだけ**取得してインストールします。標準ライブラリだけを使うので何も入っていない Python でもそのまま動き、取得したファイルは GitHub が示す SHA-256 と照合します。リポジトリは private なので、読み取り権限のあるトークンを環境変数 `GH_TOKEN` に入れます（トークンは表示せず、ダウンロードのリダイレクト先のストレージには送りません）。インストール先の Python（仮想環境の python など）で実行します。

```bash
python tools/install_wheel.py                          # 最新リリースから合う wheel を1つだけ取得してインストール
python tools/install_wheel.py --version 0.3.4 --download-only --dest wheels-cache
python tools/install_wheel.py --source wheels-cache    # オフライン: フォルダから合うものを1つ選んでインストール
python tools/install_wheel.py --show                   # この Python が必要とする条件（バージョン・OS・CPU）を表示
```

以前のコミットには 0.3.1 の wheel（約 112MB）が含まれています。履歴のファイルを取得せずに軽く clone するには `git clone --filter=blob:none https://github.com/Aminoragit/sailing_pdf.git` を使います。

**ソースから**: リポジトリを取得し、ルートで `python -m pip install .` を実行します（下のエンジンの説明を参照）。

**エンジン**: リリース wheel（Windows x64、Linux x86_64・aarch64（glibc 2.17 以上）、macOS arm64・x86_64／CPython 3.10 以上、3.10–3.15 で試験）には sailing エンジンとネイティブコアが入っており、依存は `Pillow>=10.0` だけです。エンジンが入っていないインストール（ソースからのインストール、その他のプラットフォーム）には `pypdfium2`（>=5.0,<6）が依存として入り、その PDFium を代替エンジンとして使います。結果は同じで、テキストのみの抽出だけが遅くなります。使用中のエンジンは `sailing_pdf.engine_info()`（バージョン、エンジン、内蔵エンジン・ネイティブコア・テキスト専用パーサーの有無）と結果の `engine_version` に表れ、`SAILING_PDF_ENGINE=bundled|pypdfium2` で選べます。C コンパイラがあればインストール時にレイアウト計算用の任意のネイティブコア（`sailing_pdf._native`）もビルドされ、なければ同じ結果の純 Python コードで動きます（`SAILING_PDF_PURE_PYTHON=1` で強制）。

## クイックスタート

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    print(doc.page_count, doc.metadata.get("title"))
    page = doc[0]                      # 0 始まり
    print(page.get_text())             # 読み順に並べたテキスト
    print(page.get_text("markdown"))   # 表は Markdown の表として
    words = page.get_text("words")     # (x0, y0, x1, y1, 単語, ブロック, 行, 単語番号)
    tables = page.find_tables()        # 一部を抽出できなかったページは tables.warnings に理由
    for table in tables:
        print(table.rows)              # 結合セルの文字は先頭の位置に、覆われた位置は ""
        for cell in table.cells:       # 結合セルは row_span・column_span で
            print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
    with page.get_pixmap(dpi=144) as pixmap:
        pixmap.save("page.png")        # 拡張子で形式を決定、既存ファイルは上書きしない
```

文書全体をメモリ上で抽出するか、ディレクトリへ書き出します。

```python
result = sailing_pdf.extract("document.pdf")              # テキストと表、ファイルは作らない
print(result.markdown)

result = sailing_pdf.extract("document.pdf", "output", workers=8)   # 大きな文書を並列処理
```

```text
output/
  document.md          # 読み順のテキスト、表、相対画像リンク
  document.json        # ページ、ブロック、座標、表のセル、診断
  page-0001.png        # ページプレビュー（render_pages=False / --no-render で省略）
  image-<sha256>.jpg   # 埋め込み JPEG は元のバイトのまま
  image-<sha256>.png   # その他の埋め込み画像（extract_images=False / --no-images で省略）
```

`output` は新規または空のディレクトリである必要があり（存在しない親ディレクトリは作成します）、既存ファイルは上書きしません。同じ画像は文書内で 1 回だけ保存します。パスのほか `bytes` やバイナリストリームも受け付けます: `sailing_pdf.open(data)`、`sailing_pdf.open(stream=data, filetype="pdf")`、`sailing_pdf.extract(data)`。

`document_files=False` を渡すと `document.json`・`document.md` を書きません。返された結果を直接使い、画像ファイルだけが必要な場合（サービスへの組み込みなど）に使います。ブロックの順序は `dpi` に依存せず、`dpi` が変えるのはピクセル座標とページ画像のサイズだけです。

## PyMuPDF からの移行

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
| 編集、注釈、フォーム、署名、OCR、他形式 | 非対応 | |

## 性能

異なる実際の公共文書 9 件（非公開、9–940 ページ）で計測した秒数です。環境: Windows 11、Python 3.15、16 論理コア、sailing エンジン（PDFium 156.0.8076.0 ベース）、PyMuPDF 1.28.2。他の作業と共有している PC のため数値にはノイズがあり、文書ごとに両エンジンを続けて計測し、import 時間は除いています。

- **+表**: PyMuPDF `get_text("blocks")` + `find_tables()` / sailing_pdf `extract()`（経過時間）
- **エクスポート**: 上記に加え 96 DPI のページ PNG と埋め込み画像をファイルに保存 / sailing_pdf `extract(output_dir)`
- **×8**: `workers=8`

| 文書 | +表 PyMuPDF | +表 sailing | +表 sailing ×8 | エクスポート PyMuPDF | エクスポート sailing | エクスポート sailing ×8 |
|---|---:|---:|---:|---:|---:|---:|
| 940 ページ、全ページ `/Rotate` | 34.98 | 3.00 | **1.08** | 92.79 | 47.07 | **14.36** |
| 651 ページ、点線罫線が多い | 100.13 | 7.96 | **2.40** | 122.42 | 16.57 | **5.08** |
| 213 ページ | 4.23 | **0.59** | 0.60 | 8.15 | 1.66 | **1.06** |
| 87 ページ、2 段・表 | 40.87 | 3.56 | **1.30** | 42.91 | 5.65 | **1.68** |
| 29 ページ、ベクターが多い | 9.83 | 1.89 | **1.82** | 11.48 | 3.14 | **1.31** |
| 22 ページ、HWP | 6.34 | 0.97 | **0.94** | 7.11 | 1.65 | **0.88** |
| 19 ページ | 0.40 | 0.15 | **0.13** | 1.62 | **1.00** | 1.33 |
| 17 ページ、スライド | 0.51 | **0.20** | 0.22 | 1.54 | 1.52 | **1.03** |
| 9 ページ | 0.18 | 0.10 | **0.05** | 0.80 | **0.77** | 0.78 |
| **合計** | **197.5** | **18.4** | **8.5** | **288.8** | **79.0** | **27.5** |

- 合計で、表を含む抽出は **10.7 倍**（`workers=8` で **23.1 倍**）、エクスポートは **3.7 倍**（**10.5 倍**）高速です。ベクター罫線が多いほど差が大きく、エクスポート時間の大半は PNG エンコードです。
- 120 秒の上限を超えていた 29 ページの文書は、表を含めて 1.9 秒、エクスポート 3.1 秒（`workers=8` で 1.3 秒）です（PyMuPDF は 9.8 秒 / 11.5 秒）。

### テキストのみの抽出

単一プロセス・単一ワーカーで PyMuPDF `get_text()` と sailing_pdf `analyze_pdf()`（読み順解析を含む）を比べた CPU 秒です。文書ごとに新しいプロセスで交互に 5 回ずつ計測し、最速値を示します。

| 文書 | PyMuPDF | 純 Python（pypdfium2 エンジン） | ネイティブコア（pypdfium2 エンジン） | **sailing_pdf（同梱エンジン）** |
|---|---:|---:|---:|---:|
| 940 ページ、全ページ `/Rotate` | 1.03 | 4.34 | 1.78 | **0.86** |
| 651 ページ、点線罫線が多い | 2.83 | 6.34 | 3.50 | **1.30** |
| 213 ページ | 0.27 | 0.69 | 0.39 | **0.14** |
| 87 ページ、2 段・表 | 0.33 | 0.78 | 0.42 | **0.23** |
| 29 ページ、ベクターが多い | 0.30 | 0.47 | 0.33 | **0.12** |
| 22 ページ、HWP | 0.17 | 0.23 | 0.19 | **0.08** |
| 19 ページ | 0.06 | 0.09 | 0.06 | **0.03** |
| 17 ページ、スライド | 0.06 | 0.08 | 0.05 | **0.02** |
| 9 ページ | **0.02** | 0.03 | **0.02** | **0.02** |
| **合計** | **5.06** | **13.06** | **6.73** | **2.80** |

- **sailing_pdf（同梱エンジン）**: 合計 **0.55 倍**（実行ごとの中央値 0.56 倍）で、9 件すべてで **PyMuPDF と同等以上の速さ**です。940 ページの文書は 0.86 秒対 1.03 秒、651 ページの文書は 1.30 秒対 2.83 秒です。テキストだけが必要な呼び出しでは、同梱エンジンがパス・色・画像データを飛ばすテキスト専用パースを使います（[pdfium/](pdfium/README.md) 参照）。
- **pypdfium2 エンジン**（同梱エンジンがないインストール）: ネイティブコアで PyMuPDF の 1.3 倍、純 Python（`SAILING_PDF_PURE_PYTHON=1` またはコンパイラなし）で 2.6 倍の時間で、結果は同梱エンジンとバイト単位で同一です。
- エンジンだけを比べると（ページの読み込みとテキストページの構築、C++）、標準の PDFium は PyMuPDF 全体の 1.14 倍、同梱エンジンは 0.40 倍です（メモリ入力、中央値）。小さな文書では差は 0.1 秒前後です。

再現: `python benchmarks/speed.py file.pdf --workers 8`（PyMuPDF がインストールされていれば一緒に計測し、所要時間だけを出力します）。

## 精度

- **読み順**: `python benchmarks/reading_order.py` は正解順が分かっている合成ページ（2 段、全幅見出し、狭い段間、3 段、1 段）を 2 通りに描画して採点します（LCS 比）。段ごとに描画した場合は PyMuPDF `get_text()` 0.997、sailing_pdf 1.000、描画順をシャッフルした場合は PyMuPDF `get_text()` 0.230、`get_text(sort=True)` 0.549、sailing_pdf 1.000 です。合成ページなので、すべての実文書での精度を保証するものではありません。
- **表**: 異なる実文書 9 件（1,987 ページ）で、pdfplumber 0.11.9 が見つけた 461 個の表のうち 458 個を同じ領域（IoU 0.9 以上）で見つけ、そのうち 456 個が同じ行列構造で、セルのテキストは 98.9% が一致します。同じ基準で PyMuPDF `find_tables()` は 383 個・335 個・93.4% で、pdfplumber にない表を 553 個多く出します（sailing_pdf は 2 個）。残る差の大半は、重なったセルで pdfplumber が同じ文字を複数のセルに繰り返す場合（sailing_pdf は 1 つのセルにだけ入れる）と、sailing_pdf が意図的に捨てる私用領域（PUA）の記号グリフです。
- **表の構造**: `python benchmarks/tables.py` は、正解が分かっている合成の表（罫線の格子、結合セル・空セル、2 段の見出し、罫線のない表、1 ページ内の罫線あり・なしの表）と表のないページ（2 段の本文、罫線の表の横の図・散らばったラベル）で、検出（適合率・再現率）、構造（結合まで同じ格子）、セル（位置・結合・文字）を別々に採点します。0.3.4 は 8 個の表すべてで 1.0、同じ基準で 0.3.3 は再現率 0.875、構造 0.5、セル 0.72 です。見逃した表は平均から除かず失敗として数えます。自分でラベル付けした文書は `--labels フォルダ` で文書の系統・分割（開発/試験）ごとに採点します（形式はスクリプトの説明を参照）。合成ページなので実文書全般の精度を保証するものではありません。
- **グリフの保存**: 上記コーパスと公開文書 9 件（arXiv 論文、IRS のフォームと説明書、米国勢調査局の報告書、Apple の 10-K など）を合わせた 18 件で、レイアウト解析を通る 2,343 ページすべてが表を含めて「PDFium のグリフ = 本文 + 表のセル」を満たします（欠落・重複なし）。残るページは文字方向の判定により PDFium のコンテンツ順を使います。PUA のアイコングリフは意図的に除外します。`python benchmarks/conservation.py file.pdf` で手元のファイルを確認できます。
- **堅牢性**: mozilla/pdf.js のテストコーパス（2MB 未満の 678 件: 壊れた xref、Type3 フォント、回転、アラビア語、フォーム、注釈など）でクラッシュ・ハングは 0 件、成功は 665 件で PDFium の元の経路と同じです。テキストのあるすべてのファイルで PDFium の元テキストの 90% 以上を出し、フォームや注釈のある 58 件では 3,202 文字多く読み取ります。

PyMuPDF と文字数を単純比較すると誤解を招くことがあります。HWP 文書で影の効果として 19 回わずかにずらして重ね描きされた見出しを、PyMuPDF は 19 回、PDFium は見えている 1 回だけ抽出します。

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

自動化では `--password-stdin` で UTF-8 のパスワードを 1 行渡せます。パスワードはコマンドライン引数では受け取りません。終了コードは成功 `0`、抽出失敗 `1`、使い方の誤り `2` です。失敗時の stderr は `{"ok": false, "error": {"code": "..."}}` のみで、文書内容・パスワード・パスは含みません。エクスポート成功時の stdout は `{"ok": true, "pages": N}` です。

## API と座標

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

`Page.number` は 0 始まり、`PageResult.number` は 1 始まりです。JSON の `schema_version` は `1` です（0.3.4 で表ブロックに `cells` を追加）。`blocks[].bbox` の `{x, y, w, h}` は**指定 DPI での表示ページ左上原点のピクセル**、`blocks[].rect`、`page.rect`、`Table.bbox`、`TableCell.bbox`、`get_text("words"/"blocks")`、`LayoutResult`、`diagnostics.split_x` は**表示ページ左上原点の point** です（`pixel = point × dpi / 72`）。CropBox、`/Rotate`、Form XObject の変換を反映します。

**並行性**: PDFium は文書が違ってもスレッドセーフではありません。sailing_pdf はすべての PDFium 呼び出しをプロセス全体のロックで直列化するため、スレッドプール（FastAPI など）から呼んでもクラッシュしませんが、スレッドで速くはなりません。スループットが必要なら `workers=N` を使ってください。ワーカーは multiprocessing ではなく通常の Python サブプロセスとして起動するので、`if __name__ == "__main__":` ガードは不要です。ページ数が少ない場合は起動コストを避けるため自動的に逐次処理します。同じプロセスで pypdfium2 を直接呼ぶコードはこのロックの外にあります。

## 読み順と診断

- グリフごとの PDFium 座標から行・行片・段落を作り、段間の両側に繰り返し現れる行から 2 段組みを判定します。全幅の見出しや行でページを区間に分け、各区間を**左段の上から下、右段の上から下、その後に全幅の行**の順に読みます。段落は縦の間隔、番号付き見出し、文字サイズの変化（見出し、キャプション、脚注）で区切ります。
- 判定はページごとに独立しています。後ろのフォームや表のページが前の論文ページに影響しません。
- `/Rotate` ページも、画面上で文字が左から右へ読める場合は同様に処理します。縦書き、横倒し、右から左の文字が主なページは PDFium のコンテンツ順を保ちます。
- 横書きページ内の回転した文字（arXiv の余白スタンプ、グラフの縦軸タイトル、図の縦ラベル）は横の行に混ぜず、ページのテキストの後にまとまった段落として置きます。表のセル内にあればそのセルに入ります。1 文字ずつ回転して描かれていても基準線が水平な文字（一部ソフトの斜体など）は本文に残します。
- 3 段以上の本文ページ（IRS の説明書、統計報告書など）は `multi_column` と判定し、全幅見出しの下の区間ごとに左の段から読みます。短いセルが並ぶ表のページは行順を保ちます。
- 入力済みのフォーム値とテキスト注釈はその場所で読みます（例: "Applicant name: Jane Q Example"）。PDFium による注釈の平坦化は同じファイルを開いた 2 つ目のコピーで行い、元のページの文字が 1 つでも失われる場合は使いません。元のファイルは変わりません。
- 罫線のある表は PDFium のベクターパスから、罫線のない表は短いセルが 3 行 3 列以上そろっている場合にだけ検出します。罫線のセルがあるページでは、その上・下・間の帯で罫線のない表を探し、縦の罫線が中を通る候補（図の枠）や格子の 40% 未満しか埋まらない候補（散らばったラベル、短く切れた文章）は表とみなしません。表の領域は本文から除き、表と画像は段組みの順序を崩さずに挿入します。スライドの枠や 1 セルの囲みは表とみなしません。

診断 `kind`: `two_column`、`single_column`、`blank`、`multi_column`、`unsupported_layout`、`unsupported_rotation`、`unsupported_text_direction`、`unreadable`。
警告: `no_text_layer`、`low_column_confidence`、`more_than_two_columns`、`rotation_not_supported`、`text_direction_not_supported`、`rotated_tables_not_extracted`、`text_direction_tables_not_extracted`、`partially_clipped_table_not_extracted`、`table_detection_failed`、`vector_graphics_too_complex_for_tables`、`text_too_complex_for_tables`、`table_only_page`、`page_load_failed`、`page_not_rendered`、`image_skipped_pixel_limit`、`image_extraction_failed`。

## 制限事項と処理上限

- PDFium が開けない破損ファイルは `pdf_open_failed` で失敗します。pdf.js 回帰コーパス 678 件中 8 件が該当し、PyMuPDF が内容を復元できるのはそのうち 1 件（Brotli 圧縮、PDF 2.0 の新フィルター）です。
- **OCR はありません。** テキスト層のないスキャンページはレンダリングできますが、本文は空で `no_text_layer` を返します。
- グラフのラベルが混在する多段ページ、重なったテキスト、不規則な雑誌レイアウト、段をまたぐ図表の複雑な配置では読み順を保証しません。
- 表の 1 行目を Markdown のヘッダーにします。`rows` と Markdown は結合セルを空の位置を含む長方形の行列で表し、結合範囲は `Table.cells` と JSON の `blocks[].cells`（`row_span`・`column_span`）にあります。本当に空のセルは文字が "" のセルで、どのセルも覆わない位置（L 字形の表の空いた角など）にはセルがありません。描かれた罫線が重なるとセルも重なることがあります。CropBox で切れた表は除外して警告します。
- SMask 付きの JPEG は元のバイトのまま書き出すため透明度が失われます（PyMuPDF の `extract_image()` と同じ動作）。
- 既定の上限: PDF 1 GiB、10,000 ページ、1 ページ 40 万文字、ページ PNG・デコード画像それぞれ 4,000 万ピクセル、エクスポート累計 100 億ピクセル・10 万画像、本文+Markdown 累計 6,400 万文字、JSON 256 MiB、DPI 36–300。文書全体の上限を超えると切り捨てずに失敗します。1 ページや 1 画像の問題（読み込めない、レンダリングやデコードの上限を超える、描画できる領域がない）はその項目だけを飛ばし、ページの警告で知らせます。
- 表の検出はページごとにパスの線分 25 万本、罫線の交点 10 万個、段階ごと（交点の検査・セルの探索・文字の割り当て）400 万ステップまでです。超えるとそのページの罫線表は探さず、`vector_graphics_too_complex_for_tables`（罫線のない表は `text_too_complex_for_tables`）を警告し、文字は本文に残ります。数 KB の細かい格子 1 ページが数十秒・数 GB を使わないための上限で、実際の文書が必要とする量の 8 倍以上あります。

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

`workers` が 2 以上のときは `Settings(worker_timeout=秒)` で worker プロセス全体の制限時間を設けられます（既定は制限なし）。超えると worker を止め、この呼び出しが作ったファイル（worker がすでに書いたものを含む）を削除して `TimeoutError("worker_timeout")` を送出します。実行中の中断（Ctrl+C）も同じように片付けます。worker が送る結果は合計で `max_json_bytes` を超えられず、超えると worker を止めて `output_limit_exceeded` を送出します。結果は JSON の半分ほどの大きさで渡るため、JSON の上限内の結果はすべて通ります。worker の結果は sailing_pdf の結果型だけに復元するため、worker 側のパーサーが乗っ取られても呼び出し側のプロセスでコードは実行されません。

`document.json` はページ単位で書き進めるため、JSON 全体をメモリに作りません（940 ページの文書で JSON 書き出しの最大メモリ 69 MiB → 1 MiB、出力はバイト単位で同じ）。上限を超えるとすぐに止め、書きかけのファイルを削除します。文字列を返す `to_json()` は文字列全体の分のメモリを使います。

上限は 1 プロセス内の実行時間制限やパーサーのサンドボックスではありません。サーバーで信頼できない PDF を処理する場合は、プロセス分離とタイムアウトを併用してください。

## 開発

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # 任意: ネイティブコア（エンジンバイナリがあれば一緒に配置）
python -m pytest
SAILING_PDF_ENGINE=pypdfium2 python -m pytest   # 代替エンジンの経路
python benchmarks/reading_order.py
python benchmarks/tables.py                  # 表の検出・構造・セルの採点（--labels フォルダ: 自分の文書）
python benchmarks/conservation.py your.pdf   # no lost or repeated text
python tools/vendor_pdfium.py   # エンジンのバインディングを再生成（pypdfium2 5.14.0 ベース）
```

テストは合成 PDF だけを使います。韓国語テストは Windows では Malgun Gothic を自動で使い、他の OS では `SAILING_PDF_TEST_FONT` を指定します（未指定ならそのテストだけスキップ）。`tests/test_native.py` はネイティブコアと純 Python の結果が同一であることを確認します。変更履歴は [CHANGELOG.md](CHANGELOG.md) を参照してください。 エンジンのビルド、パッチ、エンジンを同梱する wheel は [pdfium/README.md](pdfium/README.md) を参照してください。`.github/workflows/release.yml` が各プラットフォームのエンジンと wheel をビルド・テストし、`v*` タグを push するとリリースに添付します。

## ライセンス

**sailing_pdf 独自のソースコードは Apache License 2.0 で配布しています**（Copyright 2026 Aminoragit）。全文は [LICENSE](LICENSE)、出典は [NOTICE](NOTICE)、サードパーティ構成要素は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照してください。

**将来のバージョンでは独自コードのライセンスが変わる可能性があります。** 変更は該当バージョンで明示し、Apache-2.0 で配布済みのバージョンで付与した権利を遡って取り消すものではありません。変更できる範囲は、著作権者が再ライセンスする権利を持つコードに限られます。外部からの貢献とサードパーティの依存は、それぞれの権利とライセンスに従います。

| コンポーネント | 役割 | ライセンス |
| --- | --- | --- |
| sailing_pdf（内部 paper_columnfix、tables を含む） | API、レイアウト、表検出 | Apache-2.0 |
| sailing エンジン: [PDFium](https://pdfium.googlesource.com/pdfium/) + [テキスト抽出パッチ](pdfium/README.md) | 同梱 PDF エンジン（`sailing_pdf/_pdfium`、リリース wheel） | BSD-3-Clause およびビルドに含まれるサードパーティ条項（`sailing_pdf/_pdfium/licenses/pdfium`） |
| エンジンのバインディングとヘルパー（[pypdfium2](https://github.com/pypdfium2-team/pypdfium2) から取り込み、パッケージ名のみ変更） | `sailing_pdf/_pdfium` | Apache-2.0 OR BSD-3-Clause（`sailing_pdf/_pdfium/licenses/pypdfium2`） |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 同梱エンジンがないインストールの代替エンジン | Apache-2.0 OR BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | 画像バッファとエンコード | MIT-CMU（HPND 系） |

表検出は pdfplumber（MIT）が文書化した手法を PDFium 上で再実装したもので、pdfplumber は依存ではありません（告知は THIRD_PARTY_NOTICES.md）。バイナリ、wheel、実行ファイル、コンテナで再配布する場合は、LICENSE/NOTICE と `sailing_pdf/_pdfium/licenses` のエンジン告知を保持してください。[pypdfium2 のライセンス案内](https://github.com/pypdfium2-team/pypdfium2#licensing)
