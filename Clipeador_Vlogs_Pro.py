#!/usr/bin/env python3
"""
Clipeador de Vlogs Pro 🎬🚀
Descarga un video estándar de YouTube, transcribe, detecta los mejores momentos de vlog
con Gemini y renderiza Reels/Shorts verticales (incluyendo CROP_INTELIGENTE por caras).

Usa el paquete compartido `core/`:
  - core.gemini_client : rotación paciente de hasta 10 keys + freeze 429 + persistencia
  - core.downloader    : descarga yt-dlp en temp anti-OneDrive + subtítulos YT manuales primero
  - core.transcriber   : Whisper local + caché JSON
  - core.video_engine  : auto-enfoque OpenCV dinámico (cualquier resolución) + GPU/CPU + ASS karaoke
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
    filtrar_transcripcion_por_inicio,
    generar_transcripcion_maestra,
    guardar_transcripcion_cache,
    transcribir_audio_whisper,
)
from core.video_engine import (
    SplitLayoutConfig,
    SubtitleStyleConfig,
    calcular_crop_x_optimo,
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
DIR_CLIPS = PROJECT_ROOT / "clips_vlogs"
DIR_SUBS = PROJECT_ROOT / "output" / "subtitulos"
DIR_ASSETS = PROJECT_ROOT / "assets"

# ── Assets gráficos ───────────────────────────────────────────────────────────
VIDEO_FONDO = DIR_ASSETS / "FONDO PARA REELS.mp4"
IMAGEN_FONDO = DIR_ASSETS / "fondo_estatico.jpg"
LOGOS_ABAJO = DIR_ASSETS / "logos_abajo_vlog.png"
NUEVO_LOGO = DIR_ASSETS / "logo_marca_vlog.png"

_posible_cierre = DIR_ASSETS / "cierre del reel.mp4"
VIDEO_CIERRE = _posible_cierre if _posible_cierre.exists() else (DIR_ASSETS / "CIERRE DE REEL YOUTUBE.mp4")

# ── Parámetros de proceso ─────────────────────────────────────────────────────
URL_VIDEO = os.environ.get("URL_VIDEO", "")
VIDEO_LOCAL = os.environ.get("VIDEO_LOCAL", "")
USAR_CLIPS_MANUALES = os.environ.get("USAR_CLIPS_MANUALES", "False").lower() == "true"
USAR_CIERRE_VLOGS = os.environ.get("USAR_CIERRE_VLOGS", "False").lower() == "true"

CANTIDAD_CLIPS = int(os.environ.get("CANTIDAD_CLIPS", "15"))
DURACION_MIN = int(os.environ.get("DURACION_MIN", "30"))
DURACION_MAX = int(os.environ.get("DURACION_MAX", "60"))


def _obtener_omitir_minutos_defecto(url: str) -> float:
    m = re.search(r"[?&]t=(\d+)s?", url)
    if m:
        return float(m.group(1)) / 60.0
    return 0.0


OMITIR_MINUTOS_INICIO = float(
    os.environ.get("OMITIR_MINUTOS_INICIO", str(_obtener_omitir_minutos_defecto(URL_VIDEO)))
)

MARGEN_INICIO = float(os.environ.get("MARGEN_INICIO", "1.5"))
MARGEN_FIN = float(os.environ.get("MARGEN_FIN", "1.0"))

CANTIDAD_HILOS_CPU = int(os.environ.get("CANTIDAD_HILOS_CPU", "4"))
MODELO_WHISPER = os.environ.get("MODELO_WHISPER", "small")

USAR_MARCA_DE_AGUA = os.environ.get("USAR_MARCA_DE_AGUA", "False").lower() == "true"
GENERAR_SUBTITULOS = os.environ.get("GENERAR_SUBTITULOS", "False").lower() == "true"
FORMATO_SALIDA = os.environ.get("FORMATO_SALIDA", "CROP_CENTRO")
DESFASE_SUBTITULOS = float(os.environ.get("DESFASE_SUBTITULOS", "0.0"))
VOLUMEN_CIERRE = os.environ.get("VOLUMEN_CIERRE", "0.6").strip() or "0.6"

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

SUB_STYLE = SubtitleStyleConfig(
    font=os.environ.get("SUB_FONT", "Arial"),
    size=int(os.environ.get("SUB_SIZE", "52")),
    color_pri=os.environ.get("SUB_COLOR_PRI", "&H00FFFFFF"),
    color_sec=os.environ.get("SUB_COLOR_SEC", "&H0000FFFF"),
    outline=int(os.environ.get("SUB_OUTLINE", "3")),
    desfase=DESFASE_SUBTITULOS,
)

CLIPS_FALLBACK: list[dict] = [
    {"inicio": "0:10", "fin": "0:55", "titulo": "momento_vlog_1", "tema": "vlog"},
    {"inicio": "0:55", "fin": "1:40", "titulo": "momento_vlog_2", "tema": "vlog"},
    {"inicio": "1:40", "fin": "2:25", "titulo": "momento_vlog_3", "tema": "vlog"},
    {"inicio": "2:25", "fin": "3:10", "titulo": "momento_vlog_4", "tema": "vlog"},
    {"inicio": "3:10", "fin": "3:55", "titulo": "momento_vlog_5", "tema": "vlog"},
]

JERGA_VLOGS = (
    "vlog, Barrio Chino, Buenos Aires, novio, Deni Bruschi, "
    "divertido, anécdota, comida, risas, recorrido, paseo, cotidiano."
)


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

    inicio_util = OMITIR_MINUTOS_INICIO * 60.0 + 30
    fin_util = duracion - 30
    if fin_util <= inicio_util + 30:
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
            "titulo": f"clip_vlog_auto_{i + 1:02d}",
            "titulo_tecnico": f"clip_vlog_auto_{i + 1:02d}",
            "tema": "vlog",
        })
    return clips


# ─────────────────────────────────────────────────────────────────────────────
# [GEMINI] Detección de momentos virales de vlogs y copys
# ─────────────────────────────────────────────────────────────────────────────

def _parsear_clips_gemini(crudos: list) -> tuple[list[dict], int]:
    """Convierte el JSON de Gemini a clips internos para vlogs."""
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
            max_lim = int(DURACION_MAX * 1.6)
            if dur < min_lim or dur > max_lim:
                log.warning(
                    "      ⚠️ Descartando clip '%s' por duración: %.1fs (permitido: %d-%d)",
                    c.get("activo", "vlog"), dur, DURACION_MIN, DURACION_MAX,
                )
                descartados += 1
                continue
        except Exception:
            pass

        if c.get("tiene_conclusion_clara") is False:
            descartados += 1
            continue
        resumen = str(c.get("resumen_tesis") or c.get("resumen_de_tesis") or c.get("resumen") or "").strip()
        justif = str(c.get("justificacion") or c.get("justificacion_del_corte") or "").strip()
        if not resumen and not justif:
            descartados += 1
            continue

        activo = str(c.get("activo") or c.get("activo_o_tema") or c.get("tema") or "vlog").strip()
        slug = re.sub(r"[^a-z0-9]+", "_", activo.lower()).strip("_")[:30] or "vlog"
        clips.append({
            "inicio": ini,
            "fin": fin,
            "titulo_tecnico": slug,
            "titulo_portada": f"🎬 {activo.upper()}",
            "tema": "vlog",
            "resumen": resumen or justif,
        })
    return clips, descartados


def _gemini_clips_de_texto(texto_chunk: str, max_clips: int) -> tuple[list[dict], int]:
    prompt = f"""Sos un Productor de Contenido y Editor Estrella de VLOGS de YouTube y TikTok. Tu especialidad es recortar videos largos (vlogs cotidianos, viajes, comidas, humor, paseos) para extraer los fragmentos más divertidos, con alto gancho, risas, anécdotas, bromas o momentos llamativos.

