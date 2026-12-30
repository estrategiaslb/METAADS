#!/usr/bin/env python3
"""
Clipeador Financiero Pro — Estrategias LB 🚀
Descarga un live de YouTube, transcribe, detecta los mejores momentos con Gemini
y renderiza Reels/Shorts verticales con subtítulos animados en 1 solo pase.

Usa el paquete compartido `core/`:
  - core.gemini_client : rotación paciente de hasta 10 keys + freeze 429 + persistencia
  - core.downloader    : descarga yt-dlp en temp anti-OneDrive + subtítulos YT manuales primero
  - core.transcriber   : Whisper local + glosario dinámico (tickers.json + Comafi XLSX + Tiket-*.txt)
  - core.video_engine  : GPU auto (nvenc/amf/qsv) + ASS karaoke + render en 1 pase con cierre
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

import requests

# Asegurar raíz en sys.path incluso si se invoca desde otro directorio
_ROOT_DIR = Path(sys.executable).parent.resolve() if getattr(sys, "frozen", False) else Path(__file__).parent.resolve()
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from core import (
    PROJECT_ROOT,
    Word,
    cargar_env,
    configure_utf8_stdio,
    extraer_json_seguro,
    get_binary_path,
    run_silent,
    seconds_to_mmss,
    str_to_seconds,
)
from core.downloader import (
    descargar_transcripcion_youtube,
    descargar_video,
    parse_subtitle_file_to_words,
)
from core.gemini_client import (
    cargar_progreso_bloques,
    dividir_en_bloques,
    gemini_post,
    guardar_progreso_bloques,
    has_gemini_keys,
    limpiar_progreso_bloques,
    obtener_transcripcion_segmento,
)
from core.transcriber import (
    cargar_modelo_whisper,
    cargar_transcripcion_cache,
    clasificar_activo,
    construir_prompt_financiero,
    corregir_jerga_financiera,
    filtrar_transcripcion_por_inicio,
    generar_transcripcion_maestra,
    guardar_transcripcion_cache,
    transcribir_audio_whisper,
)
from core.video_engine import (
    SplitLayoutConfig,
    SubtitleStyleConfig,
    generar_ass_karaoke,
    obtener_duracion_video,
    renderizar_clip_con_cierre,
)

configure_utf8_stdio()
cargar_env(override=False)

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    stream=sys.stdout,
)
log = logging.getLogger(__name__)

# ── Rutas de trabajo ──────────────────────────────────────────────────────────
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

DIR_VIDEOS = PROJECT_ROOT / "videos_originales"
DIR_CLIPS = PROJECT_ROOT / "clips_terminados"
DIR_SUBS = PROJECT_ROOT / "output" / "subtitulos"
DIR_ASSETS = PROJECT_ROOT / "assets"

# ── Assets gráficos ───────────────────────────────────────────────────────────
VIDEO_FONDO = DIR_ASSETS / "FONDO PARA REELS.mp4"
IMAGEN_FONDO = DIR_ASSETS / "fondo_estatico.jpg"
LOGOS_ABAJO = DIR_ASSETS / "logos_abajo.png"
NUEVO_LOGO = DIR_ASSETS / "logo_marca.png"

_posible_cierre = DIR_ASSETS / "cierre del reel.mp4"
VIDEO_CIERRE = _posible_cierre if _posible_cierre.exists() else (DIR_ASSETS / "CIERRE DE REEL YOUTUBE.mp4")


# ── Parámetros de proceso ─────────────────────────────────────────────────────
URL_VIDEO = os.environ.get("URL_VIDEO", "https://www.youtube.com/watch?v=g4ZzO6EPRYo&t=1s")
VIDEO_LOCAL = os.environ.get("VIDEO_LOCAL", "")
USAR_CLIPS_MANUALES = os.environ.get("USAR_CLIPS_MANUALES", "False").lower() == "true"

CANTIDAD_CLIPS = int(os.environ.get("CANTIDAD_CLIPS", "30"))
DURACION_MIN = int(os.environ.get("DURACION_MIN", "40"))
DURACION_MAX = int(os.environ.get("DURACION_MAX", "70"))


def _obtener_omitir_minutos_defecto(url: str) -> float:
    m = re.search(r"[?&]t=(\d+)s?", url)
    if m:
        return float(m.group(1)) / 60.0
    return 0.0


OMITIR_MINUTOS_INICIO = float(
    os.environ.get("OMITIR_MINUTOS_INICIO", str(_obtener_omitir_minutos_defecto(URL_VIDEO)))
)

MARGEN_INICIO = float(os.environ.get("MARGEN_INICIO", "5.0"))
MARGEN_FIN = float(os.environ.get("MARGEN_FIN", "0.5"))

CANTIDAD_HILOS_CPU = int(os.environ.get("CANTIDAD_HILOS_CPU", "4"))
MODELO_WHISPER = os.environ.get("MODELO_WHISPER", "medium")

USAR_MARCA_DE_AGUA = os.environ.get("USAR_MARCA_DE_AGUA", "False").lower() == "true"
GENERAR_SUBTITULOS = os.environ.get("GENERAR_SUBTITULOS", "True").lower() == "true"
FORMATO_SALIDA = os.environ.get("FORMATO_SALIDA", "SPLIT")
DESFASE_SUBTITULOS = float(os.environ.get("DESFASE_SUBTITULOS", "0.0"))
VOLUMEN_CIERRE = os.environ.get("VOLUMEN_CIERRE", "0.6").strip() or "0.6"

# ── Layout vertical (SPLIT) ───────────────────────────────────────────────────
LAYOUT_CONFIG = SplitLayoutConfig(
    cam_x=int(os.environ.get("CAM_X", "94")),
    cam_y=int(os.environ.get("CAM_Y", "363")),
    cam_w=int(os.environ.get("CAM_W", "327")),
    cam_h=int(os.environ.get("CAM_H", "308")),
    pant_x=int(os.environ.get("PANT_X", "448")),
    pant_y=int(os.environ.get("PANT_Y", "159")),
    pant_w=int(os.environ.get("PANT_W", "1462")),
    pant_h=int(os.environ.get("PANT_H", "704")),
    scale_camara=int(os.environ.get("SCALE_CAMARA", "450")),
    pos_y_camara=int(os.environ.get("POS_Y_CAMARA", "100")),
    scale_pantalla=int(os.environ.get("SCALE_PANTALLA", "1080")),
    pos_y_logos_abajo=1650,
    pos_x_logo="main_w-overlay_w-40",
    pos_y_logo="40",
)

# ── Estilo de subtítulos ──────────────────────────────────────────────────────
SUB_STYLE = SubtitleStyleConfig(
    font=os.environ.get("SUB_FONT", "Arial"),
    size=int(os.environ.get("SUB_SIZE", "55")),
    color_pri=os.environ.get("SUB_COLOR_PRI", "&H00FFFFFF"),
    color_sec=os.environ.get("SUB_COLOR_SEC", "&H0000FFFF"),
    outline=int(os.environ.get("SUB_OUTLINE", "3")),
    desfase=DESFASE_SUBTITULOS,
)

# ── Clips de fallback (solo modo manual si no se cargan desde GUI) ────────────
CLIPS_FALLBACK: list[dict] = [
    {"inicio": "0:56", "fin": "2:30", "titulo": "analisis_potencial_ypf_y_sector_energetico"},
    {"inicio": "2:49", "fin": "3:31", "titulo": "edenor_castigada_y_analisis_de_cuna_bajista"},
    {"inicio": "3:26", "fin": "5:02", "titulo": "loma_negra_y_sector_construccion"},
    {"inicio": "6:23", "fin": "7:36", "titulo": "edenor_vision_semanal_y_objetivo_alcista"},
    {"inicio": "7:36", "fin": "9:12", "titulo": "analisis_banco_galicia_y_soportes_clave"},
    {"inicio": "9:56", "fin": "11:08", "titulo": "pampa_energia_lateralizacion_y_objetivos"},
    {"inicio": "11:03", "fin": "12:14", "titulo": "tgs_oportunidad_y_volumen_llamativo"},
    {"inicio": "12:09", "fin": "13:24", "titulo": "diversificacion_merval_y_analisis_cepu"},
    {"inicio": "13:44", "fin": "15:50", "titulo": "tesla_toma_de_ganancias_y_movimiento_correctivo"},
    {"inicio": "15:54", "fin": "16:31", "titulo": "vista_maximos_historicos_y_proyecto_rigi"},
    {"inicio": "16:28", "fin": "16:54", "titulo": "spotify_rendimiento_y_estrategia_de_compra"},
    {"inicio": "16:52", "fin": "17:27", "titulo": "netflix_analisis_de_rebote_y_macd"},
    {"inicio": "17:24", "fin": "18:39", "titulo": "semiconductores_intel_amd_y_posible_lateralizacion"},
    {"inicio": "18:58", "fin": "20:05", "titulo": "adobe_y_castigo_al_sector_software"},
    {"inicio": "20:01", "fin": "20:44", "titulo": "microsoft_oportunidad_largo_plazo_y_vision_semanal"},
    {"inicio": "20:40", "fin": "21:28", "titulo": "shopify_recuperacion_y_rotacion_de_cartera"},
    {"inicio": "21:28", "fin": "22:44", "titulo": "toyota_motor_ratio_riesgo_beneficio_y_stop"},
    {"inicio": "22:33", "fin": "23:46", "titulo": "ibm_computacion_cuantica_y_oportunidad_de_compra"},
    {"inicio": "23:42", "fin": "24:36", "titulo": "nvidia_balance_y_toma_de_ganancias"},
    {"inicio": "24:49", "fin": "25:37", "titulo": "cierre_de_stream_y_agradecimientos"},
]


def preparar_carpetas() -> None:
    """Crea las carpetas de trabajo si no existen y limpia clips y subtítulos anteriores."""
    for d in (DIR_VIDEOS, DIR_CLIPS, DIR_SUBS):
        d.mkdir(parents=True, exist_ok=True)

    log.info("🧹 Limpiando clips y subtítulos anteriores...")
    for carpeta, etiqueta in ((DIR_CLIPS, "clip"), (DIR_SUBS, "subtítulo")):
        for f in carpeta.glob("*"):
            try:
                if f.is_file():
                    f.unlink()
            except Exception as exc:
                log.warning("⚠️ No se pudo eliminar %s anterior %s: %s", etiqueta, f.name, exc)

    log.info("✅ Carpetas de trabajo verificadas y limpias.")


def generar_clips_fallback_dinamico(video_path: Path, n_clips: Optional[int] = None) -> list[dict]:
    """Genera clips de fallback distribuidos uniformemente a lo largo del video real."""
    if n_clips is None:
        n_clips = max(CANTIDAD_CLIPS, 5)

    duracion = obtener_duracion_video(video_path)
    if duracion <= 0:
        log.warning("⚠️ No se pudo obtener la duración. Usando CLIPS_FALLBACK estático.")
        return CLIPS_FALLBACK

    inicio_util = OMITIR_MINUTOS_INICIO * 60.0 + 60
    fin_util = duracion - 120
    if fin_util <= inicio_util + 60:
        inicio_util = max(0.0, duracion * 0.05)
        fin_util = duracion * 0.95

    tiempo_disponible = fin_util - inicio_util
    if tiempo_disponible <= 0:
        return CLIPS_FALLBACK

    dur_clip = (DURACION_MIN + DURACION_MAX) / 2
    paso = tiempo_disponible / n_clips
    clips = []
    for i in range(n_clips):
        seg_inicio = inicio_util + i * paso
        seg_fin = min(seg_inicio + dur_clip, fin_util)
        clips.append({
            "inicio": seconds_to_mmss(seg_inicio),
            "fin": seconds_to_mmss(seg_fin),
            "titulo": f"clip_automatico_{i + 1:02d}",
            "titulo_tecnico": f"clip_automatico_{i + 1:02d}",
            "tema": "finanzas",
        })
    return clips


# ─────────────────────────────────────────────────────────────────────────────
# [GEMINI] Detección de clips financieros (Protocolo Maestro) y copys
# ─────────────────────────────────────────────────────────────────────────────

def _parsear_clips_gemini(crudos: list) -> tuple[list[dict], int]:
    """Convierte el JSON de Gemini a clips internos, validando tesis, duración y sector."""
    clips: list[dict] = []
    descartados = 0
    for c in (crudos or []):
        if not isinstance(c, dict):
            continue
        ini = str(c.get("timestamp_inicio") or c.get("inicio") or "").strip()
        fin = str(c.get("timestamp_fin") or c.get("fin") or "").strip()
        if not ini or not fin:
            continue

        try:
            dur = str_to_seconds(fin) - str_to_seconds(ini)
            min_lim = max(10, int(DURACION_MIN * 0.8))
            max_lim = int(DURACION_MAX * 1.3)
            if dur < min_lim or dur > max_lim:
                log.warning(
                    "      ⚠️ Descartando clip '%s' por duración fuera de rango: %.1fs (permitido: %d-%d)",
                    c.get("activo", "mercado"), dur, DURACION_MIN, DURACION_MAX,
                )
                descartados += 1
                continue
        except Exception:
            pass

        if c.get("tiene_conclusion_clara") is False:
            descartados += 1
            continue

        resumen = str(c.get("resumen_tesis") or c.get("resumen_de_tesis") or "").strip()
        justif = str(c.get("justificacion") or c.get("justificacion_del_corte") or "").strip()
        if not resumen and not justif:
            descartados += 1
            continue

        activo_raw = str(c.get("activo") or c.get("activo_o_tema") or c.get("tema") or "mercado").strip()
        tema_sector, display_name = clasificar_activo(activo_raw)
        slug = re.sub(r"[^a-z0-9]+", "_", activo_raw.lower()).strip("_")[:30] or "mercado"
        clips.append({
            "inicio": ini,
            "fin": fin,
            "titulo_tecnico": slug,
            "titulo_portada": f"📊 {display_name}",
            "tema": tema_sector,
            "resumen": resumen or justif,
        })
    return clips, descartados


def _gemini_clips_de_texto(texto_chunk: str, max_clips: int) -> tuple[list[dict], int]:
    """Pide a Gemini los clips de UN bloque de texto. Propaga 429 para que el caller pause."""
    prompt = f"""Sos Luis Barberán, agente productor matriculado en la C.N.V. y especialista en análisis técnico del canal Estrategias LB. Leé este FRAGMENTO de la transcripción de un vivo y extraé ÚNICAMENTE los bloques que formen una TESIS DE INVERSIÓN completa y coherente.

