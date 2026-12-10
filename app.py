import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from pypdf import PdfReader
import json
import re
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

# -------------------------------------------------------------------------
# CONFIGURACIÓN DE PÁGINA Y ESTILO INSTITUCIONAL (INSITU V1 · LAB. TEMPERATURA)
# -------------------------------------------------------------------------
st.set_page_config(
    page_title="INSITU V1 · LABORATORIO TEMPERATURA",
    page_icon="🌡️",
    layout="centered",
    initial_sidebar_state="auto"
)

st.markdown("""
    <style>
    /* Sidebar azul marino institucional */
    [data-testid="stSidebar"] {
        background-color: #0B2545;
    }
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3,
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] span {
        color: #F8FAFC !important;
    }

    /* Selectbox legible en sidebar oscuro */
    [data-testid="stSidebar"] div[data-baseweb="select"] > div {
        background-color: #163A63 !important;
        border: 1px solid #3B6998 !important;
        color: #FFFFFF !important;
        border-radius: 8px !important;
    }
    [data-testid="stSidebar"] div[data-baseweb="select"] span {
        color: #FFFFFF !important;
        font-weight: 600 !important;
    }

    /* Botones de navegación en sidebar sin círculos de radio */
    [data-testid="stSidebar"] .stButton > button {
        width: 100%;
        text-align: left !important;
        justify-content: flex-start !important;
        background-color: transparent !important;
        color: #E2E8F0 !important;
        border: 1px solid transparent !important;
        border-radius: 8px !important;
        padding: 0.55rem 0.85rem !important;
        font-weight: 500 !important;
        min-height: 2.6em !important;
        box-shadow: none !important;
    }
    [data-testid="stSidebar"] .stButton > button:hover {
        background-color: #163A63 !important;
        color: #FFFFFF !important;
    }
    /* Botón primario en sidebar (sección activa o acción destacada) */
    [data-testid="stSidebar"] .stButton > button[kind="primary"] {
        background-color: #1E4D82 !important;
        color: #FFFFFF !important;
        border-left: 4px solid #F4A261 !important;
        font-weight: 700 !important;
    }

    /* Sub-opciones indentadas dentro del equipo */
    .submenu-indent {
        padding-left: 16px;
        border-left: 2px solid #2B5B8C;
        margin-left: 8px;
        margin-top: 4px;
        margin-bottom: 6px;
    }

    /* Botones principales en el cuerpo de la app */
    .main .stButton > button, .main .stDownloadButton > button {
        width: 100%;
        min-height: 3em;
        font-weight: 600;
        border-radius: 8px;
    }

    /* Encabezado superior */
    .app-header {
        background-color: #0B2545;
        color: white;
        padding: 14px 18px;
        border-radius: 10px;
        margin-bottom: 16px;
        border-left: 6px solid #F4A261;
    }
    .app-header h2 {
        margin: 0;
        font-size: 1.25rem;
        color: white;
    }
    .app-header p {
        margin: 4px 0 0 0;
        font-size: 0.85rem;
        color: #CBD5E1;
    }
    </style>
""", unsafe_allow_html=True)

# -------------------------------------------------------------------------
# PARSER AUTOMÁTICO DE COTIZACIÓN PDF (IBM-PG-06/F07) - LIMPIO
# -------------------------------------------------------------------------
def extraer_datos_pdf(uploaded_file) -> dict:
    """Extrae cotización, cliente e ítems limpiando las columnas derechas del PDF."""
    reader = PdfReader(uploaded_file)
    texto_completo = "\n".join(page.extract_text() or "" for page in reader.pages)

    match_ctz = re.search(r"CTZ-DMIC-(\d+)-(\d{4})", texto_completo)
    nro_ctz = match_ctz.group(1) if match_ctz else ""
    anio_ctz = match_ctz.group(2) if match_ctz else str(datetime.now().year)

    def buscar_campo_limpio(etiqueta: str, cortar_en: list[str]) -> str:
        m = re.search(rf"{etiqueta}\s*:\s*(.+)", texto_completo)
        if not m:
            return ""
        valor = m.group(1).strip()
        for corte in cortar_en:
            if corte in valor:
                valor = valor.split(corte)[0].strip()
        return valor

    empresa = buscar_campo_limpio("Cliente", ["Nº Cotización", "N° Cotización", "No. Cotización"])
    direccion = buscar_campo_limpio("Dirección", ["N° HSS", "Nº HSS", "No. HSS"])
    departamento = buscar_campo_limpio("Departamento", ["Fecha Solicitud", "Fecha"]) or "La Paz"

    equipos_detectados = []
    bloques_obs = re.findall(
        r"Parámetro:\s*hasta\s*(\d+)\s*sensores.*?Observaciones:\s*(.+?)(?=\n(?:T00\d+|Sub Total|IN SITU|\d{4}-\d{2}-\d{2}))",
        texto_completo,
        re.DOTALL
    )

    for cant_sensores, obs_raw in bloques_obs:
        obs_limpia = " ".join(obs_raw.split())
        m_det = re.search(r"^([A-ZÁÉÍÓÚÑ0-9\s\-]+?)\s*\((.+?)\)\s*:\s*(\d+(?:\.\d+)?)\s*°C", obs_limpia)
        equipo_tipo = "AUTOCLAVE"
        marca = ""
        modelo = ""
        ubicacion = ""
        id_interna = ""
        pto_temp = 121.0

        if m_det:
            desc_eq = m_det.group(1).strip()
            paren = m_det.group(2).strip()
            pto_temp = float(m_det.group(3))

            for tipo in ["AUTOCLAVE", "CAMARA DE FRIO", "POZO", "HORNO", "MUFLA"]:
                if tipo in desc_eq.upper():
                    equipo_tipo = tipo
                    resto = desc_eq.upper().replace(tipo, "").strip().split()
                    if len(resto) >= 1:
                        marca = resto[0]
                    if len(resto) >= 2:
                        modelo = " ".join(resto[1:])
                    break

            partes_paren = paren.split()
            if len(partes_paren) >= 1:
                id_interna = partes_paren[-1]
                ubicacion = " ".join(partes_paren[:-1])

        equipos_detectados.append({
            "equipo": equipo_tipo,
            "marca": marca,
            "modelo": modelo,
            "serie": "",
            "div_escala": 0.1,
            "rango_min": 20.0,
            "rango_max": pto_temp,
            "ubicacion": ubicacion,
            "id_interna": id_interna,
            "cant_sensores": 4 if int(cant_sensores) <= 4 else 8,
            "pto_sugerido": pto_temp
        })

    return {
        "nro_ctz": nro_ctz,
        "anio_ctz": anio_ctz,
        "empresa": empresa,
        "direccion": direccion,
        "departamento": departamento,
        "equipos": equipos_detectados
    }

