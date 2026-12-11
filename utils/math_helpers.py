import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import html
import re
import unicodedata
import csv
import difflib
import copy
import streamlit as st
import base64
import io
from PIL import Image
from utils.load_engine import *
from utils.load_engine import SENTINEL_STRINGS, safe_float, safe_bool, limpiar_nombre

DEFAULT_CONFIG_MAPEO = {
    "wellness": {
        "nombre": "Nombre",
        "fecha": "Marca temporal",
        "tqr": "TQR",
        "fatiga": "W_Fatiga",
        "sueno": "W_Sueño",
        "dolor": "W_Dolor",
        "estres": "W_Estres",
        "humor": "W_Humor",
    },
    "rpe": {
        "nombre": "Nombre",
        "fecha": "Marca temporal",
        "minutos": "MIN",
        "rpe": "RPE",
    },
    "gps": {
        "nombre": "Player Name",
        "fecha": "Activity Date",
        "min_gps": "Time Played",
        "dis": "Distance (km)",
        "v_med": "Avg Speed (km/h)",
        "v_max": "Max Speed (km/h)",
        "hid_21": "HID distance (> 21.00 km/h)",
        "hid_24": "HID distance (> 24.00 km/h)",
        "spr_24": "# of Sprints (> 24.00 km/h)",
        "spr_27": "# of Sprints (> 30.00 km/h)",
        "acc_max": "ACC. MÁXIMA",
        "acc_2": "# of Accelerations (> 2.00 m/s²)",
        "acc_3": "# of Accelerations (> 3.00 m/s²)",
        "acc_4": "# of Accelerations (> 4.00 m/s²)",
        "dcc_2": "# of Decelerations (> 2.00 m/s²)",
        "dcc_3": "# of Decelerations (> 3.00 m/s²)",
        "dcc_4": "# of Decelerations (> 4.00 m/s²)",
        "r_0_7": "Distance Speed Range (0 - 7 km)",
        "r_7_14": "Distance Speed Range (7 - 14 km)",
        "r_14_21": "Distance Speed Range (14 - 21 km)",
        "r_21_24": "Distance Speed Range (21 - 24 km)",
        "r_24_27": "Distance Speed Range (24 - 27 km)",
        "r_27_30": "Distance Speed Range (27 - 30 km)",
        "r_30_45": "Distance Speed Range (30 - 45 km)",
    },
}


def get_default_config_mapeo():
    """Devuelve una copia independiente del mapeo por defecto de columnas."""
    return copy.deepcopy(DEFAULT_CONFIG_MAPEO)


def get_col(row, possible_names):
    # Motor de búsqueda robusto: ignora mayúsculas y espacios invisibles en el Excel
    row_keys = {str(k).strip().lower(): k for k in row.index}
    for name in possible_names:
        clean_name = str(name).strip().lower()
        if clean_name in row_keys:
            original_key = row_keys[clean_name]
            if not pd.isna(row[original_key]):
                return safe_float(row[original_key])
    return 0.0


def extraer_minutos(tiempo_str):
    """Interpreta minutos GPS en múltiples formatos (65' 38'', 85', 75 min, MM:SS, HH:MM:SS, numérico)."""
    if tiempo_str is None or isinstance(tiempo_str, bool):
        return 0.0
    if isinstance(tiempo_str, (int, float, np.integer, np.floating)):
        num = float(tiempo_str)
        return max(0.0, round(num, 2)) if np.isfinite(num) else 0.0
    try:
        if pd.isna(tiempo_str):
            return 0.0
    except Exception:
        pass

    if isinstance(tiempo_str, (timedelta, pd.Timedelta)):
        return max(0.0, round(tiempo_str.total_seconds() / 60.0, 2))

    if hasattr(tiempo_str, "hour") and hasattr(tiempo_str, "minute") and hasattr(tiempo_str, "second"):
        total_min = tiempo_str.hour * 60.0 + tiempo_str.minute + (tiempo_str.second / 60.0)
        return max(0.0, round(total_min, 2))

    s = str(tiempo_str).replace("\xa0", " ").strip()
    if s.lower() in SENTINEL_STRINGS:
        return 0.0

    # Normalizar comillas tipográficas y dobles apóstrofes
    for q in ("’", "‘", "′", "´", "`"):
        s = s.replace(q, "'")
    for dq in ("”", "“", "″"):
        s = s.replace(dq, '"')
    s = s.replace("''", '"')

    # 1. HH:MM:SS
    m_hms = re.match(r"^\s*(\d+)\s*:\s*(\d{1,2})\s*:\s*(\d{1,2}(?:[.,]\d+)?)\s*$", s)
    if m_hms:
        h = int(m_hms.group(1))
        mins = int(m_hms.group(2))
        sec = safe_float(m_hms.group(3))
        return max(0.0, round(h * 60.0 + mins + sec / 60.0, 2))

    # 2. MM:SS
    m_ms = re.match(r"^\s*(\d+)\s*:\s*(\d{1,2}(?:[.,]\d+)?)\s*$", s)
    if m_ms:
        mins = int(m_ms.group(1))
        sec = safe_float(m_ms.group(2))
        return max(0.0, round(mins + sec / 60.0, 2))

    # 3. Minutos y segundos con comillas: ej. "65' 38\"", "65'38\"", "1h 05' 38\""
    m_qms = re.search(
        r"(?:(\d+)\s*h\s*)?(\d+)\s*'\s*(\d+(?:[.,]\d+)?)\s*(?:\"|s|sec|seg)?",
        s,
        flags=re.IGNORECASE,
    )
    if m_qms:
        h = int(m_qms.group(1)) if m_qms.group(1) else 0
        mins = int(m_qms.group(2))
        sec = safe_float(m_qms.group(3))
        return max(0.0, round(h * 60.0 + mins + sec / 60.0, 2))

    # 4. Solo minutos con apóstrofe: ej. "85'"
    m_qm = re.search(r"(\d+(?:[.,]\d+)?)\s*'", s)
    if m_qm:
        return max(0.0, round(safe_float(m_qm.group(1)), 2))

    # 5. Solo segundos con comilla doble: ej. '45"'
    m_qs = re.match(r'^\s*(\d+(?:[.,]\d+)?)\s*"\s*$', s)
    if m_qs:
        return max(0.0, round(safe_float(m_qs.group(1)) / 60.0, 2))

    # 6. Fallback numérico (ej. "75 min", "75,5", "75")
    return max(0.0, round(safe_float(s), 2))


