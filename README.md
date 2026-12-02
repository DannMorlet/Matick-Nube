---
title: Matick Nube
emoji: ☁️
colorFrom: yellow
colorTo: orange
sdk: docker
app_port: 7860
pinned: false
short_description: Matick Studio LM en español mexicano, totalmente en la nube.
---

# Matick Studio LM · Nube

Versión en la nube de Matick Studio LM con Gemma 4 E2B Mexicano v3, llama.cpp, visión, lectura de archivos y búsqueda web.

La pestaña Vista web busca fuentes y abre direcciones HTTPS en un marco aislado. Algunos sitios impiden que su contenido se muestre dentro de otra página. Nube no sube archivos HTML, CSS o JavaScript locales; esa previsualización se hace desde la interfaz de escritorio.

## Elco

Vista web incluye el buscador propio Elco, basado en un índice local SQLite FTS5, con rutas públicas de búsqueda y estado. El rastreador continuo respeta `robots.txt`, revisa mapas del sitio y permanece apagado hasta que el Space tenga almacenamiento persistente configurado. Consulta [huggingface/ELCO.md](huggingface/ELCO.md) para los diez obstáculos, las soluciones y la configuración del nodo. Esta versión todavía no indexa millones de páginas y no se ha desplegado en el Space público.