# -------------------------------------------------------------------------
# GENERADOR DE ESQUEMAS EN CM (CORTES A-A Y B-B SEPARADOS, N.R. DESDE ARRIBA)
# -------------------------------------------------------------------------
def dibujar_cota_horizontal(ax, x1, x2, y, texto, color="#0F172A", offset_text=0.25):
    ax.annotate("", xy=(x1, y), xytext=(x2, y), arrowprops=dict(arrowstyle="<->", color=color, lw=1.2))
    ax.plot([x1, x1], [y - 0.18, y + 0.18], color=color, lw=1.0)
    ax.plot([x2, x2], [y - 0.18, y + 0.18], color=color, lw=1.0)
    ax.text((x1 + x2) / 2, y + offset_text, texto, ha="center", va="bottom", fontsize=7.5, fontweight="bold", color=color)

def dibujar_cota_vertical(ax, x, y1, y2, texto, color="#0F172A", side="left"):
    ax.annotate("", xy=(x, y1), xytext=(x, y2), arrowprops=dict(arrowstyle="<->", color=color, lw=1.2))
    ax.plot([x - 0.18, x + 0.18], [y1, y1], color=color, lw=1.0)
    ax.plot([x - 0.18, x + 0.18], [y2, y2], color=color, lw=1.0)
    ha = "right" if side == "left" else "left"
    dx = -0.25 if side == "left" else 0.25
    ax.text(x + dx, (y1 + y2) / 2, texto, ha=ha, va="center", fontsize=7.5, fontweight="bold", color=color)

def dibujar_planta_individual(ax, titulo, es_cil_ext, es_cil_int, sensores_nivel, marcador, color_s, ext, inte):
    ax.set_title(titulo, fontsize=9.5, fontweight="bold", color="#0B2545", pad=8)
    ax.set_xlim(-2.2, 12.2)
    ax.set_ylim(-2.2, 12.2)
    ax.set_aspect("equal")
    ax.axis("off")

    # Contorno Exterior
    if es_cil_ext:
        ax.add_patch(patches.Circle((5, 5), 4.1, facecolor="#CBD5E1", edgecolor="#1E293B", lw=1.5))
        dibujar_cota_horizontal(ax, 0.9, 9.1, 9.7, f"Ø Ext: {ext['diametro']} cm", "#1E293B")
    else:
        ax.add_patch(patches.Rectangle((1.0, 1.0), 8.0, 8.0, facecolor="#CBD5E1", edgecolor="#1E293B", lw=1.5))
        dibujar_cota_horizontal(ax, 1.0, 9.0, 9.7, f"Ancho Ext: {ext['ancho']} cm", "#1E293B")
        dibujar_cota_vertical(ax, 0.3, 1.0, 9.0, f"Largo Ext:\n{ext['largo']} cm", "#1E293B", side="left")

    # Cámara Interior
    if es_cil_int:
        ax.add_patch(patches.Circle((5, 5), 3.2, facecolor="#FFF7ED", edgecolor="#1E293B", lw=1.5))
        dibujar_cota_horizontal(ax, 1.8, 8.2, -0.3, f"Ø Int: {inte['diametro']} cm", "#B45309", offset_text=-0.85)
    else:
        ax.add_patch(patches.Rectangle((1.9, 1.9), 6.2, 6.2, facecolor="#FFF7ED", edgecolor="#1E293B", lw=1.5))
        dibujar_cota_horizontal(ax, 1.9, 8.1, -0.3, f"Ancho Int: {inte['ancho']} cm", "#B45309", offset_text=-0.85)
        dibujar_cota_vertical(ax, 10.1, 1.9, 8.1, f"Largo Int:\n{inte['largo']} cm", "#B45309", side="right")

    # Sensores bien separados de las paredes interiores (margen holgado hacia el centro)
    if len(sensores_nivel) == 4:
        posiciones = [(3.4, 3.4), (3.4, 6.6), (6.6, 6.6), (6.6, 3.4)]
        offsets_txt = [(-0.2, -0.65), (-0.2, 0.45), (0.2, 0.45), (0.2, -0.65)]
    else:
        posiciones = [
            (3.2, 3.2), (3.2, 5.0), (3.2, 6.8), (5.0, 6.8),
            (6.8, 6.8), (6.8, 5.0), (6.8, 3.2), (5.0, 3.2)
        ]
        offsets_txt = [
            (-0.3, -0.6), (-0.6, 0.35), (-0.3, 0.45), (0.0, 0.45),
            (0.3, 0.45), (0.5, 0.35), (0.3, -0.6), (0.0, -0.65)
        ]

    for idx, (x, y) in enumerate(posiciones):
        ax.plot(x, y, marcador, color=color_s, markersize=7.5)
        dx, dy = offsets_txt[idx]
        ax.text(x + dx, y + dy, sensores_nivel[idx], ha="center", va="center", fontsize=7.5, fontweight="bold", color=color_s)

