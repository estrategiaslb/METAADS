import os
import sys
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import time
import json
from pathlib import Path

def cargar_env():
    env_path = Path(__file__).parent / "config" / ".env"
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    key, _, val = line.partition("=")
                    k = key.strip()
                    if k not in os.environ:
                        os.environ[k] = val.strip()

cargar_env()

class ClipeadorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Estrategias LB — Clipeador Pro \U0001f3ac")
        self.root.geometry("1100x900")
        self.root.configure(bg="#060d1a")
        self.proceso_activo = None
        self.hilo_lectura = None
        self.color_bg = "#060d1a"
        self.color_card = "#0d1f38"
        self.color_border = "#1a3a5c"
        self.color_accent = "#2196f3"
        self.color_accent_hover = "#1565c0"
        self.color_text = "#e8f4ff"
        self.color_text_muted = "#7aadcc"
        self.color_console_bg = "#04101e"
        self.color_console_fg = "#4dd0e1"
        self.font_title = ("Segoe UI", 16, "bold")
        self.font_header = ("Segoe UI", 10, "bold")
        self.font_body = ("Segoe UI", 9)
        self.font_btn = ("Segoe UI", 10, "bold")
        self.font_console = ("Consolas", 9)
        self.crear_interfaz()
        self.aplicar_estilos_ttk()

    def aplicar_estilos_ttk(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure("TCombobox", fieldbackground=self.color_bg, background=self.color_card,
                        foreground=self.color_text, bordercolor=self.color_border, arrowcolor=self.color_accent)
        style.map("TCombobox", fieldbackground=[("readonly", self.color_bg)], foreground=[("readonly", self.color_text)])
        style.configure("TNotebook", background=self.color_bg, bordercolor=self.color_border)
        style.configure("TNotebook.Tab", background=self.color_card, foreground=self.color_text_muted,
                        bordercolor=self.color_border, padding=[10, 4])
        style.map("TNotebook.Tab", background=[("selected", self.color_accent)], foreground=[("selected", "#ffffff")])

    def crear_interfaz(self):
        header_frame = tk.Frame(self.root, bg=self.color_bg, pady=8)
        header_frame.pack(fill="x", padx=25)
        tk.Label(header_frame, text="\U0001f4ca ESTRATEGIAS LB — CLIPEADOR FINANCIERO PRO",
                 font=self.font_title, fg=self.color_accent, bg=self.color_bg).pack(anchor="w")
        tk.Label(header_frame, text="Generador inteligente de clips virales con IA · Subtitulos animados · Edicion automatica",
                 font=self.font_body, fg=self.color_text_muted, bg=self.color_bg).pack(anchor="w", pady=(2, 0))

        main_config_frame = tk.Frame(self.root, bg=self.color_card, highlightbackground=self.color_border, highlightthickness=1, bd=0)
        main_config_frame.pack(fill="x", padx=25, pady=(0, 10))
        grid_frame = tk.Frame(main_config_frame, bg=self.color_card, padx=12, pady=12)
        grid_frame.pack(fill="both", expand=True)
        grid_frame.columnconfigure(0, weight=1)
        grid_frame.columnconfigure(1, weight=1)

        col1 = tk.Frame(grid_frame, bg=self.color_card, padx=5)
        col1.grid(row=0, column=0, sticky="nsew")

        tk.Label(col1, text="Enlace del Video de YouTube:", font=self.font_header, fg=self.color_text, bg=self.color_card).pack(anchor="w", pady=(0, 2))
        self.entry_url = tk.Entry(col1, font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                  insertbackground=self.color_text, bd=0, highlightbackground=self.color_border, highlightthickness=1)
        self.entry_url.pack(fill="x", pady=(0, 10), ipady=5)
        self.entry_url.insert(0, "https://www.youtube.com/watch?v=cvBkKNIvA-Y")

        tk.Label(col1, text="Modo de Seleccion de Clips:", font=self.font_header, fg=self.color_text, bg=self.color_card).pack(anchor="w", pady=(0, 2))
        self.var_modo = tk.StringVar(value="auto")
        tk.Radiobutton(col1, text="\U0001f916 Automatico (Gemini AI detecta los mejores momentos)", variable=self.var_modo,
                       value="auto", font=self.font_body, fg=self.color_text, bg=self.color_card,
                       activebackground=self.color_card, activeforeground=self.color_accent,
                       selectcolor=self.color_bg, command=self.toggle_modo).pack(anchor="w", pady=(0, 2))
        tk.Radiobutton(col1, text="\U0001f4cb Manual (Carga tus propios clips o usa los fallbacks)", variable=self.var_modo,
                       value="manual", font=self.font_body, fg=self.color_text, bg=self.color_card,
                       activebackground=self.color_card, activeforeground=self.color_accent,
                       selectcolor=self.color_bg, command=self.toggle_modo).pack(anchor="w", pady=(0, 10))

        tk.Label(col1, text="Modelo de Transcripcion (Whisper):", font=self.font_header, fg=self.color_text, bg=self.color_card).pack(anchor="w", pady=(0, 2))
        self.combo_whisper = ttk.Combobox(col1, values=["tiny", "base", "small", "medium", "large"], state="readonly", font=self.font_body)
        self.combo_whisper.pack(fill="x", pady=(0, 10), ipady=2)
        self.combo_whisper.set("base")

        dur_frame = tk.Frame(col1, bg=self.color_card)
        dur_frame.pack(fill="x", pady=(0, 10))
        dur_frame.columnconfigure(0, weight=1)
        dur_frame.columnconfigure(1, weight=1)
        self.lbl_cant = tk.Label(dur_frame, text="Cantidad Clips:", font=self.font_header, fg=self.color_text, bg=self.color_card)
        self.lbl_cant.grid(row=0, column=0, sticky="w", pady=(0, 2))
        self.spin_cant = tk.Spinbox(dur_frame, from_=5, to=60, font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                    bd=0, highlightbackground=self.color_border, highlightthickness=1, width=10, justify="center")
        self.spin_cant.grid(row=1, column=0, sticky="w", ipady=3)
        self.spin_cant.delete(0, "end"); self.spin_cant.insert(0, "10")
        tk.Label(dur_frame, text="Margenes Corte (seg):", font=self.font_header, fg=self.color_text, bg=self.color_card).grid(row=0, column=1, sticky="w", pady=(0, 2), padx=(10, 0))
        margin_sub = tk.Frame(dur_frame, bg=self.color_card)
        margin_sub.grid(row=1, column=1, sticky="w", padx=(10, 0))
        self.spin_margin_in = tk.Spinbox(margin_sub, from_=0.0, to=15.0, increment=0.5, font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                         bd=0, highlightbackground=self.color_border, highlightthickness=1, width=6, justify="center")
        self.spin_margin_in.pack(side="left", ipady=3)
        self.spin_margin_in.delete(0, "end"); self.spin_margin_in.insert(0, "5.0")
        self.spin_margin_out = tk.Spinbox(margin_sub, from_=0.0, to=10.0, increment=0.5, font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                          bd=0, highlightbackground=self.color_border, highlightthickness=1, width=6, justify="center")
        self.spin_margin_out.pack(side="left", padx=(5, 0), ipady=3)
        self.spin_margin_out.delete(0, "end"); self.spin_margin_out.insert(0, "0.5")

        tk.Label(col1, text="Duracion de Clips (segundos Min - Max):", font=self.font_header, fg=self.color_text, bg=self.color_card).pack(anchor="w", pady=(0, 2))
        range_frame = tk.Frame(col1, bg=self.color_card)
        range_frame.pack(fill="x", pady=(0, 5))
        self.spin_dur_min = tk.Spinbox(range_frame, from_=10, to=180, font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                       bd=0, highlightbackground=self.color_border, highlightthickness=1, width=12, justify="center")
        self.spin_dur_min.pack(side="left", ipady=3)
        self.spin_dur_min.delete(0, "end"); self.spin_dur_min.insert(0, "45")
        tk.Label(range_frame, text=" a ", font=self.font_body, fg=self.color_text, bg=self.color_card).pack(side="left", padx=5)
        self.spin_dur_max = tk.Spinbox(range_frame, from_=15, to=300, font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                       bd=0, highlightbackground=self.color_border, highlightthickness=1, width=12, justify="center")
        self.spin_dur_max.pack(side="left", ipady=3)
        self.spin_dur_max.delete(0, "end"); self.spin_dur_max.insert(0, "95")

        col2 = tk.Frame(grid_frame, bg=self.color_card, padx=15)
        col2.grid(row=0, column=1, sticky="nsew")

        tk.Label(col2, text="Diseno (Formato de Salida):", font=self.font_header, fg=self.color_text, bg=self.color_card).pack(anchor="w", pady=(0, 2))
        self.combo_layout = ttk.Combobox(col2,
            values=["SPLIT (Financiero: Camara + Pantalla)", "CROP_CENTRO (Celular centrado)",
                    "BLUR_FIT (Centrado con fondo borroso)", "FULL (Lienzo completo con barras)"],
            state="readonly", font=self.font_body)
        self.combo_layout.pack(fill="x", pady=(0, 10), ipady=2)
        self.combo_layout.set("SPLIT (Financiero: Camara + Pantalla)")
        self.combo_layout.bind("<<ComboboxSelected>>", self.on_layout_changed)

        checks_frame = tk.Frame(col2, bg=self.color_card)
        checks_frame.pack(anchor="w", pady=(0, 10))
        self.var_subtitles = tk.BooleanVar(value=True)
        tk.Checkbutton(checks_frame, text="Generar Subtitulos Animados", variable=self.var_subtitles,
                       font=self.font_body, fg=self.color_text, bg=self.color_card,
                       activebackground=self.color_card, activeforeground=self.color_accent,
                       selectcolor=self.color_bg, command=self.toggle_subtitles).pack(anchor="w", pady=(0, 2))
        self.var_watermark = tk.BooleanVar(value=False)
        tk.Checkbutton(checks_frame, text="Aplicar Marca de Agua (Logo)", variable=self.var_watermark,
                       font=self.font_body, fg=self.color_text, bg=self.color_card,
                       activebackground=self.color_card, activeforeground=self.color_accent,
                       selectcolor=self.color_bg).pack(anchor="w")

        self.sub_style_frame = tk.LabelFrame(col2, text="\U0001f3a8 Estilo de Subtitulos", font=self.font_header,
                                              fg=self.color_accent, bg=self.color_card, bd=1, relief="solid", padx=10, pady=8)
        self.sub_style_frame.pack(fill="x", pady=(0, 10))
        self.sub_style_frame.columnconfigure(0, weight=1)
        self.sub_style_frame.columnconfigure(1, weight=1)

        tk.Label(self.sub_style_frame, text="Fuente:", font=self.font_body, fg=self.color_text, bg=self.color_card).grid(row=0, column=0, sticky="w", pady=2)
        self.combo_font = ttk.Combobox(self.sub_style_frame, values=["Arial", "Montserrat", "Trebuchet MS", "Impact", "Arial Black", "Segoe UI"],
                                        state="readonly", font=self.font_body, width=14)
        self.combo_font.grid(row=0, column=1, sticky="ew", pady=2, padx=(5, 0))
        self.combo_font.set("Arial")

        tk.Label(self.sub_style_frame, text="Tamano (px):", font=self.font_body, fg=self.color_text, bg=self.color_card).grid(row=1, column=0, sticky="w", pady=2)
        self.spin_font_size = tk.Spinbox(self.sub_style_frame, from_=15, to=150, font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                          bd=0, highlightbackground=self.color_border, highlightthickness=1, width=6, justify="center")
        self.spin_font_size.grid(row=1, column=1, sticky="w", pady=2, padx=(5, 0), ipady=2)
        self.spin_font_size.delete(0, "end"); self.spin_font_size.insert(0, "55")

        tk.Label(self.sub_style_frame, text="Color Texto:", font=self.font_body, fg=self.color_text, bg=self.color_card).grid(row=2, column=0, sticky="w", pady=2)
        self.combo_color_pri = ttk.Combobox(self.sub_style_frame, values=["Blanco", "Amarillo", "Celeste", "Verde"],
                                             state="readonly", font=self.font_body, width=10)
        self.combo_color_pri.grid(row=2, column=1, sticky="w", pady=2, padx=(5, 0))
        self.combo_color_pri.set("Blanco")

        tk.Label(self.sub_style_frame, text="Color Activo (Karaoke):", font=self.font_body, fg=self.color_text, bg=self.color_card).grid(row=3, column=0, sticky="w", pady=2)
        self.combo_color_sec = ttk.Combobox(self.sub_style_frame, values=["Rojo", "Amarillo", "Verde", "Celeste", "Naranja"],
                                             state="readonly", font=self.font_body, width=10)
        self.combo_color_sec.grid(row=3, column=1, sticky="w", pady=2, padx=(5, 0))
        self.combo_color_sec.set("Amarillo")

        tk.Label(self.sub_style_frame, text="Borde Grosor:", font=self.font_body, fg=self.color_text, bg=self.color_card).grid(row=4, column=0, sticky="w", pady=2)
        self.spin_outline = tk.Spinbox(self.sub_style_frame, from_=0, to=10, font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                        bd=0, highlightbackground=self.color_border, highlightthickness=1, width=6, justify="center")
        self.spin_outline.grid(row=4, column=1, sticky="w", pady=2, padx=(5, 0), ipady=2)
        self.spin_outline.delete(0, "end"); self.spin_outline.insert(0, "3")

        tk.Label(self.sub_style_frame, text="Desfase Sync (seg):", font=self.font_body, fg=self.color_text, bg=self.color_card).grid(row=5, column=0, sticky="w", pady=2)
        self.spin_desfase = tk.Spinbox(self.sub_style_frame, from_=-2.0, to=2.0, increment=0.1, format="%.1f",
                                        font=self.font_body, bg=self.color_bg, fg=self.color_text,
                                        bd=0, highlightbackground=self.color_border, highlightthickness=1, width=6, justify="center")
        self.spin_desfase.grid(row=5, column=1, sticky="w", pady=2, padx=(5, 0), ipady=2)
        self.spin_desfase.delete(0, "end"); self.spin_desfase.insert(0, "0.0")
        tk.Label(self.sub_style_frame, text="(+ = retrasar subs  /  - = adelantar subs)", font=("Segoe UI", 8),
                 fg=self.color_text_muted, bg=self.color_card).grid(row=6, column=0, columnspan=2, sticky="w", pady=(0, 2))

        self.coords_frame = tk.LabelFrame(col2, text="✂️ Escena, Recortes y Escala (Modo SPLIT)", font=self.font_header,
                                           fg=self.color_accent, bg=self.color_card, bd=1, relief="solid", padx=10, pady=8)
        self.coords_frame.pack(fill="x", pady=(0, 5))
        tk.Label(self.coords_frame, text="\U0001f4f8 Presentador (Camara):", font=self.font_header, fg=self.color_text, bg=self.color_card).grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 2))
        self.entries_cam = {}
        for idx, (lbl, default) in enumerate(zip(["X:", "Y:", "Ancho:", "Alto:", "Escala:", "Pos Y:"], ["94", "363", "327", "308", "450", "100"])):
            tk.Label(self.coords_frame, text=lbl, font=self.font_body, fg=self.color_text_muted, bg=self.color_card).grid(row=1, column=idx*2, sticky="w")
            e = tk.Entry(self.coords_frame, bg=self.color_bg, fg=self.color_text, bd=0, highlightbackground=self.color_border, highlightthickness=1, width=5, justify="center")
            e.grid(row=1, column=idx*2+1, sticky="w", padx=(2, 6)); e.insert(0, default)
            self.entries_cam[lbl] = e
        tk.Label(self.coords_frame, text="\U0001f4bb Grafico (Pantalla TradingView):", font=self.font_header, fg=self.color_text, bg=self.color_card).grid(row=2, column=0, columnspan=6, sticky="w", pady=(8, 2))
        self.entries_pant = {}
        for idx, (lbl, default) in enumerate(zip(["X:", "Y:", "Ancho:", "Alto:", "Escala:"], ["448", "159", "1462", "704", "1080"])):
            tk.Label(self.coords_frame, text=lbl, font=self.font_body, fg=self.color_text_muted, bg=self.color_card).grid(row=3, column=idx*2, sticky="w")
            e = tk.Entry(self.coords_frame, bg=self.color_bg, fg=self.color_text, bd=0, highlightbackground=self.color_border, highlightthickness=1, width=5, justify="center")
            e.grid(row=3, column=idx*2+1, sticky="w", padx=(2, 6)); e.insert(0, default)
            self.entries_pant[lbl] = e

        self.manual_clips_frame = tk.LabelFrame(self.root, text="\U0001f4cb Ingresar Clips Manuales (Un clip por linea)",
                                                  font=self.font_header, fg=self.color_accent, bg=self.color_card, bd=1, relief="solid", padx=15, pady=10)
        tk.Label(self.manual_clips_frame, text="Formato: inicio - fin - titulo_del_clip (Ejemplo: 0:56 - 2:30 - analisis_ypf)",
                 font=self.font_body, fg=self.color_text_muted, bg=self.color_card).pack(anchor="w", pady=(0, 5))
        self.txt_manual_clips = scrolledtext.ScrolledText(self.manual_clips_frame, height=6, bg=self.color_bg, fg=self.color_text,
                                                           insertbackground=self.color_text, font=self.font_console,
                                                           bd=0, highlightbackground=self.color_border, highlightthickness=1)
        self.txt_manual_clips.pack(fill="both", expand=True)
        self.txt_manual_clips.insert("end", "0:56 - 2:30 - analisis_potencial_ypf\n2:49 - 3:31 - edenor_castigada\n3:26 - 5:02 - loma_negra_sector_construccion\n")

        self.btn_frame = tk.Frame(self.root, bg=self.color_bg)
        self.btn_frame.pack(fill="x", padx=25, pady=(10, 10))
        self.btn_start = tk.Button(self.btn_frame, text="\U0001f680 INICIAR PROCESO DE CLIPEADO", font=self.font_btn,
                                    bg=self.color_accent, fg=self.color_text, activebackground=self.color_accent_hover,
                                    activeforeground=self.color_text, bd=0, cursor="hand2", command=self.iniciar_proceso, padx=20, pady=10)
        self.btn_start.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.btn_stop = tk.Button(self.btn_frame, text="\U0001f6d1 DETENER", font=self.font_btn, bg="#dc2626", fg=self.color_text,
                                   activebackground="#b91c1c", activeforeground=self.color_text, bd=0, cursor="hand2",
                                   command=self.detener_proceso, padx=20, pady=10, state="disabled")
        self.btn_stop.pack(side="right", padx=(10, 0))

        tk.Label(self.root, text="Consola de Salida / Progreso en Vivo:", font=self.font_header, fg=self.color_text, bg=self.color_bg).pack(anchor="w", padx=25, pady=(0, 3))
        self.console = scrolledtext.ScrolledText(self.root, bg=self.color_console_bg, fg=self.color_console_fg,
                                                  insertbackground=self.color_console_fg, font=self.font_console,
                                                  bd=0, highlightbackground=self.color_border, highlightthickness=1)
        self.console.pack(fill="both", expand=True, padx=25, pady=(0, 15))
        self.console.insert("end", "[INFO] Listo para comenzar. Configura las variables y presiona Iniciar.\n")
        self.console.configure(state="disabled")

    def toggle_subtitles(self):
        state = "normal" if self.var_subtitles.get() else "disabled"
        self.combo_font.configure(state="readonly" if state == "normal" else "disabled")
        self.spin_font_size.configure(state=state)
        self.combo_color_pri.configure(state="readonly" if state == "normal" else "disabled")
        self.combo_color_sec.configure(state="readonly" if state == "normal" else "disabled")
        self.spin_outline.configure(state=state)
        self.spin_desfase.configure(state=state)

    def on_layout_changed(self, event):
        layout = self.combo_layout.get()
        st = "normal" if "SPLIT" in layout else "disabled"
        for entries in [self.entries_cam.values(), self.entries_pant.values()]:
            for entry in entries:
                entry.configure(state=st)

    def toggle_modo(self):
        if self.var_modo.get() == "manual":
            self.spin_cant.configure(state="disabled")
            self.lbl_cant.configure(fg=self.color_text_muted)
            self.manual_clips_frame.pack(fill="x", padx=25, pady=(0, 10), before=self.btn_frame)
            self.log_mensaje("[INFO] Carga manual activa.\n")
        else:
            self.spin_cant.configure(state="normal")
            self.lbl_cant.configure(fg=self.color_text)
            self.manual_clips_frame.pack_forget()
            self.log_mensaje("[INFO] Modo automatico seleccionado.\n")

    def log_mensaje(self, mensaje):
        self.console.configure(state="normal")
        self.console.insert("end", mensaje)
        self.console.see("end")
        self.console.configure(state="disabled")

    def limpiar_consola(self):
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def iniciar_proceso(self):
        url = self.entry_url.get().strip()
        if not url:
            messagebox.showerror("Error", "Debes ingresar una URL de YouTube.")
            return
        self.btn_start.configure(state="disabled", bg="#1a3a5c", text="⚙️ CLIPEANDO...")
        self.btn_stop.configure(state="normal")
        self.limpiar_consola()

        layout_sel = self.combo_layout.get()
        if "SPLIT" in layout_sel: formato_salida = "SPLIT"
        elif "CROP_CENTRO" in layout_sel: formato_salida = "CROP_CENTRO"
        elif "BLUR_FIT" in layout_sel: formato_salida = "BLUR_FIT"
        else: formato_salida = "FULL"

        color_pri_map = {"Blanco": "&H00FFFFFF", "Amarillo": "&H0000FFFF", "Celeste": "&H00FFFF00", "Verde": "&H0000FF00"}
        color_sec_map = {"Rojo": "&H000000FF", "Amarillo": "&H0000FFFF", "Verde": "&H0000FF00", "Celeste": "&H00FFFF00", "Naranja": "&H00006BFF"}

        sub_font = self.combo_font.get()
        sub_size = self.spin_font_size.get()
        sub_color_pri = color_pri_map.get(self.combo_color_pri.get(), "&H00FFFFFF")
        sub_color_sec = color_sec_map.get(self.combo_color_sec.get(), "&H000000FF")
        sub_outline = self.spin_outline.get()
        desfase = self.spin_desfase.get()

        self.log_mensaje("[INICIO] Estrategias LB Clipeador - Iniciando proceso...\n")
        self.log_mensaje(f"[PARAM] URL: {url}\n")
        self.log_mensaje(f"[PARAM] Modo: {self.var_modo.get().upper()}\n")
        self.log_mensaje(f"[PARAM] Whisper: {self.combo_whisper.get()} | Layout: {formato_salida}\n")
        self.log_mensaje(f"[PARAM] Margen inicio: {self.spin_margin_in.get()}s | fin: {self.spin_margin_out.get()}s\n")
        if self.var_subtitles.get():
            self.log_mensaje(f"[PARAM] Subs -> {sub_font} {sub_size}px borde:{sub_outline} desfase:{desfase}s\n")

        env = os.environ.copy()
        env["URL_VIDEO"] = url
        env["USAR_CLIPS_MANUALES"] = "True" if self.var_modo.get() == "manual" else "False"
        env["CANTIDAD_CLIPS"] = self.spin_cant.get()
        env["MODELO_WHISPER"] = self.combo_whisper.get()
        env["FORMATO_SALIDA"] = formato_salida
        env["GENERAR_SUBTITULOS"] = "True" if self.var_subtitles.get() else "False"
        env["USAR_MARCA_DE_AGUA"] = "True" if self.var_watermark.get() else "False"
        env["MARGEN_INICIO"] = self.spin_margin_in.get()
        env["MARGEN_FIN"] = self.spin_margin_out.get()
        env["DURACION_MIN"] = self.spin_dur_min.get()
        env["DURACION_MAX"] = self.spin_dur_max.get()
        env["SUB_FONT"] = sub_font
        env["SUB_SIZE"] = sub_size
        env["SUB_COLOR_PRI"] = sub_color_pri
        env["SUB_COLOR_SEC"] = sub_color_sec
        env["SUB_OUTLINE"] = sub_outline
        env["DESFASE_SUBTITULOS"] = desfase
        env["CAM_X"] = self.entries_cam["X:"].get()
        env["CAM_Y"] = self.entries_cam["Y:"].get()
        env["CAM_W"] = self.entries_cam["Ancho:"].get()
        env["CAM_H"] = self.entries_cam["Alto:"].get()
        env["PANT_X"] = self.entries_pant["X:"].get()
        env["PANT_Y"] = self.entries_pant["Y:"].get()
        env["PANT_W"] = self.entries_pant["Ancho:"].get()
        env["PANT_H"] = self.entries_pant["Alto:"].get()
        env["SCALE_CAMARA"] = self.entries_cam["Escala:"].get()
        env["POS_Y_CAMARA"] = self.entries_cam["Pos Y:"].get()
        env["SCALE_PANTALLA"] = self.entries_pant["Escala:"].get()

        if self.var_modo.get() == "manual":
            clips_list = []
            for line in self.txt_manual_clips.get("1.0", "end").strip().split("\n"):
                if not line.strip(): continue
                parts = line.split("-")
                if len(parts) >= 3:
                    clips_list.append({"inicio": parts[0].strip(), "fin": parts[1].strip(), "titulo": parts[2].strip()})
            env["CLIPS_MANUALES_DATA"] = json.dumps(clips_list)
            self.log_mensaje(f"[PARAM] {len(clips_list)} clips manuales cargados.\n")

        self.log_mensaje("----------------------------------------------------------------------\n")
        python_bin = "python" if hasattr(sys, "frozen") else sys.executable
        self.proceso_activo = subprocess.Popen(
            [python_bin, "-u", "Clipeador_Financiero_Pro.py"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", env=env, bufsize=1
        )
        self.hilo_lectura = threading.Thread(target=self.leer_consola_proceso, daemon=True)
        self.hilo_lectura.start()

    def leer_consola_proceso(self):
        try:
            for line in iter(self.proceso_activo.stdout.readline, ""):
                if "frag" in line or ("[download]" in line and "%" in line and "ETA" in line):
                    if not hasattr(self, '_last_frag_log') or time.time() - self._last_frag_log > 1.5:
                        self.log_mensaje(line)
                        self._last_frag_log = time.time()
                else:
                    self.log_mensaje(line)
            self.proceso_activo.stdout.close()
            rc = self.proceso_activo.wait()
            if rc == 0:
                self.log_mensaje("\n[EXITO] Proceso finalizado correctamente!\n")
            else:
                self.log_mensaje(f"\n[FIN] Proceso termino con codigo: {rc}\n")
        except Exception as e:
            self.log_mensaje(f"\n[ERROR] {e}\n")
        finally:
            self.proceso_finalizado_ui()

    def detener_proceso(self):
        if self.proceso_activo and self.proceso_activo.poll() is None:
            if messagebox.askyesno("Confirmar", "Cancelar la ejecucion actual?"):
                self.log_mensaje("\n[CANCELACION] Deteniendo...\n")
                self.proceso_activo.terminate()
                try:
                    self.proceso_activo.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.proceso_activo.kill()
                self.log_mensaje("[INFO] Proceso detenido.\n")
                self.proceso_finalizado_ui()

    def proceso_finalizado_ui(self):
        self.btn_start.configure(state="normal", bg=self.color_accent, text="\U0001f680 INICIAR PROCESO DE CLIPEADO")
        self.btn_stop.configure(state="disabled")
        self.proceso_activo = None

if __name__ == "__main__":
    root = tk.Tk()
    app = ClipeadorGUI(root)
    root.mainloop()
