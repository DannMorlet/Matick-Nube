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

test('la interfaz pública de Gradio integra la vista web y el endpoint de búsqueda', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const base = path.join(__dirname, '../huggingface');
  const app = fs.readFileSync(path.join(base, 'gradio_app.py'), 'utf8');
  const html = fs.readFileSync(path.join(base, 'web/gradio-vista.html'), 'utf8');
  const css = fs.readFileSync(path.join(base, 'web/vista-web.css'), 'utf8');

  assert.match(app, /mount_gradio_app/);
  assert.match(app, /\/api\/web\/buscar/);
  assert.match(app, /gradio-vista\.html/);
  assert.match(html, /id="webview-frame"[^>]*sandbox="allow-scripts"/);
  assert.match(html, /id="web-search-form"/);
  assert.match(css, /#vista-web\{display:flex/);
});

test('Gradio cambia entre Chat y Vista web con pestañas nativas', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const base = path.join(__dirname, '../huggingface');
  const app = fs.readFileSync(path.join(base, 'gradio_app.py'), 'utf8');
  const html = fs.readFileSync(path.join(base, 'web/gradio-vista.html'), 'utf8');
  const css = fs.readFileSync(path.join(base, 'web/vista-web.css'), 'utf8');

  assert.match(app, /with gr\.Tabs\(/);
  assert.match(app, /with gr\.Tab\("Chat"\)/);
  assert.match(app, /with gr\.Tab\("Vista web"\)/);
  assert.doesNotMatch(html, /\shidden(?:\s|>)/);
  assert.match(css, /#vista-web\{display:flex/);
  assert.doesNotMatch(css, /body\.nube-vista-web-activa #distribucion/);
});

test('el script de Vista web se carga desde el head de Gradio y espera los controles', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const base = path.join(__dirname, '../huggingface');
  const app = fs.readFileSync(path.join(base, 'gradio_app.py'), 'utf8');
  assert.match(app, /head\s*=\s*f?["']<script>/);
  assert.match(app, /WEB_JS/);
  assert.doesNotMatch(app, /js\s*=\s*WEB_JS/);
  assert.equal(typeof vista.iniciarCuandoListo, 'function');
});

test('espera a que Gradio monte los controles antes de enlazar eventos', () => {
  const ids=['webview-frame','webview-status','webview-url','webview-url-form','web-search-form','web-search-results','webview-html-file','webview-css-file','webview-js-file','webview-back','webview-forward','webview-reload','webview-open-tab','web-search-query','web-search-button','webview-render-files','webview-mobile','webview-desktop','tab-chat','tab-web','vista-web'];
  const elementos={};
  let callback;
  let desconectado=false;
  class MutationObserverFalso {
    constructor(fn) { callback=fn; }
    observe() {}
    disconnect() { desconectado=true; }
  }
  const doc={documentElement:{},getElementById(id){return elementos[id]||null;}};
  vista.iniciarCuandoListo(doc,{MutationObserver:MutationObserverFalso});
  for (const id of ids) elementos[id]=new ElementoFalso(id);
  callback();
  assert.equal(elementos['web-search-form'].listeners.submit.length,1);
  assert.equal(desconectado,true);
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

test('busca fuentes y las abre dentro del iframe aislado', async () => {
  const ids=['webview-frame','webview-status','webview-url','webview-url-form','web-search-form','web-search-results','webview-html-file','webview-css-file','webview-js-file','webview-back','webview-forward','webview-reload','webview-open-tab','web-search-query','web-search-button','webview-render-files','webview-mobile','webview-desktop','tab-chat','tab-web','vista-web'];
  const elementos=Object.fromEntries(ids.map(id=>[id,new ElementoFalso(id)]));
  const doc={body:new ElementoFalso('body'),getElementById(id){return elementos[id]||null;},createElement(){return new ElementoFalso();}};
  let llamada='';
  vista.iniciar(doc,{fetch:async url=>{llamada=url;return {ok:true,json:async()=>({resultados:[{titulo:'Documentación',resumen:'Guía oficial',url:'https://example.com/docs'}]})};},open(){}});
  elementos['web-search-query'].value='API local';
  await elementos['web-search-form'].emitir('submit');
  assert.equal(llamada,'/api/web/buscar?q=API%20local');
  assert.equal(elementos['web-search-results'].children.length,1);
  const ver=elementos['web-search-results'].children[0].children[3].children[0];
  await ver.click();
  assert.equal(elementos['webview-frame'].src,'https://example.com/docs');
  assert.equal(elementos['webview-frame'].attributes.sandbox,'allow-scripts');
});

test('previsualiza HTML CSS y JavaScript seleccionados localmente', async () => {
  const ids=['webview-frame','webview-status','webview-url','webview-url-form','web-search-form','web-search-results','webview-html-file','webview-css-file','webview-js-file','webview-back','webview-forward','webview-reload','webview-open-tab','web-search-query','web-search-button','webview-render-files','webview-mobile','webview-desktop','tab-chat','tab-web','vista-web'];
  const elementos=Object.fromEntries(ids.map(id=>[id,new ElementoFalso(id)]));
  const doc={body:new ElementoFalso('body'),getElementById(id){return elementos[id]||null;},createElement(){return new ElementoFalso();}};
  vista.iniciar(doc,{fetch:async()=>({ok:true,json:async()=>({resultados:[]})}),open(){}});
  elementos['webview-html-file'].files=[{size:20,text:async()=>'<h1>Demo local</h1>'}];
  elementos['webview-css-file'].files=[{size:15,text:async()=> 'h1 { color: blue; }'}];
  elementos['webview-js-file'].files=[{size:25,text:async()=> 'document.title = "Demo";'}];
  await elementos['webview-render-files'].click();
  assert.match(elementos['webview-frame'].srcdoc,/Demo local/);
  assert.match(elementos['webview-frame'].srcdoc,/color: blue/);
  assert.match(elementos['webview-frame'].srcdoc,/document.title = "Demo"/);
  assert.match(elementos['webview-status'].textContent,/no se subió al servidor/);
});

test('controla URL, historial, recarga, pestaña nueva y vista móvil', async () => {
  const ids=['webview-frame','webview-status','webview-url','webview-url-form','web-search-form','web-search-results','webview-html-file','webview-css-file','webview-js-file','webview-back','webview-forward','webview-reload','webview-open-tab','web-search-query','web-search-button','webview-render-files','webview-mobile','webview-desktop','tab-chat','tab-web','vista-web'];
  const elementos=Object.fromEntries(ids.map(id=>[id,new ElementoFalso(id)]));
  const doc={body:new ElementoFalso('body'),getElementById(id){return elementos[id]||null;},createElement(){return new ElementoFalso();}};
  const abiertos=[];
  vista.iniciar(doc,{fetch:async()=>({ok:true,json:async()=>({resultados:[]})}),open:(...args)=>abiertos.push(args)});
  elementos['webview-url'].value='javascript://alert(1)';
  await elementos['webview-url-form'].emitir('submit');
  assert.match(elementos['webview-status'].textContent,/HTTP o HTTPS/);
  elementos['webview-url'].value='example.com/uno';
  await elementos['webview-url-form'].emitir('submit');
  elementos['webview-url'].value='https://example.org/dos';
  await elementos['webview-url-form'].emitir('submit');
  await elementos['webview-back'].click();
  assert.equal(elementos['webview-frame'].src,'https://example.com/uno');
  await elementos['webview-forward'].click();
  await elementos['webview-reload'].click();
  await elementos['webview-open-tab'].click();
  assert.equal(abiertos[0][0],'https://example.org/dos');
  await elementos['webview-mobile'].click();
  assert.equal(elementos['webview-frame'].classList.contains('webview-frame-mobile'),true);
  await elementos['webview-desktop'].click();
  assert.equal(elementos['webview-frame'].classList.contains('webview-frame-mobile'),false);
});

test('expone fallas de búsqueda y archivos sin contenido', async () => {
  const ids=['webview-frame','webview-status','webview-url','webview-url-form','web-search-form','web-search-results','webview-html-file','webview-css-file','webview-js-file','webview-back','webview-forward','webview-reload','webview-open-tab','web-search-query','web-search-button','webview-render-files','webview-mobile','webview-desktop','tab-chat','tab-web','vista-web'];
  const elementos=Object.fromEntries(ids.map(id=>[id,new ElementoFalso(id)]));
  const doc={body:new ElementoFalso('body'),getElementById(id){return elementos[id]||null;},createElement(){return new ElementoFalso();}};
  let llamadas=0;
  vista.iniciar(doc,{fetch:async()=>{llamadas++;return {ok:false,json:async()=>({detail:'Búsqueda no disponible'})};},open(){}});
  elementos['web-search-query'].value='   ';
  await elementos['web-search-form'].emitir('submit');
  assert.equal(llamadas,0);
  elementos['web-search-query'].value='consulta';
  await elementos['web-search-form'].emitir('submit');
  assert.match(elementos['webview-status'].textContent,/Búsqueda no disponible/);
  assert.equal(elementos['web-search-button'].disabled,false);
  await elementos['webview-render-files'].click();
  assert.match(elementos['webview-status'].textContent,/Selecciona un archivo HTML/);
});
