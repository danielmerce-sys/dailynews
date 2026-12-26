# Talaia

Panel de noticias diario: https://danielmerce-sys.github.io/talaia/

Cada hora (GitHub Actions, gratis) se leen los RSS públicos de varios medios, se agrupan las noticias
que tratan lo mismo y se elige la mejor versión con criterios explícitos (detalle, datos concretos, tono sobrio,
frescura). El panel (`docs/`, GitHub Pages) permite ver por qué se eligió cada una y las versiones de otros medios.

- Una sola página: Portada (5 nacionales, 4 internacionales y 3 locales, las más cubiertas), Internacionales, Nacionales y Locales (Barcelona, Maresme, Mataró y Les 3 Viles; reglas en `zone_of`). Cada noticia sale una sola vez.
- `sources.json`: medios y pesos (nacionales y locales; `zone` es la zona por defecto del medio).
  `only_places` deja pasar solo noticias que mencionan Barcelona o municipios del Maresme.
- `scripts/build.py`: genera `docs/data.json` (solo librería estándar de Python).
- `python -m unittest discover -s tests`: pruebas.
- `sync/`: servicio opcional de Cloudflare (Worker + D1, plan gratuito) que comparte la lista de leídas entre dispositivos.
  La clave no está en el repositorio, solo su huella.