REGLAS ESTRICTAS (cada clip debe cumplir las 3):
1. INICIO CON SUJETO: arranca EXACTAMENTE cuando se nombra el activo ($BTC, $GGAL, SPY, QQQ, LECAPs, YPF...) o un concepto macro. PROHIBIDO empezar con "este nivel", "acá vemos", "esta vela" sin nombrar el activo en la primera oración (clip huérfano = descartar).
2. DESARROLLO: incluye el análisis técnico (soportes, resistencias, RSI, canales, medias, volumen, tasas) o el contexto fundamental.
3. CIERRE CON REMATE: termina JUSTO DESPUÉS de la conclusión accionable ("zona de compra", "hay que esperar", "ajustamos stop", "objetivo en X"). NUNCA cortes una idea por la mitad.
- Cada clip DEBE durar estrictamente entre {DURACION_MIN} y {DURACION_MAX} segundos. Este límite de duración es absoluto.
- Si en todo el fragmento se habla de un solo activo (por ejemplo, SpaceX), NO extraigas un único bloque gigante. En su lugar, identifica múltiples puntos clave de análisis de {DURACION_MIN} a {DURACION_MAX} segundos cada uno (por ejemplo, uno para la valuación, otro para los riesgos, otro para el soporte del precio) y extráelos como clips independientes y cortos.
- PROHIBIDO extraer clips de más de {DURACION_MAX} segundos o de menos de {DURACION_MIN} segundos. Cualquier propuesta fuera de este rango será descartada automáticamente.