_NON_PLAYER_STRINGS = {
    "nan", "none", "null", "n/a", "na", "-", "--",
    "total", "media", "promedio", "equipo", "team",
}


def emparejar_nombre(nombre_excel, nombres_plantilla):
    """Empareja un nombre importado con la plantilla evitando falsos positivos y cruces ambiguos."""
    if nombre_excel is None or not nombres_plantilla:
        return None
    try:
        if pd.isna(nombre_excel):
            return None
    except Exception:
        pass

    n_ex = limpiar_nombre(nombre_excel)
    if not n_ex or len(n_ex) < 2 or n_ex in _NON_PLAYER_STRINGS:
        return None

    candidatos = [(n_app, limpiar_nombre(n_app)) for n_app in nombres_plantilla if limpiar_nombre(n_app)]
    if not candidatos:
        return None

    # Nivel 1: Coincidencia exacta tras normalizar tildes y espacios
    for n_app, n_app_cl in candidatos:
        if n_ex == n_app_cl:
            return n_app

    def _tokens(txt):
        return re.sub(r"[,.;:/_-]+", " ", txt).split()

    toks_ex = _tokens(n_ex)
    set_ex = set(toks_ex)

    # Nivel 2a: Mismo conjunto exacto de palabras (ej. "Pérez, Juan" == "Juan Pérez")
    if set_ex:
        matches_exact_set = [n_app for n_app, n_app_cl in candidatos if set(_tokens(n_app_cl)) == set_ex]
        if len(matches_exact_set) == 1:
            return matches_exact_set[0]
        if len(matches_exact_set) > 1:
            return None

    # Nivel 2b: Subconjunto único de tokens completos (nunca subcadena parcial como "Juan" en "Juanma")
    matches_subset = []
    for n_app, n_app_cl in candidatos:
        set_app = set(_tokens(n_app_cl))
        if not set_app:
            continue
        if set_ex < set_app or set_app < set_ex:
            inter = set_ex & set_app
            if any(len(t) >= 3 for t in inter):
                matches_subset.append(n_app)

    if len(matches_subset) == 1:
        return matches_subset[0]
    if len(matches_subset) > 1:
        return None

    # Nivel 3: Fuzzy estricto solo para errores tipográficos claros (longitud >= 5 y sin ambigüedad)
    if len(n_ex) >= 5:
        scored = []
        for n_app, n_app_cl in candidatos:
            if len(n_app_cl) < 5:
                continue
            score = difflib.SequenceMatcher(None, n_ex, n_app_cl).ratio()
            scored.append((score, n_app))
        if scored:
            scored.sort(key=lambda x: x[0], reverse=True)
            best_score, best_name = scored[0]
            second_score = scored[1][0] if len(scored) > 1 else 0.0
            if best_score >= 0.85 and (len(scored) == 1 or (best_score - second_score >= 0.05 and second_score < 0.85)):
                return best_name

    return None


def leer_archivo_tabular(uploaded_file):
    """Lee archivos .xlsx o .csv detectando automáticamente codificación (UTF-8/Latin-1) y separador."""
    if uploaded_file is None:
        return pd.DataFrame()

    nombre = str(getattr(uploaded_file, "name", "")).lower()
    if nombre.endswith(".csv") or nombre.endswith(".txt"):
        uploaded_file.seek(0)
        raw_bytes = uploaded_file.read()
        uploaded_file.seek(0)
        if not raw_bytes:
            return pd.DataFrame()

        texto = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                texto = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if texto is None:
            texto = raw_bytes.decode("latin-1", errors="replace")

        lineas_no_vacias = [ln for ln in texto.splitlines() if ln.strip()]
        if not lineas_no_vacias:
            return pd.DataFrame()

        muestra = "\n".join(lineas_no_vacias[:5])
        sep = None
        try:
            dialect = csv.Sniffer().sniff(muestra, delimiters=";,\t")
            sep = dialect.delimiter
        except Exception:
            cabecera = lineas_no_vacias[0]
            if cabecera.count(";") >= cabecera.count(",") and cabecera.count(";") > 0:
                sep = ";"
            elif cabecera.count("\t") > 0 and cabecera.count(",") == 0:
                sep = "\t"
            else:
                sep = ","

        df = pd.read_csv(io.StringIO(texto), sep=sep)
        if len(df.columns) == 1:
            col0 = str(df.columns[0])
            alt_sep = ";" if ";" in col0 else ("," if "," in col0 else None)
            if alt_sep and alt_sep != sep:
                df_alt = pd.read_csv(io.StringIO(texto), sep=alt_sep)
                if len(df_alt.columns) > 1:
                    return df_alt
        return df

    uploaded_file.seek(0)
    return pd.read_excel(uploaded_file)


def construir_mapa_columnas(df):
    """Mapea nombres de columnas normalizados (sin espacios ni mayúsculas) al nombre real del DataFrame."""
    if df is None or df.empty:
        return {}
    return {str(c).strip().lower(): c for c in df.columns}


def resolver_columna(df, nombre_esperado):
    """Devuelve el nombre real de columna en df ignorando mayúsculas y espacios alrededor."""
    if not nombre_esperado:
        return None
    col_map = construir_mapa_columnas(df)
    return col_map.get(str(nombre_esperado).strip().lower())


def obtener_valor_col(row, col_map, nombre_esperado, default=None):
    """Obtiene el valor de una fila usando un nombre de columna insensible a mayúsculas y espacios."""
    if not nombre_esperado:
        return default
    col_real = col_map.get(str(nombre_esperado).strip().lower())
    if col_real is not None:
        return row.get(col_real, default)
    return default


