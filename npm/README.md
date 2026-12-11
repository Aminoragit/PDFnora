# Nora PDF

Extract text from PDFs in Node.js with a bundled PDFium engine. Give Nora a file path or PDF bytes and get one string per page. Everything runs locally using the native library included in the npm package.

## Install

```sh
npm install nora-pdf
```

## Extract text

```js
import { extractText } from 'nora-pdf';

const pages = extractText('report.pdf');
console.log(pages[0]);
```

Use `const { extractText } = require('nora-pdf')` in CommonJS. `extractText` also accepts a `Uint8Array` or Node.js `Buffer`. Pass `{ password }` as the second argument to open an encrypted file. An empty page returns an empty string, so array positions always correspond to PDF pages.

## API

| Function | Returns |
| --- | --- |
| `extractText(source, options?)` | Page strings in PDFium's text order |
| `getEngineInfo()` | PDFium version, platform target, and native editing ABI version |
| `getPdfiumPath()` | Absolute path to the bundled library for the current platform |

The Node.js API covers page text extraction. Nora's Python interface also provides OCR, table reconstruction, and editing.

## Supported environments

Node.js 22 or newer. Call the synchronous extraction API from a process's main thread.

| Platform | Architecture |
| --- | --- |
| Windows | x64 |
| Linux with glibc | x64, ARM64 |
| macOS 13+ | x64, ARM64 |

## License

The Node.js wrapper is Apache-2.0. Each bundled engine includes the PDFium and third-party license notices for its platform.