Leé este fragmento de la transcripción y detectá los momentos de mayor impacto y valor de entretenimiento.

PRIORIDAD DE CRITERIO DE SELECCIÓN DE CLIPS (VLOG VIRAL):
1. MOMENTOS ENTRETENIDOS, INTERESANTES O DE ACCIÓN: Degustaciones de comida y bebidas, paseos, descubrimientos de lugares, interacciones graciosas o dinámicas con el entorno o personas.
2. ANÉCDOTAS PERSONALES, HISTORIAS Y DIÁLOGOS: Historias graciosas, opiniones cómicas, charlas relajadas o chistes divertidos.
3. EXPRESIONES DE EMOCION O ALTA ENERGÍA: Risas genuinas, sorpresa, sustos o momentos de comedia.
4. MOMENTOS CLAVE DEL VLOG: Cualquier parte donde ocurra algo interesante que se entienda y tenga enganche.

REGLAS DE DURACIÓN Y SENTIDO:
- INICIO CON GANCHO: Arrancá el clip justo cuando se presenta una situación curiosa, se inicia la anécdota, se presenta el plato, se cuenta la broma, o empieza un diálogo entretenido. Evitá empezar en el medio de una frase sin sentido.
- DESARROLLO DINÁMICO: Debe sostener el interés y entenderse por sí mismo.
- CIERRE CON REMATE: Termina con el remate de la anécdota, una risa, la reacción final, o el veredicto del plato. NUNCA cortes la idea por la mitad.
- Duración sugerida: entre {DURACION_MIN} y {DURACION_MAX} segundos. Priorizá siempre que la idea empiece y termine de forma natural (se permite excederse hasta un 60% de la duración máxima para cerrar bien la escena).