DESCARTAR: clips huérfanos (sin activo al inicio), cortes abruptos (sin conclusión), dispersión (salta de un activo a otro sin cerrar), saludos, chistes, relleno con el chat.

TIMESTAMPS LITERALES: usá marcas que existan literalmente en el fragmento (HH:MM:SS o MM:SS). NO inventes.

SALIDA: SOLO un objeto JSON válido, sin texto extra ni markdown:
{{"clips_extraidos": [{{"activo": "GGAL", "timestamp_inicio": "00:15:20", "timestamp_fin": "00:16:45", "resumen_tesis": "Resumen en 1 oración de la tesis.", "tiene_conclusion_clara": true, "justificacion": "Empieza nombrando el activo, analiza el soporte y cierra con la recomendación."}}]}}

VALIDACIÓN: si no podés resumir la tesis en una oración o el bloque no cierra una idea, NO lo incluyas. Máximo {max_clips} clips de este fragmento, solo impecables.

FRAGMENTO:
{texto_chunk}"""

    for intento in range(2):
        try:
            text = gemini_post(prompt, temperature=0.25, timeout=120, logger=log)
            data = extraer_json_seguro(text)
            crudos = data.get("clips_extraidos") or data.get("clips") or []  # type: ignore[union-attr]
            return _parsear_clips_gemini(crudos)
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 429:
                raise
            log.warning("      ⚠️ Intento %d: %s", intento + 1, exc)
        except Exception as exc:
            log.warning("      ⚠️ Intento %d: respuesta no válida (%s). Reintentando...", intento + 1, exc)
            time.sleep(3)
    return [], 0


def obtener_clips_con_gemini(texto_para_gemini: str, video_path: Optional[Path] = None) -> list[dict]:
    """Analiza el vivo con Gemini por bloques de 10 min con persistencia anti-429."""
    log.info("🤖 Analizando el vivo con Gemini en bloques de 10 min (modo paciente)...")
    bloques = dividir_en_bloques(texto_para_gemini, minutos=10) or [texto_para_gemini]

    proc_path: Optional[Path] = None
    hechos: set[int] = set()
    clips: list[dict] = []
    if video_path is not None:
        proc_path = PROJECT_ROOT / "output" / "transcripciones" / f"{Path(video_path).stem}_proceso.json"
        hechos, clips = cargar_progreso_bloques(proc_path)
        if hechos:
            log.info(
                "   ↩️ Retomando proceso: %d/%d bloques ya hechos, %d clips guardados.",
                len(hechos), len(bloques), len(clips),
            )

    max_por_bloque = max(2, min(15, CANTIDAD_CLIPS // max(1, len(bloques)) + 2))
    descanso = float(os.environ.get("GEMINI_DESCANSO_BLOQUE", "30"))
    pendientes = False

    for bi, bloque in enumerate(bloques):
        if bi in hechos:
            continue
        log.info("   📦 Bloque %d/%d...", bi + 1, len(bloques))
        try:
            cb, desc = _gemini_clips_de_texto(bloque, max_por_bloque)
        except requests.HTTPError:
            log.warning("   ⏸️ Bloque %d: todas las keys sin cuota. Guardo el avance y freno (retomá más tarde).", bi + 1)
            pendientes = True
            break
        clips += cb
        hechos.add(bi)
        log.info("      ✅ %d clips válidos%s.", len(cb), f" (🚫 {desc} descartados)" if desc else "")
        if proc_path is not None:
            guardar_progreso_bloques(proc_path, hechos, clips)
        if bi < len(bloques) - 1:
            time.sleep(descanso)

    vistos: set[str] = set()
    unicos: list[dict] = []
    for c in clips:
        k = c.get("inicio", "")
        if k in vistos:
            continue
        vistos.add(k)
        unicos.append(c)

    if pendientes:
        log.warning("⚠️ Quedaron bloques sin procesar por falta de cuota. Volvé a correr más tarde y RETOMA solo lo que falta.")
    log.info("✅ Gemini: %d clips con tesis completa (de %d bloques analizados).", len(unicos), len(bloques))
    return unicos


def _construir_prompt_copys(lote: list[dict]) -> str:
    prompt = """Actúa como un Copywriter y Estratega de Redes Sociales de Élite para la marca de educación financiera y trading 'Estrategias LB'.