def detectar_factores_gps(df, col_map, cfg_g):
    """Detecta si las distancias GPS vienen en km o ya en metros para evitar multiplicar por 1000."""
    def _max_pos(cfg_key):
        col_cfg = cfg_g.get(cfg_key, "")
        col_real = col_map.get(str(col_cfg).strip().lower()) if col_cfg else None
        if not col_real or col_real not in df.columns:
            return 0.0
        vals = df[col_real].apply(safe_float)
        vals_pos = vals[vals > 0]
        return float(vals_pos.max()) if not vals_pos.empty else 0.0

    factor_dis = 0.001 if _max_pos("dis") > 50.0 else 1.0
    factor_hid21 = 1.0 if _max_pos("hid_21") > 15.0 else 1000.0
    factor_hid24 = 1.0 if _max_pos("hid_24") > 15.0 else 1000.0

    zonas_keys = ["r_0_7", "r_7_14", "r_14_21", "r_21_24", "r_24_27", "r_27_30", "r_30_45"]
    max_zona = max((_max_pos(k) for k in zonas_keys), default=0.0)
    factor_zonas = 1.0 if max_zona > 25.0 else 1000.0

    return {
        "dis": factor_dis,
        "hid_21": factor_hid21,
        "hid_24": factor_hid24,
        "zonas": factor_zonas,
        "metros_detectados": (
            factor_dis < 1.0 or factor_hid21 == 1.0 or factor_hid24 == 1.0 or factor_zonas == 1.0
        ),
    }

def obtener_numero_semana(fecha_str):
    fecha = datetime.strptime(fecha_str, "%Y-%m-%d")
    iso_year, iso_week, _ = fecha.isocalendar()
    return (iso_year * 100) + iso_week

def obtener_rango_fechas_semana(fecha_str):
    fecha = datetime.strptime(fecha_str, "%Y-%m-%d")
    lunes = fecha - timedelta(days=fecha.weekday())
    domingo = lunes + timedelta(days=6)
    return lunes.strftime("%d/%m"), domingo.strftime("%d/%m"), lunes, domingo

def categorizar_duracion(dias):
    if pd.isna(dias) or dias is None or dias == "": return "Activa"
    dias = int(dias)
    if dias <= 3: return "Mínima (1-3d)"
    if dias <= 7: return "Leve (4-7d)"
    if dias <= 28: return "Moderada (8-28d)"
    return "Grave (>28d)"

def validar_estructuras_memoria():
    for p in st.session_state.get("plantilla", []):
        if "lateralidad" not in p: p["lateralidad"] = "Diestro"
        if "foto" not in p: p["foto"] = None

    for les in st.session_state.get("lesiones", []):
        if "dias_baja" not in les: les["dias_baja"] = None
        if "estado" not in les: les["estado"] = "Activa"

    for s in st.session_state.get("sesiones", []):
        if s.get("informe_generado"):
            for d in s.get("datos_informe", []):
                for z in ['Z1', 'Z2', 'Z3', 'Z4', 'Z5', 'Z6', 'W_Fatiga', 'W_Sueño', 'W_Dolor', 'W_Estres', 'W_Humor', 'MIN_GPS']:
                    if z not in d: d[z] = 0.0

def sincronizar_plantilla_sesiones():
    if "plantilla" in st.session_state and st.session_state.plantilla:
        dict_pos = {limpiar_nombre(p["JUGADOR"]): p["POS"] for p in st.session_state.plantilla}
        dict_nombres = {limpiar_nombre(p["JUGADOR"]): p["JUGADOR"] for p in st.session_state.plantilla}

        for s in st.session_state.get("sesiones", []):
            if s.get("datos_informe"):
                for d in s["datos_informe"]:
                    jug_limpio = limpiar_nombre(d.get("JUGADOR", ""))
                    if jug_limpio in dict_pos:
                        d["POS"] = dict_pos[jug_limpio]
                        d["JUGADOR"] = dict_nombres[jug_limpio]

def get_base64_of_bin_file(bin_file):
    if bin_file:
        try:
            # 1. Abrir la imagen subida
            img = Image.open(bin_file)
            
            # 2. Convertir a RGB (Evita errores con PNGs transparentes al guardar como JPEG)
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
                
            # 3. Redimensionar manteniendo la proporción (máximo 200x200)
            img.thumbnail((200, 200))
            
            # 4. Guardar temporalmente en memoria con compresión
            buffered = io.BytesIO()
            img.save(buffered, format="JPEG", quality=70)
            
            # 5. Convertir a Base64 el archivo ya comprimido
            return base64.b64encode(buffered.getvalue()).decode()
        except Exception:
            # Fallback de seguridad por si falla la lectura de la imagen
            bin_file.seek(0)
            return base64.b64encode(bin_file.read()).decode()
    return None

