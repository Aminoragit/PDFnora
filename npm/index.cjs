'use strict';

const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { isMainThread } = require('node:worker_threads');

const manifest = require('./vendor/engines.json');
const target = `${process.platform}-${process.arch}`;
let engine;
let activeInput;

function getPdfiumPath() {
  const entry = manifest.targets[target];

  if (!entry) {
    throw new Error(`Nora has no bundled PDFium engine for ${target}.`);
  }

  if (process.platform === 'linux' && !process.report.getReport().header.glibcVersionRuntime) {
    throw new Error('Nora PDFium requires glibc on Linux.');
  }

  return join(__dirname, 'vendor', target, entry.binary);
}

function getEngine() {
  if (!isMainThread) {
    throw new Error('Use Nora on the main thread of a Node.js process.');
  }

  if (engine) return engine;

  const koffi = require('koffi');
  const library = koffi.load(getPdfiumPath());
  const pageBox = koffi.struct({ left: 'float', top: 'float', right: 'float', bottom: 'float' });

  const functions = {
    editingAbi: library.func('int FPDF_NoraTextEditingVersion()'),
    load: library.func('void *FPDF_LoadMemDocument64(void *data, size_t size, const char *password)'),
    lastError: library.func('unsigned long FPDF_GetLastError()'),
    close: library.func('void FPDF_CloseDocument(void *document)'),
    pageCount: library.func('int FPDF_GetPageCount(void *document)'),
    loadPage: library.func('void *FPDF_LoadPage(void *document, int index)'),
    closePage: library.func('void FPDF_ClosePage(void *page)'),
    bounds: library.func('FPDF_GetPageBoundingBox', 'int', ['void *', koffi.out(koffi.pointer(pageBox))]),
    loadText: library.func('void *FPDFText_LoadPage(void *page)'),
    closeText: library.func('void FPDFText_ClosePage(void *textPage)'),
    readText: library.func('int FPDFText_GetBoundedText(void *textPage, double left, double top, double right, double bottom, uint16_t *output, int capacity)'),
  };

  library.func('void FPDF_InitLibrary()')();
  engine = functions;

  return engine;
}

function getEngineInfo() {
  return {
    version: manifest.pdfiumVersion,
    target,
    editingAbi: getEngine().editingAbi(),
  };
}

function readPage(pdfium, document, index) {
  const page = pdfium.loadPage(document, index);

  if (!page) throw new Error(`PDFium could not load page ${index + 1}.`);

  try {
    const bounds = {};

    if (!pdfium.bounds(page, bounds)) throw new Error(`PDFium could not get the box for page ${index + 1}.`);

    const textPage = pdfium.loadText(page);

    if (!textPage) throw new Error(`PDFium could not read page ${index + 1}.`);

    try {
      const { left, top, right, bottom } = bounds;
      const count = pdfium.readText(textPage, left, top, right, bottom, null, 0);

      if (count < 0 || count >= 0x7fffffff) {
        throw new Error(`PDFium could not size the text on page ${index + 1}.`);
      }

      if (count === 0) return '';

      const capacity = count + 1;
      const output = Buffer.alloc(2 * capacity);
      const written = pdfium.readText(textPage, left, top, right, bottom, output, capacity);

      if (written !== capacity) {
        throw new Error(`PDFium could not extract text from page ${index + 1}.`);
      }

      return output.toString('utf16le', 0, 2 * count);
    } finally {
      pdfium.closeText(textPage);
    }
  } finally {
    pdfium.closePage(page);
  }
}

function extractText(source, { password = null } = {}) {
  const passwordString = password === null ? null : String.prototype.valueOf.call(password);

  if (passwordString?.includes('\0')) {
    throw new TypeError('A PDF password cannot contain null characters.');
  }

  const pdfium = getEngine();

  // PDFium keeps a pointer into the input until the document is closed.
  activeInput = source instanceof Uint8Array ? Buffer.from(source) : readFileSync(String.prototype.valueOf.call(source));
  let document;

  try {
    document = pdfium.load(activeInput, activeInput.length, passwordString);

    if (!document) throw new Error(`PDFium could not open the document (error ${pdfium.lastError()}).`);

    const count = pdfium.pageCount(document);

    return Array.from({ length: count }, (_, index) => readPage(pdfium, document, index));
  } finally {
    if (document) pdfium.close(document);
    activeInput = undefined;
  }
}

exports.extractText = extractText;

exports.getEngineInfo = getEngineInfo;

exports.getPdfiumPath = getPdfiumPath;