def generar_graficos_completos(geom: str, dist: str, ext: dict, inte: dict, prof_sup_nr: float, prof_inf_nr: float, sensores: list):
    """Genera las vistas de planta (separadas A-A y B-B si son 2 niveles) y el corte vertical con N.R. arriba."""
    es_cil_ext = geom == "Cilíndrica Vertical"
    es_cil_int = "Cilíndrica" in geom
    dos_niveles = (len(sensores) == 8 and "2 Niveles" in dist)

    if dos_niveles:
        fig, axes = plt.subplots(1, 3, figsize=(11.5, 4.3), dpi=130)
        fig.patch.set_facecolor("#F8FAFC")
        ax_aa, ax_bb, ax_corte = axes
        # Sensores 1..4 en B-B (Inferior), Sensores 5..8 en A-A (Superior)
        dibujar_planta_individual(ax_aa, "Corte Planta A-A (Superior)", es_cil_ext, es_cil_int, sensores[4:8], "s", "#DC2626", ext, inte)
        dibujar_planta_individual(ax_bb, "Corte Planta B-B (Inferior)", es_cil_ext, es_cil_int, sensores[0:4], "o", "#2563EB", ext, inte)
    else:
        fig, axes = plt.subplots(1, 2, figsize=(8.8, 4.3), dpi=130)
        fig.patch.set_facecolor("#F8FAFC")
        ax_bb, ax_corte = axes
        dibujar_planta_individual(ax_bb, "Corte Planta B-B (Base)", es_cil_ext, es_cil_int, sensores, "o", "#2563EB", ext, inte)

    # --- VISTA DE CORTE VERTICAL / ELEVACIÓN (N.R. DESDE ARRIBA) ---
    ax_corte.set_title("Vista Corte / Elevación (cm)", fontsize=9.5, fontweight="bold", color="#0B2545", pad=8)
    ax_corte.set_xlim(-2.2, 12.8)
    ax_corte.set_ylim(-1.8, 11.8)
    ax_corte.axis("off")

    # Cuerpo exterior e interior
    ax_corte.add_patch(patches.Rectangle((1.6, 1.0), 5.6, 8.6, facecolor="#CBD5E1", edgecolor="#1E293B", lw=1.5))
    ax_corte.add_patch(patches.Rectangle((2.4, 1.8), 4.0, 7.0, facecolor="#FFFFFF", edgecolor="#1E293B", lw=1.5))

    # Cotas de altura exterior e interior
    dibujar_cota_vertical(ax_corte, 0.9, 1.0, 9.6, f"Alto Ext:\n{ext['alto']} cm", "#1E293B", side="left")
    dibujar_cota_horizontal(ax_corte, 2.4, 6.4, 0.2, f"Alto Int: {inte['alto']} cm", "#B45309", offset_text=-0.75)

    # Línea Nivel de Referencia (N.R.) en el borde superior interior (y = 8.8)
    y_nr = 8.8
    ax_corte.plot([2.4, 11.6], [y_nr, y_nr], "-", color="#65A30D", lw=1.8)
    ax_corte.text(11.7, y_nr + 0.15, "N.R. (Nivel Ref.)", ha="right", va="bottom", fontsize=7.5, fontweight="bold", color="#4D7C0F")

    if dos_niveles:
        # Plano A-A más cerca de N.R. (arriba)
        y_aa = 6.5
        ax_corte.plot([2.4, 7.6], [y_aa, y_aa], "--", color="#DC2626", lw=1.4)
        ax_corte.plot([3.4, 5.4], [y_aa, y_aa], "s", color="#DC2626", markersize=7)
        ax_corte.text(6.6, y_aa + 0.15, "A-A", fontsize=7.5, fontweight="bold", color="#DC2626")
        dibujar_cota_vertical(ax_corte, 8.2, y_aa, y_nr, f"Prof. A-A:\n{prof_sup_nr} cm", "#DC2626", side="right")

        # Plano B-B más abajo desde N.R.
        y_bb = 3.5
        ax_corte.plot([2.4, 10.4], [y_bb, y_bb], "--", color="#2563EB", lw=1.4)
        ax_corte.plot([3.4, 5.4], [y_bb, y_bb], "o", color="#2563EB", markersize=7)
        ax_corte.text(6.6, y_bb + 0.15, "B-B", fontsize=7.5, fontweight="bold", color="#2563EB")
        dibujar_cota_vertical(ax_corte, 10.6, y_bb, y_nr, f"Prof. B-B:\n{prof_inf_nr} cm", "#2563EB", side="right")
    else:
        y_bb = 3.5
        ax_corte.plot([2.4, 8.5], [y_bb, y_bb], "--", color="#2563EB", lw=1.4)
        ax_corte.plot([3.4, 5.4], [y_bb, y_bb], "o", color="#2563EB", markersize=7)
        ax_corte.text(6.6, y_bb + 0.15, "B-B", fontsize=7.5, fontweight="bold", color="#2563EB")
        dibujar_cota_vertical(ax_corte, 8.8, y_bb, y_nr, f"Prof. B-B:\n{prof_inf_nr} cm", "#2563EB", side="right")

    plt.tight_layout()
    return fig

# -------------------------------------------------------------------------
# INICIALIZACIÓN DE ESTADO MULTI-EQUIPO
# -------------------------------------------------------------------------
def crear_equipo_vacio(idx: int, prefill: dict = None) -> dict:
    p = prefill or {}
    pto_def = float(p.get("pto_sugerido", 121.0))
    cant_s = int(p.get("cant_sensores", 8))
    min_puntos = 2 if cant_s == 4 else 1

    puntos = {}
    for pt_num in (1, 2, 3):
        val_temp = pto_def if pt_num == 1 else 100.0
        puntos[pt_num] = {
            "activo": pt_num <= min_puntos,
            "pto_termometrico": val_temp,
            "hora_i": "",
            "hora_f": "",
            "temp_i": 20.0,
            "temp_f": 21.0,
            "hum_i": 45,
            "hum_f": 46,
            # T_IND. inicia completamente en blanco (None)
            "lecturas": [None] * 30
        }

    return {
        "equipo": p.get("equipo", "AUTOCLAVE"),
        "equipo_otro": "",
        "ubicacion": p.get("ubicacion", ""),
        "marca": p.get("marca", ""),
        "modelo": p.get("modelo", ""),
        "serie": p.get("serie", ""),
        "div_escala": float(p.get("div_escala", 0.1)),
        "rango_min": float(p.get("rango_min", 20.0)),
        "rango_max": float(p.get("rango_max", pto_def)),
        "id_interna": p.get("id_interna", ""),
        "patron_central": "",
        "indicador": "DIGI SENSE",
        "cant_sensores": cant_s,
        "sensores_codigos": [f"TPT- {i:02d}" for i in range(1, 9)],
        "geometria": "Cúbica / Rectangular Frontal",
        "distribucion": "2 Niveles (4 Superior + 4 Inferior)" if cant_s == 8 else "1 Nivel (4 en Bandeja Inferior / Base)",
        "dim_ext": {"alto": "N.R.", "ancho": "N.R.", "largo": "N.R.", "diametro": "N.R."},
        "dim_int": {"alto": "N.R.", "ancho": "N.R.", "largo": "N.R.", "diametro": "N.R."},
        "prof_sup_nr_cm": 15.0,
        "prof_inf_nr_cm": 49.0,
        "caracterizacion": "Sin Carga",
        "puntos": puntos,
        "observaciones": ""
    }

def hora_local_bolivia() -> datetime:
    try:
        return datetime.now(ZoneInfo("America/La_Paz"))
    except Exception:
        return datetime.now()