REGLAS VISUALES OBLIGATORIAS (basándote en el flujo de la conversación):
- EVITAR IMÁGENES VACÍAS Y B-ROLL SIN PERSONAS: Descartá segmentos donde parece que solo hay silencio o donde no hay conversación ni narración protagónica.
- EXCLUSIÓN DE TRÁNSITO O PLANOS DETALLE LARGOS: No elijas momentos de silencio donde solo se describe el viaje sin acción ni voz.

DESCARTAR: silencios largos, charlas de relleno técnico sin humor, transiciones aburridas o momentos que requieran demasiado contexto previo para entenderse.

TIMESTAMPS LITERALES: usá marcas que existan literalmente en el fragmento (HH:MM:SS o MM:SS). NO inventes.

SALIDA: SOLO un objeto JSON válido, sin texto extra ni markdown:
{{"clips_extraidos": [{{"activo": "tema_del_momento", "timestamp_inicio": "00:15:20", "timestamp_fin": "00:16:15", "resumen_tesis": "Resumen divertido del momento en una frase.", "tiene_conclusion_clara": true, "justificacion": "Empieza cuando presenta el plato, muestra la reacción al comer y concluye con la risa final."}}]}}

VALIDACIÓN: Sé generoso. Tu objetivo es proponer hasta {max_clips} clips que resulten divertidos o interesantes.

FRAGMENTO:
{texto_chunk}"""

    for intento in range(2):
        try:
            text = gemini_post(prompt, temperature=0.40, timeout=120, logger=log)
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
    """Analiza el vlog con Gemini por bloques de 10 min, con persistencia."""
    log.info("🤖 Analizando el vlog con Gemini en bloques de 10 min (modo paciente)...")
    bloques = dividir_en_bloques(texto_para_gemini, minutos=10) or [texto_para_gemini]

    proc_path: Optional[Path] = None
    hechos: set[int] = set()
    clips: list[dict] = []
    if video_path is not None:
        proc_path = PROJECT_ROOT / "output" / "transcripciones" / f"{Path(video_path).stem}_vlog_proceso.json"
        hechos, clips = cargar_progreso_bloques(proc_path)
        if hechos:
            log.info(
                "   ↩️ Retomando proceso: %d/%d bloques ya hechos, %d clips guardados.",
                len(hechos), len(bloques), len(clips),
            )

    max_por_bloque = max(5, min(25, (CANTIDAD_CLIPS * 2) // max(1, len(bloques)) + 3))
    descanso = float(os.environ.get("GEMINI_DESCANSO_BLOQUE", "30"))
    pendientes = False

    for bi, bloque in enumerate(bloques):
        if bi in hechos:
            continue
        log.info("   📦 Bloque %d/%d...", bi + 1, len(bloques))
        try:
            cb, desc = _gemini_clips_de_texto(bloque, max_por_bloque)
        except requests.HTTPError:
            log.warning("   ⏸️ Bloque %d: todas las keys sin cuota. Guardando avance.", bi + 1)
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

    if len(unicos) > CANTIDAD_CLIPS:
        log.info("✂️ Limitando de %d clips encontrados a los %d mejores pedidos...", len(unicos), CANTIDAD_CLIPS)
        unicos = unicos[:CANTIDAD_CLIPS]

    if pendientes:
        log.warning("⚠️ Quedaron bloques sin procesar por falta de cuota.")
    log.info("✅ Gemini: %d clips con estructura completa (de %d bloques analizados).", len(unicos), len(bloques))
    return unicos


def _construir_prompt_copys(lote: list[dict]) -> str:
    prompt = """Actúa como un Copywriter y Editor Creativo de VLOGS para Instagram Reels, TikTok y YouTube Shorts en castellano de Argentina (voseo natural).
