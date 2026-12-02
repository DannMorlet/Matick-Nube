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
  assert.match(documento, /navigate-to 'none'/);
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
  assert.match(html, /id="webview-url" type="text"/);
  assert.match(html, /id="web-search-form"/);
  assert.match(script, /\/api\/web\/buscar/);
});

class ElementoFalso {
  constructor(id = '') { this.id=id; this.listeners={}; this.attributes={}; this.children=[]; this.classList={valores:new Set(),add(v){this.valores.add(v)},remove(v){this.valores.delete(v)},contains(v){return this.valores.has(v)}}; this.hidden=id==='vista-web'; this.files=[]; this.value=''; }
  addEventListener(tipo, fn) { (this.listeners[tipo] ||= []).push(fn); }
  async emitir(tipo) { for (const fn of this.listeners[tipo] || []) await fn({preventDefault(){}}); }
  async click() { await this.emitir('click'); }
  setAttribute(clave, valor) { this.attributes[clave]=String(valor); }
  removeAttribute(clave) { delete this.attributes[clave]; }
  replaceChildren(...hijos) { this.children=[...hijos]; }
  append(...hijos) { this.children.push(...hijos); }
}

test('cambiar entre Chat y Vista web muestra el panel correcto', () => {
  const ids=['webview-frame','webview-status','webview-url','webview-url-form','web-search-form','web-search-results','webview-html-file','webview-css-file','webview-js-file','webview-back','webview-forward','webview-reload','webview-open-tab','web-search-query','web-search-button','webview-render-files','webview-mobile','webview-desktop','tab-chat','tab-web','vista-web'];
  const elementos=Object.fromEntries(ids.map(id=>[id,new ElementoFalso(id)]));
  const doc={body:new ElementoFalso('body'),getElementById(id){return elementos[id]||null;},createElement(){return new ElementoFalso();}};
  vista.iniciar(doc,{fetch:async()=>({ok:true,json:async()=>({resultados:[]})}),open(){}});
  elementos['tab-web'].click();
  assert.equal(elementos['vista-web'].hidden,false);
  assert.equal(doc.body.classList.contains('nube-vista-web-activa'),true);
  elementos['tab-chat'].click();
  assert.equal(elementos['vista-web'].hidden,true);
  assert.equal(doc.body.classList.contains('nube-vista-web-activa'),false);
});
