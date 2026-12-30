# Estudio Madre — Estudio LB + Clipeadores Pro

Estudio audiovisual integral 100% local y costo cero para **`@estrategiaslb` (Estrategias LB)**.

## Lanzadores principales

- **`ABRIR ESTUDIO LB.bat`** — Tablero web local (`http://localhost:8510`) con 4 pestañas:
  1. **Radar IG**: métricas oficiales (`Instagram Graph API`), monitor de competencia (`business_discovery` + `yt-dlp` anónimo) y buzón rápido de URLs virales.
  2. **Estilo y Referencias**: carga *drag & drop* (`fotos_propias/`, `fondos_editoriales/`, referencias de Reels y Posts, videos en bruto, SFX) y analizador de estilo.
  3. **Cerebro (Skills + Meta Ads)**: 11 Skills `/ig-*` en castellano de Argentina con cumplimiento CNV + Armador Estratégico de Campañas Meta Ads + exportador JSON v1.
  4. **Fábrica Visual**: generación y vista previa en vivo de **Reels 9:16** (`1080×1920`, Edge TTS + Whisper + Montserrat + `-14 LUFS` + Auto-ritmo cámara), **Posts/Carruseles 4:5** (`1080×1350`, manual Estrategias LB) y **Portadas 9:16** con descarga ZIP.
- **`ABRIR CLIPEADOR.bat`** — Clipeador Financiero Pro (YouTube/local → clips verticales con glosario financiero).
- **`ABRIR CLIPEADOR VLOGS.bat`** — Clipeador de Vlogs Pro.

## Estructura principal

- `core/` — Motor compartido (rotador de hasta 10 keys Gemini anti-429, `yt-dlp`, Whisper + glosario financiero, FFmpeg NVENC/CPU).
- `radar_ig/` — SQLite `data/ig_brain.db`, conectores de cuenta/competencia y analizador de estilo.
- `skills_ig/` — 30 fórmulas de hooks AR, 12 prompts CNV, router `/ig-*` y estratega Meta Ads.
- `estudio_reels/` — Motores visuales (`reel_renderer`, `post_renderer`, `cover_renderer`), fuentes Montserrat locales, SFX, prompts maestros y exportaciones.
- `estudio_web/` — Servidor FastAPI + interfaz oscura local.
- `config/` — `.env`, `competidores.json`, `tickers.json`, `cookies.txt`.