Tu objetivo es redactar copys casuales, entretenidos y de alto enganche (engagement) para cada clip.

REGLAS DE COPYWRITING (Hacerlos separados, fluidos y divertidos):
1. ESTRUCTURA DEL COPY (Campo "copy"):
   - GANCHO INICIAL: Empieza con una frase corta, divertida o intrigante en MAYÚSCULAS con emojis llamativos (ej: "🤣 ¡NO PUEDE SER LO QUE PASÓ! 🇨🇳").
   - ESPACIADO DE PÁRRAFOS: Separa el gancho, la explicación humorística/curiosa y la llamada a la acción con saltos de línea (párrafos separados con línea en blanco).
   - EXPLICACIÓN DIVERTIDA: Describe la situación graciosa o curiosa del clip con un tono cómplice, divertido y muy de vlog (1-2 oraciones cortas).
   - LLAMADO A LA ACCIÓN (CTA): Invita a los usuarios de forma natural a interactuar o seguir el canal (ej: "👉 ¿Vos te animarías a probar esto? Contanos acá abajo. ¡Seguinos para más vlogs cotidianos!").
   - Longitud total de "copy" debe estar entre 180 y 350 caracteres.

2. HASHTAGS (Campo "hashtags"):
   - Genera exactamente 5 hashtags virales y relevantes para el tema del vlog (ej: "#Vlog #Humor #BarrioChino #Viajes #Reels").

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
    """Genera copy y hashtags casuales usando el rotador completo de keys Gemini."""
    log.info("🤖 Generando copys y hashtags por lotes para Vlogs...")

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
                    log.warning("      ⚠️ Límite de cuota (429). Esperando %ds...", tiempo_espera)
                else:
                    log.warning("      ⚠️ Intento %d fallido para lote %d: %s", intento + 1, n_lote, exc)
                time.sleep(tiempo_espera)

        if not lote_exitoso:
            log.error("      ❌ No se pudieron generar copys para el lote %d.", n_lote)
        elif n_lote < len(lotes):
            time.sleep(5)