meses_esp = {1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril", 5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto", 9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre"}

def esc_html(val):
    """Escapa texto dinámico para inyección segura en HTML (prevención XSS)."""
    if val is None:
        return ""
    return html.escape(str(val), quote=True)


def mostrar_tabla_moderna(styler_obj):
    if hasattr(styler_obj, 'data'):
        df_base = styler_obj.data
        cols_texto = [c for c in df_base.columns if not pd.api.types.is_numeric_dtype(df_base[c])]
        styler_obj = styler_obj.hide(axis="index").set_table_attributes('class="modern-table"')
        if cols_texto:
            styler_obj = styler_obj.format(escape="html", subset=cols_texto)
        styler_obj = styler_obj.format_index(escape="html", axis=1)
        html_tabla = styler_obj.to_html()
        st.markdown(html_tabla, unsafe_allow_html=True)
    else:
        df_temp = styler_obj.copy()
        for col in df_temp.columns:
            if 'fecha' in col.lower() or 'id_sesion' in col.lower():
                df_temp[col] = pd.to_datetime(df_temp[col], errors='coerce').dt.strftime('%d-%m-%Y')
            elif pd.api.types.is_numeric_dtype(df_temp[col]):
                col_lower = col.lower()
                if any(m in col_lower for m in ['wellness', 'tqr', 'rpe', 'ratio', 'dis (km)', 'dis ai', 'vmax', 'v_max']):
                    df_temp[col] = df_temp[col].round(1)
                elif any(m in col_lower for m in ['min', 'carga', 'sprint', 'acc', 'dcc', 'z1', 'z2', 'z3', 'z4', 'z5', 'z6']):
                    df_temp[col] = df_temp[col].round(0)
                else:
                    df_temp[col] = df_temp[col].round(2)
        html_tabla = df_temp.to_html(index=False, classes="modern-table", escape=True, border=0)
        st.markdown(html_tabla, unsafe_allow_html=True)
    
def set_login_background():
    css = """
    <style>
    /* --- EXPANSIÓN A LOS LATERALES --- */
    .block-container { 
        padding-top: 4rem !important; 
        max-width: 96% !important; 
        position: relative; 
        z-index: 1; 
    }

    /* --- ELIMINAR RECUADROS GRISES --- */
    div[data-testid="stVerticalBlockBorderWrapper"],
    div[data-testid="stDecoration"] {
        border: none !important;
        box-shadow: none !important;
        background: transparent !important;
    }

    /* --- FONDO ANIMADO DE PARTÍCULAS (LOGIN) --- */
    .stApp {
        background-color: #0b0e14 !important;
        background-image: 
            radial-gradient(circle at 15% 50%, rgba(197, 160, 89, 0.08), transparent 30%), 
            radial-gradient(circle at 85% 30%, rgba(226, 232, 240, 0.05), transparent 25%) !important;
    }

    /* Malla / Grid base */
    .stApp::before {
        content: "";
        position: fixed;
        top: 0; left: 0; width: 100vw; height: 100vh;
        background-image: 
            linear-gradient(rgba(255, 255, 255, 0.015) 1px, transparent 1px),
            linear-gradient(90deg, rgba(255, 255, 255, 0.015) 1px, transparent 1px);
        background-size: 50px 50px;
        pointer-events: none;
        z-index: 0;
    }

    /* Partículas Doradas y Plateadas en movimiento continuo */
    .stApp::after {
        content: "";
        position: fixed;
        top: -50%; left: -50%; width: 200%; height: 200%;
        background-image: 
            radial-gradient(2px 2px at 20px 30px, #C5A059, rgba(0,0,0,0)),
            radial-gradient(2px 2px at 40px 70px, #E2E8F0, rgba(0,0,0,0)),
            radial-gradient(2.5px 2.5px at 90px 40px, #C5A059, rgba(0,0,0,0)),
            radial-gradient(2px 2px at 160px 120px, #E2E8F0, rgba(0,0,0,0)),
            radial-gradient(2.5px 2.5px at 200px 50px, #C5A059, rgba(0,0,0,0));
        background-size: 250px 250px;
        animation: particleDrift 40s linear infinite;
        pointer-events: none;
        z-index: 0;
        opacity: 0.7; /* Opacidad forzada para que las veas claramente */
    }

    @keyframes particleDrift {
        0% { transform: translateY(0) translateX(0); }
        100% { transform: translateY(-250px) translateX(-250px); }
    }

    header[data-testid="stHeader"] { background: transparent !important; }
    [data-testid="stToolbar"] { display: none !important; }
    [data-testid="InputInstructions"] { display: none !important; }
    
    /* --- TARJETA DE LOGIN OSCURA --- */
    div[data-testid="stTabs"] {
        background-color: rgba(11, 16, 26, 0.85) !important; 
        padding: 35px 40px 45px 40px !important;
        border-radius: 20px !important;
        box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.8), 0 0 20px rgba(197, 160, 89, 0.1) !important;
        border: 1px solid rgba(197, 160, 89, 0.2) !important;
        backdrop-filter: blur(12px);
    }
    div[role="tabpanel"] { background-color: transparent !important; }
    div[data-testid="stTabs"] [data-baseweb="tab-list"] { background-color: transparent !important; border: none !important; border-bottom: 1px solid #111318 !important; border-radius: 0 !important; gap: 20px !important; margin-bottom: 20px !important; }
    div[data-testid="stTabs"] [data-baseweb="tab"] { color: #64748b !important; font-size: 0.85rem !important; font-weight: 700 !important; background-color: transparent !important; text-transform: uppercase; letter-spacing: 0.5px; }
    div[data-testid="stTabs"] [aria-selected="true"] { color: #C5A059 !important; border-bottom: 2px solid #C5A059 !important; background-color: transparent !important; }
    div[data-testid="stTabs"] label { color: #cbd5e1 !important; font-size: 0.85rem !important; font-weight: 600 !important; margin-bottom: 4px !important; }
    div[data-testid="stTextInput"] input { background-color: #0b0e14 !important; border: 1px solid #111318 !important; color: #f8fafc !important; padding: 12px 14px !important; border-radius: 8px !important; font-size: 0.95rem !important; }
    div[data-testid="stTextInput"] input:focus { border: 1px solid #C5A059 !important; box-shadow: none !important; }
    div[data-testid="stFormSubmitButton"] button { background-color: #C5A059 !important; color: #111318 !important; border: none !important; border-radius: 8px !important; box-shadow: 0 4px 10px rgba(197, 160, 89, 0.3) !important; width: 100% !important; margin-top: 10px; padding: 12px !important; font-size: 1rem !important; font-weight: 800 !important; transition: all 0.2s ease; }
    div[data-testid="stFormSubmitButton"] button:hover { background-color: #D6B26E !important; transform: translateY(-2px); box-shadow: 0 6px 15px rgba(197, 160, 89, 0.4) !important; }
    div[data-testid="stCheckbox"] label span { color: #94a3b8 !important; font-size: 0.85rem !important; }
    </style>
    """
    import streamlit as st
    st.markdown(css, unsafe_allow_html=True)

import requests
from geopy.geocoders import Nominatim
import streamlit as st

@st.cache_data(ttl=86400, show_spinner=False)
def obtener_coordenadas(ciudad):
    if not ciudad: return None, None
    # 1. API rápida de Geocoding de Open-Meteo (no bloquea IPs de Streamlit Cloud)
    try:
        url_geo = f"https://geocoding-api.open-meteo.com/v1/search?name={ requests.utils.quote(str(ciudad).strip()) }&count=1&language=es&format=json"
        r_geo = requests.get(url_geo, timeout=3).json()
        if r_geo.get("results"):
            return r_geo["results"][0]["latitude"], r_geo["results"][0]["longitude"]
    except Exception:
        pass
    # 2. Fallback a Nominatim con timeout corto
    try:
        geolocator = Nominatim(user_agent="loadlab_elite_v2")
        location = geolocator.geocode(ciudad, timeout=3)
        if location:
            return location.latitude, location.longitude
    except Exception:
        pass
    return None, None

@st.cache_data(ttl=3600, show_spinner=False)
def obtener_clima(ciudad, fecha_str):
    if not ciudad or not fecha_str:
        return None
    try:
        fecha_dt = datetime.strptime(str(fecha_str)[:10], "%Y-%m-%d").date()
        dias_diferencia = (fecha_dt - datetime.today().date()).days
        # No existe previsión meteorológica a más de 15 días vista
        if dias_diferencia > 15:
            return None
    except Exception:
        dias_diferencia = 0

    lat, lon = obtener_coordenadas(ciudad)
    if not lat or not lon:
        return None
    
    try:
        response = {}
        # Solo llamamos al archivo histórico si la sesión es de hace más de 5 días
        if dias_diferencia < -5:
            url_archive = f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}&daily=temperature_2m_max,precipitation_sum&timezone=auto&start_date={fecha_str}&end_date={fecha_str}"
            response = requests.get(url_archive, timeout=3).json()
        
        if "error" in response or "daily" not in response:
            url_forecast = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=temperature_2m_max,precipitation_sum&timezone=auto&start_date={fecha_str}&end_date={fecha_str}"
            response = requests.get(url_forecast, timeout=3).json()

        if "daily" in response and response["daily"].get("temperature_2m_max"):
            t_max = response["daily"]["temperature_2m_max"][0]
            lluvia = response["daily"]["precipitation_sum"][0]
            
            if t_max is not None:
                temp_real = float(t_max)
                estado = "🌧️ Lluvia" if lluvia and lluvia > 1.0 else "☀️ Despejado"
                return {"temp": temp_real, "estado": estado}
    except Exception as e:
        print(f"Error clima: {e}")
    return None

