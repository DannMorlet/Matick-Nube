# Elco: buscador público de Matick Nube

Elco es el índice propio de Matick Nube. Su primera versión combina una cola de rastreo en SQLite, búsqueda de texto completo FTS5, lectura de mapas del sitio y reglas `robots.txt`. El rastreador trabaja una página a la vez, limita cada descarga a 1 MB, separa solicitudes por sitio y vuelve a revisar páginas indexadas después de 30 días.

## Estado de esta versión

- La interfaz de Vista web permite buscar en el índice de Elco.
- `GET /api/elco/buscar?q=...` consulta únicamente el índice local de Elco.
- `GET /api/elco/estado` reporta páginas, pendientes, última actualización y si el proceso de rastreo está activo; no revela la ruta del disco.
- `POST /api/elco/semillas` acepta hasta 50 direcciones públicas, pero exige el rastreador habilitado y un token administrativo enviado como `Authorization: Bearer …`.
- El rastreo está **apagado por defecto**. Solo inicia cuando se declaran explícitamente un archivo de base de datos y almacenamiento persistente.
- Las páginas JavaScript que no entregan texto HTML al servidor y los documentos que no son HTML todavía no se indexan.

La instancia pública actual de Hugging Face no tiene un volumen persistente adjunto. Por eso el código de esta rama no activa el rastreador en producción y no afirma que Elco ya indexe millones de páginas. Los archivos guardados solo en el disco efímero de un Space pueden desaparecer al reiniciarse. [Guía oficial de almacenamiento persistente en Spaces](https://huggingface.co/docs/hub/spaces-storage).

## Configuración para un nodo con almacenamiento durable

Después de adjuntar y comprobar un volumen persistente, configura en el servidor:

```text
ELCO_DB_PATH=/data/elco/elco.sqlite3
ELCO_STORAGE_PERSISTENT=1
ELCO_ENABLE_CRAWLER=1
ELCO_ADMIN_TOKEN=<secreto aleatorio guardado como variable privada>
ELCO_SEEDS=https://sitio-publico.example/,https://otro-sitio.example/sitemap.xml
```

El operador declara `ELCO_STORAGE_PERSISTENT=1` solo después de comprobar que la ruta pertenece al volumen durable. `ELCO_SEEDS` es opcional; las semillas también se pueden agregar con el endpoint administrativo. No pongas el token en el repositorio, el HTML, una captura ni la URL.

La lista de semillas debe cumplir los términos de los sitios. Elco revisa `robots.txt` y sigue `Allow`, `Disallow` y `Sitemap`. Un `401` o `403` elimina esa página de la cola; `429` y errores `5xx` la posponen 24 horas. Las reglas del protocolo están definidas por [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html).

## Diez obstáculos y soluciones concretas

| # | Causa real | Solución aplicada o necesaria |
|---|---|---|
| 1 | Un índice empieza vacío si no recibe direcciones iniciales. | Agregar semillas por configuración o por el endpoint administrativo protegido. |
| 2 | Algunos sitios prohíben el rastreo de ciertas rutas. | Consultar `robots.txt`, respetar `Allow` y `Disallow`, y no rastrear cuando las reglas no están disponibles. |
| 3 | Muchas solicitudes rápidas pueden saturar un sitio. | Procesar una sola URL a la vez, esperar dos segundos por origen y espaciar reintentos. |
| 4 | El almacenamiento temporal se borra al reiniciar el Space. | Requerir una ruta de base y una marca explícita de volumen persistente antes de arrancar el crawler. |
| 5 | Una URL puede apuntar a la red privada o a metadatos del servidor. | Aceptar solo HTTP/HTTPS, validar DNS/IP antes de descargar y volver a validar los destinos de redirección. La ruta administrativa nunca recibe una orden de rastreo inmediata. |
| 6 | Fragmentos, mayúsculas y páginas repetidas generan duplicados. | Normalizar esquema, host y fragmentos; almacenar URLs con clave única y seguir la URL canónica cuando sea pública. |
| 7 | El HTML renderizado por JavaScript puede venir vacío al crawler. | Indexar el HTML recibido y sus enlaces; el renderizado con navegador automatizado queda pendiente porque aumenta consumo y superficie de riesgo. |
| 8 | Páginas grandes o con contenido privado/noindex no deben entrar al índice. | Limitar descargas a 1 MB y texto a 30,000 caracteres; descartar `noindex` y tipos que no sean HTML. |
| 9 | Buscar con coincidencias simples produce resultados irrelevantes. | Usar SQLite FTS5, ranking BM25, títulos y fragmentos; las métricas y relevancia aún requieren una colección real de evaluación. |
| 10 | Un nodo único no puede prometer rastrear millones de páginas de forma continua. | Medir primero el volumen real; para millones se necesita almacenamiento durable, varios workers coordinados, deduplicación global, límites por host, monitoreo y posiblemente un índice distribuido. El nodo actual es la base funcional, no esa infraestructura. |

## Ruta para crecer

1. Adjuntar almacenamiento persistente y comprobar reinicios conservando el índice.
2. Configurar un token secreto, cargar una lista inicial de semillas y ejecutar un rastreo pequeño con sitios que permitan indexación.
3. Revisar contadores, fallas y tiempos por origen antes de aumentar concurrencia.
4. Medir búsqueda y refresco con un conjunto de páginas conocido.
5. Diseñar varios workers con coordinación por host y almacenamiento repartido cuando la carga medida lo justifique.

Common Crawl puede ayudar a descubrir URLs, pero su archivo de datos está a escala de cientos de terabytes/petabytes y no cabe en el almacenamiento predeterminado de un Space; no se usa como sustituto del índice propio de Elco. [Common Crawl: primeros pasos](https://www.commoncrawl.org/get-started).