if "cotizacion" not in st.session_state:
    st.session_state.cotizacion = {
        "nro_ctz": "",
        "anio_ctz": str(datetime.now().year),
        "empresa": "",
        "direccion": "",
        "departamento": "La Paz"
    }

if "calibrado_por" not in st.session_state:
    st.session_state.calibrado_por = " "

if "equipos_lista" not in st.session_state:
    st.session_state.equipos_lista = [crear_equipo_vacio(1)]

if "equipo_activo_idx" not in st.session_state:
    st.session_state.equipo_activo_idx = 0

if "seccion_activa" not in st.session_state:
    st.session_state.seccion_activa = "cotizacion"

if "fecha_inicial" not in st.session_state:
    st.session_state.fecha_inicial = date.today()
if "fecha_final" not in st.session_state:
    st.session_state.fecha_final = date.today()

# -------------------------------------------------------------------------
# BARRA LATERAL CON JERARQUÍA E ICONOS LIMPIOS
# -------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🌡️ INSITU V1")
    st.caption("LABORATORIO TEMPERATURA")
    st.divider()

    # 1. Cotización y Empresa
    if st.button(
        "📄 Cotización y Empresa",
        type="primary" if st.session_state.seccion_activa == "cotizacion" else "secondary",
        key="nav_cotizacion"
    ):
        st.session_state.seccion_activa = "cotizacion"
        st.rerun()

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    # 2. Selector de Equipo / Instrumento
    st.caption("EQUIPO / INSTRUMENTO")
    nombres_eq = [
        f"🔧 #{i+1} · {eq['id_interna'] or eq['equipo']}"
        for i, eq in enumerate(st.session_state.equipos_lista)
    ]
    sel_eq = st.selectbox(
        "Equipo seleccionado",
        options=list(range(len(nombres_eq))),
        format_func=lambda i: nombres_eq[i],
        index=st.session_state.equipo_activo_idx,
        label_visibility="collapsed"
    )
    st.session_state.equipo_activo_idx = sel_eq

    # Sub-opciones indentadas del equipo seleccionado
    st.markdown('<div class="submenu-indent">', unsafe_allow_html=True)
    if st.button(
        "📋 Datos del Instrumento",
        type="primary" if st.session_state.seccion_activa == "instrumento" else "secondary",
        key="nav_instrumento"
    ):
        st.session_state.seccion_activa = "instrumento"
        st.rerun()

    if st.button(
        "📐 Patrones y Esquema (cm)",
        type="primary" if st.session_state.seccion_activa == "patrones" else "secondary",
        key="nav_patrones"
    ):
        st.session_state.seccion_activa = "patrones"
        st.rerun()

    if st.button(
        "⏱️ Mediciones y Cronómetro",
        type="primary" if st.session_state.seccion_activa == "mediciones" else "secondary",
        key="nav_mediciones"
    ):
        st.session_state.seccion_activa = "mediciones"
        st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

    st.divider()

    # 3. Agregar otro equipo
    if st.button("➕ Agregar otro equipo", key="nav_add_eq"):
        nuevo_idx = len(st.session_state.equipos_lista) + 1
        st.session_state.equipos_lista.append(crear_equipo_vacio(nuevo_idx))
        st.session_state.equipo_activo_idx = nuevo_idx - 1
        st.session_state.seccion_activa = "instrumento"
        st.rerun()

    # 4. Revisar y Descargar JSON (al final)
    if st.button(
        "📥 Revisar y Descargar JSON",
        type="primary" if st.session_state.seccion_activa == "descargar" else "secondary",
        key="nav_descargar"
    ):
        st.session_state.seccion_activa = "descargar"
        st.rerun()

# Encabezado superior permanente
eq_actual = st.session_state.equipos_lista[st.session_state.equipo_activo_idx]
st.markdown(f"""
    <div class="app-header">
        <h2>INSITU V1 · LABORATORIO TEMPERATURA</h2>
        <p>Cotización: <b>CTZ-DMIC-{st.session_state.cotizacion['nro_ctz'] or 'XXXX'}-{st.session_state.cotizacion['anio_ctz']}</b> |
        Equipo activo: <b>#{st.session_state.equipo_activo_idx + 1} ({eq_actual['id_interna'] or eq_actual['equipo']})</b></p>
    </div>
""", unsafe_allow_html=True)

# -------------------------------------------------------------------------
# VISTA 1: COTIZACIÓN Y EMPRESA
# -------------------------------------------------------------------------
if st.session_state.seccion_activa == "cotizacion":
    st.subheader("📄 Datos de Cotización, Empresa y Metrólogo")

    pdf_file = st.file_uploader("Subir PDF de Cotización IBMETRO (Opcional - Autorrelleno)", type=["pdf"])
    if pdf_file is not None:
        if st.button("⚡ Extraer datos del PDF ahora", type="primary"):
            datos_pdf = extraer_datos_pdf(pdf_file)
            st.session_state.cotizacion["nro_ctz"] = datos_pdf["nro_ctz"]
            st.session_state.cotizacion["anio_ctz"] = datos_pdf["anio_ctz"]
            st.session_state.cotizacion["empresa"] = datos_pdf["empresa"]
            st.session_state.cotizacion["direccion"] = datos_pdf["direccion"]
            st.session_state.cotizacion["departamento"] = datos_pdf["departamento"]

            if datos_pdf["equipos"]:
                st.session_state.equipos_lista = [
                    crear_equipo_vacio(i + 1, item) for i, item in enumerate(datos_pdf["equipos"])
                ]
                st.session_state.equipo_activo_idx = 0
                st.success(f"¡Listo! Se cargó la cotización y {len(datos_pdf['equipos'])} equipo(s) detectado(s).")
            else:
                st.success("Datos de cotización y empresa cargados.")

    st.divider()
    col_c1, col_c2 = st.columns([2, 1])
    st.session_state.cotizacion["nro_ctz"] = col_c1.text_input(
        "Nº Cotización (4-5 dígitos) *",
        value=st.session_state.cotizacion["nro_ctz"],
        placeholder="Ej. 04547"
    )
    st.session_state.cotizacion["anio_ctz"] = col_c2.text_input(
        "Año *",
        value=st.session_state.cotizacion["anio_ctz"]
    )
    st.caption("Nota: N° Registro y Certificado (Doc. Emitido) se omiten porque los asigna el sistema interno.")

    st.session_state.cotizacion["empresa"] = st.text_input(
        "Empresa (Solicitante) *",
        value=st.session_state.cotizacion["empresa"]
    )
    st.session_state.cotizacion["direccion"] = st.text_input(
        "Dirección (Opcional)",
        value=st.session_state.cotizacion["direccion"]
    )
    st.session_state.cotizacion["departamento"] = st.text_input(
        "Departamento *",
        value=st.session_state.cotizacion["departamento"]
    )

    st.divider()
    # Selector/Campo editable para la persona que calibra
    st.session_state.calibrado_por = st.text_input(
        "Calibrado por (Personal Técnico) *",
        value=st.session_state.calibrado_por,
        help="Puedes editar este campo si calibra otra persona."
    )