# ─────────────────────────────────────────────────────────────────────────────
# [RENDER] Recorte y composición vertical con auto-enfoque dinámico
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
    if palabras_maestras is not None:
        return [
            Word(w.word, w.start_time - inicio_seg, w.end_time - inicio_seg)
            for w in palabras_maestras
            if w.start_time >= inicio_seg and w.end_time <= fin_seg
        ]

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
            return []
        try:
            transcript = transcribir_audio_whisper(audio_path, modelo_ia, jerga)
            raw_words = transcript.get("words", [])
            return [Word(w["word"], w["start_time"], w["end_time"]) for w in raw_words]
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
    """Recorta, compone en vertical (con CROP_INTELIGENTE si corresponde) y renderiza."""
    inicio = clip["inicio"]
    fin = clip["fin"]
    titulo = re.sub(r'[\\/*?:"<>|]', "", clip.get("titulo_tecnico") or clip.get("titulo", f"clip_{idx}"))
    titulo = titulo.replace(" ", "_")
    tema = re.sub(r'[\\/*?:"<>|]', "", clip.get("tema", "vlog"))

    out_path = DIR_CLIPS / f"[Vlog_Reel] #{idx:02d}_{tema}_{titulo}.mp4"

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
                420
                if FORMATO_SALIDA in ("CROP_CENTRO", "CROP_INTELIGENTE", "BLUR_FIT", "FULL")
                else LAYOUT_CONFIG.margin_v_pixeles_desde_piso
            )
            ass_path = DIR_SUBS / f"sub_vlog_{idx}.ass"
            generar_ass_karaoke(palabras_clip, ass_path, 0.0, margin_v, style=SUB_STYLE)
            tmp_ass = Path.cwd() / f"temp_sub_vlog_{idx}.ass"
            shutil.copy(ass_path, tmp_ass)

    logo_marca_path: Optional[Path] = None
    if USAR_MARCA_DE_AGUA:
        candidato = NUEVO_LOGO if NUEVO_LOGO.exists() else (PROJECT_ROOT / "LOGO BLANCO.png")
        if candidato.exists():
            logo_marca_path = candidato

    crop_x: Optional[int] = None
    if FORMATO_SALIDA == "CROP_INTELIGENTE":
        try:
            crop_x = calcular_crop_x_optimo(video_path, inicio_seg, fin_seg, logger=log)
        except Exception as exc:
            log.warning("   ⚠️ Error al calcular auto-enfoque inteligente: %s. Usando centro.", exc)
            crop_x = None

    try:
        renderizar_clip_con_cierre(
            video_path=video_path,
            out_path=out_path,
            inicio_seg=inicio_seg,
            fin_seg=fin_seg,
            formato=FORMATO_SALIDA,
            layout=LAYOUT_CONFIG,
            video_fondo=VIDEO_FONDO if (FORMATO_SALIDA == "SPLIT" and VIDEO_FONDO.exists()) else None,
            imagen_fondo=IMAGEN_FONDO if (FORMATO_SALIDA == "SPLIT" and IMAGEN_FONDO.exists()) else None,
            logos_abajo=LOGOS_ABAJO if LOGOS_ABAJO.exists() else None,
            logo_marca=logo_marca_path,
            ass_path=tmp_ass,
            crop_x=crop_x,
            cierre_path=VIDEO_CIERRE if (USAR_CIERRE_VLOGS and VIDEO_CIERRE.exists()) else None,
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
    log.info("📝 Generando archivo de Copys sugeridos...")
    archivo_txt = directorio_salida / "copys_vlogs.txt"

    contenido = (
        "==========================================\n"
        "🚀 COPYS Y TÍTULOS SUGERIDOS PARA VLOGS 🚀\n"
        "==========================================\n\n"
    )

    for i, clip in enumerate(clips, 1):
        titulo_tec = clip.get("titulo_tecnico") or clip.get("titulo", f"clip_{i}")
        titulo_portada = clip.get("titulo_portada", "TITULO REEL")
        copy_text = clip.get("copy", "No se generó copy.")
        hashtags = clip.get("hashtags", "#Vlog #Humor #Shorts")
        tema = clip.get("tema", "vlog")

        titulo_clean = re.sub(r'[\\/*?:"<>|]', "", titulo_tec).replace(" ", "_")
        tema_clean = re.sub(r'[\\/*?:"<>|]', "", tema)
        filename = f"[Vlog_Reel] #{i:02d}_{tema_clean}_{titulo_clean}.mp4"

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
    log.info("🎬 CLIPEADOR DE VLOGS PRO")
    log.info("==========================================")

    preparar_carpetas()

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
                Path(subtitulos_locales), logger=log
            )
            if texto_para_gemini:
                log.info("🎉 Subtítulos locales cargados (%d palabras).", len(palabras_maestras))
        except Exception as exc:
            log.warning("⚠️ Error al cargar subtítulos locales: %s", exc)

    if not texto_para_gemini and not VIDEO_LOCAL and URL_VIDEO:
        texto_para_gemini, palabras_maestras = descargar_transcripcion_youtube(
            URL_VIDEO, logger=log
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
            jerga=JERGA_VLOGS,
            dir_videos=DIR_VIDEOS,
            omitir_minutos=OMITIR_MINUTOS_INICIO,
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
            log.error("❌ Gemini no entregó clips válidos. Freno el proceso.")
            log.error("==========================================")
            return

    generar_copys_por_lotes(clips_detectados, texto_para_gemini)
    exportar_copys_a_txt(clips_detectados, DIR_CLIPS)

    log.info("\n🎬 Iniciando recortes rápidos para %d clips...", len(clips_detectados))
    for i, clip in enumerate(clips_detectados, 1):
        recortar_clip(
            video_path,
            clip,
            i,
            palabras_maestras=palabras_maestras,
            modelo_ia=modelo_ia,
            jerga=JERGA_VLOGS,
        )

    try:
        from upload_drive import subir_todos_los_clips

        log.info("\n☁️ Iniciando subida automática a Google Drive...")
        subir_todos_los_clips(DIR_CLIPS)
    except Exception as exc:
        log.warning("\n⚠️ Omitiendo subida a Drive o configuración pendiente: %s", exc)

    if video_path is not None:
        proc_path = PROJECT_ROOT / "output" / "transcripciones" / f"{Path(video_path).stem}_vlog_proceso.json"
        limpiar_progreso_bloques(proc_path)

    log.info("\n==========================================")
    log.info("🎉 ¡PROCESO COMPLETADO!")
    log.info("Tus clips de vlogs están listos en: %s", DIR_CLIPS)
    log.info("==========================================")


if __name__ == "__main__":
    main()