@st.cache_data(show_spinner=False)
def cargar_imagen_base64(ruta_archivo):
    """Lee y codifica una imagen en base64 con caché ligera para evitar lecturas en cada recarga."""
    try:
        with open(ruta_archivo, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode()
    except Exception:
        return None


@st.cache_data(ttl=3600, show_spinner=False)
def cargar_css_global():
    """Lee el archivo CSS en tiempo real (Caché eliminada para evitar bloqueos visuales)"""
    try:
        with open("style.css", "r", encoding="utf-8") as f:
            return f"<style>{f.read()}</style>"
    except Exception:
        return ""

def aplicar_color_sidebar():
    """Inyecta el color dinámico, la tipografía, el CSS global, el escudo y los botones de sesión en orden estricto."""
    css_dinamico = """
    <style>
        /* =========================================================
           OPERACIÓN RESCATE: BLINDAJE ABSOLUTO DE LA FLECHA
           ========================================================= */
        /* 1. Resucitamos el header padre, pero lo hacemos fantasma (intocable) */
        html body div[class^="stApp"] header[data-testid="stHeader"] {
            display: block !important;
            visibility: visible !important;
            background: transparent !important;
            z-index: 999990 !important;
            pointer-events: none !important; /* No bloquea los clics en la app */
        }
                
        /* 3. Ocultamos el menú nativo derecho (tres puntos) */
        html body div[class^="stApp"] header[data-testid="stHeader"] [data-testid="stToolbar"] {
            display: none !important;
        }

        /* 4. Garantizamos que el contenedor del menú siempre pueda abrirse */
        html body div[class^="stApp"] [data-testid="stSidebar"] {
            display: block !important;
        }

        /* =========================================================
           RESTO DEL DISEÑO DEL SIDEBAR
           ========================================================= */
        [data-testid="stSidebar"] {
            background-color: #0b0e14 !important;
            border-right: 1px solid #111318 !important;
        }
        [data-testid="stSidebarUserContent"] {
            height: calc(100vh - 6rem) !important;
            padding-bottom: 0 !important;
        }
        [data-testid="stSidebarUserContent"] > div {
            display: flex !important;
            flex-direction: column !important;
            height: 100% !important;
        }
        div.element-container:has(.spacer-bottom) {
            margin-top: auto !important;
        }
        @keyframes pulse-green {
            0% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
            70% { box-shadow: 0 0 0 6px rgba(16, 185, 129, 0); }
            100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
        }
        .live-dot {
            height: 8px; width: 8px; background-color: #10b981; border-radius: 50%;
            display: inline-block; animation: pulse-green 2s infinite; margin-right: 6px;
        }
        [data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3,
        [data-testid="stSidebar"] label, [data-testid="stSidebar"] p, [data-testid="stSidebar"] span {
            color: #f8fafc !important; 
            font-weight: 800 !important;
        }
    </style>
    """
    import streamlit as st
    
    # 1. Inyectar CSS dinámico del sidebar
    st.markdown(css_dinamico, unsafe_allow_html=True)
    
    # 2. Inyectar CSS global
    st.markdown(cargar_css_global(), unsafe_allow_html=True)

    # Modifica la sección de inyección de imagen y nombre en la barra lateral en math_helpers.py
    if st.session_state.get("equipo_seleccionado", False):
        with st.sidebar:
            from database.db_manager import resolver_url_media
            nombre = st.session_state.get("nombre_equipo", "EQUIPO")
            nombre_esc = esc_html(nombre)
            escudo = st.session_state.get("escudo_equipo")
            img_src = resolver_url_media(escudo) if escudo else ""

            # 1. ESCUDO Y NOMBRE DEL EQUIPO ARRIBA DE TODO
            if img_src:
                st.markdown(f"""
                    <div style='text-align: center; margin-bottom: 30px; margin-top: 10px;'>
                        <img src='{esc_html(img_src)}' style='width: 95px; height: 95px; border-radius: 50%; object-fit: cover; border: 2px solid #C5A059; box-shadow: 0 4px 15px rgba(197, 160, 89, 0.2);'>
                        <h3 style='color: #E2E8F0; margin-top: 15px; margin-bottom: 0; font-size: 1.15rem; text-transform: uppercase; letter-spacing: 0.5px;'>{nombre_esc}</h3>
                    </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown(f"""
                    <div style='text-align: center; margin-bottom: 30px; margin-top: 10px;'>
                        <div style='display: flex; justify-content: center; align-items: center; height: 95px; width: 95px; margin: 0 auto; border-radius: 50%; border: 2px solid #C5A059; background: #111318;'>
                            <span class='material-symbols-rounded' style='font-size: 45px; color: #C5A059;'>shield</span>
                        </div>
                        <h3 style='color: #E2E8F0; margin-top: 15px; margin-bottom: 0; font-size: 1.15rem; text-transform: uppercase; letter-spacing: 0.5px;'>{nombre_esc}</h3>
                    </div>
                """, unsafe_allow_html=True)
            
            # CSS para estilizar los enlaces
            st.markdown("""
            <style>
            [data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] p, 
            [data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] span {
                font-weight: 700 !important;
                font-size: 0.95rem !important;
                letter-spacing: 0.3px !important;
            }
            [data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] {
                border-radius: 8px !important;
                transition: background-color 0.2s ease !important;
            }
            [data-testid="stSidebar"] [data-testid="stPageLink-NavLink"]:hover {
                background-color: rgba(197, 160, 89, 0.1) !important;
            }
            </style>
            """, unsafe_allow_html=True)

            # 2. ENLACES DE NAVEGACIÓN
            st.markdown("<p style='color: #64748b; font-size: 0.75rem; text-transform: uppercase; font-weight: 800; margin-bottom: 8px; letter-spacing: 0.5px;'>Navegación</p>", unsafe_allow_html=True)

            st.page_link("Inicio.py", label="Inicio", icon=":material/home:")
            st.page_link("pages/1_Entrenamiento.py", label="Entrenamiento", icon=":material/calendar_month:")
            st.page_link("pages/2_Plantilla.py", label="Plantilla", icon=":material/groups:")
            st.page_link("pages/3_Lesiones.py", label="Lesiones", icon=":material/healing:")
            st.page_link("pages/4_GPS.py", label="GPS", icon=":material/satellite_alt:")
            st.page_link("pages/5_Antropometria.py", label="Antropometría", icon=":material/scale:")
            st.page_link("pages/6_Valoraciones.py", label="Valoraciones", icon=":material/fitness_center:")
            st.page_link("pages/7_Estadisticas.py", label="Estadísticas", icon=":material/query_stats:")
            st.page_link("pages/8_Predicción_de_lesiones.py", label="Predicción", icon=":material/psychology:")
            
            # 3. ESPACIADOR (Empuja los siguientes elementos abajo del todo)
            st.markdown("<div class='spacer-bottom'></div>", unsafe_allow_html=True)
            
            # 4. LOGO ICONO Y BOTONES INFERIORES
            app_logo_b64 = cargar_imagen_base64("assets/logo_icono.png")
            if app_logo_b64:
                st.markdown(f"<div style='text-align: center; margin-bottom: 15px;'><img src='data:image/png;base64,{app_logo_b64}' style='width: 38px; object-fit: contain; opacity: 0.9; border-radius: 8px; box-shadow: 0 2px 6px rgba(0,0,0,0.5);'></div>", unsafe_allow_html=True)
            
            st.markdown(f"""
                <div style='display: flex; justify-content: center; margin-bottom: 15px;'>
                    <div style='background-color: #111318; border: 1px solid rgba(197, 160, 89, 0.3); padding: 4px 12px; border-radius: 10px; font-size: 0.65rem; color: #C5A059; font-weight: 800; text-transform: uppercase; display: flex; align-items: center; box-shadow: 0 2px 5px rgba(0,0,0,0.3);'>
                        <span class='live-dot'></span> LIVE SYNC
                    </div>
                </div>
            """, unsafe_allow_html=True)

            if st.button(":material/swap_horiz: Cambiar Equipo", use_container_width=True, key="btn_cambiar_eq_sb"):
                st.session_state.equipo_seleccionado = False
                st.rerun()
            if st.button(":material/logout: Cerrar Sesión", use_container_width=True, key="btn_cerrar_ses_sb"):
                try:
                    from database.db_manager import get_supabase_client
                    get_supabase_client().auth.sign_out()
                except Exception:
                    pass

                st.session_state.clear()
                st.session_state["logout_intent"] = True
                st.session_state["borrar_cookies"] = True
                st.session_state["autenticado"] = False
                st.session_state["equipo_seleccionado"] = False
                st.session_state["usuario_id"] = None
                try:
                    st.switch_page("Inicio.py")
                except Exception:
                    st.rerun()
                               
def render_estado_vacio(icono, titulo, descripcion, accion_sugerida=None):
    """Renderiza una tarjeta moderna Dark Mode para pantallas sin datos (Onboarding)"""
    html_accion = f'<p style="color: #C5A059; font-weight: 800; font-size: 0.85rem; margin-top: 20px; text-transform: uppercase; letter-spacing: 0.05em;">↳ {esc_html(accion_sugerida)}</p>' if accion_sugerida else ''
    
    html = f"""
    <div style="background-color: #111318; border: 2px dashed #1c1f26; border-radius: 12px; padding: 50px 20px; text-align: center; margin: 20px 0; box-shadow: 0 4px 12px rgba(0, 0, 0, 0.25);">
        <div style="font-size: 3.5rem; margin-bottom: 15px; opacity: 0.9;">{esc_html(icono)}</div>
        <h3 style="color: #f8fafc; font-weight: 800; font-size: 1.3rem; margin-bottom: 10px; text-transform: uppercase;">{esc_html(titulo)}</h3>
        <p style="color: #94a3b8; font-size: 0.95rem; max-width: 500px; margin: 0 auto; line-height: 1.5;">{esc_html(descripcion)}</p>
        {html_accion}
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)

def validar_columnas_excel(df, nombre_archivo, columnas_esperadas):
    """
    Analiza un DataFrame recién subido. Si le faltan columnas críticas,
    devuelve un mensaje de error descriptivo para el usuario en lugar de un colapso.
    """
    nom_safe = esc_html(nombre_archivo)
    if df.empty:
        return False, f"El archivo <b>{nom_safe}</b> está vacío o corrupto."
        
    columnas_reales = [str(c).strip().lower() for c in df.columns]
    faltantes = []
    
    for col_esperada in columnas_esperadas:
        if str(col_esperada).strip().lower() not in columnas_reales:
            faltantes.append(f"'{esc_html(col_esperada)}'")
            
    if faltantes:
        msg = f"<b>🚨 Error de formato en {nom_safe}:</b> No se han encontrado las columnas {', '.join(faltantes)}. <br><br><span style='font-size: 0.85rem; color: #475569;'><i>Solución: Revisa que el encabezado del Excel coincida exactamente con lo que espera el sistema o ajusta los nombres en el 'Mapeador Dinámico' de la configuración. Cuidado con los espacios en blanco invisibles.</i></span>"
        return False, msg
        
    return True, "OK"
def render_kpi_elite(titulo, valor, subtitulo="", icono="", color_borde="#C5A059", tendencia=None):
    """
    Tarjeta KPI Spotlight con iluminación cenital y tipografía técnica tabular (JetBrains Mono).
    """
    tendencia_html = ""
    if tendencia is not None:
        val_t = tendencia.get('valor', 0)
        inverso = tendencia.get('inverso', False)
        texto_personalizado = tendencia.get('texto', 'vs Sem. Ant.')
        
        if val_t > 0.5:
            color = "#ef4444" if inverso else "#10b981"
            flecha = "▲"
        elif val_t < -0.5:
            color = "#10b981" if inverso else "#ef4444"
            flecha = "▼"
        else:
            color = "#94a3b8"
            flecha = "▬"
            if "semana" in texto_personalizado:
                texto_personalizado = "igual esta semana"
            
        tendencia_html = f"<div class='font-mono-hud' style='color: {color}; font-size: 0.78rem; font-weight: 700; margin-top: 8px; line-height: 1.2; text-align: center;'>{flecha} {abs(val_t):.1f}% <span style='font-family: Plus Jakarta Sans, sans-serif;'>{esc_html(texto_personalizado)}</span></div>"

    subtitulo_html = f"<p style='color: {color_borde}; font-size: 0.68rem; font-weight: 700; margin: 6px 0 0 0; text-align: center;'>{esc_html(subtitulo)}</p>" if subtitulo else ""
    html = (
        f'<div style="background: radial-gradient(120% 100% at 50% 0%, {color_borde}18 0%, #111318 70%); border: 1px solid rgba(255,255,255,0.07); border-top: 2px solid {color_borde}; padding: 11px 9px; border-radius: 10px; box-shadow: 0 8px 18px -4px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.08); display: flex; flex-direction: column; justify-content: center; height: 100%;">'
        f'<p style="color: #94a3b8; font-size: 0.75rem; font-weight: 800; margin: 0 0 6px 0; text-transform: uppercase; letter-spacing: 0.6px; line-height: 1.1; word-wrap: break-word; text-align: left;">{esc_html(titulo)} {esc_html(icono)}</p>'
        f'<h2 class="font-mono-hud" style="color: #f8fafc; font-size: 1.45rem; font-weight: 800; margin: 0; line-height: 1; text-align: center;">{esc_html(valor)}</h2>'
        f'{tendencia_html}'
        f'{subtitulo_html}'
        f'</div>'
    )
    import streamlit as st
    st.markdown(html, unsafe_allow_html=True)
def _limpiar_gps_virtual(reg, min_jug):
    """Revierte métricas virtuales previamente imputadas cuando el jugador ya no es elegible."""
    reg["MIN_GPS"] = min_jug
    reg["DIS"] = 0.0
    reg["DIS AI"] = 0.0
    reg["HID >21"] = 0.0
    reg["Nº SPR"] = 0.0
    reg["SPR >24"] = 0.0
    reg["ACC"] = 0.0
    reg["ACC >3"] = 0.0
    reg["DCC"] = 0.0
    reg["DCC >3"] = 0.0
    reg["Z1"] = 0.0
    reg["Z2"] = 0.0
    reg["Z3"] = 0.0
    reg["Z4"] = 0.0
    reg["Z5"] = 0.0
    reg["Z6"] = 0.0
    reg["VMAX"] = 0.0
    reg["V_Max"] = 0.0
    reg["GPS_VIRTUAL"] = False


def aplicar_imputacion_gps_global(registros, sesion_actual, plantilla_global):
    """
    Motor de imputación de élite.
    Traspasa TODAS las métricas GPS (incluidos MIN_GPS) aislando por Estado y Posición.
    Añade la bandera GPS_VIRTUAL = True para proteger los perfiles de rendimiento individual.
    """
    import pandas as pd
    es_partido_flag = "Partido" in sesion_actual.get("tipo", "")
    disp_dict = {limpiar_nombre(k): v for k, v in sesion_actual.get("disponibilidad", {}).items()}
    default_estado = "No convocado" if es_partido_flag else "Disponible"
    stats_partido = {limpiar_nombre(k): v for k, v in sesion_actual.get("estadisticas_partido", {}).items()}
    plantilla_por_nombre = {limpiar_nombre(p["JUGADOR"]): p for p in (plantilla_global or [])}

    datos_validos = []
    for reg in registros:
        jug = reg["JUGADOR"]
        jug_key = limpiar_nombre(jug)
        pos = reg.get("POS", "DEF")
        estado = disp_dict.get(jug_key, default_estado)

        # Solo usamos datos como referencia si tienen GPS real (DIS > 0 y NO virtual) y no son porteros
        if safe_float(reg.get("DIS", 0)) > 0 and not reg.get("GPS_VIRTUAL", False) and pos != "POR":
            p_match = plantilla_por_nombre.get(jug_key, {})
            pos_esp = p_match.get("pos_1", pos)
            min_gps = safe_float(reg.get("MIN_GPS", reg.get("MIN", 0)))
            if min_gps > 0:
                datos_validos.append({
                    "ESTADO": estado, "POS_ESP": pos_esp, "POS_GEN": pos, "MIN_GPS": min_gps,
                    "DIS": safe_float(reg.get("DIS")), "DIS AI": safe_float(reg.get("HID >21", reg.get("DIS AI", 0))),
                    "Nº SPR": safe_float(reg.get("SPR >24", reg.get("Nº SPR", 0))),
                    "ACC": safe_float(reg.get("ACC >3", reg.get("ACC", 0))), "DCC": safe_float(reg.get("DCC >3", reg.get("DCC", 0))),
                    "VMAX": safe_float(reg.get("V_Max", reg.get("VMAX", 0))),
                    "Z1": safe_float(reg.get("Z1", 0)), "Z2": safe_float(reg.get("Z2", 0)), "Z3": safe_float(reg.get("Z3", 0)),
                    "Z4": safe_float(reg.get("Z4", 0)), "Z5": safe_float(reg.get("Z5", 0)), "Z6": safe_float(reg.get("Z6", 0))
                })

    medias_estado_esp = {}
    medias_estado_gen = {}
    medias_estado = {}
    medias_eq = {}
    if datos_validos:
        df_val = pd.DataFrame(datos_validos)
        df_val["DIS_pm"] = df_val["DIS"] / df_val["MIN_GPS"]
        df_val["DIS_AI_pm"] = df_val["DIS AI"] / df_val["MIN_GPS"]
        df_val["SPR_pm"] = df_val["Nº SPR"] / df_val["MIN_GPS"]
        df_val["ACC_pm"] = df_val["ACC"] / df_val["MIN_GPS"]
        df_val["DCC_pm"] = df_val["DCC"] / df_val["MIN_GPS"]

        medias_estado_esp = df_val.groupby(["ESTADO", "POS_ESP"]).mean(numeric_only=True).to_dict('index')
        medias_estado_gen = df_val.groupby(["ESTADO", "POS_GEN"]).mean(numeric_only=True).to_dict('index')
        medias_estado = df_val.groupby("ESTADO").mean(numeric_only=True).to_dict('index')
        medias_eq = df_val.mean(numeric_only=True).to_dict()

    for reg in registros:
        jug = reg["JUGADOR"]
        jug_key = limpiar_nombre(jug)
        pos = reg.get("POS", "DEF")
        estado = disp_dict.get(jug_key, default_estado)

        es_virtual_previo = bool(reg.get("GPS_VIRTUAL", False))
        sin_gps_real = safe_float(reg.get("DIS", 0)) == 0 or es_virtual_previo
        min_jug = safe_float(reg.get("MIN", 0))
        rpe_jug = safe_float(reg.get("RPE", 0))

        if es_partido_flag:
            min_stats = safe_float(stats_partido.get(jug_key, {}).get("Minutos", 0))
            min_partido = min_stats if min_stats > 0 else (
                min_jug if (jug_key in disp_dict and estado in ["Titular", "Suplente"] and min_jug > 0) else 0.0
            )
            debe_imputar = (estado in ["Titular", "Suplente"]) and (pos != "POR") and sin_gps_real and (min_partido > 0)
        else:
            evidencia_entreno = (min_jug > 0) or (rpe_jug > 0)
            debe_imputar = (
                (estado in ["Disponible", "Recuperación Post-Partido"])
                and (pos != "POR")
                and sin_gps_real
                and evidencia_entreno
            )

        if datos_validos and debe_imputar:
            p_match = plantilla_por_nombre.get(jug_key, {})
            pos_esp = p_match.get("pos_1", pos)

            # Respeto estricto del ESTADO de disponibilidad
            ratios = medias_estado_esp.get(
                (estado, pos_esp),
                medias_estado_gen.get((estado, pos), medias_estado.get(estado, medias_eq))
            )

            def seguro(v):
                return 0.0 if pd.isna(v) else float(v)

            if es_partido_flag:
                # IMPUTACIÓN ESTRICTA DE GPS (Respetando MIN y CARGA manuales)
                reg["MIN_GPS"] = min_partido
                reg["DIS"] = seguro(ratios.get("DIS_pm", 0) * min_partido)
                reg["DIS AI"] = seguro(ratios.get("DIS_AI_pm", 0) * min_partido)
                reg["HID >21"] = reg["DIS AI"]
                reg["Nº SPR"] = seguro(ratios.get("SPR_pm", 0) * min_partido)
                reg["SPR >24"] = reg["Nº SPR"]
                reg["ACC"] = seguro(ratios.get("ACC_pm", 0) * min_partido)
                reg["ACC >3"] = reg["ACC"]
                reg["DCC"] = seguro(ratios.get("DCC_pm", 0) * min_partido)
                reg["DCC >3"] = reg["DCC"]
                reg["VMAX"] = seguro(ratios.get("VMAX", 0))
                reg["V_Max"] = reg["VMAX"]
                reg["GPS_VIRTUAL"] = True
            else:
                # En entrenamientos, prorrateamos según los minutos reales del jugador respecto al grupo
                min_grupo = seguro(ratios.get("MIN_GPS", 0))
                if min_grupo > 0:
                    min_efectivo_imp = min_jug if min_jug > 0 else min_grupo
                    factor_t = min_efectivo_imp / min_grupo

                    # IMPUTACIÓN ESTRICTA DE GPS (Escalada por tiempo real en campo)
                    reg["MIN_GPS"] = min_efectivo_imp
                    reg["DIS"] = seguro(ratios.get("DIS", 0) * factor_t)
                    reg["DIS AI"] = seguro(ratios.get("DIS AI", 0) * factor_t)
                    reg["HID >21"] = reg["DIS AI"]
                    reg["Nº SPR"] = seguro(ratios.get("Nº SPR", 0) * factor_t)
                    reg["SPR >24"] = reg["Nº SPR"]
                    reg["ACC"] = seguro(ratios.get("ACC", 0) * factor_t)
                    reg["ACC >3"] = reg["ACC"]
                    reg["DCC"] = seguro(ratios.get("DCC", 0) * factor_t)
                    reg["DCC >3"] = reg["DCC"]
                    reg["Z1"] = seguro(ratios.get("Z1", 0) * factor_t)
                    reg["Z2"] = seguro(ratios.get("Z2", 0) * factor_t)
                    reg["Z3"] = seguro(ratios.get("Z3", 0) * factor_t)
                    reg["Z4"] = seguro(ratios.get("Z4", 0) * factor_t)
                    reg["Z5"] = seguro(ratios.get("Z5", 0) * factor_t)
                    reg["Z6"] = seguro(ratios.get("Z6", 0) * factor_t)
                    reg["VMAX"] = seguro(ratios.get("VMAX", 0))
                    reg["V_Max"] = reg["VMAX"]
                    reg["GPS_VIRTUAL"] = True
                elif es_virtual_previo:
                    _limpiar_gps_virtual(reg, min_jug)
        elif es_virtual_previo and not debe_imputar:
            # --- REVERSIÓN DE SEGURIDAD (BUGFIX DATOS FANTASMA) ---
            # Si el jugador ya no es elegible (ej. lo cambias a Lesionado o está ausente sin MIN/RPE)
            # pero antes se le había imputado data, DEBEMOS BORRARLA.
            _limpiar_gps_virtual(reg, min_jug)

    return registros