# -------------------------------------------------------------------------
# VISTA 2: DATOS DEL INSTRUMENTO (VERIFICACIÓN EN PLANTA)
# -------------------------------------------------------------------------
elif st.session_state.seccion_activa == "instrumento":
    st.subheader(f"📋 Datos del Instrumento (#{st.session_state.equipo_activo_idx + 1})")
    st.info("⚠️ Verifica siempre la placa física del equipo en planta; los datos de cotización son referenciales.")

    opciones_eq = ["AUTOCLAVE", "CAMARA DE FRIO", "POZO", "HORNO", "MUFLA", "Otro (escribir manualmente)"]
    idx_eq = opciones_eq.index(eq_actual["equipo"]) if eq_actual["equipo"] in opciones_eq else 5
    sel_tipo = st.selectbox("Equipo *", options=opciones_eq, index=idx_eq)

    if sel_tipo == "Otro (escribir manualmente)":
        eq_actual["equipo"] = st.text_input("Especifique el tipo de equipo *", value=eq_actual["equipo_otro"])
        eq_actual["equipo_otro"] = eq_actual["equipo"]
    else:
        eq_actual["equipo"] = sel_tipo

    eq_actual["ubicacion"] = st.text_input("Ubicación en planta *", value=eq_actual["ubicacion"], placeholder="Ej. Laboratorio / Sala Esterilización")
    eq_actual["id_interna"] = st.text_input("ID Interna *", value=eq_actual["id_interna"], placeholder="Ej. AUTEL502")

    c1, c2 = st.columns(2)
    eq_actual["marca"] = c1.text_input("Marca *", value=eq_actual["marca"])
    eq_actual["modelo"] = c2.text_input("Modelo *", value=eq_actual["modelo"])

    c3, c4 = st.columns(2)
    eq_actual["serie"] = c3.text_input("Número de Serie *", value=eq_actual["serie"], placeholder="Verificar en placa")
    eq_actual["div_escala"] = c4.number_input("Div. Escala (°C) *", value=float(eq_actual["div_escala"]), step=0.1, format="%.2f")

    c5, c6 = st.columns(2)
    eq_actual["rango_min"] = c5.number_input("Rango Mín. (°C) *", value=float(eq_actual["rango_min"]), step=1.0, format="%.1f")
    eq_actual["rango_max"] = c6.number_input("Rango Máx. (°C) *", value=float(eq_actual["rango_max"]), step=1.0, format="%.1f")