Tu objetivo es redactar copys de altísima conversión para Reels de Instagram, TikTok y YouTube Shorts en castellano de Argentina (voseo natural).

REGLAS DE COPYWRITING (Hacerlos más separados y profesionales):
1. ESTRUCTURA DEL COPY (Campo "copy"):
   - GANCHO INICIAL: Empieza con una frase corta e impactante en MAYÚSCULAS con emojis relevantes que despierte curiosidad o urgencia (ej: "🚨 ¿SE VIENE UN REBOTE EN YPF? 📈").
   - ESPACIADO DE PÁRRAFOS (CRÍTICO): Usa saltos de línea (párrafos separados con una línea en blanco) para separar el Gancho, la Explicación Breve y el Llamado a la Acción.
   - EXPLICACIÓN BREVE: Describe la tesis del clip de forma sumamente persuasiva y directa (1-2 oraciones cortas).
   - REGLA TERMINOLÓGICA: Usa siempre "rendimiento acumulado" (nunca "retorno promedio"). Todo el crédito analítico es de Estrategias LB.
   - LLAMADO A LA ACCIÓN (CTA): Termina con un párrafo separado invitando al usuario a seguir a la cuenta y unirse a la comunidad (ej: "👉 ¿Querés ver el análisis completo de este y otros activos? Seguinos en @EstrategiasLB y sumate a nuestra comunidad de trading. Link en bio.").
   - Longitud total de "copy" debe estar entre 250 y 450 caracteres.

