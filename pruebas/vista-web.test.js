const test = require('node:test');
const assert = require('node:assert/strict');
const vista = require('../huggingface/web/vista-web.js');

test('normaliza direcciones web y permite HTTP solo en localhost', () => {
  assert.equal(vista.validarUrl('example.com'), 'https://example.com/');
  assert.equal(vista.validarUrl('http://127.0.0.1:7860/app'), 'http://127.0.0.1:7860/app');
});

test('rechaza esquemas inseguros, HTTP externo y credenciales en la URL', () => {
  for (const url of ['javascript:alert(1)', 'data:text/html,x', 'file:///C:/private', 'http://example.com', 'https://user:pass@example.com']) {
    assert.throws(() => vista.validarUrl(url));
  }
});

test('crea una vista local con CSP restrictiva y sin salida de red', () => {
  const documento = vista.construirSrcdoc('<h1>Hola Nube</h1>', 'h1 { color: teal; }', 'document.title = "Vista";');
  assert.match(documento, /Content-Security-Policy/);
  assert.match(documento, /default-src 'none'/);
  assert.match(documento, /connect-src 'none'/);
  assert.match(documento, /Hola Nube/);
  assert.match(documento, /h1 \{ color: teal/);
  assert.match(documento, /document.title = "Vista"/);
});

test('neutraliza cierres HTML inyectados desde CSS y JavaScript', () => {
  const documento = vista.construirSrcdoc('<p>Prueba</p>', 'p::after{content:"</style>"}', 'const marca = "</script><script>alert(1)</script>";');
  assert.match(documento, /<\\\/style>/i);
  assert.match(documento, /<\\\/script>/i);
  assert.doesNotMatch(documento, /<\/script><script>alert\(1\)/i);
});

test('limita a 2 MB el total de archivos locales', () => {
  assert.equal(vista.validarArchivos([{size: 100}, {size: 200}]), true);
  assert.throws(() => vista.validarArchivos([{size: 2 * 1024 * 1024 + 1}]));
  assert.throws(() => vista.validarArchivos([{size: 1024 * 1024}, {size: 1024 * 1024 + 1}]));
});

test('Nube incluye controles para buscar y previsualizar en su pestaña Web', () => {
  const fs = require('node:fs');
  const html = fs.readFileSync(require('node:path').join(__dirname, '../huggingface/web/index.html'), 'utf8');
  const script = fs.readFileSync(require('node:path').join(__dirname, '../huggingface/web/vista-web.js'), 'utf8');
  assert.match(html, /id="tab-web"/);
  assert.match(html, /id="webview-frame"[^>]*sandbox="allow-scripts"/);
  assert.match(html, /id="web-search-form"/);
  assert.match(script, /\/api\/web\/buscar/);
});