# -------------------------------------------------------------------------
# VISTA 3: PATRONES Y ESQUEMA DE INSTALACIÓN (cm)
# -------------------------------------------------------------------------
elif st.session_state.seccion_activa == "patrones":
    st.subheader("📐 Patrones Utilizados y Esquema (cm)")

    eq_actual["patron_central"] = st.text_input("Patrón Central *", value=eq_actual["patron_central"], placeholder="Ej. Fluke / Data Logger...")
    eq_actual["indicador"] = st.text_input("Indicador (Opcional)", value=eq_actual["indicador"])

    cant_sensores = st.radio(
        "Cantidad de sensores utilizados en este equipo *",
        options=[8, 4],
        index=0 if eq_actual["cant_sensores"] == 8 else 1,
        horizontal=True,
        help="Con 8 sensores se exige mínimo 1 punto de prueba. Con 4 sensores se exigen mínimo 2 puntos."
    )
    if cant_sensores != eq_actual["cant_sensores"]:
        eq_actual["cant_sensores"] = cant_sensores
        if cant_sensores == 4:
            eq_actual["puntos"][1]["activo"] = True
            eq_actual["puntos"][2]["activo"] = True
            eq_actual["distribucion"] = "1 Nivel (4 en Bandeja Inferior / Base)"
        else:
            eq_actual["distribucion"] = "2 Niveles (4 Superior + 4 Inferior)"

    st.markdown("**Códigos de Sensores (Obligatorios)**")
    cols_s = st.columns(2)
    for i in range(cant_sensores):
        etiqueta = f"Sensor {i+1} ({'Inf B-B' if i < 4 else 'Sup A-A'}) *" if cant_sensores == 8 else f"Sensor {i+1} (Base B-B) *"
        eq_actual["sensores_codigos"][i] = cols_s[i % 2].text_input(
            etiqueta,
            value=eq_actual["sensores_codigos"][i],
            key=f"s_{st.session_state.equipo_activo_idx}_{i}"
        )

    st.divider()
    st.markdown("**Esquema de Instalación y Cotas (en cm)**")

    geometrias = [
        "Cúbica / Rectangular Frontal",
        "Cilíndrica Vertical",
        "Rectangular Horizontal (Baúl)",
        "Exterior Rectangular + Interior Cilíndrica"
    ]
    eq_actual["geometria"] = st.selectbox(
        "Geometría del equipo *",
        options=geometrias,
        index=geometrias.index(eq_actual["geometria"])
    )

    if cant_sensores == 8:
        opciones_dist = ["2 Niveles (4 Superior + 4 Inferior)", "1 Nivel (8 en Bandeja Inferior / Base)"]
        eq_actual["distribucion"] = st.selectbox(
            "Distribución de los 8 sensores *",
            options=opciones_dist,
            index=opciones_dist.index(eq_actual["distribucion"]) if eq_actual["distribucion"] in opciones_dist else 0
        )
    else:
        eq_actual["distribucion"] = "1 Nivel (4 en Bandeja Inferior / Base)"
        st.caption("Distribución automática: **4 sensores en Bandeja Inferior / Base (B-B)**.")

    # Cotas dinámicas según geometría (Cilíndrica pide Diámetro; Rectangular pide Ancho y Largo)
    es_cil_ext = eq_actual["geometria"] == "Cilíndrica Vertical"
    es_cil_int = "Cilíndrica" in eq_actual["geometria"]

    st.markdown("*Referencia Externa (cm)*")
    if es_cil_ext:
        ce1, ce2 = st.columns(2)
        eq_actual["dim_ext"]["alto"] = ce1.text_input("Alto Exterior (cm)", value=eq_actual["dim_ext"]["alto"])
        eq_actual["dim_ext"]["diametro"] = ce2.text_input("Diámetro Exterior Ø (cm)", value=eq_actual["dim_ext"]["diametro"])
        eq_actual["dim_ext"]["ancho"] = eq_actual["dim_ext"]["diametro"]
        eq_actual["dim_ext"]["largo"] = eq_actual["dim_ext"]["diametro"]
    else:
        ce1, ce2, ce3 = st.columns(3)
        eq_actual["dim_ext"]["alto"] = ce1.text_input("Alto Ext. (cm)", value=eq_actual["dim_ext"]["alto"])
        eq_actual["dim_ext"]["ancho"] = ce2.text_input("Ancho Ext. (cm)", value=eq_actual["dim_ext"]["ancho"])
        eq_actual["dim_ext"]["largo"] = ce3.text_input("Largo Ext. (cm)", value=eq_actual["dim_ext"]["largo"])

    st.markdown("*Referencia Interior (cm)*")
    if es_cil_int:
        ci1, ci2 = st.columns(2)
        eq_actual["dim_int"]["alto"] = ci1.text_input("Alto Interior (cm)", value=eq_actual["dim_int"]["alto"])
        eq_actual["dim_int"]["diametro"] = ci2.text_input("Diámetro Interior Ø (cm)", value=eq_actual["dim_int"]["diametro"])
        eq_actual["dim_int"]["ancho"] = eq_actual["dim_int"]["diametro"]
        eq_actual["dim_int"]["largo"] = eq_actual["dim_int"]["diametro"]
    else:
        ci1, ci2, ci3 = st.columns(3)
        eq_actual["dim_int"]["alto"] = ci1.text_input("Alto Int. (cm)", value=eq_actual["dim_int"]["alto"])
        eq_actual["dim_int"]["ancho"] = ci2.text_input("Ancho Int. (cm)", value=eq_actual["dim_int"]["ancho"])
        eq_actual["dim_int"]["largo"] = ci3.text_input("Largo Int. (cm)", value=eq_actual["dim_int"]["largo"])

    st.markdown("*Nivel de Referencia (N.R.) — Profundidad desde borde superior hacia abajo (cm)*")
    ch1, ch2 = st.columns(2)
    if cant_sensores == 8 and "2 Niveles" in eq_actual["distribucion"]:
        eq_actual["prof_sup_nr_cm"] = ch1.number_input("Prof. desde N.R. a Nivel Superior A-A (cm)", value=float(eq_actual["prof_sup_nr_cm"]), step=1.0)
        eq_actual["prof_inf_nr_cm"] = ch2.number_input("Prof. desde N.R. a Nivel Inferior B-B (cm)", value=float(eq_actual["prof_inf_nr_cm"]), step=1.0)
    else:
        eq_actual["prof_inf_nr_cm"] = ch1.number_input("Prof. desde N.R. a Nivel B-B (cm)", value=float(eq_actual["prof_inf_nr_cm"]), step=1.0)

    fig_esquema = generar_graficos_completos(
        eq_actual["geometria"],
        eq_actual["distribucion"],
        eq_actual["dim_ext"],
        eq_actual["dim_int"],
        eq_actual["prof_sup_nr_cm"],
        eq_actual["prof_inf_nr_cm"],
        eq_actual["sensores_codigos"][:cant_sensores]
    )
    st.pyplot(fig_esquema)
    plt.close(fig_esquema)