2. HASHTAGS (Campo "hashtags"):
   - Genera exactamente 5 hashtags financieros estratégicos y de alto alcance, separados por espacios (ej: "#Trading #Cedears #Merval #Acciones #Finanzas").

REGLAS DE FORMATO (ESTRICTAS):
- Responde EXCLUSIVAMENTE con un objeto JSON válido. No uses markdown (no uses ```).
- Estructura: El JSON debe contener una lista "clips". Cada objeto debe tener exactamente: "idx", "copy" y "hashtags".

CLIPS A PROCESAR:
"""
    for clip in lote:
        prompt += f"\n--- CLIP #{clip['idx']} ---\n"
        prompt += f"PORTADA: {clip.get('titulo_portada') or clip.get('titulo', 'Clip')}\n"
        prompt += f"TRANSCRIPCIÓN:\n{clip['segmento_transcripcion']}\n"
    return prompt


def generar_copys_por_lotes(clips: list[dict], texto_completo: str) -> None:
    """Genera copy y hashtags para cada clip usando el rotador completo de keys Gemini."""
    log.info("🤖 Generando copys y hashtags por lotes...")

    if not has_gemini_keys():
        log.warning("⚠️ No hay API keys de Gemini configuradas en config/.env — omitiendo copys.")
        return

    for i, clip in enumerate(clips, 1):
        clip["idx"] = i
        clip["segmento_transcripcion"] = obtener_transcripcion_segmento(
            texto_completo, clip["inicio"], clip["fin"]
        )

    lotes = [clips[i : i + 5] for i in range(0, len(clips), 5)]

    for n_lote, lote in enumerate(lotes, 1):
        log.info("   👉 Lote %d/%d (clips %d–%d)...", n_lote, len(lotes), lote[0]["idx"], lote[-1]["idx"])
        prompt = _construir_prompt_copys(lote)

        lote_exitoso = False
        for intento in range(3):
            try:
                text = gemini_post(prompt, temperature=0.3, timeout=60, logger=log)
                data = extraer_json_seguro(text)
                for item in data.get("clips", []):  # type: ignore[union-attr]
                    item_idx = item.get("idx")
                    for c in lote:
                        if c["idx"] == item_idx:
                            c["copy"] = item.get("copy", "")
                            c["hashtags"] = item.get("hashtags", "")
                            break
                lote_exitoso = True
                break
            except Exception as exc:
                tiempo_espera = 5
                if isinstance(exc, requests.HTTPError) and exc.response is not None and exc.response.status_code == 429:
                    tiempo_espera = 25
                    log.warning("      ⚠️ Límite de cuota (429). Esperando %ds antes de reintentar...", tiempo_espera)
                else:
                    log.warning("      ⚠️ Intento %d fallido para lote %d: %s", intento + 1, n_lote, exc)
                time.sleep(tiempo_espera)

        if not lote_exitoso:
            log.error("      ❌ No se pudieron generar copys para el lote %d.", n_lote)
        elif n_lote < len(lotes):
            time.sleep(5)


# ─────────────────────────────────────────────────────────────────────────────
# [RENDER] Recorte y composición vertical en 1 solo pase
# ─────────────────────────────────────────────────────────────────────────────

def _obtener_palabras_clip(
    inicio_seg: float,
    fin_seg: float,
    idx: int,
    video_path: Path,
    palabras_maestras: Optional[list[Word]],
    modelo_ia,
    jerga: str,
) -> list[Word]:
    """Devuelve las palabras para el clip ajustadas a tiempo-cero."""
    if palabras_maestras is not None:
        log.info("   ✍️ Subtítulos desde transcripción maestra...")
        clip_words = [
            Word(w.word, w.start_time - inicio_seg, w.end_time - inicio_seg)
            for w in palabras_maestras
            if w.start_time >= inicio_seg and w.end_time <= fin_seg
        ]
        log.info("   ✅ %d palabras asociadas.", len(clip_words))
        return clip_words

    if modelo_ia is not None:
        log.info("   🎧 Transcribiendo este clip con Whisper...")
        audio_path = DIR_CLIPS / f"temp_audio_{idx}.flac"
        rc = run_silent([
            get_binary_path("ffmpeg"), "-y",
            "-ss", seconds_to_mmss(inicio_seg), "-to", seconds_to_mmss(fin_seg),
            "-i", str(video_path),
            "-vn", "-acodec", "flac", "-ar", "16000", "-ac", "1", str(audio_path),
        ])
        if rc.returncode != 0:
            log.warning("   ⚠️ FFmpeg no pudo extraer audio para Whisper.")
            return []
        try:
            transcript = transcribir_audio_whisper(audio_path, modelo_ia, jerga)
            raw_words = transcript.get("words", [])
            clip_words = [
                Word(corregir_jerga_financiera(w["word"]), w["start_time"], w["end_time"])
                for w in raw_words
            ]
            log.info("   ✅ Se extrajeron %d palabras con Whisper para este clip.", len(clip_words))
            return clip_words
        except Exception as exc:
            log.warning("   ⚠️ Error en Whisper local: %s", exc)
            return []
        finally:
            if audio_path.exists():
                audio_path.unlink()
    return []


def recortar_clip(
    video_path: Path,
    clip: dict,
    idx: int,
    palabras_maestras: Optional[list[Word]] = None,
    modelo_ia=None,
    jerga: str = "",
) -> None:
    """Recorta, compone en vertical, quema subtítulos y concatena cierre en 1 solo pase."""
    inicio = clip["inicio"]
    fin = clip["fin"]
    titulo = re.sub(r'[\\/*?:"<>|]', "", clip.get("titulo_tecnico") or clip.get("titulo", f"clip_{idx}"))
    titulo = titulo.replace(" ", "_")
    tema = re.sub(r'[\\/*?:"<>|]', "", clip.get("tema", "finanzas"))

    out_path = DIR_CLIPS / f"[Reel] #{idx:02d}_{tema}_{titulo}.mp4"

    inicio_seg = max(0.0, str_to_seconds(inicio) - MARGEN_INICIO)
    fin_seg = str_to_seconds(fin) + MARGEN_FIN
    ss_str = seconds_to_mmss(inicio_seg)
    to_str = seconds_to_mmss(fin_seg)

    log.info(
        "✂️  Cortando clip %d: %s (%s→%s) | con margen %s→%s",
        idx, titulo, inicio, fin, ss_str, to_str,
    )

    tmp_ass: Optional[Path] = None
    if GENERAR_SUBTITULOS:
        palabras_clip = _obtener_palabras_clip(
            inicio_seg, fin_seg, idx, video_path, palabras_maestras, modelo_ia, jerga
        )
        if palabras_clip:
            margin_v = (
                400
                if FORMATO_SALIDA in ("CROP_CENTRO", "BLUR_FIT", "FULL")
                else LAYOUT_CONFIG.margin_v_pixeles_desde_piso
            )
            ass_path = DIR_SUBS / f"sub_{idx}.ass"
            generar_ass_karaoke(palabras_clip, ass_path, 0.0, margin_v, style=SUB_STYLE)
            tmp_ass = Path.cwd() / f"temp_sub_{idx}.ass"
            shutil.copy(ass_path, tmp_ass)

    logo_marca_path: Optional[Path] = None
    if USAR_MARCA_DE_AGUA:
        candidato = NUEVO_LOGO if NUEVO_LOGO.exists() else (PROJECT_ROOT / "LOGO BLANCO.png")
        if candidato.exists():
            logo_marca_path = candidato

    try:
        renderizar_clip_con_cierre(
            video_path=video_path,
            out_path=out_path,
            inicio_seg=inicio_seg,
            fin_seg=fin_seg,
            formato=FORMATO_SALIDA,
            layout=LAYOUT_CONFIG,
            video_fondo=VIDEO_FONDO if VIDEO_FONDO.exists() else None,
            imagen_fondo=IMAGEN_FONDO if IMAGEN_FONDO.exists() else None,
            logos_abajo=LOGOS_ABAJO if LOGOS_ABAJO.exists() else None,
            logo_marca=logo_marca_path,
            ass_path=tmp_ass,
            cierre_path=VIDEO_CIERRE if VIDEO_CIERRE.exists() else None,
            vol_cierre=VOLUMEN_CIERRE,
            logger=log,
        )
    finally:
        if tmp_ass and tmp_ass.exists():
            try:
                tmp_ass.unlink()
            except OSError:
                pass


# ─────────────────────────────────────────────────────────────────────────────
# [EXPORT] Exportación de copys
# ─────────────────────────────────────────────────────────────────────────────

def exportar_copys_a_txt(clips: list[dict], directorio_salida: Path) -> None:
    """Exporta los copys profesionales generados a un archivo TXT."""
    log.info("📝 Generando archivo de Copys profesionales...")
    archivo_txt = directorio_salida / "copys_estrategias_lb.txt"

    contenido = (
        "==========================================\n"
        "🚀 COPYS Y TÍTULOS SUGERIDOS PARA REELS 🚀\n"
        "==========================================\n\n"
    )

    for i, clip in enumerate(clips, 1):
        titulo_tec = clip.get("titulo_tecnico") or clip.get("titulo", f"clip_{i}")
        titulo_portada = clip.get("titulo_portada", "TITULO PORTADA")
        copy_text = clip.get("copy", "No se generó copy.")
        hashtags = clip.get("hashtags", "#Trading #EstrategiasLB")
        tema = clip.get("tema", "finanzas")

        titulo_clean = re.sub(r'[\\/*?:"<>|]', "", titulo_tec).replace(" ", "_")
        tema_clean = re.sub(r'[\\/*?:"<>|]', "", tema)
        filename = f"[Reel] #{i:02d}_{tema_clean}_{titulo_clean}.mp4"

        contenido += f"--- CLIP #{i} | Archivo: {filename} ---\n"
        contenido += f"TÍTULO SUGERIDO: {titulo_portada}\n\n"
        contenido += f"{copy_text}\n\n"
        contenido += f"{hashtags}\n\n\n"

    try:
        archivo_txt.write_text(contenido, encoding="utf-8")
        log.info("✅ Archivo de copys guardado junto a los clips en: %s", archivo_txt)
    except Exception as exc:
        log.error("❌ Error al guardar el archivo de copys: %s", exc)


# ─────────────────────────────────────────────────────────────────────────────
# [MAIN] Orquestador principal
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    log.info("==========================================")
    log.info("🚀 CLIPEADOR ESTRATEGIAS LB")
    log.info("==========================================")

    preparar_carpetas()
    jerga_financiera = construir_prompt_financiero()

    video_path: Optional[Path] = None
    if VIDEO_LOCAL:
        p = Path(VIDEO_LOCAL)
        if p.exists():
            video_path = p
            log.info("📂 Usando video local: %s", video_path)

    if not video_path:
        if not URL_VIDEO or "TU_LINK_AQUI" in URL_VIDEO:
            log.error("❌ Error: Debes configurar URL_VIDEO o VIDEO_LOCAL.")
            sys.exit(1)
        video_path = descargar_video(URL_VIDEO, DIR_VIDEOS, logger=log)

    texto_para_gemini, palabras_maestras = cargar_transcripcion_cache(video_path, logger=log)

    subtitulos_locales = os.environ.get("SUBTITULOS_LOCALES", "").strip()
    modelo_ia = None

    if not texto_para_gemini and subtitulos_locales and Path(subtitulos_locales).exists():
        log.info("📖 Cargando subtítulos locales desde: %s", subtitulos_locales)
        try:
            texto_para_gemini, palabras_maestras = parse_subtitle_file_to_words(
                Path(subtitulos_locales), transform_fn=corregir_jerga_financiera, logger=log
            )
            if texto_para_gemini:
                log.info("🎉 Subtítulos locales cargados (%d palabras).", len(palabras_maestras))
        except Exception as exc:
            log.warning("⚠️ Error al cargar subtítulos locales: %s", exc)

    if not texto_para_gemini and not VIDEO_LOCAL and URL_VIDEO:
        texto_para_gemini, palabras_maestras = descargar_transcripcion_youtube(
            URL_VIDEO, transform_fn=corregir_jerga_financiera, logger=log
        )
        if texto_para_gemini:
            log.info("🎉 Subtítulos de YouTube cargados (%d palabras).", len(palabras_maestras))

    if not texto_para_gemini:
        log.warning("⚠️ Sin subtítulos disponibles. Iniciando transcripción local con Whisper...")
        try:
            modelo_ia = cargar_modelo_whisper(MODELO_WHISPER, CANTIDAD_HILOS_CPU, logger=log)
        except ImportError:
            log.error("❌ Error: Whisper/PyTorch no están disponibles en este entorno.")
            sys.exit(1)

        texto_para_gemini, palabras_maestras = generar_transcripcion_maestra(
            video_path=video_path,
            modelo_ia=modelo_ia,
            jerga=jerga_financiera,
            dir_videos=DIR_VIDEOS,
            omitir_minutos=OMITIR_MINUTOS_INICIO,
            transform_fn=corregir_jerga_financiera,
            logger=log,
        )
        guardar_transcripcion_cache(video_path, texto_para_gemini, palabras_maestras, logger=log)

    if OMITIR_MINUTOS_INICIO > 0.0 and texto_para_gemini:
        log.info("⏳ Filtrando transcripción para omitir los primeros %s minutos...", OMITIR_MINUTOS_INICIO)
        texto_para_gemini = filtrar_transcripcion_por_inicio(texto_para_gemini, OMITIR_MINUTOS_INICIO)

    if USAR_CLIPS_MANUALES:
        clips_env = os.environ.get("CLIPS_MANUALES_DATA")
        if clips_env:
            try:
                clips_detectados = json.loads(clips_env)
                log.info("📋 Usando %d clips configurados manualmente desde la interfaz...", len(clips_detectados))
            except Exception as exc:
                log.warning("⚠️ Error al procesar clips manuales: %s. Generando fallback dinámico...", exc)
                clips_detectados = generar_clips_fallback_dinamico(video_path)
        else:
            log.info("📋 Usando la lista de clips por defecto (CLIPS_FALLBACK)...")
            clips_detectados = CLIPS_FALLBACK
    else:
        clips_detectados = obtener_clips_con_gemini(texto_para_gemini, video_path)
        if not clips_detectados:
            log.error("==========================================")
            log.error("❌ Gemini no entregó clips válidos (todas las keys sin cuota, o ningún bloque cerró una tesis).")
            log.error("   NO se genera nada para no entregar clips basura.")
            log.error("   Qué hacer: (1) esperá unos minutos y volvé a correr — RETOMA donde quedó;")
            log.error("              (2) agregá más API keys en config/.env (cuentas distintas).")
            log.error("==========================================")
            return

    generar_copys_por_lotes(clips_detectados, texto_para_gemini)
    exportar_copys_a_txt(clips_detectados, DIR_CLIPS)

    log.info("\n🎬 Iniciando recortes en 1 solo pase para %d clips...", len(clips_detectados))
    for i, clip in enumerate(clips_detectados, 1):
        recortar_clip(
            video_path,
            clip,
            i,
            palabras_maestras=palabras_maestras,
            modelo_ia=modelo_ia,
            jerga=jerga_financiera,
        )

    try:
        from upload_drive import subir_todos_los_clips

        log.info("\n☁️ Iniciando subida automática a Google Drive...")
        subir_todos_los_clips(DIR_CLIPS)
    except Exception as exc:
        log.warning("\n⚠️ Omitiendo subida a Drive o configuración pendiente: %s", exc)

    if video_path is not None:
        proc_path = PROJECT_ROOT / "output" / "transcripciones" / f"{Path(video_path).stem}_proceso.json"
        limpiar_progreso_bloques(proc_path)

    log.info("\n==========================================")
    log.info("🎉 ¡PROCESO COMPLETADO!")
    log.info("Tus clips están listos en: %s", DIR_CLIPS)
    log.info("==========================================")


if __name__ == "__main__":
    main()