# -------------------------------------------------------------------------
# VISTA 4: MEDICIONES, CRONÓMETRO CON ALARMA Y CONDICIONES
# -------------------------------------------------------------------------
elif st.session_state.seccion_activa == "mediciones":
    st.subheader("⏱️ Fechas, Cronómetro y Lecturas")

    cf1, cf2, cf3 = st.columns(3)
    st.session_state.fecha_inicial = cf1.date_input("Fecha Inicial *", value=st.session_state.fecha_inicial)
    st.session_state.fecha_final = cf2.date_input("Fecha Final *", value=st.session_state.fecha_final)
    cars = ["Sin Carga", "Con Carga", "Carga Mínima", "Carga Máxima"]
    eq_actual["caracterizacion"] = cf3.selectbox(
        "Caracterización *",
        options=cars,
        index=cars.index(eq_actual["caracterizacion"])
    )

    min_pts = 2 if eq_actual["cant_sensores"] == 4 else 1
    st.caption(f"Regla activa: Con **{eq_actual['cant_sensores']} sensores**, debes completar mínimo **{min_pts} punto(s) termométrico(s)**.")

    tabs_puntos = st.tabs([
        "Pto. Termométrico 1 *",
        f"Pto. Termométrico 2 {'*' if min_pts == 2 else '(Opcional)'}",
        "Pto. Termométrico 3 (Opcional)"
    ])

    for pt_idx, tab in enumerate(tabs_puntos, start=1):
        with tab:
            pt_data = eq_actual["puntos"][pt_idx]
            if pt_idx > min_pts:
                pt_data["activo"] = st.checkbox(
                    f"Habilitar Punto Termométrico {pt_idx}",
                    value=pt_data["activo"],
                    key=f"act_{st.session_state.equipo_activo_idx}_{pt_idx}"
                )
            else:
                pt_data["activo"] = True

            if pt_data["activo"]:
                # Botón unificado: Inicia cronómetro con alarma Y captura Hora I. / Hora F. en formato 24h
                col_pto, col_start = st.columns([1, 1])
                pt_data["pto_termometrico"] = col_pto.number_input(
                    f"Pto. Termométrico {pt_idx} (°C) *",
                    value=float(pt_data["pto_termometrico"]),
                    step=0.5,
                    key=f"pto_{st.session_state.equipo_activo_idx}_{pt_idx}"
                )

                crono_key = f"crono_activo_{st.session_state.equipo_activo_idx}_{pt_idx}"
                if crono_key not in st.session_state:
                    st.session_state[crono_key] = False

                col_start.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
                if col_start.button(f"▶️ INICIAR TOMA DE DATOS (Pto {pt_idx})", type="primary", key=f"btn_start_{st.session_state.equipo_activo_idx}_{pt_idx}"):
                    ahora = hora_local_bolivia()
                    fin = ahora + timedelta(minutes=15)
                    pt_data["hora_i"] = ahora.strftime("%H:%M:%S")
                    pt_data["hora_f"] = fin.strftime("%H:%M:%S")
                    st.session_state[crono_key] = True
                    st.rerun()

                # Si el cronómetro está activo para este punto, mostrar reloj con alarma sonora a los 27s
                if st.session_state[crono_key]:
                    components.html(f"""
                        <div style="background:#0B2545; color:white; padding:12px; border-radius:10px; font-family:sans-serif; text-align:center; margin-bottom:10px; border: 2px solid #2A9D8F;">
                            <div id="status" style="font-size:13px; color:#4ADE80; font-weight:bold;">▶️ MIDIENDO PTO {pt_idx} (Iniciado: {pt_data['hora_i']})</div>
                            <div id="timer" style="font-size:36px; font-weight:bold; margin:4px 0;">00:00</div>
                            <div id="lectura_info" style="font-size:14px; margin-bottom:8px;">En curso: Lectura #1 de 30</div>
                            <button onclick="detenerCrono()" style="background:#E76F51; color:white; border:none; padding:7px 16px; border-radius:6px; font-size:13px; font-weight:bold; cursor:pointer;">⏹️ PAUSAR / SILENCIAR</button>
                        </div>
                        <script>
                            let segundos = 0;
                            const audioCtx = new (window.AudioContext || window.webkitAudioContext)();

                            function beep(freq, dur) {{
                                if (audioCtx.state === 'suspended') audioCtx.resume();
                                const osc = audioCtx.createOscillator();
                                const gain = audioCtx.createGain();
                                osc.type = 'sine';
                                osc.frequency.value = freq;
                                osc.connect(gain);
                                gain.connect(audioCtx.destination);
                                osc.start();
                                setTimeout(() => osc.stop(), dur);
                            }}

                            beep(660, 150);
                            let interval = setInterval(() => {{
                                segundos++;
                                let mins = String(Math.floor(segundos / 60)).padStart(2, '0');
                                let secs = String(segundos % 60).padStart(2, '0');
                                document.getElementById('timer').innerText = mins + ":" + secs;

                                let resto = segundos % 30;
                                let nroLectura = Math.floor(segundos / 30) + 1;

                                if (nroLectura <= 30) {{
                                    document.getElementById('lectura_info').innerText = "En curso: Lectura #" + nroLectura + " de 30";
                                    if (resto === 27 || resto === 28 || resto === 29) {{
                                        document.getElementById('status').innerText = "⚠️ ¡ATENCIÓN! TOMAR LECTURA #" + nroLectura;
                                        document.getElementById('timer').style.color = "#F4A261";
                                        beep(880, 180);
                                    }} else if (resto === 0) {{
                                        document.getElementById('status').innerText = "✅ ¡ANOTAR DATO #" + (nroLectura - 1) + "!";
                                        document.getElementById('timer').style.color = "#4ADE80";
                                        beep(1100, 350);
                                    }} else {{
                                        document.getElementById('status').innerText = "MIDIENDO INTERVALO DE 30s...";
                                        document.getElementById('timer').style.color = "#FFFFFF";
                                    }}
                                }} else {{
                                    document.getElementById('status').innerText = "🏁 ¡30 LECTURAS COMPLETADAS (15:00)!";
                                    beep(1200, 600);
                                    clearInterval(interval);
                                }}
                            }}, 1000);

                            function detenerCrono() {{
                                clearInterval(interval);
                                document.getElementById('status').innerText = "⏹️ CRONÓMETRO DETENIDO";
                            }}
                        </script>
                    """, height=165)

                ci1, ci2, ci3 = st.columns(3)
                pt_data["hora_i"] = ci1.text_input("Hora I. (24h) *", value=pt_data["hora_i"], placeholder="HH:MM:SS", key=f"hi_{st.session_state.equipo_activo_idx}_{pt_idx}")
                pt_data["temp_i"] = ci2.number_input("Temp I. (°C) *", value=float(pt_data["temp_i"]), step=0.1, key=f"ti_{st.session_state.equipo_activo_idx}_{pt_idx}")
                pt_data["hum_i"] = ci3.number_input("Hum I. (%HR) *", value=int(pt_data["hum_i"]), step=1, key=f"hui_{st.session_state.equipo_activo_idx}_{pt_idx}")

                cf1, cf2, cf3 = st.columns(3)
                # Calcular Hora F. automática (+15 min) en formato 24h si Hora I. es válida
                hora_f_calc = pt_data["hora_f"]
                if pt_data["hora_i"].strip():
                    try:
                        t_ini_dt = datetime.strptime(pt_data["hora_i"].strip(), "%H:%M:%S")
                        hora_f_calc = (t_ini_dt + timedelta(minutes=15)).strftime("%H:%M:%S")
                    except ValueError:
                        pass

                pt_data["hora_f"] = cf1.text_input("Hora F. (Auto +15m) *", value=hora_f_calc, placeholder="HH:MM:SS", key=f"hf_{st.session_state.equipo_activo_idx}_{pt_idx}")
                pt_data["temp_f"] = cf2.number_input("Temp F. (°C) *", value=float(pt_data["temp_f"]), step=0.1, key=f"tf_{st.session_state.equipo_activo_idx}_{pt_idx}")
                pt_data["hum_f"] = cf3.number_input("Hum F. (%HR) *", value=int(pt_data["hum_f"]), step=1, key=f"huf_{st.session_state.equipo_activo_idx}_{pt_idx}")

                tiempos_rel = [timedelta(seconds=30 * i) for i in range(1, 31)]
                tiempos_rel_str = [f"00:{t.seconds // 60:02d}:{t.seconds % 60:02d}" for t in tiempos_rel]

                # Tabla con T_IND. inicialmente en blanco (None)
                df_pt = pd.DataFrame({
                    "NRO.": list(range(1, 31)),
                    "t": tiempos_rel_str,
                    "T_IND.": pt_data["lecturas"]
                })

                df_editado = st.data_editor(
                    df_pt,
                    use_container_width=True,
                    hide_index=True,
                    height=380,
                    disabled=["NRO.", "t"],
                    column_config={
                        "NRO.": st.column_config.NumberColumn("NRO.", width="small"),
                        "t": st.column_config.TextColumn("t", width="small"),
                        "T_IND.": st.column_config.NumberColumn("T_IND. (°C)", format="%.2f", step=0.1)
                    },
                    key=f"ed_{st.session_state.equipo_activo_idx}_{pt_idx}"
                )
                pt_data["lecturas"] = [None if pd.isna(v) else float(v) for v in df_editado["T_IND."].tolist()]

    eq_actual["observaciones"] = st.text_area("Observaciones (Opcional)", value=eq_actual["observaciones"])

# -------------------------------------------------------------------------
# VISTA 5: REVISAR Y DESCARGAR JSON POR EQUIPO
# -------------------------------------------------------------------------
elif st.session_state.seccion_activa == "descargar":
    st.subheader("📥 Revisión y Descarga de Archivos JSON")
    st.write("Se generará **un archivo `.json` independiente por cada equipo**, incluyendo los datos en común de la cotización.")

    for idx, eq in enumerate(st.session_state.equipos_lista):
        with st.container(border=True):
            st.markdown(f"### Equipo #{idx + 1}: `{eq['equipo']}` — ID: `{eq['id_interna'] or 'SIN ID'}`")

            faltantes = []
            if not st.session_state.cotizacion["nro_ctz"].strip():
                faltantes.append("Nº Cotización")
            if not st.session_state.cotizacion["empresa"].strip():
                faltantes.append("Empresa")
            if not st.session_state.cotizacion["departamento"].strip():
                faltantes.append("Departamento")
            if not st.session_state.calibrado_por.strip():
                faltantes.append("Calibrado por")

            for campo_key, nombre_campo in [
                ("equipo", "Equipo"), ("ubicacion", "Ubicación"), ("marca", "Marca"),
                ("modelo", "Modelo"), ("serie", "Serie"), ("id_interna", "ID Interna"),
                ("patron_central", "Patrón Central")
            ]:
                if not str(eq[campo_key]).strip():
                    faltantes.append(nombre_campo)

            # Validar que las horas y lecturas de puntos activos estén llenas
            for pt_num in (1, 2, 3):
                pt = eq["puntos"][pt_num]
                if pt["activo"]:
                    if not pt["hora_i"].strip() or not pt["hora_f"].strip():
                        faltantes.append(f"Hora I./F. (Pto {pt_num})")
                    if any(v is None for v in pt["lecturas"]):
                        faltantes.append(f"Lecturas T_IND. incompletas (Pto {pt_num})")

            if faltantes:
                st.warning(f"⚠️ Faltan datos obligatorios: **{', '.join(faltantes)}**")
            else:
                st.success("✅ Todos los campos obligatorios y las 30 lecturas están completos.")

            puntos_export = []
            for pt_num in (1, 2, 3):
                pt = eq["puntos"][pt_num]
                if pt["activo"]:
                    mediciones_lista = []
                    for i in range(30):
                        seg_totales = 30 * (i + 1)
                        t_rel = f"00:{seg_totales // 60:02d}:{seg_totales % 60:02d}"
                        mediciones_lista.append({
                            "NRO": i + 1,
                            "t": t_rel,
                            "T_IND": pt["lecturas"][i]
                        })
                    puntos_export.append({
                        "punto_nro": pt_num,
                        "pto_termometrico_c": pt["pto_termometrico"],
                        "hora_inicial": pt["hora_i"],
                        "hora_final": pt["hora_f"],
                        "temp_inicial_c": pt["temp_i"],
                        "temp_final_c": pt["temp_f"],
                        "hum_inicial_pct": pt["hum_i"],
                        "hum_final_pct": pt["hum_f"],
                        "mediciones": mediciones_lista
                    })

            payload_equipo = {
                "metadata": {
                    "formulario": "DMIC-LT-PE-07/F01",
                    "app_version": "INSITU V1 - LABORATORIO TEMPERATURA",
                    "fecha_generacion": hora_local_bolivia().strftime("%Y-%m-%d %H:%M:%S")
                },
                "cotizacion_empresa": {
                    "codigo_cotizacion": f"CTZ-DMIC-{st.session_state.cotizacion['nro_ctz']}-{st.session_state.cotizacion['anio_ctz']}",
                    "nro_cotizacion": st.session_state.cotizacion["nro_ctz"],
                    "anio": st.session_state.cotizacion["anio_ctz"],
                    "empresa": st.session_state.cotizacion["empresa"],
                    "direccion": st.session_state.cotizacion["direccion"],
                    "departamento": st.session_state.cotizacion["departamento"]
                },
                "instrumento": {
                    "equipo": eq["equipo"],
                    "ubicacion": eq["ubicacion"],
                    "marca": eq["marca"],
                    "modelo": eq["modelo"],
                    "serie": eq["serie"],
                    "div_escala": eq["div_escala"],
                    "rango_min": eq["rango_min"],
                    "rango_max": eq["rango_max"],
                    "id_interna": eq["id_interna"]
                },
                "patrones_esquema": {
                    "patron_central": eq["patron_central"],
                    "indicador": eq["indicador"],
                    "cantidad_sensores": eq["cant_sensores"],
                    "sensores": eq["sensores_codigos"][:eq["cant_sensores"]],
                    "geometria": eq["geometria"],
                    "distribucion": eq["distribucion"],
                    "dimensiones_externas_cm": eq["dim_ext"],
                    "dimensiones_internas_cm": eq["dim_int"],
                    "nivel_referencia_desde_arriba_cm": {
                        "profundidad_superior_AA": eq["prof_sup_nr_cm"] if (eq["cant_sensores"] == 8 and "2 Niveles" in eq["distribucion"]) else None,
                        "profundidad_inferior_BB": eq["prof_inf_nr_cm"]
                    }
                },
                "calibracion": {
                    "fecha_inicial": str(st.session_state.fecha_inicial),
                    "fecha_final": str(st.session_state.fecha_final),
                    "caracterizacion": eq["caracterizacion"],
                    "puntos_termometricos": puntos_export,
                    "observaciones": eq["observaciones"],
                    "calibrado_por": st.session_state.calibrado_por
                }
            }

            id_limpia = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in eq["id_interna"].strip()) or f"EQ{idx+1}"
            ctz_limpia = st.session_state.cotizacion["nro_ctz"].strip() or "0000"
            nombre_json = f"CTZ-{ctz_limpia}_{id_limpia}_{hora_local_bolivia().strftime('%Y%m%d_%H%M')}.json"

            st.download_button(
                label=f"📥 Descargar JSON · {nombre_json}",
                data=json.dumps(payload_equipo, indent=4, ensure_ascii=False).encode("utf-8"),
                file_name=nombre_json,
                mime="application/json",
                type="primary",
                key=f"dl_{idx}"
            )
