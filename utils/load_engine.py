import copy
import json
import re
import unicodedata
from datetime import date, datetime, timedelta
import numpy as np
import pandas as pd

# ==============================================================================
# CONSTANTES ÚNICAS DEL MOTOR DE CARGA, READINESS Y ALERTAS (FUENTE DE VERDAD)
# ==============================================================================
SPAN_AGUDA = 7
SPAN_CRONICA = 21
SHIFT_CRONICA = 7
ALPHA_AGUDA = 2.0 / (SPAN_AGUDA + 1.0)     # 0.25
ALPHA_CRONICA = 2.0 / (SPAN_CRONICA + 1.0) # 2/22 ≈ 0.0909
MAX_RATIO_AC = 4.0

ACWR_LOW = 0.80
ACWR_SWEET_MAX = 1.30
ACWR_WARN_MIN = 1.31
ACWR_DANGER = 1.50

# Suelos mínimos absolutos de carga aguda semanal para emitir alertas ACWR
MIN_AGUDA_CARGA = 1200.0   # UA
MIN_AGUDA_HSR = 400.0      # m (>21 km/h)
MIN_AGUDA_ACC = 35.0       # aceleraciones >3 m/s²
MIN_AGUDA_DCC = 35.0       # deceleraciones >3 m/s²
MIN_AGUDA_SPRINT = 100.0   # m (>24 km/h)

# Z-Score Wellness (ventana móvil 28 días)
VENTANA_DIAS_WELLNESS = 28
MIN_OBS_ZSCORE_WELLNESS = 6
MIN_STD_WELLNESS_ITEM = 0.7
MIN_STD_WELLNESS_TOTAL = 1.5
MIN_DOLOR_ROJO = 4.0
MIN_DOLOR_AMARILLO = 3.0

# Eficiencia (ventana móvil 56 días, excluyendo GPS virtual)
VENTANA_DIAS_EFICIENCIA = 56
MIN_OBS_EFICIENCIA = 5

# Expiración de alertas basadas en última sesión registrada
VENTANA_EXPIRACION_WELLNESS_DIAS = 3
VENTANA_EXPIRACION_EFICIENCIA_DIAS = 5

# Veto clínico en Readiness por dolor muscular agudo
VETO_DOLOR_AMARILLO = 5.0
VETO_DOLOR_ROJO = 6.0

EWMA_METRICAS = {
    "CARGA": {
        "sufijo": "",
        "c_min": 10.0,
        "min_aguda_alerta": MIN_AGUDA_CARGA,
        "ready_col": "EWMA_READY",
        "label": "Carga",
    },
    "EWMA_DIS_AI": {
        "sufijo": " HSR",
        "c_min": 1.0,
        "min_aguda_alerta": MIN_AGUDA_HSR,
        "ready_col": "EWMA_READY_HSR",
        "label": "HSR",
    },
    "EWMA_ACC": {
        "sufijo": " ACC",
        "c_min": 1.0,
        "min_aguda_alerta": MIN_AGUDA_ACC,
        "ready_col": "EWMA_READY_ACC",
        "label": "Tensión (ACC)",
    },
    "EWMA_DCC": {
        "sufijo": " DCC",
        "c_min": 1.0,
        "min_aguda_alerta": MIN_AGUDA_DCC,
        "ready_col": "EWMA_READY_DCC",
        "label": "Frenado (DCC)",
    },
    "EWMA_SPRINT": {
        "sufijo": " SPRINT",
        "c_min": 1.0,
        "min_aguda_alerta": MIN_AGUDA_SPRINT,
        "ready_col": "EWMA_READY_SPRINT",
        "label": "Sprint (>24 km/h)",
    },
}

SENTINEL_STRINGS = frozenset({
    "", "-", "--", "—", "–", "n/a", "na", "null", "none", "nan",
    "#n/a", "#value!", "#div/0!", "#ref!", "s/d",
})
_SENTINEL_STRINGS = SENTINEL_STRINGS


def safe_float(val):
    """Convierte valores numéricos o cadenas (coma decimal española, unidades, vacíos) a float seguro."""
    if val is None or isinstance(val, bool):
        return 0.0
    if isinstance(val, (int, float, np.integer, np.floating)):
        num = float(val)
        return num if np.isfinite(num) else 0.0
    try:
        if pd.isna(val):
            return 0.0
    except Exception:
        pass

    s = str(val).replace("\xa0", " ").strip()
    if s.lower() in SENTINEL_STRINGS:
        return 0.0

    try:
        num = float(s)
        return num if np.isfinite(num) else 0.0
    except Exception:
        pass

    match = re.search(r"[-+]?\d+(?:[.,]\d+)*(?:[eE][-+]?\d+)?", s)
    if not match:
        return 0.0

    token = match.group(0)
    if "," in token and "." in token:
        if token.rfind(",") > token.rfind("."):
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif "," in token:
        if token.count(",") > 1:
            token = token.replace(",", "")
        else:
            token = token.replace(",", ".")
    elif token.count(".") > 1:
        token = token.replace(".", "")

    try:
        num = float(token)
        return num if np.isfinite(num) else 0.0
    except Exception:
        return 0.0


def limpiar_nombre(nombre):
    """Normaliza tildes/diacríticos y espacios para comparar nombres sin alterar el texto original."""
    if nombre is None:
        return ""
    try:
        if pd.isna(nombre):
            return ""
    except Exception:
        pass
    texto = str(nombre).replace("\xa0", " ").strip()
    if not texto:
        return ""
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", texto).strip().lower()


def _es_vacio(obj):
    """Comprueba de forma segura si un dict, Series o DataFrame es None o está vacío."""
    if obj is None:
        return True
    if isinstance(obj, (pd.Series, pd.DataFrame)):
        return obj.empty
    try:
        return len(obj) == 0
    except TypeError:
        return False


def safe_bool(val, default=False):
    """Convierte a bool de forma segura evitando que NaN/None/strings falsos se evalúen como True."""
    if val is None:
        return default
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    try:
        if pd.isna(val):
            return default
    except Exception:
        pass
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("true", "1", "sí", "si", "yes"):
            return True
        if s in ("false", "0", "no", ""):
            return False
    return bool(val)


_safe_bool = safe_bool


def _num_series(df, col_name):
    if col_name not in df.columns:
        return pd.Series(0.0, index=df.index, dtype=float)
    return pd.to_numeric(df[col_name], errors="coerce").fillna(0.0).astype(float)


def extraer_distancia_sprint_df(df):
    """Extrae distancia de Sprint (>24 km/h) desde HID >24, con fallback a Z4+Z5+Z6 o R_24_27+R_27_30+R_30_45."""
    if df is None or df.empty:
        return pd.Series(dtype=float)

    res = pd.Series(0.0, index=df.index, dtype=float)
    if "HID >24" in df.columns:
        h24 = _num_series(df, "HID >24").clip(lower=0.0)
        res = res.where(res > 0, h24)

    cols_z = [c for c in ("Z4", "Z5", "Z6") if c in df.columns]
    if cols_z:
        z_sum = sum((_num_series(df, c).clip(lower=0.0) for c in cols_z), pd.Series(0.0, index=df.index, dtype=float))
        res = res.where(res > 0, z_sum)

    cols_r = [c for c in ("R_24_27", "R_27_30", "R_30_45") if c in df.columns]
    if cols_r:
        r_sum = sum((_num_series(df, c).clip(lower=0.0) for c in cols_r), pd.Series(0.0, index=df.index, dtype=float))
        res = res.where(res > 0, r_sum)

    return res


def _preparar_columnas_ewma_df(df):
    """Normaliza las métricas compuestas de entrada para el motor EWMA."""
    out = df.copy()
    dis_ai = _num_series(out, "DIS AI")
    if "HID >21" in out.columns:
        hid21 = _num_series(out, "HID >21")
        dis_ai = dis_ai.where(dis_ai > 0, hid21)
    out["EWMA_DIS_AI"] = (dis_ai + _num_series(out, "COMP_DIS_AI")).clip(lower=0.0)

    acc = _num_series(out, "ACC")
    if "ACC >3" in out.columns:
        acc3 = _num_series(out, "ACC >3")
        acc = acc.where(acc > 0, acc3)
    out["EWMA_ACC"] = (acc + _num_series(out, "COMP_ACC")).clip(lower=0.0)

    dcc = _num_series(out, "DCC")
    if "DCC >3" in out.columns:
        dcc3 = _num_series(out, "DCC >3")
        dcc = dcc.where(dcc > 0, dcc3)
    out["EWMA_DCC"] = (dcc + _num_series(out, "COMP_DCC")).clip(lower=0.0)

    out["EWMA_SPRINT"] = extraer_distancia_sprint_df(out).clip(lower=0.0)
    out["CARGA"] = _num_series(out, "CARGA").clip(lower=0.0)
    return out


def _df_desde_sesiones(sesiones, fecha_objetivo=None):
    filas = []
    for s in (sesiones or []):
        if not s.get("informe_generado") or not s.get("datos_informe"):
            continue
        fecha_s = s.get("fecha")
        if fecha_objetivo and str(fecha_s) > str(fecha_objetivo):
            continue
        for d in s["datos_informe"]:
            row = {
                "FECHA": fecha_s,
                "JUGADOR": d.get("JUGADOR", ""),
                "CARGA": safe_float(d.get("CARGA", 0.0)),
                "DIS": safe_float(d.get("DIS", 0.0)),
                "DIS AI": safe_float(d.get("DIS AI", d.get("HID >21", 0.0))),
                "HID >21": safe_float(d.get("HID >21", d.get("DIS AI", 0.0))),
                "HID >24": safe_float(d.get("HID >24", 0.0)),
                "ACC": safe_float(d.get("ACC", d.get("ACC >3", 0.0))),
                "ACC >3": safe_float(d.get("ACC >3", d.get("ACC", 0.0))),
                "DCC": safe_float(d.get("DCC", d.get("DCC >3", 0.0))),
                "DCC >3": safe_float(d.get("DCC >3", d.get("DCC", 0.0))),
                "COMP_DIS_AI": safe_float(d.get("COMP_DIS_AI", 0.0)),
                "COMP_ACC": safe_float(d.get("COMP_ACC", 0.0)),
                "COMP_DCC": safe_float(d.get("COMP_DCC", 0.0)),
                "Z4": safe_float(d.get("Z4", d.get("R_24_27", 0.0))),
                "Z5": safe_float(d.get("Z5", d.get("R_27_30", 0.0))),
                "Z6": safe_float(d.get("Z6", d.get("R_30_45", 0.0))),
                "R_24_27": safe_float(d.get("R_24_27", 0.0)),
                "R_27_30": safe_float(d.get("R_27_30", 0.0)),
                "R_30_45": safe_float(d.get("R_30_45", 0.0)),
            }
            filas.append(row)
    return pd.DataFrame(filas) if filas else pd.DataFrame()


def _columnas_ewma_dinamicas():
    cols = []
    for cfg in EWMA_METRICAS.values():
        suf = cfg["sufijo"]
        cols.extend([
            f"EWMA AGUDA{suf}",
            f"EWMA CRÓNICA{suf}",
            f"RATIO A/C{suf}",
            cfg["ready_col"],
        ])
    return cols


def construir_motor_ewma(df_master, fecha_hasta=None):
    """
    Motor único Uncoupled EWMA causal (sin fuga hacia adelante ni sobreestimación crónica).
    Devuelve (df_master_actualizado, ewma_cache_diario).
    """
    if df_master is None or df_master.empty:
        return (pd.DataFrame() if df_master is None else df_master), {}

    df = df_master.copy()
    if "FECHA_DT" not in df.columns:
        df["FECHA_DT"] = pd.to_datetime(df["FECHA"], errors="coerce")
    df = df[df["FECHA_DT"].notna()].copy()
    if df.empty:
        return df_master, {}

    df = _preparar_columnas_ewma_df(df)
    df.drop(columns=[c for c in _columnas_ewma_dinamicas() if c in df.columns], inplace=True, errors="ignore")

    fecha_min = df["FECHA_DT"].min()
    fecha_max_df = df["FECHA_DT"].max()
    if fecha_hasta is not None:
        fecha_hasta_dt = pd.to_datetime(fecha_hasta)
        fecha_max = max(fecha_max_df, fecha_hasta_dt)
    else:
        fecha_max = fecha_max_df

    rango_fechas = pd.date_range(start=fecha_min, end=fecha_max, freq="D")

    # Días abiertos solo con Wellness matutino (sin RPE ni GPS cargado todavía)
    carga_eq = df.groupby("FECHA_DT")["CARGA"].sum()
    dis_eq = df.groupby("FECHA_DT")["DIS"].sum() if "DIS" in df.columns else pd.Series(0.0, index=carga_eq.index)
    rpe_eq = df.groupby("FECHA_DT")["RPE"].sum() if "RPE" in df.columns else pd.Series(0.0, index=carga_eq.index)
    fechas_con_carga = carga_eq[(carga_eq > 0.0) | (dis_eq > 0.0) | (rpe_eq > 0.0)].index
    fechas_pendientes_carga = carga_eq[(carga_eq == 0.0) & (dis_eq == 0.0) & (rpe_eq == 0.0)].index

    ewma_cache = {
        "min_fecha": fecha_min,
        "max_fecha": fecha_max,
        "has_sprint": bool((df["EWMA_SPRINT"] > 0).any()),
        "metricas": {},
    }

    for col_metrica, cfg in EWMA_METRICAS.items():
        sufijo = cfg["sufijo"]
        c_min = cfg["c_min"]
        ready_col = cfg["ready_col"]

        df_pivot_raw = df.pivot_table(
            index="FECHA_DT", columns="JUGADOR", values=col_metrica, aggfunc="sum"
        ).fillna(0.0).astype(float)

        if df_pivot_raw.empty:
            continue

        fechas_pendientes = df_pivot_raw.index.intersection(fechas_pendientes_carga)
        df_pivot = df_pivot_raw.reindex(rango_fechas, fill_value=0.0).astype(float)

        aguda_df = pd.DataFrame(0.0, index=rango_fechas, columns=df_pivot.columns, dtype=float)
        cronica_df = pd.DataFrame(0.0, index=rango_fechas, columns=df_pivot.columns, dtype=float)
        ready_float_df = pd.DataFrame(0.0, index=rango_fechas, columns=df_pivot.columns, dtype=float)

        for jug_col in df_pivot.columns:
            s_orig = df_pivot[jug_col]
            primer_idx = s_orig[s_orig > 0].first_valid_index()
            if primer_idx is None:
                continue

            s_causal = s_orig.copy()
            s_causal.loc[s_causal.index < primer_idx] = np.nan

            mask_activo = s_causal.index >= primer_idx
            days_since = pd.Series(np.nan, index=s_causal.index, dtype=float)
            days_since.loc[mask_activo] = np.arange(1, int(mask_activo.sum()) + 1, dtype=float)
            days_cronica = np.maximum(days_since - float(SHIFT_CRONICA), 0.0)

            aguda_col = (
                s_causal.ewm(span=SPAN_AGUDA, adjust=True).mean() * np.minimum(days_since, float(SPAN_AGUDA))
            ).fillna(0.0)

            s_shift = s_causal.shift(SHIFT_CRONICA)
            cronica_raw = s_shift.ewm(span=SPAN_CRONICA, adjust=True).mean() * np.minimum(days_cronica, float(SPAN_AGUDA))
            cronica_col = cronica_raw.where(days_cronica > 0.0, 0.0).fillna(0.0)

            ready_col_s = ((days_cronica >= float(SHIFT_CRONICA)) & (cronica_col > 0.0)).astype(float)

            aguda_df[jug_col] = aguda_col
            cronica_df[jug_col] = cronica_col
            ready_float_df[jug_col] = ready_col_s

        if len(fechas_pendientes) > 0:
            fechas_con_carga_ord = sorted(fechas_con_carga)
            aguda_df.loc[fechas_pendientes] = np.nan
            cronica_df.loc[fechas_pendientes] = np.nan
            ready_float_df.loc[fechas_pendientes] = np.nan
            for f_p in fechas_pendientes:
                prev_carga = [f_c for f_c in fechas_con_carga_ord if f_c < f_p]
                if prev_carga:
                    f_ref_c = prev_carga[-1]
                    aguda_df.loc[f_p] = aguda_df.loc[f_ref_c]
                    cronica_df.loc[f_p] = cronica_df.loc[f_ref_c]
                    ready_float_df.loc[f_p] = ready_float_df.loc[f_ref_c]
            aguda_df = aguda_df.ffill().fillna(0.0)
            cronica_df = cronica_df.ffill().fillna(0.0)
            ready_float_df = ready_float_df.ffill().fillna(0.0)

        ready_bool_df = ready_float_df >= 0.5
        cronica_segura = cronica_df.clip(lower=c_min)
        ratio_df = (aguda_df / cronica_segura).clip(upper=MAX_RATIO_AC).where(ready_bool_df, 1.0)

        ewma_cache["metricas"][col_metrica] = {
            "aguda": aguda_df,
            "cronica": cronica_df,
            "ratio": ratio_df,
            "ready": ready_bool_df,
            "daily": df_pivot,
        }

        a_melt = aguda_df.reset_index().melt(id_vars="index", var_name="JUGADOR", value_name=f"EWMA AGUDA{sufijo}")
        c_melt = cronica_df.reset_index().melt(id_vars="index", var_name="JUGADOR", value_name=f"EWMA CRÓNICA{sufijo}")
        r_melt = ratio_df.reset_index().melt(id_vars="index", var_name="JUGADOR", value_name=f"RATIO A/C{sufijo}")
        b_melt = ready_bool_df.reset_index().melt(id_vars="index", var_name="JUGADOR", value_name=ready_col)

        for df_melt in (a_melt, c_melt, r_melt, b_melt):
            df_melt.rename(columns={"index": "FECHA_DT"}, inplace=True)

        df = df.merge(a_melt, on=["FECHA_DT", "JUGADOR"], how="left")
        df = df.merge(c_melt, on=["FECHA_DT", "JUGADOR"], how="left")
        df = df.merge(r_melt, on=["FECHA_DT", "JUGADOR"], how="left")
        df = df.merge(b_melt, on=["FECHA_DT", "JUGADOR"], how="left")

        df[f"EWMA AGUDA{sufijo}"] = df[f"EWMA AGUDA{sufijo}"].fillna(0.0).astype(float)
        df[f"EWMA CRÓNICA{sufijo}"] = df[f"EWMA CRÓNICA{sufijo}"].fillna(0.0).astype(float)
        df[f"RATIO A/C{sufijo}"] = df[f"RATIO A/C{sufijo}"].fillna(1.0).astype(float)
        df[ready_col] = df[ready_col].fillna(False).astype(bool)

    return df, ewma_cache


def _mask_filas_con_carga(df):
    """Devuelve máscara booleana de filas con carga o GPS/RPE registrado (> 0)."""
    if df is None or df.empty:
        return pd.Series(dtype=bool)
    cols_carga = (
        "CARGA", "DIS", "RPE", "DIS AI", "HID >21", "ACC", "ACC >3",
        "DCC", "DCC >3", "HID >24", "COMP_DIS_AI", "COMP_ACC", "COMP_DCC",
    )
    mask = pd.Series(False, index=df.index, dtype=bool)
    for col in cols_carga:
        if col in df.columns:
            mask = mask | (_num_series(df, col) > 0.0)
    return mask


def obtener_fecha_evaluacion_ewma(df_master=None, sesiones=None, fecha_ref=None):
    """
    Determina la fecha efectiva de evaluación EWMA del equipo:
    - Si en `fecha_ref` ya existe al menos una sesión con carga registrada, usa `fecha_ref`.
    - Si en `fecha_ref` todavía no hay carga (día libre o sesión pendiente), usa la fecha
      de la última sesión con carga registrada sin inyectar un 0.0 prematuro.
    """
    fecha_ref_dt = _to_date_safe(fecha_ref)
    fecha_ref_str = fecha_ref_dt.strftime("%Y-%m-%d")

    fechas_con_carga = set()
    if df_master is not None and not df_master.empty and "FECHA" in df_master.columns:
        df_f = df_master.copy()
        df_f["FECHA_STR"] = df_f["FECHA"].astype(str).str.slice(0, 10)
        df_f = df_f[df_f["FECHA_STR"] <= fecha_ref_str]
        if not df_f.empty:
            mask_c = _mask_filas_con_carga(df_f)
            if mask_c.any():
                fechas_con_carga.update(df_f.loc[mask_c, "FECHA_STR"].dropna().astype(str).tolist())
    elif sesiones:
        cols_chk = (
            "CARGA", "DIS", "RPE", "DIS AI", "HID >21", "ACC", "ACC >3",
            "DCC", "DCC >3", "HID >24", "COMP_DIS_AI", "COMP_ACC", "COMP_DCC",
        )
        for s in sesiones:
            if not s.get("informe_generado") or not s.get("datos_informe"):
                continue
            f_s = str(s.get("fecha", ""))[:10]
            if not f_s or f_s > fecha_ref_str:
                continue
            if any(any(safe_float(d.get(c, 0.0)) > 0.0 for c in cols_chk) for d in s.get("datos_informe", [])):
                fechas_con_carga.add(f_s)

    if fecha_ref_str in fechas_con_carga:
        return fecha_ref_str
    if fechas_con_carga:
        return max(fechas_con_carga)
    return fecha_ref_str


def _resolver_ewma_cache(fecha_objetivo, df_master=None, sesiones=None, ewma_cache=None):
    """Obtiene el caché EWMA diario válido hasta `fecha_objetivo` sin recálculos innecesarios."""
    fecha_dt = pd.to_datetime(fecha_objetivo)

    if ewma_cache is None:
        try:
            import streamlit as st
            ewma_cache = st.session_state.get("ewma_diario_cache")
            if df_master is None and "df_master_informes" in st.session_state:
                df_master = st.session_state.df_master_informes
            if sesiones is None and "sesiones" in st.session_state:
                sesiones = st.session_state.sesiones
        except Exception:
            pass

    if ewma_cache and ewma_cache.get("metricas"):
        min_f = ewma_cache.get("min_fecha")
        max_f = ewma_cache.get("max_fecha")
        if min_f is not None and max_f is not None and min_f <= fecha_dt <= max_f:
            return ewma_cache

    df_src = df_master if (df_master is not None and not df_master.empty) else _df_desde_sesiones(sesiones, fecha_objetivo)
    if df_src is None or df_src.empty:
        return {}

    _, nuevo_cache = construir_motor_ewma(df_src, fecha_hasta=fecha_dt)
    return nuevo_cache


def obtener_ewma_fecha(fecha_objetivo, df_master=None, sesiones=None, ewma_cache=None):
    """Devuelve en O(1) el diccionario de EWMA/ACWR por jugador para una fecha concreta."""
    fecha_dt = pd.to_datetime(fecha_objetivo)
    cache = _resolver_ewma_cache(fecha_dt, df_master=df_master, sesiones=sesiones, ewma_cache=ewma_cache)
    if not cache or not cache.get("metricas"):
        return {}

    res = {}
    for col_metrica, cfg in EWMA_METRICAS.items():
        m_data = cache["metricas"].get(col_metrica)
        if not m_data:
            continue
        aguda_df = m_data["aguda"]
        if fecha_dt not in aguda_df.index:
            continue

        sufijo = cfg["sufijo"]
        ready_col = cfg["ready_col"]
        a_row = aguda_df.loc[fecha_dt]
        c_row = m_data["cronica"].loc[fecha_dt]
        r_row = m_data["ratio"].loc[fecha_dt]
        rd_row = m_data["ready"].loc[fecha_dt]

        for jug in aguda_df.columns:
            if jug not in res:
                res[jug] = {}
            res[jug][f"EWMA AGUDA{sufijo}"] = round(float(a_row.get(jug, 0.0)), 2)
            res[jug][f"EWMA CRÓNICA{sufijo}"] = round(float(c_row.get(jug, 0.0)), 2)
            res[jug][f"RATIO A/C{sufijo}"] = round(float(r_row.get(jug, 1.0)), 2)
            res[jug][ready_col] = bool(rd_row.get(jug, False))

    return res


def calcular_ewma_historico(_sesiones, fecha_objetivo):
    """Wrapper compatible que delega al motor único EWMA."""
    return obtener_ewma_fecha(fecha_objetivo, sesiones=_sesiones)


def obtener_estado_simulador_ewma(fecha_sim_str, df_master=None, sesiones=None, ewma_cache=None):
    """
    Extrae el estado pre-sesión al cierre de ayer (fecha_sim - 1d) y la carga real de (fecha_sim - 7d)
    para proyectar el paso de hoy sin doble decaimiento y actualizando la carga crónica.
    """
    fecha_sim_dt = pd.to_datetime(fecha_sim_str)
    ayer_dt = fecha_sim_dt - pd.Timedelta(days=1)
    fecha_t7_dt = fecha_sim_dt - pd.Timedelta(days=SHIFT_CRONICA)

    cache = _resolver_ewma_cache(fecha_sim_dt, df_master=df_master, sesiones=sesiones, ewma_cache=ewma_cache)
    if not cache or not cache.get("metricas"):
        return {}, False

    estados = {}
    for col_metrica, cfg in EWMA_METRICAS.items():
        m_data = cache["metricas"].get(col_metrica)
        if not m_data:
            continue

        aguda_df = m_data["aguda"]
        cronica_df = m_data["cronica"]
        ratio_df = m_data["ratio"]
        ready_df = m_data["ready"]
        daily_df = m_data["daily"]

        tiene_ayer = ayer_dt in aguda_df.index
        tiene_t7 = fecha_t7_dt in daily_df.index

        for jug in aguda_df.columns:
            if jug not in estados:
                estados[jug] = {}
            ag_pre = float(aguda_df.loc[ayer_dt, jug]) if tiene_ayer else 0.0
            cr_pre = float(cronica_df.loc[ayer_dt, jug]) if tiene_ayer else 0.0
            rt_pre = float(ratio_df.loc[ayer_dt, jug]) if tiene_ayer else 1.0
            rd_pre = bool(ready_df.loc[ayer_dt, jug]) if tiene_ayer else False
            val_t7 = daily_df.loc[fecha_t7_dt, jug] if tiene_t7 else 0.0
            load_t7 = float(val_t7) if pd.notna(val_t7) else 0.0

            estados[jug][col_metrica] = {
                "aguda_pre": ag_pre,
                "cronica_pre": cr_pre,
                "ratio_pre": rt_pre,
                "ready": rd_pre,
                "load_t_minus_7": load_t7,
            }

    return estados, bool(cache.get("has_sprint", False))


def proyectar_sesion_ewma(estado_metrica, carga_proy, c_min=10.0):
    """
    Proyecta Uncoupled EWMA tras una sesión simulada con un único decaimiento (0.75)
    y actualiza la crónica desplazada 7 días. Devuelve también el techo de carga para A/C <= 1.30.
    """
    if _es_vacio(estado_metrica):
        estado_metrica = {}
    ag_pre = safe_float(estado_metrica.get("aguda_pre", 0.0))
    cr_pre = safe_float(estado_metrica.get("cronica_pre", 0.0))
    load_t7 = safe_float(estado_metrica.get("load_t_minus_7", 0.0))
    ready = safe_bool(estado_metrica.get("ready", False), False)

    ag_post = (ag_pre * (1.0 - ALPHA_AGUDA)) + ((carga_proy * float(SPAN_AGUDA)) * ALPHA_AGUDA)
    cr_post = (cr_pre * (1.0 - ALPHA_CRONICA)) + ((load_t7 * float(SPAN_AGUDA)) * ALPHA_CRONICA)

    if ready and cr_post > 0.0:
        ratio_post = min(ag_post / max(cr_post, c_min), MAX_RATIO_AC)
        max_carga_segura = (
            (ACWR_SWEET_MAX * max(cr_post, c_min)) - (ag_pre * (1.0 - ALPHA_AGUDA))
        ) / (float(SPAN_AGUDA) * ALPHA_AGUDA)
        max_carga_segura = max(0.0, max_carga_segura)
    else:
        ratio_post = 1.0
        max_carga_segura = None

    return {
        "aguda_post": ag_post,
        "cronica_post": cr_post,
        "ratio_post": ratio_post,
        "max_carga_segura": max_carga_segura,
    }


def color_ratio_ac(valor):
    if valor >= ACWR_DANGER:
        return "#ef4444"
    if valor >= ACWR_WARN_MIN:
        return "#f59e0b"
    if valor >= ACWR_LOW:
        return "#10b981"
    if valor > 0:
        return "#C5A059"
    return "#64748b"


def calcular_zscore_wellness(df_master, fecha_objetivo):
    """
    Calcula baseline intra-sujeto de Wellness, Dolor y Fatiga en ventana móvil de 28 días
    excluyendo la fecha evaluada, con mínimo de observaciones (n >= 6) y suelos de desviación estándar.
    """
    if df_master is None or df_master.empty or "WELLNESS" not in df_master.columns:
        return {}

    fecha_obj = pd.to_datetime(fecha_objetivo)
    fecha_inicio = fecha_obj - pd.Timedelta(days=VENTANA_DIAS_WELLNESS)

    fechas_dt = pd.to_datetime(df_master["FECHA"], errors="coerce")
    df_hist = df_master[(fechas_dt >= fecha_inicio) & (fechas_dt < fecha_obj)].copy()
    if df_hist.empty:
        return {}

    df_hist["FECHA_DIA"] = pd.to_datetime(df_hist["FECHA"], errors="coerce").dt.normalize()
    for col in ("WELLNESS", "W_Dolor", "W_Fatiga"):
        if col in df_hist.columns:
            df_hist[col] = pd.to_numeric(df_hist[col], errors="coerce").replace(0.0, np.nan)
        else:
            df_hist[col] = np.nan

    # Colapsar dobles sesiones del mismo día para que cada día cuente como una observación
    df_diario = (
        df_hist.groupby(["JUGADOR", "FECHA_DIA"], as_index=False)[["WELLNESS", "W_Dolor", "W_Fatiga"]]
        .mean()
    )

    stats_well = df_diario.groupby("JUGADOR")["WELLNESS"].agg(["count", "mean", "std"])
    stats_dolor = df_diario.groupby("JUGADOR")["W_Dolor"].agg(["count", "mean", "std"])
    stats_fatiga = df_diario.groupby("JUGADOR")["W_Fatiga"].agg(["count", "mean", "std"])

    res = {}
    for jug in df_diario["JUGADOR"].unique():
        n_w = int(stats_well.loc[jug, "count"]) if jug in stats_well.index else 0
        m_w = float(stats_well.loc[jug, "mean"]) if n_w > 0 and pd.notna(stats_well.loc[jug, "mean"]) else 0.0
        s_w_raw = float(stats_well.loc[jug, "std"]) if n_w > 1 and pd.notna(stats_well.loc[jug, "std"]) else 0.0
        s_w = max(s_w_raw, MIN_STD_WELLNESS_TOTAL)

        n_d = int(stats_dolor.loc[jug, "count"]) if jug in stats_dolor.index else 0
        m_d = float(stats_dolor.loc[jug, "mean"]) if n_d > 0 and pd.notna(stats_dolor.loc[jug, "mean"]) else 0.0
        s_d_raw = float(stats_dolor.loc[jug, "std"]) if n_d > 1 and pd.notna(stats_dolor.loc[jug, "std"]) else 0.0
        s_d = max(s_d_raw, MIN_STD_WELLNESS_ITEM)

        n_f = int(stats_fatiga.loc[jug, "count"]) if jug in stats_fatiga.index else 0
        m_f = float(stats_fatiga.loc[jug, "mean"]) if n_f > 0 and pd.notna(stats_fatiga.loc[jug, "mean"]) else 0.0
        s_f_raw = float(stats_fatiga.loc[jug, "std"]) if n_f > 1 and pd.notna(stats_fatiga.loc[jug, "std"]) else 0.0
        s_f = max(s_f_raw, MIN_STD_WELLNESS_ITEM)

        b_w_ok = n_w >= MIN_OBS_ZSCORE_WELLNESS
        b_d_ok = n_d >= MIN_OBS_ZSCORE_WELLNESS
        b_f_ok = n_f >= MIN_OBS_ZSCORE_WELLNESS

        res[jug] = {
            "media": m_w,
            "std": s_w,
            "n_well": n_w,
            "baseline_well_ok": b_w_ok,
            "dolor_media": m_d,
            "dolor_std": s_d,
            "n_dolor": n_d,
            "baseline_dolor_ok": b_d_ok,
            "fatiga_media": m_f,
            "fatiga_std": s_f,
            "n_fatiga": n_f,
            "baseline_fatiga_ok": b_f_ok,
            "baseline_ok": b_w_ok or b_d_ok or b_f_ok,
        }

    return res


def calcular_monotonia_7d(_sesiones, jugador, fecha_objetivo, metrica="CARGA", devolver_strain=False, df_master=None):
    """
    Calcula Monotonía y Strain de Foster (1998) en los 7 días que terminan en `fecha_objetivo`,
    utilizando desviación estándar poblacional (ddof=0).
    """
    fecha_fin = datetime.strptime(str(fecha_objetivo)[:10], "%Y-%m-%d")
    fecha_ini = fecha_fin - timedelta(days=6)
    fechas_7d = [(fecha_ini + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]
    dic_cargas = {f_s: 0.0 for f_s in fechas_7d}
    jug_clean = limpiar_nombre(jugador)

    if df_master is not None and not df_master.empty and metrica in df_master.columns:
        sub = df_master[
            (df_master["FECHA"] >= fechas_7d[0])
            & (df_master["FECHA"] <= fechas_7d[-1])
        ]
        if not sub.empty:
            for _, row in sub.iterrows():
                if limpiar_nombre(row.get("JUGADOR", "")) == jug_clean:
                    f_row = str(row.get("FECHA", ""))[:10]
                    if f_row in dic_cargas:
                        val_m = safe_float(row.get(metrica, 0.0))
                        if metrica == "DIS AI":
                            val_m += safe_float(row.get("COMP_DIS_AI", 0.0))
                        dic_cargas[f_row] += val_m
    else:
        for s in (_sesiones or []):
            if s.get("informe_generado") and s.get("fecha") in dic_cargas:
                for d in s.get("datos_informe", []):
                    if limpiar_nombre(d.get("JUGADOR", "")) == jug_clean:
                        val_m = safe_float(d.get(metrica, 0.0))
                        if metrica == "DIS AI":
                            val_m += safe_float(d.get("COMP_DIS_AI", 0.0))
                        dic_cargas[s["fecha"]] += val_m

    cargas = list(dic_cargas.values())
    carga_7d = float(np.sum(cargas))
    media = float(np.mean(cargas))
    desviacion = float(np.std(cargas, ddof=0))

    if media > 0:
        desviacion_segura = max(desviacion, 1.0)
        monotonia = min(media / desviacion_segura, 3.0)
    else:
        monotonia = 0.0

    if devolver_strain:
        return monotonia, carga_7d * monotonia
    return monotonia


def calcular_eficiencia_fila(row):
    """
    Calcula (eficiencia_cardio, eficiencia_neuro) para una fila de sesión real (excluye GPS_VIRTUAL).
    - efi_cardio = RPE / (DIS * 1000 / MIN_EF)
    - efi_neuro  = RPE / ((ACC + DCC + Nº SPR) / MIN_EF)  [dimensionalmente coherente]
    """
    if _es_vacio(row) or safe_bool(row.get("GPS_VIRTUAL", False), False):
        return None, None

    min_gps = safe_float(row.get("MIN_GPS", 0.0))
    min_ses = safe_float(row.get("MIN", 0.0))
    min_ef = min_gps if min_gps > 0 else min_ses
    dis = safe_float(row.get("DIS", 0.0))
    rpe = safe_float(row.get("RPE", 0.0))

    if min_ef <= 0 or dis <= 0 or rpe <= 0:
        return None, None

    m_min = (dis * 1000.0) / min_ef
    efi_cardio = (rpe / m_min) if m_min > 0 else None

    acc = safe_float(row.get("ACC", row.get("ACC >3", 0.0)))
    dcc = safe_float(row.get("DCC", row.get("DCC >3", 0.0)))
    spr = safe_float(row.get("Nº SPR", row.get("SPR >24", 0.0)))
    mec_total = acc + dcc + spr
    mec_min = mec_total / min_ef
    efi_neuro = (rpe / mec_min) if mec_min > 0 else None

    return efi_cardio, efi_neuro


def calcular_eficiencia_media_df(df):
    """Calcula las medias de eficiencia cardio y neuromuscular excluyendo GPS virtual y valores nulos."""
    if df is None or df.empty or "DIS" not in df.columns:
        return 0.0, 0.0

    sub = df.copy()
    if "GPS_VIRTUAL" in sub.columns:
        sub = sub[sub["GPS_VIRTUAL"] != True]

    min_gps = _num_series(sub, "MIN_GPS")
    min_ses = _num_series(sub, "MIN")
    min_ef = np.where(min_gps > 0, min_gps, min_ses)
    dis = _num_series(sub, "DIS")
    rpe = _num_series(sub, "RPE")

    mask_c = (min_ef > 0) & (dis > 0) & (rpe > 0)
    efi_c = 0.0
    if mask_c.any():
        m_min = (dis[mask_c] * 1000.0) / min_ef[mask_c]
        vals_c = rpe[mask_c] / np.where(m_min > 0, m_min, np.nan)
        vals_c = pd.Series(vals_c).dropna()
        if not vals_c.empty:
            efi_c = float(vals_c.mean())

    acc = _num_series(sub, "ACC")
    dcc = _num_series(sub, "DCC")
    spr = _num_series(sub, "Nº SPR")
    mec_total = acc + dcc + spr
    mask_n = (min_ef > 0) & (dis > 0) & (rpe > 0) & (mec_total > 0)
    efi_n = 0.0
    if mask_n.any():
        mec_min = mec_total[mask_n] / min_ef[mask_n]
        vals_n = rpe[mask_n] / np.where(mec_min > 0, mec_min, np.nan)
        vals_n = pd.Series(vals_n).dropna()
        if not vals_n.empty:
            efi_n = float(vals_n.mean())

    return efi_c, efi_n


def calcular_zscores_eficiencia(df_master, fecha_objetivo):
    """
    Calcula baselines intra-sujeto de Eficiencia Cardiovascular y Neuromuscular en ventana móvil
    de 56 días excluyendo `fecha_objetivo` y registros con GPS_VIRTUAL == True.
    Exige n >= 5 observaciones antes de activar alertas por Z-Score.
    """
    if df_master is None or df_master.empty or "DIS" not in df_master.columns:
        return {}

    fecha_obj = pd.to_datetime(fecha_objetivo)
    fecha_inicio = fecha_obj - pd.Timedelta(days=VENTANA_DIAS_EFICIENCIA)
    fechas_dt = pd.to_datetime(df_master["FECHA"], errors="coerce")

    df_hist = df_master[(fechas_dt >= fecha_inicio) & (fechas_dt < fecha_obj)].copy()
    if "GPS_VIRTUAL" in df_hist.columns:
        df_hist = df_hist[df_hist["GPS_VIRTUAL"] != True]
    if df_hist.empty:
        return {}

    min_gps = _num_series(df_hist, "MIN_GPS")
    min_ses = _num_series(df_hist, "MIN")
    df_hist["MIN_EF"] = np.where(min_gps > 0, min_gps, min_ses)
    df_hist["DIS_NUM"] = _num_series(df_hist, "DIS")
    df_hist["RPE_NUM"] = _num_series(df_hist, "RPE")
    df_hist = df_hist[(df_hist["DIS_NUM"] > 0) & (df_hist["MIN_EF"] > 0) & (df_hist["RPE_NUM"] > 0)].copy()
    if df_hist.empty:
        return {}

    df_hist["m_min"] = (df_hist["DIS_NUM"] * 1000.0) / df_hist["MIN_EF"]
    df_hist["mec_total"] = _num_series(df_hist, "ACC") + _num_series(df_hist, "DCC") + _num_series(df_hist, "Nº SPR")
    df_hist["mec_min"] = df_hist["mec_total"] / df_hist["MIN_EF"]

    df_hist["EFI_CARDIO"] = np.where(df_hist["m_min"] > 0, df_hist["RPE_NUM"] / df_hist["m_min"], np.nan)
    df_hist["EFI_NEURO"] = np.where(df_hist["mec_min"] > 0, df_hist["RPE_NUM"] / df_hist["mec_min"], np.nan)

    def _pack_stats(sc_row, sn_row):
        nc = int(sc_row["count"]) if sc_row is not None and pd.notna(sc_row["count"]) else 0
        mc = float(sc_row["mean"]) if sc_row is not None and nc > 0 and pd.notna(sc_row["mean"]) else 0.0
        sc = float(sc_row["std"]) if sc_row is not None and nc > 1 and pd.notna(sc_row["std"]) else 0.0
        sc = max(sc, mc * 0.08) if mc > 0 else 0.05

        nn = int(sn_row["count"]) if sn_row is not None and pd.notna(sn_row["count"]) else 0
        mn = float(sn_row["mean"]) if sn_row is not None and nn > 0 and pd.notna(sn_row["mean"]) else 0.0
        sn = float(sn_row["std"]) if sn_row is not None and nn > 1 and pd.notna(sn_row["std"]) else 0.0
        sn = max(sn, mn * 0.08) if mn > 0 else 0.05

        return {
            "cardio_mean": mc,
            "cardio_std": sc,
            "n_cardio": nc,
            "cardio_ok": nc >= MIN_OBS_EFICIENCIA and mc > 0,
            "neuro_mean": mn,
            "neuro_std": sn,
            "n_neuro": nn,
            "neuro_ok": nn >= MIN_OBS_EFICIENCIA and mn > 0,
        }

    res = {}
    stats_c = df_hist.groupby("JUGADOR")["EFI_CARDIO"].agg(["count", "mean", lambda x: x.std(ddof=0)])
    stats_n = df_hist.groupby("JUGADOR")["EFI_NEURO"].agg(["count", "mean", lambda x: x.std(ddof=0)])
    stats_c.columns = ["count", "mean", "std"]
    stats_n.columns = ["count", "mean", "std"]

    for jug in df_hist["JUGADOR"].unique():
        sc_r = stats_c.loc[jug] if jug in stats_c.index else None
        sn_r = stats_n.loc[jug] if jug in stats_n.index else None
        res[jug] = _pack_stats(sc_r, sn_r)

    if "MD" in df_hist.columns:
        stats_c_md = df_hist.groupby(["JUGADOR", "MD"])["EFI_CARDIO"].agg(["count", "mean", lambda x: x.std(ddof=0)])
        stats_n_md = df_hist.groupby(["JUGADOR", "MD"])["EFI_NEURO"].agg(["count", "mean", lambda x: x.std(ddof=0)])
        stats_c_md.columns = ["count", "mean", "std"]
        stats_n_md.columns = ["count", "mean", "std"]

        for key_jm in stats_c_md.index.union(stats_n_md.index):
            sc_r = stats_c_md.loc[key_jm] if key_jm in stats_c_md.index else None
            sn_r = stats_n_md.loc[key_jm] if key_jm in stats_n_md.index else None
            res[key_jm] = _pack_stats(sc_r, sn_r)

    return res


def calcular_readiness(row, devolver_detalle=False):
    """
    Fórmula unificada de Readiness (0-100):
    - Escala TQR correcta: ((TQR - 1) / 9) * 50
    - Escala Wellness correcta: ((35 - WELLNESS) / 30) * 50
    - Exige los 5 ítems de Wellness (> 0) presentes para no inflar la nota.
    - Veto clínico por dolor muscular agudo (W_Dolor >= 5 impide estado Verde/Óptimo).
    """
    if _es_vacio(row):
        return {"readiness": None, "veto_dolor": False, "w_dolor": 0.0} if devolver_detalle else None
    tqr = safe_float(row.get("TQR", 0.0))
    items_cols = ("W_Fatiga", "W_Sueño", "W_Dolor", "W_Estres", "W_Humor")
    items = [safe_float(row.get(c, 0.0)) for c in items_cols]

    if tqr < 1.0 or any(v <= 0.0 for v in items):
        return {"readiness": None, "veto_dolor": False, "w_dolor": items[2]} if devolver_detalle else None

    tqr_c = min(max(tqr, 1.0), 10.0)
    well_sum = min(max(sum(items), 5.0), 35.0)
    w_dolor = items[2]

    rd_raw = (((tqr_c - 1.0) / 9.0) * 50.0) + (((35.0 - well_sum) / 30.0) * 50.0)
    veto_dolor = False
    if w_dolor >= VETO_DOLOR_ROJO:
        rd_final = min(rd_raw, 55.0)
        veto_dolor = True
    elif w_dolor >= VETO_DOLOR_AMARILLO:
        rd_final = min(rd_raw, 65.0)
        veto_dolor = True
    else:
        rd_final = rd_raw

    rd_final = round(rd_final, 1)
    if devolver_detalle:
        return {"readiness": rd_final, "veto_dolor": veto_dolor, "w_dolor": w_dolor}
    return rd_final


def calcular_readiness_df(df):
    """Versión vectorizada de `calcular_readiness` sobre un DataFrame."""
    if df is None or df.empty:
        return pd.Series(dtype=float)

    tqr = _num_series(df, "TQR")
    items = [_num_series(df, c) for c in ("W_Fatiga", "W_Sueño", "W_Dolor", "W_Estres", "W_Humor")]
    valido = tqr >= 1.0
    for it in items:
        valido = valido & (it > 0.0)

    tqr_c = tqr.clip(lower=1.0, upper=10.0)
    well_sum = sum(items).clip(lower=5.0, upper=35.0)
    w_dolor = items[2]

    rd = (((tqr_c - 1.0) / 9.0) * 50.0) + (((35.0 - well_sum) / 30.0) * 50.0)
    rd = np.where(w_dolor >= VETO_DOLOR_ROJO, np.minimum(rd, 55.0), rd)
    rd = np.where((w_dolor >= VETO_DOLOR_AMARILLO) & (w_dolor < VETO_DOLOR_ROJO), np.minimum(rd, 65.0), rd)
    rd_series = pd.Series(np.where(valido, np.round(rd, 1), np.nan), index=df.index, dtype=float)
    return rd_series


def color_readiness(valor, w_dolor=0.0):
    """Devuelve el color semántico de Readiness respetando el veto clínico de dolor >= 5."""
    if valor is None or pd.isna(valor) or float(valor) <= 0.0:
        return "#334155"
    v = float(valor)
    wd = safe_float(w_dolor)
    if wd >= VETO_DOLOR_ROJO or v < 60.0:
        return "#ef4444"
    if wd >= VETO_DOLOR_AMARILLO or v < 75.0:
        return "#f59e0b"
    return "#10b981"


def evaluar_alertas_readiness(row, stats_zscore):
    """
    Evalúa alertas de Readiness/Wellness con baseline verificado (n >= 6),
    suelo std >= 0.7 y corte absoluto W_Dolor >= 4 para daño muscular rojo.
    """
    if _es_vacio(row) or _es_vacio(stats_zscore) or not safe_bool(stats_zscore.get("baseline_ok", False), False):
        return []

    alertas = []
    tqr = safe_float(row.get("TQR", 0.0))
    well = safe_float(row.get("WELLNESS", 0.0))
    w_dolor = safe_float(row.get("W_Dolor", 0.0))
    w_fatiga = safe_float(row.get("W_Fatiga", 0.0))

    b_well_ok = safe_bool(stats_zscore.get("baseline_well_ok", False), False)
    b_dolor_ok = safe_bool(stats_zscore.get("baseline_dolor_ok", False), False)
    b_fatiga_ok = safe_bool(stats_zscore.get("baseline_fatiga_ok", False), False)

    z_well = (well - stats_zscore["media"]) / stats_zscore["std"] if b_well_ok else 0.0
    z_dolor = (w_dolor - stats_zscore["dolor_media"]) / stats_zscore["dolor_std"] if b_dolor_ok else 0.0
    z_fatiga = (w_fatiga - stats_zscore["fatiga_media"]) / stats_zscore["fatiga_std"] if b_fatiga_ok else 0.0

    if b_dolor_ok and w_dolor > 0:
        if w_dolor >= MIN_DOLOR_ROJO and z_dolor >= 1.5:
            alertas.append({
                "lvl": "rojo",
                "titulo": "Daño Muscular",
                "txt": f"Daño Muscular (Dolor {w_dolor:.0f}/7, Z: +{z_dolor:.1f})",
            })
        elif w_dolor >= MIN_DOLOR_AMARILLO and z_dolor >= 1.0:
            alertas.append({
                "lvl": "amarillo",
                "titulo": "Sobrecarga Tisular",
                "txt": f"Sobrecarga Tisular (Dolor {w_dolor:.0f}/7, Z: +{z_dolor:.1f})",
            })

    if tqr > 0 and well > 0:
        if b_well_ok and tqr <= 3 and z_well >= 1.0:
            alertas.append({
                "lvl": "rojo",
                "titulo": "Fatiga Sistémica",
                "txt": f"Fatiga Sistémica (TQR {tqr:.0f}/10, Z: +{z_well:.1f})",
            })
        elif b_fatiga_ok and tqr <= 4 and z_fatiga >= 1.5:
            alertas.append({
                "lvl": "rojo",
                "titulo": "Fatiga Muscular",
                "txt": f"Fatiga Muscular (TQR {tqr:.0f}/10, Fatiga Z: +{z_fatiga:.1f})",
            })
        elif b_well_ok and ((tqr <= 4 and z_well < 1.0) or (tqr > 4 and z_well >= 1.5)):
            alertas.append({
                "lvl": "amarillo",
                "titulo": "Discordancia TQR/Wellness",
                "txt": "Discordancia TQR/Wellness",
            })

    return alertas


ESTADOS_EXCLUIDOS_ALERTAS_CARGA = {"lesionado", "readaptacion", "enfermo", "no disponible"}
DESC_DIA_LIBRE_TOKENS = frozenset({"descanso", "dia libre", "libre", "off", "festivo"})


def es_dia_libre(sesiones, fecha_ref=None):
    """Devuelve True si en la fecha de referencia no hay sesión o está marcada como descanso/día libre."""
    if fecha_ref is None:
        fecha_dt = date.today()
    elif isinstance(fecha_ref, date) and not isinstance(fecha_ref, datetime):
        fecha_dt = fecha_ref
    else:
        fecha_dt = pd.to_datetime(fecha_ref).date()
    fecha_str = fecha_dt.strftime("%Y-%m-%d")

    ses_dia = [s for s in (sesiones or []) if str(s.get("fecha", ""))[:10] == fecha_str]
    if not ses_dia:
        return True

    for s in ses_dia:
        tipo_c = limpiar_nombre(s.get("tipo", ""))
        desc_c = limpiar_nombre(s.get("descripcion", ""))
        if tipo_c in DESC_DIA_LIBRE_TOKENS or desc_c in DESC_DIA_LIBRE_TOKENS:
            continue
        return False
    return True


MD1_DESC_TOKENS = frozenset({"md-1", "md - 1", "md -1", "md- 1", "tapering", "activacion"})


def clasificar_contexto_dia_microciclo(sesiones, fecha_ref=None):
    """Clasifica si la fecha es día libre, MATCH DAY o MD-1 (tapering) para suprimir alertas de carga baja."""
    if fecha_ref is None:
        fecha_dt = date.today()
    elif isinstance(fecha_ref, date) and not isinstance(fecha_ref, datetime):
        fecha_dt = fecha_ref
    else:
        fecha_dt = pd.to_datetime(fecha_ref).date()

    fecha_str = fecha_dt.strftime("%Y-%m-%d")
    manana_str = (fecha_dt + timedelta(days=1)).strftime("%Y-%m-%d")

    dia_libre = es_dia_libre(sesiones, fecha_dt)
    ses_hoy = [s for s in (sesiones or []) if str(s.get("fecha", ""))[:10] == fecha_str]
    ses_manana = [s for s in (sesiones or []) if str(s.get("fecha", ""))[:10] == manana_str]

    es_match_day = any("partido" in limpiar_nombre(s.get("tipo", "")) for s in ses_hoy)
    es_md_minus_1 = (not es_match_day) and (
        any("partido" in limpiar_nombre(s.get("tipo", "")) for s in ses_manana)
        or any(limpiar_nombre(s.get("descripcion", "")) in MD1_DESC_TOKENS for s in ses_hoy)
    )
    suprimir_carga_baja = dia_libre or es_match_day or es_md_minus_1

    return {
        "es_dia_libre": dia_libre,
        "es_match_day": es_match_day,
        "es_md_minus_1": es_md_minus_1,
        "suprimir_carga_baja": suprimir_carga_baja,
    }


def es_jugador_excluido_alertas_carga(estado_disponibilidad=None, tiene_lesion_activa=False):
    """Indica si un jugador debe quedar excluido de alertas estándar de carga de grupo."""
    if tiene_lesion_activa:
        return True
    if estado_disponibilidad is None:
        return False
    return limpiar_nombre(estado_disponibilidad) in ESTADOS_EXCLUIDOS_ALERTAS_CARGA


def calcular_dias_baja_lesion(lesion, hoy=None):
    """Calcula días de baja respetando la regla actual de alta médica (Readaptación ya cierra alta)."""
    if _es_vacio(lesion):
        return 0
    hoy_dt = hoy if isinstance(hoy, date) else (date.today() if hoy is None else pd.to_datetime(hoy).date())
    if lesion.get("estado") == "Activa":
        try:
            fecha_les = datetime.strptime(str(lesion.get("id_sesion", ""))[:10], "%Y-%m-%d").date()
            return max((hoy_dt - fecha_les).days, 0)
        except Exception:
            return 0
    return max(int(round(safe_float(lesion.get("dias_baja", 0.0)))), 0)


def evaluar_regresion_carga_rtp(
    ratio_ac,
    carga_aguda,
    carga_cronica,
    ewma_ready=False,
    cronica_pre_lesion=0.0,
    carga_7d_actual=0.0,
    carga_7d_prev=0.0,
):
    """
    Evalúa si una sesión RTP debe penalizarse por sobrecarga evitando la trampa de crónica baja.
    Con crónica insuficiente, no penaliza por ACWR > 1.5 y evalúa únicamente saltos semanales extremos.
    """
    c_pre = safe_float(cronica_pre_lesion)
    umbral_cronica_rtp = max(800.0, c_pre * 0.40) if c_pre > 0 else 800.0
    c_aguda = safe_float(carga_aguda)
    c_cron = safe_float(carga_cronica)
    r_ac = safe_float(ratio_ac)
    c7_act = safe_float(carga_7d_actual)
    c7_prev = safe_float(carga_7d_prev)

    acwr_fiable = safe_bool(ewma_ready, False) and c_cron >= umbral_cronica_rtp and c_aguda >= MIN_AGUDA_CARGA
    if acwr_fiable:
        if r_ac > ACWR_DANGER:
            return {
                "penalizado": True,
                "acwr_fiable": True,
                "motivo": f"Ratio A/C Alto ({r_ac:.2f} | Crónica {c_cron:.0f} UA)",
                "umbral_cronica": umbral_cronica_rtp,
            }
        return {
            "penalizado": False,
            "acwr_fiable": True,
            "motivo": None,
            "umbral_cronica": umbral_cronica_rtp,
        }

    techo_abs = max(c_pre * 0.90, 1800.0) if c_pre > 0 else 1800.0
    salto_semanal = c7_act - c7_prev
    if (
        c7_prev > 0
        and c7_act >= MIN_AGUDA_CARGA
        and c7_act > techo_abs
        and salto_semanal > max(800.0, 0.50 * c7_prev)
    ):
        return {
            "penalizado": True,
            "acwr_fiable": False,
            "motivo": f"Salto semanal absoluto elevado ({c7_prev:.0f} → {c7_act:.0f} UA)",
            "umbral_cronica": umbral_cronica_rtp,
        }

    motivo_info = None
    if r_ac > ACWR_DANGER:
        motivo_info = (
            f"ACWR {r_ac:.2f} no penalizado (crónica baja: {c_cron:.0f} UA; vol. 7d: {c7_act:.0f} UA)"
        )
    return {
        "penalizado": False,
        "acwr_fiable": False,
        "motivo": motivo_info,
        "umbral_cronica": umbral_cronica_rtp,
    }


def clasificar_disponibilidad_actual(plantilla, sesiones, lesiones, fecha_ref=None):
    """Clasifica el estado actual de cada jugador (Lesionado, Readaptación, No disponible o Disponible)."""
    hoy_dt = (
        fecha_ref
        if isinstance(fecha_ref, date)
        else (date.today() if fecha_ref is None else pd.to_datetime(fecha_ref).date())
    )
    hoy_str = hoy_dt.strftime("%Y-%m-%d")

    ses_pasadas = sorted(
        [s for s in (sesiones or []) if str(s.get("fecha", ""))[:10] <= hoy_str],
        key=lambda x: str(x.get("fecha", "")),
    )
    ses_con_disp = [s for s in ses_pasadas if s.get("disponibilidad")]
    ent_pasados = [s for s in ses_pasadas if s.get("tipo") == "Entrenamiento"]
    ent_con_disp = [s for s in ent_pasados if s.get("disponibilidad")]

    ult_ses = ses_con_disp[-1] if ses_con_disp else (ses_pasadas[-1] if ses_pasadas else None)
    ult_ent = ent_con_disp[-1] if ent_con_disp else (ent_pasados[-1] if ent_pasados else None)

    disp_gen = {limpiar_nombre(k): v for k, v in (ult_ses or {}).get("disponibilidad", {}).items()}
    disp_ent = {limpiar_nombre(k): v for k, v in (ult_ent or {}).get("disponibilidad", {}).items()}
    les_act_clean = {
        limpiar_nombre(l.get("jugador"))
        for l in (lesiones or [])
        if l.get("estado") == "Activa" and limpiar_nombre(l.get("jugador"))
    }

    res = {}
    for p in (plantilla or []):
        nom = p.get("JUGADOR", "")
        j_clean = limpiar_nombre(nom)
        if not j_clean:
            continue

        est_gen = disp_gen.get(j_clean, "Disponible")
        est_ent = disp_ent.get(j_clean, "Disponible")
        eg_c = limpiar_nombre(est_gen)
        ee_c = limpiar_nombre(est_ent)

        if eg_c == "lesionado" or ee_c == "lesionado":
            categoria = "Lesionado"
        elif ee_c == "readaptacion" or eg_c == "readaptacion":
            categoria = "Readaptación"
        elif j_clean in les_act_clean:
            categoria = "Lesionado"
        elif eg_c in ("enfermo", "no disponible") or ee_c in ("enfermo", "no disponible"):
            categoria = "No disponible"
        else:
            categoria = "Disponible"

        res[j_clean] = {
            "jugador": nom,
            "categoria": categoria,
            "estado_general": est_gen,
            "estado_entreno": est_ent,
        }
    return res


def evaluar_alertas_carga(
    ewma_vals,
    monot=0.0,
    strain=0.0,
    incluir_moderado=False,
    estado_jugador=None,
    suprimir_desentrenamiento=False,
):
    """
    Evalúa alertas unificadas de EWMA/ACWR (Carga, HSR, ACC, DCC, Sprint) con suelos mínimos absolutos
    y riesgo de Burnout de Foster (monotonía/strain sobre CARGA).
    Acepta tanto dict como pandas.Series.
    """
    if _es_vacio(ewma_vals):
        return []
    if estado_jugador is not None and es_jugador_excluido_alertas_carga(estado_jugador):
        return []

    alertas = []

    # 1. Carga interna
    ag_int = safe_float(ewma_vals.get("EWMA AGUDA", 0.0))
    cr_int = safe_float(ewma_vals.get("EWMA CRÓNICA", 0.0))
    rt_int = safe_float(ewma_vals.get("RATIO A/C", 1.0))
    rd_int = safe_bool(ewma_vals.get("EWMA_READY", cr_int > 0), cr_int > 0)

    if rd_int:
        if ag_int >= MIN_AGUDA_CARGA:
            if rt_int >= ACWR_DANGER:
                alertas.append({"lvl": "rojo", "txt": f"Spike Carga: {rt_int:.2f} ({ag_int:.0f} UA)"})
            elif incluir_moderado and rt_int >= ACWR_WARN_MIN:
                alertas.append({"lvl": "amarillo", "txt": f"Ratio A/C moderado: {rt_int:.2f}"})
        if (not suprimir_desentrenamiento) and cr_int >= MIN_AGUDA_CARGA and rt_int <= ACWR_LOW:
            alertas.append({"lvl": "amarillo", "txt": f"Desentrenamiento: A/C {rt_int:.2f}"})

    # 2. Carga externa: HSR, ACC, DCC y Sprint (>24 km/h) con suelo mínimo absoluto
    externas = [
        ("EWMA_DIS_AI", "Spike HSR"),
        ("EWMA_ACC", "Spike Tensión (ACC)"),
        ("EWMA_DCC", "Spike Frenado (DCC)"),
        ("EWMA_SPRINT", "Spike Sprint (>24)"),
    ]
    for m_key, etiqueta in externas:
        cfg = EWMA_METRICAS[m_key]
        suf = cfg["sufijo"]
        ag_m = safe_float(ewma_vals.get(f"EWMA AGUDA{suf}", 0.0))
        cr_m = safe_float(ewma_vals.get(f"EWMA CRÓNICA{suf}", 0.0))
        rt_m = safe_float(ewma_vals.get(f"RATIO A/C{suf}", 1.0))
        rd_m = safe_bool(ewma_vals.get(cfg["ready_col"], cr_m > 0), cr_m > 0)
        if rd_m and ag_m >= cfg["min_aguda_alerta"] and rt_m >= ACWR_DANGER:
            alertas.append({"lvl": "rojo", "txt": f"{etiqueta}: {rt_m:.2f}"})

    # 3. Monotonía y Strain (Foster 1998, solo Carga Interna)
    if monot > 2.0 and strain > 4000.0:
        alertas.append({"lvl": "rojo", "txt": f"Riesgo Burnout (Monotonía {monot:.2f}, Strain {strain:.0f})"})

    return alertas


def evaluar_alertas_eficiencia(row, md_contexto, dict_zscore_efi):
    """
    Evalúa el coste metabólico (cardio) y neuromuscular respecto al baseline intra-sujeto,
    respetando n >= 5 y excluyendo automáticamente GPS_VIRTUAL == True.
    """
    if _es_vacio(row) or _es_vacio(dict_zscore_efi):
        return []

    efi_c, efi_n = calcular_eficiencia_fila(row)
    if efi_c is None and efi_n is None:
        return []

    jug = row.get("JUGADOR", "")
    st_md = dict_zscore_efi.get((jug, md_contexto), {})
    st_gen = dict_zscore_efi.get(jug, {})

    z_c = None
    if efi_c is not None:
        st_c = st_md if safe_bool(st_md.get("cardio_ok"), False) else (st_gen if safe_bool(st_gen.get("cardio_ok"), False) else None)
        if not _es_vacio(st_c) and safe_float(st_c.get("cardio_std", 0.0)) > 0:
            z_c = (efi_c - st_c["cardio_mean"]) / st_c["cardio_std"]

    z_n = None
    if efi_n is not None:
        st_n = st_md if safe_bool(st_md.get("neuro_ok"), False) else (st_gen if safe_bool(st_gen.get("neuro_ok"), False) else None)
        if not _es_vacio(st_n) and safe_float(st_n.get("neuro_std", 0.0)) > 0:
            z_n = (efi_n - st_n["neuro_mean"]) / st_n["neuro_std"]

    c_mal = z_c is not None and z_c >= 1.5
    n_mal = z_n is not None and z_n >= 1.5

    if c_mal and n_mal:
        return [{"lvl": "rojo", "txt": f"Fatiga Integral (Cardio Z:+{z_c:.1f}, Neuro Z:+{z_n:.1f})"}]
    if c_mal:
        return [{"lvl": "amarillo", "txt": f"Coste Cardio Z:+{z_c:.1f}"}]
    if n_mal:
        return [{"lvl": "amarillo", "txt": f"Coste Neuro Z:+{z_n:.1f}"}]
    return []


def evaluar_panel_banderas_riesgo(
    df_master,
    plantilla,
    sesiones,
    lesiones,
    fecha_ref=None,
    ewma_cache=None,
    respetar_dia_libre=True,
):
    """
    Motor de Banderas Explicables de Riesgo Relativo (6 Red/Amber Flags).
    Reutiliza el motor EWMA, Readiness, Z-Scores y Monotonía/Strain de Fase 3,
    corrige la agregación diaria de dobles sesiones y separa a lesionados/RTP.
    """
    fecha_ref_dt = (
        pd.to_datetime(fecha_ref).normalize()
        if fecha_ref is not None
        else pd.to_datetime(date.today()).normalize()
    )
    fecha_ref_date = fecha_ref_dt.date()
    fecha_ref_str = fecha_ref_date.strftime("%Y-%m-%d")
    dia_libre = es_dia_libre(sesiones, fecha_ref_date) if respetar_dia_libre else False
    fecha_ewma_str = obtener_fecha_evaluacion_ewma(df_master=df_master, sesiones=sesiones, fecha_ref=fecha_ref_date)
    sesion_pendiente_carga = fecha_ewma_str < fecha_ref_str
    suprimir_desentrenamiento = dia_libre or (respetar_dia_libre and sesion_pendiente_carga)

    disp_map = clasificar_disponibilidad_actual(plantilla, sesiones, lesiones, fecha_ref=fecha_ref_date)

    excluidos = []
    for j_clean, info_d in disp_map.items():
        if info_d["categoria"] in ("Lesionado", "Readaptación"):
            excluidos.append({
                "JUGADOR": info_d["jugador"],
                "Estado": info_d["categoria"],
                "Detalle": "Enfermería (Baja Médica)" if info_d["categoria"] == "Lesionado" else "Protocolo RTP (Readaptación)",
            })

    if df_master is None or df_master.empty:
        return {
            "disponibles": pd.DataFrame(),
            "excluidos": excluidos,
            "fecha_ref": fecha_ref_str,
            "fecha_ewma": fecha_ewma_str,
            "sesion_pendiente_carga": bool(sesion_pendiente_carga),
            "es_dia_libre": dia_libre,
        }

    df = df_master.copy()
    df["FECHA_DT"] = pd.to_datetime(df["FECHA"], errors="coerce").dt.normalize()
    df = df[(df["FECHA_DT"].notna()) & (df["FECHA_DT"] <= fecha_ref_dt)].copy()
    if df.empty:
        return {
            "disponibles": pd.DataFrame(),
            "excluidos": excluidos,
            "fecha_ref": fecha_ref_str,
            "fecha_ewma": fecha_ewma_str,
            "sesion_pendiente_carga": bool(sesion_pendiente_carga),
            "es_dia_libre": dia_libre,
        }

    df["JUGADOR_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    df = df[df["JUGADOR_CLEAN"] != ""].copy()
    if df.empty:
        return {
            "disponibles": pd.DataFrame(),
            "excluidos": excluidos,
            "fecha_ref": fecha_ref_str,
            "fecha_ewma": fecha_ewma_str,
            "sesion_pendiente_carga": bool(sesion_pendiente_carga),
            "es_dia_libre": dia_libre,
        }

    fecha_ewma_str = obtener_fecha_evaluacion_ewma(df_master=df, sesiones=sesiones, fecha_ref=fecha_ref_date)
    sesion_pendiente_carga = fecha_ewma_str < fecha_ref_str
    suprimir_desentrenamiento = dia_libre or (respetar_dia_libre and sesion_pendiente_carga)

    df = _preparar_columnas_ewma_df(df)

    # Columna VMAX real excluyendo GPS_VIRTUAL == True (nunca sumar VMAX en dobles sesiones)
    vmax_num = _num_series(df, "VMAX")
    if "V_Max" in df.columns:
        vmax_alt = _num_series(df, "V_Max")
        vmax_num = vmax_num.where(vmax_num > 0, vmax_alt)
    if "GPS_VIRTUAL" in df.columns:
        mask_virtual = df["GPS_VIRTUAL"].apply(lambda x: safe_bool(x, False))
    else:
        mask_virtual = pd.Series(False, index=df.index, dtype=bool)
    df["GPS_VIRTUAL_BOOL"] = mask_virtual
    df["VMAX_REAL"] = np.where((~mask_virtual) & (vmax_num > 0), vmax_num, np.nan)

    # Agregación diaria de cargas (sum)
    cols_carga = ["CARGA", "EWMA_DIS_AI", "EWMA_ACC", "EWMA_DCC", "EWMA_SPRINT"]
    daily_load = df.groupby(["JUGADOR_CLEAN", "FECHA_DT"], as_index=False)[cols_carga].sum()

    # Agregación diaria de VMAX real (max)
    df_vmax_real = df[df["VMAX_REAL"].notna()]
    if not df_vmax_real.empty:
        daily_vmax = df_vmax_real.groupby(["JUGADOR_CLEAN", "FECHA_DT"], as_index=False)["VMAX_REAL"].max()
    else:
        daily_vmax = pd.DataFrame(columns=["JUGADOR_CLEAN", "FECHA_DT", "VMAX_REAL"])

    # Agregación diaria de Wellness / TQR (mean, ignorando ceros antes de promediar)
    cols_well = ["TQR", "WELLNESS", "W_Fatiga", "W_Sueño", "W_Dolor", "W_Estres", "W_Humor"]
    df_w_prep = df[["JUGADOR_CLEAN", "JUGADOR", "FECHA_DT"]].copy()
    for cw in cols_well:
        if cw in df.columns:
            df_w_prep[cw] = pd.to_numeric(df[cw], errors="coerce").replace(0.0, np.nan)
        else:
            df_w_prep[cw] = np.nan
    daily_well = df_w_prep.groupby(["JUGADOR_CLEAN", "FECHA_DT"], as_index=False)[cols_well].mean()

    # Mapa de sesiones para obtener MD contextual en eficiencia
    md_por_fecha = {}
    for s in (sesiones or []):
        f_s = str(s.get("fecha", ""))[:10]
        if f_s and f_s <= fecha_ref_str:
            md_por_fecha[f_s] = "MD" if "Partido" in str(s.get("tipo", "")) else s.get("descripcion", "TD")

    # EWMA unificado hasta la última fecha efectiva con carga registrada (sin 0.0 prematuro hoy)
    ewma_hoy = obtener_ewma_fecha(fecha_ewma_str, df_master=df, sesiones=sesiones, ewma_cache=ewma_cache)
    ewma_clean = {limpiar_nombre(k): v for k, v in (ewma_hoy or {}).items()}

    # Altas médicas cerradas (para reiniciar conteo de VMax tras alta)
    altas_medicas_clean = {}
    for l in (lesiones or []):
        if l.get("estado") == "Recuperado" and safe_float(l.get("dias_baja", 0)) > 0:
            try:
                f_les = datetime.strptime(str(l.get("id_sesion", ""))[:10], "%Y-%m-%d").date()
                f_alta = f_les + timedelta(days=int(round(safe_float(l.get("dias_baja", 0)))))
                j_c = limpiar_nombre(l.get("jugador"))
                if f_alta <= fecha_ref_date and (j_c not in altas_medicas_clean or f_alta > altas_medicas_clean[j_c]):
                    altas_medicas_clean[j_c] = f_alta
            except Exception:
                continue

    # Catálogo de jugadores (prioriza nombre de plantilla)
    nombres_oficiales = {}
    for p in (plantilla or []):
        nom = p.get("JUGADOR", "")
        jc = limpiar_nombre(nom)
        if jc:
            nombres_oficiales[jc] = nom
    for jug in df["JUGADOR"].dropna().unique():
        jc = limpiar_nombre(jug)
        if jc and jc not in nombres_oficiales:
            nombres_oficiales[jc] = str(jug)

    # Añadir excluidos que no estuvieran en plantilla pero sí en lesiones activas
    for l in (lesiones or []):
        if l.get("estado") == "Activa":
            jc = limpiar_nombre(l.get("jugador"))
            if jc and jc not in disp_map:
                excluidos.append({
                    "JUGADOR": l.get("jugador", jc),
                    "Estado": "Lesionado",
                    "Detalle": "Lesión Activa registrada",
                })

    zscore_well_cache = {}
    zscore_efi_cache = {}
    inicio_7d_dt = fecha_ref_dt - pd.Timedelta(days=6)
    fechas_7d_grid = pd.date_range(start=inicio_7d_dt, end=fecha_ref_dt, freq="D")

    filas_disp = []
    for j_clean, jug_nom in sorted(nombres_oficiales.items(), key=lambda x: x[1]):
        info_disp = disp_map.get(j_clean)
        if info_disp and info_disp["categoria"] in ("Lesionado", "Readaptación", "No disponible"):
            continue
        if any(limpiar_nombre(ex["JUGADOR"]) == j_clean for ex in excluidos):
            continue

        ewma_j = ewma_clean.get(j_clean, {})
        ag_int = safe_float(ewma_j.get("EWMA AGUDA", 0.0))
        cr_int = safe_float(ewma_j.get("EWMA CRÓNICA", 0.0))
        rt_int = safe_float(ewma_j.get("RATIO A/C", 1.0))
        rd_int = safe_bool(ewma_j.get("EWMA_READY", False), False)

        ag_hsr = safe_float(ewma_j.get("EWMA AGUDA HSR", 0.0))
        rt_hsr = safe_float(ewma_j.get("RATIO A/C HSR", 1.0))

        # --- Datos diarios de carga y sparkline 7d ---
        dl_j = daily_load[daily_load["JUGADOR_CLEAN"] == j_clean]
        if dl_j.empty and not ewma_j:
            # Jugador sin ningún dato registrado todavía
            dl_j = pd.DataFrame(columns=["FECHA_DT", "CARGA"])

        serie_7d = dl_j.set_index("FECHA_DT")["CARGA"].reindex(fechas_7d_grid, fill_value=0.0) if not dl_j.empty else pd.Series(0.0, index=fechas_7d_grid)
        hist_carga_7d = [round(float(v), 1) for v in serie_7d.tolist()]

        cargas_pos = dl_j[dl_j["CARGA"] > 0] if not dl_j.empty else pd.DataFrame()
        primera_carga_dt = cargas_pos["FECHA_DT"].min() if not cargas_pos.empty else None
        dias_historial = (fecha_ref_date - primera_carga_dt.date()).days + 1 if primera_carga_dt is not None else 0
        dias_activos_7d = int((cargas_pos["FECHA_DT"] >= inicio_7d_dt).sum()) if not cargas_pos.empty else 0

        # --- Bandera 1: Carga Interna (EWMA) ---
        b1_lvl, b1_pts, b1_motivo = "verde", 0, "En zona segura"
        if rd_int:
            if ag_int >= MIN_AGUDA_CARGA and rt_int >= ACWR_DANGER:
                b1_lvl, b1_pts = "rojo", 24
                b1_motivo = f"Spike Carga Interna: A/C {rt_int:.2f} ({ag_int:.0f} UA)"
            elif ag_int >= MIN_AGUDA_CARGA and rt_int >= ACWR_WARN_MIN:
                b1_lvl, b1_pts = "amarillo", 12
                b1_motivo = f"Carga Interna elevada: A/C {rt_int:.2f} ({ag_int:.0f} UA)"
            elif (not suprimir_desentrenamiento) and cr_int >= MIN_AGUDA_CARGA and rt_int <= ACWR_LOW:
                b1_lvl, b1_pts = "amarillo", 8
                b1_motivo = f"Descenso agudo de carga: A/C {rt_int:.2f}"

        # --- Bandera 2: Carga Externa / Mecánica (HSR, ACC, DCC, Sprint) ---
        ext_rojas, ext_ambar = [], []
        ext_ratios = {}
        ext_flags_det = {}
        for m_key, etiqueta in (
            ("EWMA_DIS_AI", "HSR"),
            ("EWMA_ACC", "ACC"),
            ("EWMA_DCC", "DCC"),
            ("EWMA_SPRINT", "Sprint >24"),
        ):
            cfg = EWMA_METRICAS[m_key]
            suf = cfg["sufijo"]
            ag_m = safe_float(ewma_j.get(f"EWMA AGUDA{suf}", 0.0))
            rt_m = safe_float(ewma_j.get(f"RATIO A/C{suf}", 1.0))
            rd_m = safe_bool(ewma_j.get(cfg["ready_col"], False), False)
            ext_ratios[m_key] = rt_m
            if rd_m and ag_m >= cfg["min_aguda_alerta"]:
                if rt_m >= ACWR_DANGER:
                    ext_rojas.append(f"{etiqueta} {rt_m:.2f}")
                    ext_flags_det[m_key] = ("rojo", rt_m)
                elif rt_m >= ACWR_WARN_MIN:
                    ext_ambar.append(f"{etiqueta} {rt_m:.2f}")
                    ext_flags_det[m_key] = ("amarillo", rt_m)

        b2_lvl, b2_pts, b2_motivo = "verde", 0, "Carga mecánica equilibrada"
        if ext_rojas:
            b2_lvl = "rojo"
            b2_pts = 30 if len(ext_rojas) >= 2 else 26
            b2_motivo = f"Spike externo ({', '.join(ext_rojas)})"
        elif ext_ambar:
            b2_lvl = "amarillo"
            b2_pts = 12
            b2_motivo = f"Carga externa moderada-alta ({', '.join(ext_ambar)})"

        # --- Bandera 3: Dolor Muscular, Wellness Z-Score y Readiness ---
        dw_j = daily_well[
            (daily_well["JUGADOR_CLEAN"] == j_clean)
            & (daily_well["WELLNESS"].notna() | daily_well["TQR"].notna() | daily_well["W_Dolor"].notna())
        ].sort_values("FECHA_DT")

        z_wellness_val = None
        readiness_val = None
        w_dolor_ult = 0.0
        tqr_ult = 0.0
        alertas_r = []
        b3_lvl, b3_pts, b3_motivo = "verde", 0, "Sin alertas de bienestar/dolor"

        if not dw_j.empty:
            ult_w_row = dw_j.iloc[-1]
            fecha_ult_w_dt = ult_w_row["FECHA_DT"]
            fecha_ult_w_str = fecha_ult_w_dt.strftime("%Y-%m-%d")
            dias_antig_w = (fecha_ref_date - fecha_ult_w_dt.date()).days

            row_w_dict = {cw: (0.0 if pd.isna(ult_w_row[cw]) else float(ult_w_row[cw])) for cw in cols_well}
            rd_det = calcular_readiness(row_w_dict, devolver_detalle=True)
            readiness_val = rd_det["readiness"]
            w_dolor_ult = safe_float(row_w_dict.get("W_Dolor", 0.0))
            tqr_ult = safe_float(row_w_dict.get("TQR", 0.0))

            if fecha_ult_w_str not in zscore_well_cache:
                zscore_well_cache[fecha_ult_w_str] = calcular_zscore_wellness(df, fecha_ult_w_str)
            zw_map = zscore_well_cache[fecha_ult_w_str]
            st_zw = zw_map.get(jug_nom)
            if st_zw is None:
                st_zw = next((v for k, v in zw_map.items() if limpiar_nombre(k) == j_clean), None)

            if st_zw and safe_bool(st_zw.get("baseline_well_ok"), False) and row_w_dict["WELLNESS"] > 0:
                z_wellness_val = round((row_w_dict["WELLNESS"] - st_zw["media"]) / st_zw["std"], 2)

            if dias_antig_w <= VENTANA_EXPIRACION_WELLNESS_DIAS:
                alertas_r = evaluar_alertas_readiness(row_w_dict, st_zw) if st_zw else []
                rojas_r = [a["txt"] for a in alertas_r if a["lvl"] == "rojo"]
                ambar_r = [a["txt"] for a in alertas_r if a["lvl"] == "amarillo"]

                if w_dolor_ult >= VETO_DOLOR_ROJO or rojas_r:
                    b3_lvl, b3_pts = "rojo", 26
                    partes_r = ([f"Dolor {w_dolor_ult:.0f}/7 (Veto)"] if w_dolor_ult >= VETO_DOLOR_ROJO else []) + rojas_r
                    b3_motivo = " | ".join(dict.fromkeys(partes_r))
                elif w_dolor_ult >= VETO_DOLOR_AMARILLO or ambar_r or (readiness_val is not None and readiness_val < 65.0):
                    b3_lvl, b3_pts = "amarillo", 12
                    partes_a = []
                    if w_dolor_ult >= VETO_DOLOR_AMARILLO:
                        partes_a.append(f"Dolor {w_dolor_ult:.0f}/7 (Veto)")
                    partes_a.extend(ambar_r)
                    if readiness_val is not None and readiness_val < 65.0:
                        partes_a.append(f"Readiness {readiness_val:.0f}%")
                    b3_motivo = " | ".join(dict.fromkeys(partes_a))
        else:
            b3_motivo = "Sin registros recientes de Wellness"

        # --- Bandera 4: Exposición Real a Alta Velocidad (>85% VMax, sin GPS_VIRTUAL) ---
        dv_j = daily_vmax[daily_vmax["JUGADOR_CLEAN"] == j_clean]
        vmax_hist = float(dv_j["VMAX_REAL"].max()) if not dv_j.empty else 0.0
        dias_sin_vmax = None
        b4_lvl, b4_pts, b4_motivo = "verde", 0, "Sin historial GPS"

        if vmax_hist > 25.0:
            picos_85 = dv_j[dv_j["VMAX_REAL"] >= (vmax_hist * 0.85)]
            ult_pico_dt = picos_85["FECHA_DT"].max().date() if not picos_85.empty else None
            alta_dt = altas_medicas_clean.get(j_clean)
            fechas_base = [d for d in (ult_pico_dt, alta_dt) if d is not None]
            if fechas_base:
                base_vmax = max(fechas_base)
                dias_sin_vmax = max((fecha_ref_date - base_vmax).days, 0)
                if dias_sin_vmax >= 14:
                    b4_lvl, b4_pts = "rojo", 16
                    b4_motivo = f"{dias_sin_vmax}d sin >85% VMax ({vmax_hist * 0.85:.1f} km/h)"
                elif dias_sin_vmax >= 10:
                    b4_lvl, b4_pts = "amarillo", 9
                    b4_motivo = f"{dias_sin_vmax}d sin >85% VMax ({vmax_hist * 0.85:.1f} km/h)"
                else:
                    b4_motivo = f"Estímulo reciente ({dias_sin_vmax}d desde >85% VMax)"

        # --- Bandera 5: Monotonía/Strain (Foster) y Eficiencia Metabólica/Neuro ---
        monot, strain = calcular_monotonia_7d(sesiones, jug_nom, fecha_ewma_str, devolver_strain=True, df_master=df)
        monot_strain_valido = (dias_historial >= 7 and dias_activos_7d >= 3)
        if not monot_strain_valido:
            strain_mostrable = 0.0 if dias_historial < 2 else round(float(strain), 0)
        else:
            strain_mostrable = round(float(strain), 0)

        alertas_efi = []
        df_efi_j = df[
            (df["JUGADOR_CLEAN"] == j_clean)
            & (~df["GPS_VIRTUAL_BOOL"])
            & (df["DIS"] > 0)
            & (df["RPE"] > 0)
        ].sort_values("FECHA_DT")
        if not df_efi_j.empty:
            ult_efi_row = df_efi_j.iloc[-1]
            ult_efi_date = ult_efi_row["FECHA_DT"].date()
            if (fecha_ref_date - ult_efi_date).days <= VENTANA_EXPIRACION_EFICIENCIA_DIAS:
                f_efi_str = ult_efi_date.strftime("%Y-%m-%d")
                if f_efi_str not in zscore_efi_cache:
                    zscore_efi_cache[f_efi_str] = calcular_zscores_eficiencia(df, f_efi_str)
                md_ctx = ult_efi_row.get("MD", md_por_fecha.get(f_efi_str, "TD"))
                alertas_efi = evaluar_alertas_eficiencia(ult_efi_row, md_ctx, zscore_efi_cache[f_efi_str])

        efi_rojas = [a["txt"] for a in alertas_efi if a["lvl"] == "rojo"]
        efi_ambar = [a["txt"] for a in alertas_efi if a["lvl"] == "amarillo"]
        burnout_rojo = monot_strain_valido and monot > 2.0 and strain > 4000.0
        burnout_ambar = monot_strain_valido and not burnout_rojo and monot >= 1.8 and strain >= 3000.0

        b5_lvl, b5_pts, b5_motivo = "verde", 0, "Monotonía y eficiencia estables"
        if burnout_rojo or efi_rojas:
            b5_lvl, b5_pts = "rojo", 15
            mots_5 = ([f"Burnout (Monot {monot:.2f}, Strain {strain:.0f})"] if burnout_rojo else []) + efi_rojas
            b5_motivo = " | ".join(mots_5)
        elif burnout_ambar or efi_ambar:
            b5_lvl, b5_pts = "amarillo", 8
            mots_5 = ([f"Strain elevado (Monot {monot:.2f}, Strain {strain:.0f})"] if burnout_ambar else []) + efi_ambar
            b5_motivo = " | ".join(mots_5)
        elif not monot_strain_valido:
            b5_motivo = "Ventana <7d o <3 sesiones (Strain protegido)"

        # --- Bandera 6: Historial Reciente de Lesión (Modulador) ---
        les_jug = [l for l in (lesiones or []) if limpiar_nombre(l.get("jugador")) == j_clean]
        lesion_reciente_txt = None
        zonas_180d = {}
        hay_recidiva_180d = False

        for l_item in les_jug:
            try:
                f_l = datetime.strptime(str(l_item.get("id_sesion", ""))[:10], "%Y-%m-%d").date()
            except Exception:
                continue
            if f_l > fecha_ref_date:
                continue
            d_baja_l = calcular_dias_baja_lesion(l_item, hoy=fecha_ref_date)
            f_alta_l = f_l + timedelta(days=d_baja_l)
            dias_desde_alta = (fecha_ref_date - f_alta_l).days
            dias_desde_les = (fecha_ref_date - f_l).days

            if dias_desde_les <= 180:
                z_l = str(l_item.get("zona", "N/A"))
                zonas_180d[z_l] = zonas_180d.get(z_l, 0) + 1
                if str(l_item.get("recidiva", "")).strip().lower() in ("sí", "si") and dias_desde_alta <= 180:
                    hay_recidiva_180d = True

            es_musc_o_no_contacto = (
                l_item.get("contacto") != "Sí"
                or l_item.get("tipo") in ("Muscular", "Tendinosa", "Artículo-ligamentosa")
            )
            if es_musc_o_no_contacto and 0 <= dias_desde_alta <= 60:
                lesion_reciente_txt = f"Alta reciente hace {dias_desde_alta}d ({l_item.get('tipo', 'Lesión')} - {l_item.get('zona', '')})"

        zonas_rep = [z for z, c in zonas_180d.items() if c >= 2]
        tiene_mod_lesion = bool(lesion_reciente_txt or hay_recidiva_180d or zonas_rep)

        otras_banderas = [(b1_lvl, b1_pts), (b2_lvl, b2_pts), (b3_lvl, b3_pts), (b4_lvl, b4_pts), (b5_lvl, b5_pts)]
        n_otras_activas = sum(1 for lvl, _ in otras_banderas if lvl in ("rojo", "amarillo"))
        n_otras_rojas = sum(1 for lvl, _ in otras_banderas if lvl == "rojo")

        b6_lvl, b6_pts, b6_motivo = "verde", 0, "Sin historial lesional reciente (<60d)"
        if tiene_mod_lesion:
            mot_hist = lesion_reciente_txt or (f"Recidiva / repetición en {', '.join(zonas_rep)}" if zonas_rep else "Recidiva reciente (<180d)")
            if n_otras_rojas >= 1 or n_otras_activas >= 2:
                b6_lvl, b6_pts = "rojo", 15
                b6_motivo = f"{mot_hist} (modula carga/fatiga)"
            elif n_otras_activas == 1:
                b6_lvl, b6_pts = "amarillo", 10
                b6_motivo = f"{mot_hist} (vigilancia combinada)"
            else:
                b6_lvl, b6_pts = "amarillo", 6
                b6_motivo = f"{mot_hist} (seguimiento preventivo)"

        detalle_banderas = [
            {"nombre": "Carga Interna (EWMA)", "lvl": b1_lvl, "pts": b1_pts, "motivo": b1_motivo},
            {"nombre": "Carga Externa (HSR/ACC/DCC/Sprint)", "lvl": b2_lvl, "pts": b2_pts, "motivo": b2_motivo},
            {"nombre": "Dolor y Readiness", "lvl": b3_lvl, "pts": b3_pts, "motivo": b3_motivo},
            {"nombre": "Exposición >85% VMax", "lvl": b4_lvl, "pts": b4_pts, "motivo": b4_motivo},
            {"nombre": "Monotonía, Strain y Eficiencia", "lvl": b5_lvl, "pts": b5_pts, "motivo": b5_motivo},
            {"nombre": "Historial Reciente (Modulador)", "lvl": b6_lvl, "pts": b6_pts, "motivo": b6_motivo},
        ]

        total_pts = sum(b["pts"] for b in detalle_banderas)
        indice_riesgo = min(100, max(0, int(round(total_pts))))
        n_rojas = sum(1 for b in detalle_banderas if b["lvl"] == "rojo")
        n_ambar = sum(1 for b in detalle_banderas if b["lvl"] == "amarillo")
        n_activas = n_rojas + n_ambar

        if indice_riesgo >= 50 or n_rojas >= 2:
            semaforo = "Alto"
        elif indice_riesgo >= 25 or (n_rojas == 1 and n_activas >= 2):
            semaforo = "Moderado"
        else:
            semaforo = "Bajo"

        motivos_activos = [b["motivo"] for b in detalle_banderas if b["lvl"] in ("rojo", "amarillo")]
        dolor_alerta_roja = any(a.get("lvl") == "rojo" and a.get("titulo") == "Daño Muscular" for a in alertas_r)
        dolor_rojo = (w_dolor_ult >= VETO_DOLOR_ROJO) or dolor_alerta_roja
        veto_dolor = (w_dolor_ult >= VETO_DOLOR_AMARILLO) or dolor_alerta_roja

        banderas_vestuario = traducir_banderas_vestuario(
            b1_lvl=b1_lvl,
            rt_int=rt_int,
            ext_flags_det=ext_flags_det,
            b3_lvl=b3_lvl,
            w_dolor=w_dolor_ult,
            tqr=tqr_ult,
            readiness_val=readiness_val,
            alertas_r=alertas_r,
            b4_lvl=b4_lvl,
            dias_sin_vmax=dias_sin_vmax,
            b5_lvl=b5_lvl,
            monot=monot,
            strain=strain,
            burnout_rojo=burnout_rojo,
            burnout_ambar=burnout_ambar,
            alertas_efi=alertas_efi,
            b6_lvl=b6_lvl,
            lesion_reciente_txt=lesion_reciente_txt,
            zonas_rep=zonas_rep,
            dia_libre=suprimir_desentrenamiento,
        )

        filas_disp.append({
            "JUGADOR": jug_nom,
            "Semaforo": semaforo,
            "Indice_Riesgo": indice_riesgo,
            "Banderas_Activas": n_activas,
            "Banderas_Rojas": n_rojas,
            "Banderas_Ambar": n_ambar,
            "Banderas_Txt": f"{n_activas}/6 banderas",
            "Motivos": " • ".join(motivos_activos) if motivos_activos else "Sin banderas activas",
            "Motivos_Lista": motivos_activos,
            "Detalle_Banderas": detalle_banderas,
            "Banderas_Vestuario": banderas_vestuario,
            "Veto_Dolor": bool(veto_dolor),
            "Dolor_Rojo": bool(dolor_rojo),
            "Carga_Aguda": round(ag_int, 1),
            "Carga_Cronica": round(cr_int, 1),
            "Ratio_AC": round(rt_int, 2),
            "Ratio_AC_HSR": round(rt_hsr, 2),
            "Ratio_AC_ACC": round(safe_float(ext_ratios.get("EWMA_ACC", 1.0)), 2),
            "Ratio_AC_DCC": round(safe_float(ext_ratios.get("EWMA_DCC", 1.0)), 2),
            "Ratio_AC_SPRINT": round(safe_float(ext_ratios.get("EWMA_SPRINT", 1.0)), 2),
            "Carga_Aguda_HSR": round(ag_hsr, 1),
            "Monotonia_7d": round(float(monot), 2),
            "Strain_7d": strain_mostrable,
            "Z_Wellness": z_wellness_val,
            "Readiness": readiness_val,
            "W_Dolor": round(w_dolor_ult, 1) if w_dolor_ult > 0 else 0.0,
            "Dias_Sin_VMax": dias_sin_vmax,
            "VMax_Hist": round(vmax_hist, 1) if vmax_hist > 0 else 0.0,
            "Tiene_Historial_GPS": vmax_hist > 25.0,
            "Hist_Carga_7d": hist_carga_7d,
        })

    df_disp = pd.DataFrame(filas_disp)
    if not df_disp.empty:
        orden_sem = {"Alto": 0, "Moderado": 1, "Bajo": 2}
        df_disp["_ord_sem"] = df_disp["Semaforo"].map(orden_sem).fillna(3)
        df_disp = (
            df_disp.sort_values(
                by=["_ord_sem", "Indice_Riesgo", "Banderas_Rojas", "Banderas_Activas", "JUGADOR"],
                ascending=[True, False, False, False, True],
            )
            .drop(columns=["_ord_sem"])
            .reset_index(drop=True)
        )

    return {
        "disponibles": df_disp,
        "excluidos": excluidos,
        "fecha_ref": fecha_ref_str,
        "fecha_ewma": fecha_ewma_str,
        "sesion_pendiente_carga": bool(sesion_pendiente_carga),
        "es_dia_libre": dia_libre,
    }


def traducir_banderas_vestuario(
    b1_lvl="verde",
    rt_int=1.0,
    ext_flags_det=None,
    b3_lvl="verde",
    w_dolor=0.0,
    tqr=0.0,
    readiness_val=None,
    alertas_r=None,
    b4_lvl="verde",
    dias_sin_vmax=None,
    b5_lvl="verde",
    monot=0.0,
    strain=0.0,
    burnout_rojo=False,
    burnout_ambar=False,
    alertas_efi=None,
    b6_lvl="verde",
    lesion_reciente_txt=None,
    zonas_rep=None,
    dia_libre=False,
):
    """Traduce banderas técnicas a lenguaje directo de vestuario (descripción + dato numérico, sin recomendaciones)."""
    items = []
    ext_flags_det = ext_flags_det or {}
    alertas_r = alertas_r or []
    alertas_efi = alertas_efi or []

    # 1. Carga Externa (Sprint, HSR, ACC/DCC)
    if "EWMA_SPRINT" in ext_flags_det:
        lvl_s, rt_s = ext_flags_det["EWMA_SPRINT"]
        desc_s = "Pico alto de sprint esta semana" if lvl_s == "rojo" else "Carga elevada de sprint esta semana"
        items.append({"desc": desc_s, "metric": f"ACWR {rt_s:.2f}", "lvl": lvl_s, "codigo": "sprint_alto", "es_aguda": True})

    if "EWMA_DIS_AI" in ext_flags_det:
        lvl_h, rt_h = ext_flags_det["EWMA_DIS_AI"]
        desc_h = "Pico alto de alta velocidad (HSR)" if lvl_h == "rojo" else "Alta velocidad (HSR) elevada"
        items.append({"desc": desc_h, "metric": f"ACWR {rt_h:.2f}", "lvl": lvl_h, "codigo": "hsr_alto", "es_aguda": True})

    acc_det = ext_flags_det.get("EWMA_ACC")
    dcc_det = ext_flags_det.get("EWMA_DCC")
    if acc_det or dcc_det:
        lvl_ad = "rojo" if (acc_det and acc_det[0] == "rojo") or (dcc_det and dcc_det[0] == "rojo") else "amarillo"
        partes_ad = []
        if acc_det:
            partes_ad.append(f"ACC {acc_det[1]:.2f}")
        if dcc_det:
            partes_ad.append(f"DCC {dcc_det[1]:.2f}")
        items.append({"desc": "Sobrecarga de aceleraciones/frenadas", "metric": f"ACWR {' / '.join(partes_ad)}", "lvl": lvl_ad, "codigo": "mec_alto", "es_aguda": True})

    # 2. Carga Interna (suprimiendo carga baja en días libres)
    if b1_lvl in ("rojo", "amarillo"):
        if rt_int >= ACWR_DANGER:
            items.append({"desc": "Pico elevado de carga interna", "metric": f"ACWR {rt_int:.2f}", "lvl": "rojo", "codigo": "carga_alta", "es_aguda": True})
        elif rt_int >= ACWR_WARN_MIN:
            items.append({"desc": "Carga interna elevada", "metric": f"ACWR {rt_int:.2f}", "lvl": "amarillo", "codigo": "carga_elevada", "es_aguda": True})
        elif (not dia_libre) and rt_int <= ACWR_LOW:
            items.append({"desc": "Carga semanal baja respecto a su media", "metric": f"ACWR {rt_int:.2f}", "lvl": "amarillo", "codigo": "carga_baja", "es_aguda": True})

    # 3. Dolor y Recuperación
    if b3_lvl in ("rojo", "amarillo"):
        titulos_r = {a.get("titulo") for a in alertas_r}
        dolor_rojo = (w_dolor >= VETO_DOLOR_ROJO) or any(
            a.get("lvl") == "rojo" and a.get("titulo") == "Daño Muscular" for a in alertas_r
        )
        if dolor_rojo:
            items.append({"desc": "Dolor muscular agudo", "metric": f"Dolor {w_dolor:.0f}/7", "lvl": "rojo", "codigo": "dolor_agudo", "es_aguda": True})
        elif w_dolor >= MIN_DOLOR_AMARILLO or "Sobrecarga Tisular" in titulos_r:
            lvl_d = "amarillo" if w_dolor < VETO_DOLOR_ROJO else "rojo"
            items.append({"desc": "Molestia muscular por encima de su media", "metric": f"Dolor {w_dolor:.0f}/7", "lvl": lvl_d, "codigo": "molestia_muscular", "es_aguda": True})

        if "Fatiga Sistémica" in titulos_r or "Fatiga Muscular" in titulos_r:
            items.append({"desc": "Fatiga acumulada al inicio de sesión", "metric": f"TQR {tqr:.0f}/10", "lvl": "rojo", "codigo": "fatiga_tqr", "es_aguda": True})

        if "Discordancia TQR/Wellness" in titulos_r:
            items.append({"desc": "Recuperación irregular", "metric": "TQR vs Wellness", "lvl": "amarillo", "codigo": "recuperacion_irregular", "es_aguda": True})
        elif readiness_val is not None and readiness_val < 65.0 and not dolor_rojo and "Fatiga Sistémica" not in titulos_r and "Fatiga Muscular" not in titulos_r:
            items.append({"desc": "Recuperación por debajo de su nivel habitual", "metric": f"Readiness {readiness_val:.0f}%", "lvl": "amarillo", "codigo": "readiness_bajo", "es_aguda": True})

    # 4. Exposición a Velocidad Máxima
    if b4_lvl in ("rojo", "amarillo") and dias_sin_vmax is not None:
        items.append({"desc": "Falta estímulo de velocidad máxima", "metric": f"{int(dias_sin_vmax)} días", "lvl": b4_lvl, "codigo": "falta_vmax", "es_aguda": True})

    # 5. Monotonía, Strain y Coste físico
    if b5_lvl in ("rojo", "amarillo"):
        if burnout_rojo:
            items.append({"desc": "Fatiga acumulada y monotonía alta", "metric": f"Strain {strain:.0f}", "lvl": "rojo", "codigo": "burnout_strain", "es_aguda": True})
        elif burnout_ambar:
            items.append({"desc": "Fatiga acumulada y monotonía alta", "metric": "Strain elevado", "lvl": "amarillo", "codigo": "strain_elevado", "es_aguda": True})
        if alertas_efi:
            lvl_e = "rojo" if any(a.get("lvl") == "rojo" for a in alertas_efi) else "amarillo"
            items.append({"desc": "Coste físico por encima de su media", "metric": "Eficiencia en sesión", "lvl": lvl_e, "codigo": "eficiencia_alta", "es_aguda": True})

    # 6. Historial reciente de lesión (factor de contexto, no alerta aguda)
    if b6_lvl in ("rojo", "amarillo"):
        if lesion_reciente_txt:
            m_dias = re.search(r"hace (\d+)d", str(lesion_reciente_txt))
            met_h = f"Alta hace {m_dias.group(1)} días" if m_dias else "Alta reciente"
        elif zonas_rep:
            met_h = ", ".join(zonas_rep)
        else:
            met_h = "Historial <180 días"
        items.append({"desc": "Antecedente lesional reciente", "metric": met_h, "lvl": b6_lvl, "codigo": "antecedente_lesional", "es_aguda": False})

    orden_lvl = {"rojo": 0, "amarillo": 1, "contexto": 2, "verde": 3}
    items.sort(key=lambda x: orden_lvl.get(x["lvl"], 4))
    return items


def evaluar_focos_inicio(df_master, plantilla, sesiones, lesiones, fecha_ref=None, ewma_cache=None):
    """
    Evalúa los focos de atención para Inicio.py filtrando falsos positivos:
    - 'Antecedente lesional reciente' (Bandera 6) es solo contexto y nunca dispara tarjeta por sí solo ni con carga baja.
    - 'Carga semanal baja' (ACWR <= 0.80) se suprime en días libres, MATCH DAY y MD-1 (tapering).
    - Focos principales: Riesgo Alto agudo (pts >= 50 o >= 2 banderas agudas rojas), veto clínico de dolor agudo
      o >= 2 alertas agudas reales combinadas.
    """
    fecha_ref_dt = (
        fecha_ref
        if isinstance(fecha_ref, date) and not isinstance(fecha_ref, datetime)
        else (date.today() if fecha_ref is None else pd.to_datetime(fecha_ref).date())
    )
    ctx_dia = clasificar_contexto_dia_microciclo(sesiones, fecha_ref_dt)
    panel = evaluar_panel_banderas_riesgo(
        df_master=df_master,
        plantilla=plantilla,
        sesiones=sesiones,
        lesiones=lesiones,
        fecha_ref=fecha_ref_dt,
        ewma_cache=ewma_cache,
        respetar_dia_libre=True,
    )
    sesion_pendiente_carga = bool(panel.get("sesion_pendiente_carga", False))
    suprimir_carga_baja = ctx_dia["suprimir_carga_baja"] or sesion_pendiente_carga
    disp_map = clasificar_disponibilidad_actual(plantilla, sesiones, lesiones, fecha_ref=fecha_ref_dt)
    bajas_medicas = [info["jugador"] for info in disp_map.values() if info["categoria"] == "Lesionado"]
    readaptacion = [info["jugador"] for info in disp_map.values() if info["categoria"] == "Readaptación"]

    df_disp = panel.get("disponibles", pd.DataFrame())
    focos_principales = []
    avisos_moderados = []

    if df_disp is not None and not df_disp.empty:
        for _, row in df_disp.iterrows():
            veto_dolor = bool(row.get("Veto_Dolor", False))
            dolor_rojo = bool(row.get("Dolor_Rojo", False))
            detalle_b = row.get("Detalle_Banderas", []) or []
            alertas_vest = row.get("Banderas_Vestuario", []) or []

            # Evaluar únicamente las 5 banderas agudas (excluir Bandera 6 de historial lesional y carga baja en MD/MD-1/descanso)
            agudas_detalle = []
            for b_it in detalle_b:
                if b_it.get("nombre") == "Historial Reciente (Modulador)":
                    continue
                if suprimir_carga_baja and str(b_it.get("motivo", "")).startswith("Descenso agudo de carga"):
                    continue
                if b_it.get("lvl") in ("rojo", "amarillo"):
                    agudas_detalle.append(b_it)

            n_agudas = len(agudas_detalle)
            n_agudas_rojas = sum(1 for b_it in agudas_detalle if b_it.get("lvl") == "rojo")
            pts_agudas = sum(safe_float(b_it.get("pts", 0.0)) for b_it in agudas_detalle)

            alertas_agudas = [
                al for al in alertas_vest
                if al.get("es_aguda", True)
                and al.get("codigo") != "antecedente_lesional"
                and not (suprimir_carga_baja and al.get("codigo") == "carga_baja")
            ]
            alertas_contexto = [
                {**al, "lvl": "contexto"}
                for al in alertas_vest
                if (not al.get("es_aguda", True)) or al.get("codigo") == "antecedente_lesional"
            ]

            riesgo_alto_agudo = (pts_agudas >= 50.0) or (n_agudas_rojas >= 2)
            es_principal = riesgo_alto_agudo or veto_dolor or dolor_rojo or (n_agudas >= 2)

            if es_principal and alertas_agudas:
                lvl_card = "rojo" if (riesgo_alto_agudo or dolor_rojo or n_agudas_rojas >= 1) else "amarillo"
                semaforo_inicio = "Alto" if riesgo_alto_agudo else ("Moderado" if (n_agudas >= 2 or veto_dolor) else "Bajo")
                alertas_mostrar = list(alertas_agudas) + alertas_contexto
                focos_principales.append({
                    "jugador": row["JUGADOR"],
                    "nivel": lvl_card,
                    "semaforo": semaforo_inicio,
                    "n_banderas": n_agudas,
                    "alertas": alertas_mostrar,
                })
            elif n_agudas == 1 and alertas_agudas:
                avisos_moderados.append({
                    "jugador": row["JUGADOR"],
                    "nivel": alertas_agudas[0].get("lvl", "amarillo"),
                    "alerta": alertas_agudas[0],
                })

    return {
        "focos_principales": focos_principales,
        "avisos_moderados": avisos_moderados,
        "es_dia_libre": bool(ctx_dia["es_dia_libre"]),
        "es_match_day": bool(ctx_dia["es_match_day"]),
        "es_md_minus_1": bool(ctx_dia["es_md_minus_1"]),
        "suprimir_carga_baja": bool(suprimir_carga_baja),
        "sesion_pendiente_carga": bool(sesion_pendiente_carga),
        "bajas_medicas": sorted(bajas_medicas),
        "readaptacion": sorted(readaptacion),
        "fecha_ref": panel.get("fecha_ref", fecha_ref_dt.strftime("%Y-%m-%d")),
        "fecha_ewma": panel.get("fecha_ewma", fecha_ref_dt.strftime("%Y-%m-%d")),
    }


BAREMOS_KEY_CONFIG_MAPEO = "_baremos_xmd"
MINUTOS_REF_PARTIDO_KEY = "_minutos_ref_partido"
DEFAULT_MINUTOS_REF_PARTIDO = 95
MIN_MINUTOS_REF_PARTIDO = 80
MAX_MINUTOS_REF_PARTIDO = 110

ORDEN_BAREMOS_XMD = (
    ("MD+1", "MD+1 (Recuperación)"),
    ("MD+1C", "MD+1C (Compensación suplentes)"),
    ("MD+2", "MD+2"),
    ("MD-5", "MD-5"),
    ("MD-4", "MD-4 (Tensión)"),
    ("MD-3", "MD-3 (Extensivo)"),
    ("MD-2", "MD-2 (Velocidad/Táctico)"),
    ("MD-1", "MD-1 (Activación)"),
    ("SEMANAL", "Acumulado Semanal (solo entrenos)"),
)

DEFAULT_BAREMOS_XMD = {
    "MD+1": {"TD": [20, 35], "HSR": [5, 15], "SPRINT": [0, 10], "ACC_DCC": [20, 35]},
    "MD+1C": {"TD": [40, 60], "HSR": [40, 60], "SPRINT": [30, 50], "ACC_DCC": [40, 60]},
    "MD+2": {"TD": [30, 45], "HSR": [15, 30], "SPRINT": [5, 20], "ACC_DCC": [30, 45]},
    "MD-5": {"TD": [40, 55], "HSR": [20, 35], "SPRINT": [10, 25], "ACC_DCC": [45, 65]},
    "MD-4": {"TD": [40, 55], "HSR": [15, 30], "SPRINT": [0, 15], "ACC_DCC": [60, 90]},
    "MD-3": {"TD": [55, 70], "HSR": [40, 70], "SPRINT": [40, 80], "ACC_DCC": [40, 60]},
    "MD-2": {"TD": [35, 45], "HSR": [15, 30], "SPRINT": [15, 30], "ACC_DCC": [30, 50]},
    "MD-1": {"TD": [25, 35], "HSR": [10, 20], "SPRINT": [0, 15], "ACC_DCC": [25, 40]},
    "SEMANAL": {"TD": [150, 220], "HSR": [80, 130], "SPRINT": [40, 110], "ACC_DCC": [160, 250]},
}

METRICAS_BAREMO_KEYS = ("TD", "HSR", "SPRINT", "ACC_DCC")


def get_default_baremos_xmd():
    """Devuelve una copia independiente de los baremos científicos por defecto (% partido 90')."""
    return copy.deepcopy(DEFAULT_BAREMOS_XMD)


def normalizar_md_baremo(md_str):
    """Normaliza la etiqueta de sesión/MD a una clave válida de DEFAULT_BAREMOS_XMD."""
    raw = str(md_str or "").strip().upper().replace(" ", "")
    if raw in DEFAULT_BAREMOS_XMD and raw != "SEMANAL":
        return raw
    if raw in ("POST-PARTIDO", "POSTPARTIDO", "COMPENSACION", "COMPENSACIÓN", "MD+1C"):
        return "MD+1C"
    if raw in ("MD-6", "TD", ""):
        return "MD-5"
    return "MD-5"


def _sanitizar_baremos_dict(raw_baremos):
    """Fusiona baremos personalizados con los valores por defecto asegurando pares [min, max] válidos."""
    limpio = get_default_baremos_xmd()
    if not isinstance(raw_baremos, dict):
        return limpio

    for md_key, def_metrics in limpio.items():
        usr_md = raw_baremos.get(md_key)
        if not isinstance(usr_md, dict):
            continue
        for met_key, def_rng in def_metrics.items():
            usr_rng = usr_md.get(met_key)
            if isinstance(usr_rng, (list, tuple)) and len(usr_rng) >= 2:
                lo = max(0, int(round(safe_float(usr_rng[0]))))
                hi = max(lo, int(round(safe_float(usr_rng[1]))))
                limpio[md_key][met_key] = [lo, hi]
            else:
                limpio[md_key][met_key] = list(def_rng)
    return limpio


def obtener_baremos_xmd(config_mapeo=None):
    """Lee los baremos configurables desde config_mapeo['_baremos_xmd'] con fallback científico."""
    cfg = config_mapeo
    if cfg is None:
        try:
            import streamlit as st
            cfg = st.session_state.get("config_mapeo", {})
        except Exception:
            cfg = {}
    if not isinstance(cfg, dict):
        return get_default_baremos_xmd()
    return _sanitizar_baremos_dict(cfg.get(BAREMOS_KEY_CONFIG_MAPEO))


def sanitizar_minutos_ref_partido(valor):
    """Normaliza la duración de referencia de partido (sin calentamiento) al rango 80-110' (default 95')."""
    if valor is None or isinstance(valor, bool):
        return DEFAULT_MINUTOS_REF_PARTIDO
    num = safe_float(valor)
    if num <= 0.0:
        return DEFAULT_MINUTOS_REF_PARTIDO
    return max(MIN_MINUTOS_REF_PARTIDO, min(MAX_MINUTOS_REF_PARTIDO, int(round(num))))


def obtener_minutos_ref_partido(config_mapeo=None):
    """Lee minutos de referencia de partido desde config_mapeo['_minutos_ref_partido'] (fallback 95')."""
    cfg = config_mapeo
    if cfg is None:
        try:
            import streamlit as st
            cfg = st.session_state.get("config_mapeo", {})
        except Exception:
            cfg = {}
    if not isinstance(cfg, dict) or MINUTOS_REF_PARTIDO_KEY not in cfg:
        return DEFAULT_MINUTOS_REF_PARTIDO
    return sanitizar_minutos_ref_partido(cfg.get(MINUTOS_REF_PARTIDO_KEY))


def guardar_minutos_ref_en_config_mapeo(config_mapeo, minutos_ref):
    """Devuelve una copia de config_mapeo preservando sus claves previas y actualizando _minutos_ref_partido."""
    base = copy.deepcopy(config_mapeo) if isinstance(config_mapeo, dict) else {}
    base[MINUTOS_REF_PARTIDO_KEY] = sanitizar_minutos_ref_partido(minutos_ref)
    return base


def guardar_baremos_en_config_mapeo(config_mapeo, baremos, minutos_ref_partido=None):
    """Devuelve una copia de config_mapeo preservando sus claves previas y actualizando baremos y referencia."""
    base = copy.deepcopy(config_mapeo) if isinstance(config_mapeo, dict) else {}
    base[BAREMOS_KEY_CONFIG_MAPEO] = _sanitizar_baremos_dict(baremos)
    if minutos_ref_partido is not None:
        base[MINUTOS_REF_PARTIDO_KEY] = sanitizar_minutos_ref_partido(minutos_ref_partido)
    return base


def evaluar_estado_baremo_pct(pct, min_pct, max_pct):
    """Clasifica un porcentaje de partido 90' frente a su horquilla objetivo."""
    val = safe_float(pct)
    lo = safe_float(min_pct)
    hi = safe_float(max_pct)
    if val <= 0.0 and lo > 0.0:
        return "sin_dato"
    if val < lo:
        return "bajo"
    if val <= hi:
        return "optimo"
    return "alto"


def _to_date_safe(val):
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if val is None:
        return date.today()
    return pd.to_datetime(val).date()


def calcular_auto_md_semana(lunes_dt, tipos_dia, fechas_partidos_existentes=None):
    """
    Calcula automáticamente el Match Day (MD) de los 7 días de una semana (lunes a domingo)
    considerando los partidos planificados en la semana y los partidos previos/posteriores existentes.
    """
    lunes_d = _to_date_safe(lunes_dt)
    domingo_d = lunes_d + timedelta(days=6)

    partidos_set = set()
    for f_raw in (fechas_partidos_existentes or []):
        if not f_raw:
            continue
        try:
            f_d = _to_date_safe(str(f_raw)[:10])
        except Exception:
            continue
        if f_d < lunes_d or f_d > domingo_d:
            partidos_set.add(f_d)

    tipos_norm = list(tipos_dia or [])
    while len(tipos_norm) < 7:
        tipos_norm.append("Descanso")

    for i in range(7):
        if "partido" in str(tipos_norm[i] or "").lower():
            partidos_set.add(lunes_d + timedelta(days=i))

    partidos_ord = sorted(partidos_set)
    resultado = []
    for i in range(7):
        tipo_i = str(tipos_norm[i] or "").strip().lower()
        if tipo_i == "descanso" or not tipo_i:
            resultado.append("")
            continue
        if "partido" in tipo_i:
            resultado.append("MD")
            continue

        dia_d = lunes_d + timedelta(days=i)
        prev_m = max((pm for pm in partidos_ord if pm < dia_d), default=None)
        next_m = min((nm for nm in partidos_ord if nm > dia_d), default=None)
        dias_desde = (dia_d - prev_m).days if prev_m is not None else None
        dias_hasta = (next_m - dia_d).days if next_m is not None else None

        if dias_hasta == 1:
            resultado.append("MD-1")
        elif dias_desde == 1:
            resultado.append("MD+1")
        elif dias_desde == 2 and (dias_hasta is None or dias_hasta > 2):
            resultado.append("MD+2")
        elif dias_hasta is not None:
            if dias_hasta == 2:
                resultado.append("MD-2")
            elif dias_hasta == 3:
                resultado.append("MD-3")
            elif dias_hasta == 4:
                resultado.append("MD-4")
            elif dias_hasta in (5, 6):
                resultado.append("MD-5")
            else:
                resultado.append("TD")
        else:
            resultado.append("TD")

    return resultado


def es_microciclo_visible(lunes_dt, hoy=None, tiene_informe=False):
    """
    Determina si un microciclo debe mostrarse en Sesiones/Microciclos:
    los microciclos ya informados son siempre visibles y los planificados aparecen automáticamente el domingo previo.
    """
    if tiene_informe:
        return True
    lunes_d = _to_date_safe(lunes_dt)
    hoy_d = _to_date_safe(hoy)
    return lunes_d <= (hoy_d + timedelta(days=1))


def _extraer_metricas_carga_df(df):
    """Extrae columnas homogéneas TD, HSR, SPRINT, ACC, DCC, ACC_DCC y MIN_EF desde un DataFrame de informes."""
    out = df.copy()
    out["TD_VAL"] = _num_series(out, "DIS").clip(lower=0.0)

    hsr_s = _num_series(out, "DIS AI")
    if "HID >21" in out.columns:
        h21 = _num_series(out, "HID >21")
        hsr_s = hsr_s.where(hsr_s > 0, h21)
    out["HSR_VAL"] = hsr_s.clip(lower=0.0)

    out["SPRINT_VAL"] = extraer_distancia_sprint_df(out).clip(lower=0.0)

    acc_s = _num_series(out, "ACC")
    if "ACC >3" in out.columns:
        acc_s = acc_s.where(acc_s > 0, _num_series(out, "ACC >3"))
    out["ACC_VAL"] = acc_s.clip(lower=0.0)

    dcc_s = _num_series(out, "DCC")
    if "DCC >3" in out.columns:
        dcc_s = dcc_s.where(dcc_s > 0, _num_series(out, "DCC >3"))
    out["DCC_VAL"] = dcc_s.clip(lower=0.0)
    out["ACC_DCC_VAL"] = (out["ACC_VAL"] + out["DCC_VAL"]).clip(lower=0.0)

    min_gps = _num_series(out, "MIN_GPS")
    min_rpe = _num_series(out, "MIN")
    out["MIN_EF"] = np.where(min_gps > 0, min_gps, min_rpe)
    return out


def calcular_referencias_partido_90(
    df_master,
    plantilla=None,
    fecha_hasta=None,
    max_partidos=5,
    min_partidos_indiv=3,
    min_minutos=45.0,
    minutos_ref_partido=None,
    config_mapeo=None,
):
    """
    Calcula la referencia individual de partido normalizada a `minutos_ref_partido` (default 95', sin calentamiento)
    promediando los últimos 3-5 partidos representativos escalados a dicha duración, con fallback a la
    media de su demarcación y a la media del equipo.
    """
    min_ref_int = (
        sanitizar_minutos_ref_partido(minutos_ref_partido)
        if minutos_ref_partido is not None
        else obtener_minutos_ref_partido(config_mapeo)
    )
    min_ref = float(min_ref_int)
    vacio_ref = {"TD": 0.0, "HSR": 0.0, "SPRINT": 0.0, "ACC": 0.0, "DCC": 0.0, "ACC_DCC": 0.0}
    res_vacio = {
        "por_jugador": {},
        "por_demarcacion": {},
        "equipo": dict(vacio_ref),
        "tiene_referencias": False,
        "minutos_ref_partido": min_ref_int,
    }
    if df_master is None or df_master.empty:
        return res_vacio

    pos_por_jug = {}
    for p in (plantilla or []):
        jc = limpiar_nombre(p.get("JUGADOR", ""))
        if jc:
            pos_por_jug[jc] = str(p.get("POS", "DEF") or "DEF").upper()

    df = df_master.copy()
    if "FECHA_STR" not in df.columns:
        df["FECHA_STR"] = df["FECHA"].astype(str).str.slice(0, 10)
    if fecha_hasta is not None:
        f_lim = str(fecha_hasta)[:10]
        df = df[df["FECHA_STR"] <= f_lim]
    if df.empty:
        return res_vacio

    tipo_col = df["TIPO_SESION"].astype(str) if "TIPO_SESION" in df.columns else pd.Series("", index=df.index)
    df = df[tipo_col.str.contains("Partido", na=False)].copy()
    if df.empty:
        return res_vacio

    df = _extraer_metricas_carga_df(df)
    df["JUG_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    if "POS" in df.columns:
        df["POS_CLEAN"] = df["POS"].fillna("DEF").astype(str).str.upper()
    else:
        df["POS_CLEAN"] = "DEF"
    df["POS_CLEAN"] = df.apply(lambda r: pos_por_jug.get(r["JUG_CLEAN"], r["POS_CLEAN"]), axis=1)

    df_part = df[(df["TD_VAL"] > 0) & (df["MIN_EF"] > 0) & (df["POS_CLEAN"] != "POR")].copy()
    if df_part.empty:
        return res_vacio

    if "GPS_VIRTUAL" in df_part.columns:
        df_real = df_part[df_part["GPS_VIRTUAL"] != True]
        if not df_real.empty:
            df_part = df_real.copy()

    df_part["TD_90"] = (df_part["TD_VAL"] / df_part["MIN_EF"]) * min_ref
    df_part["HSR_90"] = (df_part["HSR_VAL"] / df_part["MIN_EF"]) * min_ref
    df_part["SPRINT_90"] = (df_part["SPRINT_VAL"] / df_part["MIN_EF"]) * min_ref
    df_part["ACC_90"] = (df_part["ACC_VAL"] / df_part["MIN_EF"]) * min_ref
    df_part["DCC_90"] = (df_part["DCC_VAL"] / df_part["MIN_EF"]) * min_ref
    df_part["ACC_DCC_90"] = (df_part["ACC_DCC_VAL"] / df_part["MIN_EF"]) * min_ref

    cols_90 = {
        "TD": "TD_90",
        "HSR": "HSR_90",
        "SPRINT": "SPRINT_90",
        "ACC": "ACC_90",
        "DCC": "DCC_90",
        "ACC_DCC": "ACC_DCC_90",
    }

    def _promediar_90(sub_df):
        if sub_df is None or sub_df.empty:
            return None
        res_m = {}
        for k_m, c_90 in cols_90.items():
            vals_pos = sub_df[sub_df[c_90] > 0][c_90]
            res_m[k_m] = float(vals_pos.mean()) if not vals_pos.empty else 0.0
        return res_m if res_m["TD"] > 0 else None

    df_rep_all = df_part[df_part["MIN_EF"] >= float(min_minutos)].copy()
    df_dem_src = df_rep_all if not df_rep_all.empty else df_part

    ref_eq = _promediar_90(df_dem_src) or _promediar_90(df_part) or dict(vacio_ref)
    por_demarcacion = {}
    for pos_k, df_pos in df_part.groupby("POS_CLEAN"):
        df_pos_rep = df_pos[df_pos["MIN_EF"] >= float(min_minutos)]
        df_pos_uso = df_pos_rep if not df_pos_rep.empty else df_pos
        r_pos = _promediar_90(df_pos_uso)
        if r_pos:
            for k_m in cols_90:
                if r_pos[k_m] <= 0.0:
                    r_pos[k_m] = ref_eq.get(k_m, 0.0)
            por_demarcacion[pos_k] = r_pos

    todos_jug_clean = set(df_part["JUG_CLEAN"].unique()) | set(pos_por_jug.keys())
    por_jugador = {}
    for jc in todos_jug_clean:
        if not jc:
            continue
        pos_j = pos_por_jug.get(jc, "DEF")
        if pos_j == "POR":
            continue

        df_j = df_part[df_part["JUG_CLEAN"] == jc].sort_values("FECHA_STR")
        df_j_rep = df_j[df_j["MIN_EF"] >= float(min_minutos)].tail(int(max_partidos))
        n_rep = len(df_j_rep)

        if n_rep >= int(min_partidos_indiv):
            r_ind = _promediar_90(df_j_rep) or dict(vacio_ref)
            base_fb = por_demarcacion.get(pos_j, ref_eq)
            for k_m in cols_90:
                if r_ind.get(k_m, 0.0) <= 0.0:
                    r_ind[k_m] = base_fb.get(k_m, 0.0)
            por_jugador[jc] = {**r_ind, "origen": "individual", "n_partidos": int(n_rep)}
        elif pos_j in por_demarcacion:
            por_jugador[jc] = {**por_demarcacion[pos_j], "origen": "demarcacion", "n_partidos": int(n_rep)}
        elif ref_eq["TD"] > 0:
            por_jugador[jc] = {**ref_eq, "origen": "equipo", "n_partidos": int(n_rep)}
        elif not df_j.empty:
            r_fb = _promediar_90(df_j.tail(int(max_partidos))) or dict(vacio_ref)
            por_jugador[jc] = {**r_fb, "origen": "parcial", "n_partidos": int(len(df_j))}

    return {
        "por_jugador": por_jugador,
        "por_demarcacion": por_demarcacion,
        "equipo": ref_eq,
        "tiene_referencias": bool(ref_eq.get("TD", 0.0) > 0.0),
        "minutos_ref_partido": min_ref_int,
    }


def obtener_ref_partido_jugador_90(refs_90, jugador, pos="DEF"):
    """Obtiene la referencia 90' de un jugador con fallback automático a demarcación y equipo."""
    vacio = {"TD": 0.0, "HSR": 0.0, "SPRINT": 0.0, "ACC": 0.0, "DCC": 0.0, "ACC_DCC": 0.0, "origen": "sin_datos", "n_partidos": 0}
    if not refs_90:
        return vacio
    jc = limpiar_nombre(jugador)
    por_j = refs_90.get("por_jugador", {})
    if jc in por_j:
        return por_j[jc]
    pos_u = str(pos or "DEF").upper()
    por_d = refs_90.get("por_demarcacion", {})
    if pos_u in por_d:
        return {**por_d[pos_u], "origen": "demarcacion", "n_partidos": 0}
    eq = refs_90.get("equipo", {})
    if eq and eq.get("TD", 0.0) > 0.0:
        return {**eq, "origen": "equipo", "n_partidos": 0}
    return vacio


OBJETIVOS_MICROCICLO_90 = (
    {"key": "TD", "titulo": "Distancia Total", "unidad": "km", "obj_min": 150, "obj_max": 220, "icono": "route", "dec": 1},
    {"key": "HSR", "titulo": "Alta Velocidad (HSR)", "unidad": "m", "obj_min": 80, "obj_max": 130, "icono": "speed", "dec": 0},
    {"key": "SPRINT", "titulo": "Sprint (>24 km/h)", "unidad": "m", "obj_min": 40, "obj_max": 110, "icono": "bolt", "dec": 0},
    {"key": "ACC_DCC", "titulo": "ACC + DCC (>3 m/s²)", "unidad": "acc", "obj_min": 160, "obj_max": 250, "icono": "electric_bolt", "dec": 0},
)


def _resolver_grupos_rol_microciclo(sesiones, plantilla, lunes_str, domingo_str, fecha_ref_dt):
    """Clasifica jugadores de campo de la plantilla en Titulares, Suplentes y RTP para un microciclo."""
    disp_map = clasificar_disponibilidad_actual(plantilla, sesiones, [], fecha_ref=fecha_ref_dt)
    ses_micro = [
        s for s in (sesiones or [])
        if lunes_str <= str(s.get("fecha", ""))[:10] <= domingo_str
    ]
    ses_partidos = sorted(
        [s for s in (sesiones or []) if "Partido" in str(s.get("tipo", "")) and str(s.get("fecha", ""))[:10] <= domingo_str],
        key=lambda x: str(x.get("fecha", "")),
    )
    partido_sem = [
        s for s in ses_partidos
        if lunes_str <= str(s.get("fecha", ""))[:10] <= domingo_str
        and any(v in ("Titular", "Suplente") for v in (s.get("disponibilidad") or {}).values())
    ]
    if partido_sem:
        ses_rol = partido_sem[-1]
        origen_rol = "Partido de este microciclo"
    else:
        partidos_prev = [
            s for s in ses_partidos
            if str(s.get("fecha", ""))[:10] <= domingo_str
            and any(v in ("Titular", "Suplente") for v in (s.get("disponibilidad") or {}).values())
        ]
        ses_rol = partidos_prev[-1] if partidos_prev else None
        origen_rol = "Último partido disputado" if ses_rol else "Plantilla de campo (sin roles previos)"

    disp_rol = {limpiar_nombre(k): v for k, v in (ses_rol.get("disponibilidad") or {}).items()} if ses_rol else {}
    estados_micro_por_jug = {}
    for s in sorted(ses_micro, key=lambda x: str(x.get("fecha", ""))):
        for k, v in (s.get("disponibilidad") or {}).items():
            kc = limpiar_nombre(k)
            if kc:
                estados_micro_por_jug.setdefault(kc, []).append(v)

    titulares, suplentes, rtp = set(), set(), set()
    pos_por_jug, nom_por_jug = {}, {}
    for p in (plantilla or []):
        nom = p.get("JUGADOR", "")
        jc = limpiar_nombre(nom)
        if not jc:
            continue
        pos_p = str(p.get("POS", "DEF") or "DEF").upper()
        pos_por_jug[jc] = pos_p
        nom_por_jug[jc] = nom
        if pos_p == "POR":
            continue

        ests_sem = estados_micro_por_jug.get(jc, [])
        cat_act = disp_map.get(jc, {}).get("categoria", "Disponible")
        if "Readaptación" in ests_sem or (not ests_sem and cat_act == "Readaptación"):
            rtp.add(jc)
            continue
        if cat_act in ("Lesionado", "No disponible") and not any(
            e in ("Disponible", "Titular", "Suplente", "Recuperación Post-Partido") for e in ests_sem
        ):
            continue

        if ses_rol:
            est_r = disp_rol.get(jc, "No convocado")
            if est_r == "Titular":
                titulares.add(jc)
            else:
                suplentes.add(jc)
        else:
            titulares.add(jc)
            suplentes.add(jc)

    return {
        "Titulares": titulares,
        "Suplentes": suplentes,
        "RTP": rtp,
        "origen_rol": origen_rol,
        "pos_por_jug": pos_por_jug,
        "nom_por_jug": nom_por_jug,
    }


def calcular_progreso_microciclo_90(
    df_master,
    sesiones,
    plantilla,
    fecha_ref=None,
    rol_objetivo="Titulares",
    baremos_xmd=None,
    config_mapeo=None,
):
    """
    Calcula el acumulado de entrenamiento del microciclo actual frente al % de partido normalizado a 90'
    para el rol seleccionado ('Titulares' o 'Suplentes'), usando la referencia centralizada M_Ref 90'
    y los baremos configurables del equipo.
    """
    fecha_ref_dt = _to_date_safe(fecha_ref)
    lunes_dt = fecha_ref_dt - timedelta(days=fecha_ref_dt.weekday())
    domingo_dt = lunes_dt + timedelta(days=6)
    lunes_str = lunes_dt.strftime("%Y-%m-%d")
    domingo_str = domingo_dt.strftime("%Y-%m-%d")

    min_ref_int = obtener_minutos_ref_partido(config_mapeo)
    vacio_res = {
        "tiene_datos": False,
        "n_jugadores": 0,
        "origen_rol": "Sin partidos con rol",
        "uso_fallback_demarcacion": False,
        "minutos_ref_partido": min_ref_int,
        "metricas": [],
    }
    if df_master is None or df_master.empty:
        return vacio_res

    grupos = _resolver_grupos_rol_microciclo(sesiones, plantilla, lunes_str, domingo_str, fecha_ref_dt)
    origen_rol = grupos["origen_rol"]
    grupo_clean = grupos["Titulares"] if rol_objetivo == "Titulares" else grupos["Suplentes"]
    if not grupo_clean:
        return {**vacio_res, "origen_rol": origen_rol}

    refs_90 = calcular_referencias_partido_90(
        df_master, plantilla=plantilla, fecha_hasta=domingo_str, config_mapeo=config_mapeo
    )
    if not refs_90.get("tiene_referencias"):
        return {**vacio_res, "origen_rol": origen_rol}

    df = _extraer_metricas_carga_df(df_master)
    df["JUG_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    df["FECHA_STR"] = df["FECHA"].astype(str).str.slice(0, 10)
    tipo_col = df["TIPO_SESION"].astype(str) if "TIPO_SESION" in df.columns else pd.Series("", index=df.index)

    df_sem_ent = df[
        (df["FECHA_STR"] >= lunes_str)
        & (df["FECHA_STR"] <= domingo_str)
        & (~tipo_col.str.contains("Partido", na=False))
        & (df["TD_VAL"] > 0)
        & (df["JUG_CLEAN"].isin(grupo_clean))
    ].copy()
    if df_sem_ent.empty:
        return {**vacio_res, "origen_rol": origen_rol}

    df_sem_ent["TD_TOT"] = df_sem_ent["TD_VAL"] + _num_series(df_sem_ent, "COMP_DIS").clip(lower=0.0)
    df_sem_ent["HSR_TOT"] = df_sem_ent["HSR_VAL"] + _num_series(df_sem_ent, "COMP_DIS_AI").clip(lower=0.0)
    df_sem_ent["SPRINT_TOT"] = df_sem_ent["SPRINT_VAL"] + _num_series(df_sem_ent, "COMP_SPR").clip(lower=0.0)
    df_sem_ent["ACC_DCC_TOT"] = (
        df_sem_ent["ACC_DCC_VAL"]
        + _num_series(df_sem_ent, "COMP_ACC").clip(lower=0.0)
        + _num_series(df_sem_ent, "COMP_DCC").clip(lower=0.0)
    )

    acum_jug = df_sem_ent.groupby("JUG_CLEAN")[["TD_TOT", "HSR_TOT", "SPRINT_TOT", "ACC_DCC_TOT"]].sum()
    baremos_all = _sanitizar_baremos_dict(baremos_xmd) if baremos_xmd is not None else obtener_baremos_xmd(config_mapeo)
    baremo_sem = baremos_all.get("SEMANAL", DEFAULT_BAREMOS_XMD["SEMANAL"])

    uso_fallback = False
    col_map = {"TD": "TD_TOT", "HSR": "HSR_TOT", "SPRINT": "SPRINT_TOT", "ACC_DCC": "ACC_DCC_TOT"}
    pos_por_jug = grupos["pos_por_jug"]

    metricas_out = []
    for m_cfg in OBJETIVOS_MICROCICLO_90:
        m_key = m_cfg["key"]
        col_df = col_map[m_key]
        obj_rng = baremo_sem.get(m_key, [m_cfg["obj_min"], m_cfg["obj_max"]])
        pcts, vals_act, vals_ref = [], [], []

        for jc, row_a in acum_jug.iterrows():
            val_a = float(row_a[col_df])
            r_j = obtener_ref_partido_jugador_90(refs_90, jc, pos=pos_por_jug.get(jc, "DEF"))
            if r_j.get("origen") != "individual":
                uso_fallback = True
            ref_v = float(r_j.get(m_key, 0.0))
            if ref_v > 0.0:
                pcts.append((val_a / ref_v) * 100.0)
                vals_act.append(val_a)
                vals_ref.append(ref_v)

        pct_med = float(np.mean(pcts)) if pcts else 0.0
        act_med = float(np.mean(vals_act)) if vals_act else 0.0
        ref_med = float(np.mean(vals_ref)) if vals_ref else 0.0
        dec = m_cfg["dec"]
        unidad = m_cfg["unidad"]
        metricas_out.append({
            "key": m_key,
            "titulo": m_cfg["titulo"],
            "icono": m_cfg["icono"],
            "pct": round(pct_med, 1),
            "obj_min": int(obj_rng[0]),
            "obj_max": int(obj_rng[1]),
            "actual_txt": f"{act_med:.{dec}f} {unidad}",
            "ref_txt": f"{ref_med:.{dec}f} {unidad}" if ref_med > 0 else "S/D",
        })

    return {
        "tiene_datos": len(acum_jug) > 0,
        "n_jugadores": int(len(acum_jug)),
        "origen_rol": origen_rol,
        "uso_fallback_demarcacion": uso_fallback,
        "minutos_ref_partido": min_ref_int,
        "metricas": metricas_out,
    }


def calcular_microciclo_vivo_90(
    df_master,
    sesiones,
    plantilla,
    lunes_dt,
    domingo_dt,
    baremos_xmd=None,
    config_mapeo=None,
):
    """
    Calcula el bloque 'Microciclo Vivo (% Partido 90')' agrupado en Titulares, Suplentes y RTP,
    incluyendo cumplimiento semanal de TD, HSR, Sprint, ACC+DCC y exposición >90% VMax.
    """
    lunes_d = _to_date_safe(lunes_dt)
    domingo_d = _to_date_safe(domingo_dt)
    lunes_str = lunes_d.strftime("%Y-%m-%d")
    domingo_str = domingo_d.strftime("%Y-%m-%d")

    min_ref_int = obtener_minutos_ref_partido(config_mapeo)
    baremos_all = _sanitizar_baremos_dict(baremos_xmd) if baremos_xmd is not None else obtener_baremos_xmd(config_mapeo)
    baremo_sem = baremos_all.get("SEMANAL", DEFAULT_BAREMOS_XMD["SEMANAL"])
    vacio = {
        "grupos": {"Titulares": [], "Suplentes": [], "RTP": []},
        "baremo_sem": baremo_sem,
        "origen_rol": "Sin datos",
        "tiene_datos": False,
        "minutos_ref_partido": min_ref_int,
    }
    if df_master is None or df_master.empty:
        return vacio

    grupos = _resolver_grupos_rol_microciclo(sesiones, plantilla, lunes_str, domingo_str, domingo_d)
    refs_90 = calcular_referencias_partido_90(
        df_master, plantilla=plantilla, fecha_hasta=domingo_str, config_mapeo=config_mapeo
    )

    df = _extraer_metricas_carga_df(df_master)
    df["JUG_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    df["FECHA_STR"] = df["FECHA"].astype(str).str.slice(0, 10)
    df["VMAX_VAL"] = _num_series(df, "VMAX")
    if "V_Max" in df.columns:
        df["VMAX_VAL"] = df["VMAX_VAL"].where(df["VMAX_VAL"] > 0, _num_series(df, "V_Max"))

    df_real_all = df[df["FECHA_STR"] <= domingo_str].copy()
    if "GPS_VIRTUAL" in df_real_all.columns:
        df_real_all = df_real_all[df_real_all["GPS_VIRTUAL"] != True]
    vmax_hist_map = df_real_all[df_real_all["VMAX_VAL"] > 0].groupby("JUG_CLEAN")["VMAX_VAL"].max().to_dict()

    df_sem_real = df_real_all[(df_real_all["FECHA_STR"] >= lunes_str) & (df_real_all["FECHA_STR"] <= domingo_str)]
    vmax_sem_map = df_sem_real[df_sem_real["VMAX_VAL"] > 0].groupby("JUG_CLEAN")["VMAX_VAL"].max().to_dict()

    tipo_col = df["TIPO_SESION"].astype(str) if "TIPO_SESION" in df.columns else pd.Series("", index=df.index)
    df_sem_ent = df[
        (df["FECHA_STR"] >= lunes_str)
        & (df["FECHA_STR"] <= domingo_str)
        & (~tipo_col.str.contains("Partido", na=False))
        & (df["TD_VAL"] > 0)
    ].copy()
    if df_sem_ent.empty:
        return {**vacio, "origen_rol": grupos["origen_rol"]}

    df_sem_ent["TD_TOT"] = df_sem_ent["TD_VAL"] + _num_series(df_sem_ent, "COMP_DIS").clip(lower=0.0)
    df_sem_ent["HSR_TOT"] = df_sem_ent["HSR_VAL"] + _num_series(df_sem_ent, "COMP_DIS_AI").clip(lower=0.0)
    df_sem_ent["SPRINT_TOT"] = df_sem_ent["SPRINT_VAL"] + _num_series(df_sem_ent, "COMP_SPR").clip(lower=0.0)
    df_sem_ent["ACC_DCC_TOT"] = (
        df_sem_ent["ACC_DCC_VAL"]
        + _num_series(df_sem_ent, "COMP_ACC").clip(lower=0.0)
        + _num_series(df_sem_ent, "COMP_DCC").clip(lower=0.0)
    )
    acum_jug = df_sem_ent.groupby("JUG_CLEAN")[["TD_TOT", "HSR_TOT", "SPRINT_TOT", "ACC_DCC_TOT"]].sum()
    ses_count = df_sem_ent.groupby("JUG_CLEAN")["FECHA_STR"].nunique().to_dict()

    grupos_out = {"Titulares": [], "Suplentes": [], "RTP": []}
    pos_por_jug = grupos["pos_por_jug"]
    nom_por_jug = grupos["nom_por_jug"]

    for grupo_nombre in ("Titulares", "Suplentes", "RTP"):
        for jc in sorted(grupos[grupo_nombre]):
            if jc not in acum_jug.index:
                continue
            row_a = acum_jug.loc[jc]
            pos_j = pos_por_jug.get(jc, "DEF")
            r_j = obtener_ref_partido_jugador_90(refs_90, jc, pos=pos_j)

            td_val = float(row_a["TD_TOT"])
            hsr_val = float(row_a["HSR_TOT"])
            spr_val = float(row_a["SPRINT_TOT"])
            mec_val = float(row_a["ACC_DCC_TOT"])

            pct_td = (td_val / r_j["TD"] * 100.0) if r_j.get("TD", 0.0) > 0 else 0.0
            pct_hsr = (hsr_val / r_j["HSR"] * 100.0) if r_j.get("HSR", 0.0) > 0 else 0.0
            pct_spr = (spr_val / r_j["SPRINT"] * 100.0) if r_j.get("SPRINT", 0.0) > 0 else 0.0
            pct_mec = (mec_val / r_j["ACC_DCC"] * 100.0) if r_j.get("ACC_DCC", 0.0) > 0 else 0.0

            v_hist = float(vmax_hist_map.get(jc, 0.0))
            v_sem = float(vmax_sem_map.get(jc, 0.0))
            pct_vmax = (v_sem / v_hist * 100.0) if v_hist > 20.0 and v_sem > 0.0 else 0.0
            cumple_vmax = pct_vmax >= 90.0

            grupos_out[grupo_nombre].append({
                "JUGADOR": nom_por_jug.get(jc, jc),
                "POS": pos_j,
                "Sesiones": int(ses_count.get(jc, 0)),
                "TD (km)": round(td_val, 2),
                "% TD": round(pct_td, 1),
                "HSR (m)": round(hsr_val, 0),
                "% HSR": round(pct_hsr, 1),
                "Sprint (m)": round(spr_val, 0),
                "% Sprint": round(pct_spr, 1),
                "ACC+DCC": round(mec_val, 0),
                "% ACC+DCC": round(pct_mec, 1),
                "% VMax Sem": round(pct_vmax, 1),
                ">90% VMax": "Sí" if cumple_vmax else ("S/D" if v_hist <= 20.0 else "No"),
                f"Ref. {min_ref_int}'": r_j.get("origen", "sin_datos").capitalize(),
            })

    tiene_datos = any(len(v) > 0 for v in grupos_out.values())
    return {
        "grupos": grupos_out,
        "baremo_sem": baremo_sem,
        "origen_rol": grupos["origen_rol"],
        "tiene_datos": tiene_datos,
        "minutos_ref_partido": min_ref_int,
    }


# ==============================================================================
# FASE 10: TEMPORADA, ANTROPOMETRÍA × VMAX Y PERFILES DEL SIMULADOR DE CARGA
# ==============================================================================

ESTADOS_ACTIVOS_TEMPORADA = frozenset({
    "Disponible",
    "Titular",
    "Suplente",
    "Recuperación Post-Partido",
})

ESTADOS_BAJA_DISPONIBILIDAD = frozenset({
    "Lesionado",
    "Enfermo",
    "No disponible",
    "Falta",
    "Selección",
})

ORDEN_MD_ONDULACION = (
    "MD+1",
    "MD+1C",
    "MD+2",
    "MD-5",
    "MD-4",
    "MD-3",
    "MD-2",
    "MD-1",
    "TD",
)


def _normalizar_md_ondulacion(md_raw):
    """Normaliza la etiqueta de Match Day para análisis de ondulación manteniendo MD+1C y TD."""
    txt = str(md_raw or "").strip().upper().replace(" ", "")
    if txt in ORDEN_MD_ONDULACION:
        return txt
    if txt in ("POST-PARTIDO", "POSTPARTIDO", "COMPENSACION", "COMPENSACIÓN"):
        return "MD+1C"
    if txt in ("MD-6", ""):
        return "TD"
    return "TD"


def _preparar_df_temporada_base(df_master, plantilla=None):
    """Normaliza columnas de carga, compensatorios, VMax y demarcación para análisis de temporada."""
    if df_master is None or df_master.empty:
        return pd.DataFrame()

    df = _extraer_metricas_carga_df(df_master)
    df["JUG_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    df["FECHA_STR"] = df["FECHA"].astype(str).str.slice(0, 10)
    df["FECHA_DT"] = pd.to_datetime(df["FECHA_STR"], errors="coerce")
    df = df[df["FECHA_DT"].notna()].copy()
    if df.empty:
        return df

    pos_por_jug = {}
    nom_por_jug = {}
    for p in (plantilla or []):
        jc = limpiar_nombre(p.get("JUGADOR", ""))
        if jc:
            pos_por_jug[jc] = str(p.get("POS", "DEF") or "DEF").upper()
            nom_por_jug[jc] = p.get("JUGADOR", "")

    if "POS" in df.columns:
        df["POS_CLEAN"] = df["POS"].fillna("DEF").astype(str).str.upper()
    else:
        df["POS_CLEAN"] = "DEF"
    df["POS_CLEAN"] = df.apply(lambda r: pos_por_jug.get(r["JUG_CLEAN"], r["POS_CLEAN"]), axis=1)
    df["JUGADOR_NOM"] = df.apply(lambda r: nom_por_jug.get(r["JUG_CLEAN"], r["JUGADOR"]), axis=1)

    df["CARGA_VAL"] = _num_series(df, "CARGA").clip(lower=0.0)
    df["TD_TOT"] = df["TD_VAL"] + _num_series(df, "COMP_DIS").clip(lower=0.0)
    df["HSR_TOT"] = df["HSR_VAL"] + _num_series(df, "COMP_DIS_AI").clip(lower=0.0)
    df["SPRINT_TOT"] = df["SPRINT_VAL"] + _num_series(df, "COMP_SPR").clip(lower=0.0)
    df["ACC_DCC_TOT"] = (
        df["ACC_DCC_VAL"]
        + _num_series(df, "COMP_ACC").clip(lower=0.0)
        + _num_series(df, "COMP_DCC").clip(lower=0.0)
    )

    vmax_s = _num_series(df, "VMAX")
    if "V_Max" in df.columns:
        vmax_s = vmax_s.where(vmax_s > 0, _num_series(df, "V_Max"))
    df["VMAX_VAL"] = vmax_s.clip(lower=0.0)

    if "GPS_VIRTUAL" in df.columns:
        df["ES_GPS_REAL"] = ~df["GPS_VIRTUAL"].map(lambda x: safe_bool(x, False))
    else:
        df["ES_GPS_REAL"] = True

    df["LUNES_DT"] = df["FECHA_DT"] - pd.to_timedelta(df["FECHA_DT"].dt.weekday, unit="D")
    df["LUNES_STR"] = df["LUNES_DT"].dt.strftime("%Y-%m-%d")

    tipo_col = df["TIPO_SESION"].astype(str) if "TIPO_SESION" in df.columns else pd.Series("", index=df.index)
    df["ES_PARTIDO"] = tipo_col.str.contains("Partido", case=False, na=False)
    if "ESTADO" in df.columns:
        df["ES_ACTIVO"] = df["ESTADO"].astype(str).isin(ESTADOS_ACTIVOS_TEMPORADA)
    else:
        df["ES_ACTIVO"] = True
    return df


def calcular_resumen_temporada(df_master, sesiones, plantilla, baremos_xmd=None, config_mapeo=None):
    """
    Calcula la evolución macro semanal cronológica (carga interna, externa, % partido 90' y disponibilidad),
    los 4 KPIs globales de temporada y la tabla acumulada por jugador y demarcación.
    """
    min_ref_int = obtener_minutos_ref_partido(config_mapeo)
    _ = _sanitizar_baremos_dict(baremos_xmd) if baremos_xmd is not None else obtener_baremos_xmd(config_mapeo)
    cols_jug = [
        "JUGADOR",
        "POS",
        "Sesiones",
        "Disponibilidad (%)",
        "Media Sem. sRPE",
        "Sem. % TD",
        "Sem. % HSR",
        "Sem. % Sprint",
        "Sem. % ACC+DCC",
        "Exp. >90% VMax",
    ]
    vacio = {
        "tiene_datos": False,
        "df_semanas": pd.DataFrame(),
        "df_jugadores": pd.DataFrame(columns=cols_jug),
        "kpis": {
            "semanas_con_datos": 0,
            "srpe_semanal_medio": 0.0,
            "pct_hsr_90_medio": None,
            "disponibilidad_media": None,
        },
        "tiene_referencias_90": False,
        "minutos_ref_partido": min_ref_int,
    }

    df_base = _preparar_df_temporada_base(df_master, plantilla=plantilla)
    if df_base.empty:
        return vacio

    # Semanas con informes generados y disponibilidad semanal desde sesiones
    lunes_informados = set()
    disp_por_semana = {}
    disp_jug_reg = {}
    n_plantilla = len(plantilla or [])

    for s in (sesiones or []):
        f_raw = str(s.get("fecha", ""))[:10]
        if not f_raw:
            continue
        try:
            f_dt = _to_date_safe(f_raw)
        except Exception:
            continue
        lunes_s = (f_dt - timedelta(days=f_dt.weekday())).strftime("%Y-%m-%d")
        if s.get("informe_generado", False):
            lunes_informados.add(lunes_s)

        d_map = s.get("disponibilidad") or {}
        if isinstance(d_map, dict) and d_map:
            if n_plantilla > 0:
                bajas_s = sum(1 for v in d_map.values() if str(v) in ESTADOS_BAJA_DISPONIBILIDAD)
                pct_s = max(0.0, ((n_plantilla - bajas_s) / float(n_plantilla)) * 100.0)
                disp_por_semana.setdefault(lunes_s, []).append(pct_s)
            for k_j, v_est in d_map.items():
                kc = limpiar_nombre(k_j)
                if not kc:
                    continue
                disp_jug_reg.setdefault(kc, [0, 0])
                disp_jug_reg[kc][1] += 1
                if str(v_est) not in ESTADOS_BAJA_DISPONIBILIDAD:
                    disp_jug_reg[kc][0] += 1

    df_act = df_base[df_base["ES_ACTIVO"]].copy()
    if lunes_informados:
        df_act = df_act[df_act["LUNES_STR"].isin(lunes_informados)].copy()
    if df_act.empty:
        return vacio

    refs_90 = calcular_referencias_partido_90(df_master, plantilla=plantilla, config_mapeo=config_mapeo)
    tiene_refs = bool(refs_90.get("tiene_referencias"))

    semanas_ord = sorted(df_act["LUNES_STR"].unique())
    filas_sem = []
    pct_jug_semanales = {}

    for idx_s, lunes_str in enumerate(semanas_ord, start=1):
        df_w = df_act[df_act["LUNES_STR"] == lunes_str]
        lunes_dt = _to_date_safe(lunes_str)
        semana_lbl = f"S{idx_s} ({lunes_dt.strftime('%d/%m')})"

        # Carga interna semanal media por jugador activo
        srpe_j = df_w.groupby("JUG_CLEAN")["CARGA_VAL"].sum()
        srpe_j_pos = srpe_j[srpe_j > 0]
        srpe_med = float(srpe_j_pos.mean()) if not srpe_j_pos.empty else np.nan

        # Carga externa semanal media por jugador de campo (incluye partidos + entrenos)
        df_w_ext = df_w[(df_w["POS_CLEAN"] != "POR") & (df_w["TD_TOT"] > 0)]
        if not df_w_ext.empty:
            ext_j = df_w_ext.groupby("JUG_CLEAN")[["TD_TOT", "HSR_TOT", "SPRINT_TOT", "ACC_DCC_TOT"]].sum()
            td_med = float(ext_j["TD_TOT"].mean())
            hsr_med = float(ext_j["HSR_TOT"].mean())
            spr_med = float(ext_j["SPRINT_TOT"].mean())
            mec_med = float(ext_j["ACC_DCC_TOT"].mean())
        else:
            td_med = hsr_med = spr_med = mec_med = np.nan

        # % Partido 90' semanal medio (solo sesiones de entrenamiento, coherente con Fase 9)
        td_p90 = hsr_p90 = spr_p90 = mec_p90 = np.nan
        df_w_ent = df_w[(~df_w["ES_PARTIDO"]) & (df_w["POS_CLEAN"] != "POR") & (df_w["TD_TOT"] > 0)]
        if tiene_refs and not df_w_ent.empty:
            ent_j = df_w_ent.groupby(["JUG_CLEAN", "POS_CLEAN"])[["TD_TOT", "HSR_TOT", "SPRINT_TOT", "ACC_DCC_TOT"]].sum()
            l_td, l_hsr, l_spr, l_mec = [], [], [], []
            for (jc, pos_j), r_ent in ent_j.iterrows():
                ref_j = obtener_ref_partido_jugador_90(refs_90, jc, pos=pos_j)
                p_j_map = pct_jug_semanales.setdefault(jc, {"TD": [], "HSR": [], "SPRINT": [], "ACC_DCC": []})
                if ref_j.get("TD", 0.0) > 0:
                    val_pct = float(r_ent["TD_TOT"]) / float(ref_j["TD"]) * 100.0
                    l_td.append(val_pct)
                    p_j_map["TD"].append(val_pct)
                if ref_j.get("HSR", 0.0) > 0:
                    val_pct = float(r_ent["HSR_TOT"]) / float(ref_j["HSR"]) * 100.0
                    l_hsr.append(val_pct)
                    p_j_map["HSR"].append(val_pct)
                if ref_j.get("SPRINT", 0.0) > 0:
                    val_pct = float(r_ent["SPRINT_TOT"]) / float(ref_j["SPRINT"]) * 100.0
                    l_spr.append(val_pct)
                    p_j_map["SPRINT"].append(val_pct)
                if ref_j.get("ACC_DCC", 0.0) > 0:
                    val_pct = float(r_ent["ACC_DCC_TOT"]) / float(ref_j["ACC_DCC"]) * 100.0
                    l_mec.append(val_pct)
                    p_j_map["ACC_DCC"].append(val_pct)

            td_p90 = float(np.mean(l_td)) if l_td else np.nan
            hsr_p90 = float(np.mean(l_hsr)) if l_hsr else np.nan
            spr_p90 = float(np.mean(l_spr)) if l_spr else np.nan
            mec_p90 = float(np.mean(l_mec)) if l_mec else np.nan

        vals_disp = disp_por_semana.get(lunes_str, [])
        disp_sem = float(np.mean(vals_disp)) if vals_disp else np.nan

        filas_sem.append({
            "Orden": idx_s,
            "Microciclo": f"Microciclo {idx_s}",
            "Semana": semana_lbl,
            "Lunes": lunes_str,
            "sRPE": srpe_med,
            "TD": td_med,
            "HSR": hsr_med,
            "Sprint": spr_med,
            "ACC+DCC": mec_med,
            "TD_pct90": td_p90,
            "HSR_pct90": hsr_p90,
            "Sprint_pct90": spr_p90,
            "ACC_DCC_pct90": mec_p90,
            "Disponibilidad": disp_sem,
        })

    df_semanas = pd.DataFrame(filas_sem)
    if df_semanas.empty:
        return vacio

    srpe_valid = df_semanas["sRPE"].dropna()
    hsr_valid = df_semanas["HSR_pct90"].dropna()
    disp_valid = df_semanas["Disponibilidad"].dropna()

    kpis = {
        "semanas_con_datos": int(len(df_semanas)),
        "srpe_semanal_medio": float(srpe_valid.mean()) if not srpe_valid.empty else 0.0,
        "pct_hsr_90_medio": float(hsr_valid.mean()) if not hsr_valid.empty else None,
        "disponibilidad_media": float(disp_valid.mean()) if not disp_valid.empty else None,
    }

    # Acumulado por jugador
    df_real_gps = df_base[(df_base["ES_GPS_REAL"]) & (df_base["VMAX_VAL"] > 0)].copy()
    vmax_hist_map = df_real_gps.groupby("JUG_CLEAN")["VMAX_VAL"].max().to_dict() if not df_real_gps.empty else {}

    jugadores_meta = {}
    for p in (plantilla or []):
        nom = p.get("JUGADOR", "")
        jc = limpiar_nombre(nom)
        if jc:
            jugadores_meta[jc] = {"JUGADOR": nom, "POS": str(p.get("POS", "DEF") or "DEF").upper()}
    for _, r_j in df_act[["JUG_CLEAN", "JUGADOR_NOM", "POS_CLEAN"]].drop_duplicates("JUG_CLEAN").iterrows():
        jc = r_j["JUG_CLEAN"]
        if jc and jc not in jugadores_meta:
            jugadores_meta[jc] = {"JUGADOR": r_j["JUGADOR_NOM"], "POS": r_j["POS_CLEAN"]}

    filas_jug = []
    for jc, meta in sorted(jugadores_meta.items(), key=lambda x: str(x[1]["JUGADOR"]).lower()):
        pos_j = meta["POS"]
        df_j = df_act[df_act["JUG_CLEAN"] == jc]

        df_j_ses = df_j[(df_j["CARGA_VAL"] > 0) | (df_j["TD_TOT"] > 0)]
        n_ses = int(df_j_ses["FECHA_STR"].nunique()) if not df_j_ses.empty else 0

        d_reg = disp_jug_reg.get(jc)
        disp_j = (float(d_reg[0]) / float(d_reg[1]) * 100.0) if (d_reg and d_reg[1] > 0) else np.nan

        srpe_w_j = df_j.groupby("LUNES_STR")["CARGA_VAL"].sum()
        srpe_w_pos = srpe_w_j[srpe_w_j > 0]
        media_srpe_j = float(srpe_w_pos.mean()) if not srpe_w_pos.empty else np.nan

        p_j_map = pct_jug_semanales.get(jc, {})
        if pos_j == "POR":
            pct_td_j = pct_hsr_j = pct_spr_j = pct_mec_j = np.nan
        else:
            pct_td_j = float(np.mean(p_j_map["TD"])) if p_j_map.get("TD") else np.nan
            pct_hsr_j = float(np.mean(p_j_map["HSR"])) if p_j_map.get("HSR") else np.nan
            pct_spr_j = float(np.mean(p_j_map["SPRINT"])) if p_j_map.get("SPRINT") else np.nan
            pct_mec_j = float(np.mean(p_j_map["ACC_DCC"])) if p_j_map.get("ACC_DCC") else np.nan

        v_hist = float(vmax_hist_map.get(jc, 0.0))
        if v_hist > 20.0 and not df_real_gps.empty:
            df_j_vmax = df_real_gps[(df_real_gps["JUG_CLEAN"] == jc) & (df_real_gps["VMAX_VAL"] >= 0.90 * v_hist)]
            exp_vmax = int(df_j_vmax["FECHA_STR"].nunique()) if not df_j_vmax.empty else 0
        else:
            exp_vmax = 0

        filas_jug.append({
            "JUGADOR": meta["JUGADOR"],
            "POS": pos_j,
            "Sesiones": n_ses,
            "Disponibilidad (%)": disp_j,
            "Media Sem. sRPE": media_srpe_j,
            "Sem. % TD": pct_td_j,
            "Sem. % HSR": pct_hsr_j,
            "Sem. % Sprint": pct_spr_j,
            "Sem. % ACC+DCC": pct_mec_j,
            "Exp. >90% VMax": exp_vmax,
        })

    df_jugadores = pd.DataFrame(filas_jug, columns=cols_jug)
    return {
        "tiene_datos": True,
        "df_semanas": df_semanas,
        "df_jugadores": df_jugadores,
        "kpis": kpis,
        "tiene_referencias_90": tiene_refs,
        "minutos_ref_partido": min_ref_int,
    }


def analizar_ondulacion_md_temporada(df_master, plantilla, baremos_xmd=None, config_mapeo=None):
    """
    Calcula la distribución por Match Day (absoluta y % Partido 90') y genera 4 insights
    automáticos en lenguaje de vestuario sobre picos, descarga pre-partido, baremos y dispersión.
    """
    min_ref_int = obtener_minutos_ref_partido(config_mapeo)
    baremos = _sanitizar_baremos_dict(baremos_xmd) if baremos_xmd is not None else obtener_baremos_xmd(config_mapeo)
    vacio = {
        "tiene_datos": False,
        "df_md": pd.DataFrame(),
        "mds_disponibles": [],
        "baremos": baremos,
        "tiene_referencias_90": False,
        "minutos_ref_partido": min_ref_int,
        "insights": [],
    }

    df_base = _preparar_df_temporada_base(df_master, plantilla=plantilla)
    if df_base.empty or "MD" not in df_base.columns:
        return vacio

    estados_md = {"Disponible", "Recuperación Post-Partido"}
    mask_estado = df_base["ESTADO"].astype(str).isin(estados_md) if "ESTADO" in df_base.columns else True
    df_md = df_base[(~df_base["ES_PARTIDO"]) & mask_estado & (df_base["POS_CLEAN"] != "POR")].copy()
    if df_md.empty:
        return vacio

    df_md["MD_LABEL"] = df_md["MD"].map(_normalizar_md_ondulacion)
    df_md["MD_BAREMO"] = df_md["MD_LABEL"].map(normalizar_md_baremo)
    df_md = df_md[(df_md["CARGA_VAL"] > 0) | (df_md["TD_TOT"] > 0)].copy()
    if df_md.empty:
        return vacio

    df_md["sRPE"] = df_md["CARGA_VAL"]
    df_md["TD"] = df_md["TD_TOT"]
    df_md["HSR"] = df_md["HSR_TOT"]
    df_md["Sprint"] = df_md["SPRINT_TOT"]
    df_md["ACC+DCC"] = df_md["ACC_DCC_TOT"]

    refs_90 = calcular_referencias_partido_90(df_master, plantilla=plantilla, config_mapeo=config_mapeo)
    tiene_refs = bool(refs_90.get("tiene_referencias"))

    td_p90_list, hsr_p90_list, spr_p90_list, mec_p90_list = [], [], [], []
    for _, row in df_md.iterrows():
        if not tiene_refs or row["TD_TOT"] <= 0:
            td_p90_list.append(np.nan)
            hsr_p90_list.append(np.nan)
            spr_p90_list.append(np.nan)
            mec_p90_list.append(np.nan)
            continue
        ref_j = obtener_ref_partido_jugador_90(refs_90, row["JUG_CLEAN"], pos=row["POS_CLEAN"])
        td_p90_list.append((row["TD_TOT"] / ref_j["TD"] * 100.0) if ref_j.get("TD", 0.0) > 0 else np.nan)
        hsr_p90_list.append((row["HSR_TOT"] / ref_j["HSR"] * 100.0) if ref_j.get("HSR", 0.0) > 0 else np.nan)
        spr_p90_list.append((row["SPRINT_TOT"] / ref_j["SPRINT"] * 100.0) if ref_j.get("SPRINT", 0.0) > 0 else np.nan)
        mec_p90_list.append((row["ACC_DCC_TOT"] / ref_j["ACC_DCC"] * 100.0) if ref_j.get("ACC_DCC", 0.0) > 0 else np.nan)

    df_md["TD_pct90"] = td_p90_list
    df_md["HSR_pct90"] = hsr_p90_list
    df_md["Sprint_pct90"] = spr_p90_list
    df_md["ACC_DCC_pct90"] = mec_p90_list

    mds_disponibles = [m for m in ORDEN_MD_ONDULACION if m in set(df_md["MD_LABEL"].unique())]

    def _mediana_md(md_lbl, col):
        sub = df_md[(df_md["MD_LABEL"] == md_lbl) & (df_md[col].notna()) & (df_md[col] > 0)][col]
        return float(sub.median()) if not sub.empty else None

    # Insight 1: Identidad de picos (MD-4 neuromuscular / MD-3 extensivo)
    mds_carga = [m for m in mds_disponibles if m in ("MD-5", "MD-4", "MD-3", "MD-2", "MD-1", "TD", "MD+1C")]
    med_mec = {m: _mediana_md(m, "ACC+DCC") for m in mds_carga}
    med_mec = {k: v for k, v in med_mec.items() if v is not None}
    med_hsr = {m: _mediana_md(m, "HSR") for m in mds_carga}
    med_hsr = {k: v for k, v in med_hsr.items() if v is not None}
    med_td = {m: _mediana_md(m, "TD") for m in mds_carga}
    med_td = {k: v for k, v in med_td.items() if v is not None}

    pico_mec = max(med_mec, key=med_mec.get) if med_mec else None
    pico_ext_dict = med_hsr if med_hsr else med_td
    pico_ext_lbl = "HSR" if med_hsr else "TD"
    pico_ext = max(pico_ext_dict, key=pico_ext_dict.get) if pico_ext_dict else None

    if pico_mec is None or pico_ext is None:
        ins_picos = {
            "titulo": "Identidad de picos (MD-4 / MD-3)",
            "estado": "info",
            "icono": "bolt",
            "resumen": "Faltan registros GPS para evaluar los picos semanales.",
            "detalle": "Necesitas sesiones con datos de aceleraciones y alta velocidad en varios días del microciclo para comprobar si MD-4 concentra la tensión y MD-3 el trabajo extensivo.",
        }
    elif "MD-4" not in med_mec or "MD-3" not in pico_ext_dict:
        ins_picos = {
            "titulo": "Identidad de picos (MD-4 / MD-3)",
            "estado": "info",
            "icono": "bolt",
            "resumen": f"Pico mecánico actual en {pico_mec} y extensivo ({pico_ext_lbl}) en {pico_ext}.",
            "detalle": "No hay suficientes sesiones registradas tanto en MD-4 como en MD-3 para validar el contraste completo entre día de tensión y día extensivo.",
        }
    elif pico_mec == "MD-4" and pico_ext == "MD-3":
        ins_picos = {
            "titulo": "Identidad de picos (MD-4 / MD-3)",
            "estado": "ok",
            "icono": "check_circle",
            "resumen": "Ondulación clásica bien marcada: tensión en MD-4 y espacio amplio en MD-3.",
            "detalle": f"MD-4 lidera las acciones de freno y arranque ({med_mec['MD-4']:.0f} ACC+DCC) y MD-3 concentra el máximo estímulo extensivo ({pico_ext_dict['MD-3']:.0f} {'m' if pico_ext_lbl == 'HSR' else 'km'}).",
        }
    else:
        partes = []
        if pico_mec != "MD-4":
            partes.append(f"el pico neuromuscular (ACC+DCC) aparece en {pico_mec} ({med_mec[pico_mec]:.0f}) antes que en MD-4 ({med_mec['MD-4']:.0f})")
        if pico_ext != "MD-3":
            partes.append(f"el pico extensivo ({pico_ext_lbl}) se da en {pico_ext} ({pico_ext_dict[pico_ext]:.0f}) en lugar de MD-3 ({pico_ext_dict['MD-3']:.0f})")
        ins_picos = {
            "titulo": "Identidad de picos (MD-4 / MD-3)",
            "estado": "warn",
            "icono": "warning",
            "resumen": "Los días pico no coinciden del todo con el patrón MD-4 / MD-3.",
            "detalle": "En tus datos reales, " + " y ".join(partes) + ". Revisa si las tareas de espacios reducidos y amplios están intercambiadas o solapadas.",
        }

    # Insight 2: Descarga pre-partido (Tapering)
    med_srpe = {m: _mediana_md(m, "sRPE") for m in mds_disponibles}
    med_srpe = {k: v for k, v in med_srpe.items() if v is not None}
    dias_pico_cand = {k: v for k, v in med_srpe.items() if k not in ("MD-2", "MD-1", "MD+1")}
    if not dias_pico_cand:
        dias_pico_cand = med_srpe

    if not dias_pico_cand or ("MD-1" not in med_srpe and "MD-2" not in med_srpe):
        ins_taper = {
            "titulo": "Descarga pre-partido (Tapering)",
            "estado": "info",
            "icono": "route",
            "resumen": "Sin datos suficientes en MD-2 / MD-1 para medir la descarga.",
            "detalle": "Registra al menos un día pico de carga y sesiones en MD-2 o MD-1 para cuantificar el porcentaje de bajada antes del partido.",
        }
    else:
        dia_pico_srpe = max(dias_pico_cand, key=dias_pico_cand.get)
        val_pico_srpe = dias_pico_cand[dia_pico_srpe]
        if val_pico_srpe <= 0.0:
            ins_taper = {
                "titulo": "Descarga pre-partido (Tapering)",
                "estado": "info",
                "icono": "route",
                "resumen": "Carga pico igual a 0; no se puede calcular el tapering.",
                "detalle": "Revisa los valores de RPE y duración en las sesiones de carga de la semana.",
            }
        else:
            bajada_md2 = ((val_pico_srpe - med_srpe["MD-2"]) / val_pico_srpe * 100.0) if "MD-2" in med_srpe else None
            bajada_md1 = ((val_pico_srpe - med_srpe["MD-1"]) / val_pico_srpe * 100.0) if "MD-1" in med_srpe else None
            ref_bajada = bajada_md1 if bajada_md1 is not None else bajada_md2
            txt_partes = []
            if bajada_md2 is not None:
                txt_partes.append(f"MD-2 baja un {bajada_md2:.0f}%")
            if bajada_md1 is not None:
                txt_partes.append(f"MD-1 baja un {bajada_md1:.0f}%")
            resumen_tap = " y ".join(txt_partes) + f" respecto a {dia_pico_srpe} ({val_pico_srpe:.0f} UA)."

            if ref_bajada < 25.0:
                est_tap, ico_tap = "warn", "warning"
                eval_tap = "Descarga escasa: el equipo llega con demasiada carga acumulada al final de semana."
            elif ref_bajada > 75.0:
                est_tap, ico_tap = "warn", "warning"
                eval_tap = "Descarga muy pronunciada: vigila no perder chispa ni ritmo competitivo antes del partido."
            else:
                est_tap, ico_tap = "ok", "check_circle"
                eval_tap = "Descarga adecuada para llegar fresco al partido manteniendo activación."

            ins_taper = {
                "titulo": "Descarga pre-partido (Tapering)",
                "estado": est_tap,
                "icono": ico_tap,
                "resumen": eval_tap,
                "detalle": resumen_tap,
            }

    # Insight 3: Cumplimiento de objetivos (% vs partido) frente a baremos Fase 9
    if not tiene_refs or df_md["HSR_pct90"].dropna().empty:
        ins_baremo = {
            "titulo": "Cumplimiento de baremos (% vs partido)",
            "estado": "info",
            "icono": "flag",
            "resumen": "Sin referencias de partido o GPS suficiente para comparar contra baremos.",
            "detalle": "Cuando haya partidos con GPS real y entrenamientos etiquetados por MD, se comparará cada día frente a tus horquillas configuradas.",
        }
    else:
        col_pct_map = {"TD": "TD_pct90", "HSR": "HSR_pct90", "Sprint": "Sprint_pct90", "ACC+DCC": "ACC_DCC_pct90"}
        key_baremo_map = {"TD": "TD", "HSR": "HSR", "Sprint": "SPRINT", "ACC+DCC": "ACC_DCC"}
        cortos, pasados, ok_mds = [], [], []
        for md_lbl in mds_disponibles:
            md_bar = normalizar_md_baremo(md_lbl)
            rng_dict = baremos.get(md_bar, {})
            desv_bajo, desv_alto = [], []
            n_eval_m = 0
            for m_lbl, col_pct in col_pct_map.items():
                med_val = _mediana_md(md_lbl, col_pct)
                if med_val is None:
                    continue
                lo, hi = rng_dict.get(key_baremo_map[m_lbl], [0, 100])
                n_eval_m += 1
                if med_val < float(lo):
                    desv_bajo.append(f"{m_lbl} {med_val:.0f}% (<{lo}%)")
                elif med_val > float(hi):
                    desv_alto.append(f"{m_lbl} {med_val:.0f}% (>{hi}%)")
            if n_eval_m > 0:
                if desv_bajo:
                    cortos.append(f"{md_lbl} ({', '.join(desv_bajo[:2])})")
                if desv_alto:
                    pasados.append(f"{md_lbl} ({', '.join(desv_alto[:2])})")
                if not desv_bajo and not desv_alto:
                    ok_mds.append(md_lbl)

        if not cortos and not pasados:
            ins_baremo = {
                "titulo": "Cumplimiento de baremos (% vs partido)",
                "estado": "ok",
                "icono": "verified",
                "resumen": "Todas las medianas por Match Day encajan en los baremos configurados.",
                "detalle": f"Días validados dentro de rango objetivo: {', '.join(ok_mds)}." if ok_mds else "Cumplimiento estable en los días registrados.",
            }
        else:
            trozos = []
            if cortos:
                trozos.append("Por debajo: " + "; ".join(cortos[:3]))
            if pasados:
                trozos.append("Por encima: " + "; ".join(pasados[:3]))
            ins_baremo = {
                "titulo": "Cumplimiento de baremos (% vs partido)",
                "estado": "warn" if len(cortos) + len(pasados) <= 2 else "alert",
                "icono": "flag",
                "resumen": "Algunos Match Days se desvían del % vs partido objetivo.",
                "detalle": " | ".join(trozos) + ".",
            }

    # Insight 4: Variabilidad interna (IQR en sRPE)
    iqr_por_md = {}
    for md_lbl in mds_disponibles:
        sub_s = df_md[(df_md["MD_LABEL"] == md_lbl) & (df_md["sRPE"] > 0)]["sRPE"]
        if len(sub_s) >= 3:
            q25, q50, q75 = np.percentile(sub_s, [25, 50, 75])
            iqr_por_md[md_lbl] = {"iqr": float(q75 - q25), "q25": float(q25), "q50": float(q50), "q75": float(q75)}

    if not iqr_por_md:
        ins_var = {
            "titulo": "Variabilidad interna de la plantilla",
            "estado": "info",
            "icono": "groups",
            "resumen": "Se necesitan al menos 3 registros por MD para medir la dispersión.",
            "detalle": "Cuando acumules varias sesiones con carga interna, verás qué día genera mayor diferencia de estímulo entre jugadores.",
        }
    else:
        md_top_iqr = max(iqr_por_md, key=lambda k: iqr_por_md[k]["iqr"])
        info_iqr = iqr_por_md[md_top_iqr]
        ratio_iqr = (info_iqr["iqr"] / info_iqr["q50"] * 100.0) if info_iqr["q50"] > 0 else 0.0
        ins_var = {
            "titulo": "Variabilidad interna de la plantilla",
            "estado": "warn" if ratio_iqr >= 45.0 else "ok",
            "icono": "groups",
            "resumen": f"{md_top_iqr} presenta la mayor dispersión interna (rango central de {info_iqr['iqr']:.0f} UA).",
            "detalle": f"La mitad central de los jugadores se mueve entre {info_iqr['q25']:.0f} y {info_iqr['q75']:.0f} UA (mediana {info_iqr['q50']:.0f} UA). Vigila si hay brecha entre titulares y suplentes o roles en tareas.",
        }

    return {
        "tiene_datos": True,
        "df_md": df_md,
        "mds_disponibles": mds_disponibles,
        "baremos": baremos,
        "tiene_referencias_90": tiene_refs,
        "minutos_ref_partido": min_ref_int,
        "insights": [ins_picos, ins_taper, ins_baremo, ins_var],
    }


def calcular_cruce_antropometria_vmax(antropometria, df_master, plantilla):
    """
    Cruza controles antropométricos (inicial vs más reciente) con el pico real de VMax
    (excluyendo GPS_VIRTUAL == True y porteros) para graficar por cuadrantes sin líneas cruzadas
    y detectar cambios relevantes según los umbrales de Fase 5.
    """
    vacio = {
        "tiene_datos": False,
        "df_peso": pd.DataFrame(),
        "df_pliegues": pd.DataFrame(),
        "df_tabla": pd.DataFrame(),
    }
    if not antropometria or df_master is None or df_master.empty:
        return vacio

    df_gps = df_master.copy()
    if "GPS_VIRTUAL" in df_gps.columns:
        df_gps = df_gps[~df_gps["GPS_VIRTUAL"].map(lambda x: safe_bool(x, False))].copy()
    if df_gps.empty:
        return vacio

    vmax_s = _num_series(df_gps, "VMAX")
    if "V_Max" in df_gps.columns:
        vmax_s = vmax_s.where(vmax_s > 0, _num_series(df_gps, "V_Max"))
    df_gps["VMAX_VAL"] = vmax_s
    df_gps["FECHA_DT"] = pd.to_datetime(df_gps["FECHA"], errors="coerce")
    df_gps["JUG_CLEAN"] = df_gps["JUGADOR"].map(limpiar_nombre)
    df_gps = df_gps[(df_gps["FECHA_DT"].notna()) & (df_gps["VMAX_VAL"] > 22.0)].copy()
    if df_gps.empty:
        return vacio

    dict_alt_m = {limpiar_nombre(p.get("JUGADOR", "")): (safe_float(p.get("altura", 178)) or 178.0) / 100.0 for p in (plantilla or [])}
    dict_pos_p = {limpiar_nombre(p.get("JUGADOR", "")): str(p.get("POS", "DEF") or "DEF").upper() for p in (plantilla or [])}
    dict_nom_p = {limpiar_nombre(p.get("JUGADOR", "")): p.get("JUGADOR", "") for p in (plantilla or [])}

    registros = []
    for a in antropometria:
        j_raw = a.get("jugador", "")
        jc = limpiar_nombre(j_raw)
        if not jc or dict_pos_p.get(jc) == "POR":
            continue
        f_dt = pd.to_datetime(a.get("fecha"), errors="coerce")
        peso_v = safe_float(a.get("Peso", 0))
        if pd.isna(f_dt) or peso_v <= 0.0:
            continue

        sum_p = (
            safe_float(a.get("P_Tricipital"))
            + safe_float(a.get("P_Subescapular"))
            + safe_float(a.get("P_Suprailiaco"))
            + safe_float(a.get("P_Abdominal"))
        )
        alt_m = dict_alt_m.get(jc, 1.78)
        if sum_p > 0.0:
            sum_p_val = round(sum_p, 1)
            pct_graso = round((sum_p * 0.153) + 5.783, 2)
            kg_magros = round(peso_v * (1.0 - (pct_graso / 100.0)), 2)
            ffmi_v = round(kg_magros / (alt_m ** 2), 2) if alt_m > 0.0 else np.nan
        else:
            sum_p_val = pct_graso = kg_magros = ffmi_v = np.nan

        sub_g = df_gps[
            (df_gps["JUG_CLEAN"] == jc)
            & (df_gps["FECHA_DT"] >= f_dt - pd.Timedelta(days=15))
            & (df_gps["FECHA_DT"] <= f_dt + pd.Timedelta(days=21))
        ]
        if sub_g.empty:
            sub_g = df_gps[
                (df_gps["JUG_CLEAN"] == jc)
                & (df_gps["FECHA_DT"].dt.to_period("M") == f_dt.to_period("M"))
            ]
        if sub_g.empty:
            continue

        registros.append({
            "JUG_CLEAN": jc,
            "JUGADOR": dict_nom_p.get(jc, j_raw),
            "POS": dict_pos_p.get(jc, "DEF"),
            "FECHA": f_dt.strftime("%Y-%m-%d"),
            "FECHA_DT": f_dt,
            "Peso": round(peso_v, 1),
            "Suma_Pliegues": sum_p_val,
            "% Graso": pct_graso,
            "Kg Magros": kg_magros,
            "FFMI": ffmi_v,
            "VMax": round(float(sub_g["VMAX_VAL"].max()), 2),
        })

    if not registros:
        return vacio

    df_cruce = pd.DataFrame(registros).sort_values(["JUG_CLEAN", "FECHA_DT"]).reset_index(drop=True)

    def _clasificar_cambio(d_vmax, d_vmax_pct, d_peso, d_pliegues, d_magro, d_ffmi, d_grasa):
        caida_vmax = (d_vmax <= -1.2) or (d_vmax_pct <= -3.5)
        mejora_vmax = (d_vmax >= 0.5) or (d_vmax_pct >= 1.5)
        sube_peso = d_peso >= 1.0
        suben_pliegues = pd.notna(d_pliegues) and d_pliegues >= 4.0

        if caida_vmax and sube_peso and pd.notna(d_magro) and d_magro >= 0.8 and (pd.isna(d_grasa) or d_grasa < 0.8):
            return "Riesgo", "Posible hipertrofia no funcional (+Peso/+Masa magra y caída VMax)"
        if caida_vmax and ((pd.notna(d_grasa) and d_grasa >= 0.6 and d_peso >= 0.5) or suben_pliegues):
            return "Riesgo", "Posible pérdida de velocidad al ganar peso/pliegues"
        if caida_vmax and d_peso >= 1.5 and pd.isna(d_magro):
            return "Riesgo", "Caída relevante de VMax con aumento de peso (sin pliegues)"
        if mejora_vmax and pd.notna(d_ffmi) and d_ffmi >= 0.1:
            return "Óptimo", "Mejora funcional: potenciación neuromuscular (+FFMI y +VMax)"
        if mejora_vmax and ((pd.notna(d_grasa) and d_grasa <= -0.3) or (pd.notna(d_pliegues) and d_pliegues <= -2.0) or d_peso <= -0.5):
            return "Óptimo", "Mejora funcional: mejor relación potencia/peso (+VMax)"
        if mejora_vmax:
            return "Óptimo", "Mejora funcional destacada de VMax"
        if caida_vmax:
            return "Atención", "Caída relevante de VMax sin lastre corporal (vigilar fatiga)"
        return "Estable", "Estable / equilibrio biodinámico"

    filas_peso, filas_pliegues, filas_tabla = [], [], []
    for _, df_j in df_cruce.groupby("JUG_CLEAN"):
        if len(df_j) < 2:
            continue
        ini_w, fin_w = df_j.iloc[0], df_j.iloc[-1]
        d_peso = round(float(fin_w["Peso"] - ini_w["Peso"]), 2)
        d_vmax_w = round(float(fin_w["VMax"] - ini_w["VMax"]), 2)
        d_vmax_w_pct = (d_vmax_w / float(ini_w["VMax"])) * 100.0 if ini_w["VMax"] > 0 else 0.0

        df_j_pl = df_j[df_j["Suma_Pliegues"].notna()].copy()
        if len(df_j_pl) >= 2:
            ini_p, fin_p = df_j_pl.iloc[0], df_j_pl.iloc[-1]
            d_pliegues = round(float(fin_p["Suma_Pliegues"] - ini_p["Suma_Pliegues"]), 1)
            d_grasa = round(float(fin_p["% Graso"] - ini_p["% Graso"]), 2)
            d_magro = round(float(fin_p["Kg Magros"] - ini_p["Kg Magros"]), 2)
            d_ffmi = round(float(fin_p["FFMI"] - ini_p["FFMI"]), 2) if pd.notna(fin_p["FFMI"]) and pd.notna(ini_p["FFMI"]) else np.nan
            d_vmax_pl = round(float(fin_p["VMax"] - ini_p["VMax"]), 2)
            d_vmax_pl_pct = (d_vmax_pl / float(ini_p["VMax"])) * 100.0 if ini_p["VMax"] > 0 else 0.0
            d_peso_pl = round(float(fin_p["Peso"] - ini_p["Peso"]), 2)

            est_pl, diag_pl = _clasificar_cambio(d_vmax_pl, d_vmax_pl_pct, d_peso_pl, d_pliegues, d_magro, d_ffmi, d_grasa)
            filas_pliegues.append({
                "JUGADOR": fin_p["JUGADOR"],
                "POS": fin_p["POS"],
                "Controles": int(len(df_j_pl)),
                "Fecha Ini": ini_p["FECHA"],
                "Fecha Fin": fin_p["FECHA"],
                "Pliegues Ini": ini_p["Suma_Pliegues"],
                "Pliegues Fin": fin_p["Suma_Pliegues"],
                "Δ 4 Pliegues (mm)": d_pliegues,
                "Δ % Graso": d_grasa,
                "Δ Kg Magros": d_magro,
                "Δ FFMI": d_ffmi,
                "VMax Ini": ini_p["VMax"],
                "VMax Fin": fin_p["VMax"],
                "Δ VMax (km/h)": d_vmax_pl,
                "Δ VMax (%)": round(d_vmax_pl_pct, 2),
                "Estado": est_pl,
                "Diagnóstico": diag_pl,
                "Relevante": est_pl != "Estable",
            })
        else:
            d_pliegues = d_grasa = d_magro = d_ffmi = np.nan

        est_w, diag_w = _clasificar_cambio(d_vmax_w, d_vmax_w_pct, d_peso, d_pliegues, d_magro, d_ffmi, d_grasa)
        filas_peso.append({
            "JUGADOR": fin_w["JUGADOR"],
            "POS": fin_w["POS"],
            "Controles": int(len(df_j)),
            "Fecha Ini": ini_w["FECHA"],
            "Fecha Fin": fin_w["FECHA"],
            "Peso Ini": ini_w["Peso"],
            "Peso Fin": fin_w["Peso"],
            "Δ Peso (kg)": d_peso,
            "VMax Ini": ini_w["VMax"],
            "VMax Fin": fin_w["VMax"],
            "Δ VMax (km/h)": d_vmax_w,
            "Δ VMax (%)": round(d_vmax_w_pct, 2),
            "Estado": est_w,
            "Diagnóstico": diag_w,
            "Relevante": est_w != "Estable",
        })

        filas_tabla.append({
            "JUGADOR": fin_w["JUGADOR"],
            "POS": fin_w["POS"],
            "Controles": int(len(df_j)),
            "Periodo": f"{ini_w['FECHA']} → {fin_w['FECHA']}",
            "Δ Peso (kg)": d_peso,
            "Δ 4 Pliegues (mm)": d_pliegues,
            "Δ % Graso": d_grasa,
            "Δ Kg Magros": d_magro,
            "VMax Actual": fin_w["VMax"],
            "Δ VMax (km/h)": d_vmax_w,
            "Estado": est_w,
            "Diagnóstico": diag_w,
            "Relevante": est_w != "Estable",
        })

    df_peso = pd.DataFrame(filas_peso).sort_values("Δ VMax (km/h)", ascending=True).reset_index(drop=True) if filas_peso else pd.DataFrame()
    df_pliegues = pd.DataFrame(filas_pliegues).sort_values("Δ VMax (km/h)", ascending=True).reset_index(drop=True) if filas_pliegues else pd.DataFrame()
    df_tabla = pd.DataFrame(filas_tabla).sort_values("Δ VMax (km/h)", ascending=True).reset_index(drop=True) if filas_tabla else pd.DataFrame()

    return {
        "tiene_datos": not df_tabla.empty,
        "df_peso": df_peso,
        "df_pliegues": df_pliegues,
        "df_tabla": df_tabla,
    }


def obtener_perfil_simulador_md(md_perfil, df_hist_real, refs_90, baremos_xmd=None, config_mapeo=None):
    """
    Devuelve los controles iniciales de Minutos, RPE y % Partido 90' (HSR, Sprint, ACC+DCC)
    para el perfil rápido de sesión elegido, usando el historial real del equipo o los baremos Fase 9.
    """
    defaults_md = {
        "MD-4": {"minutos": 70, "rpe": 7.0},
        "MD-3": {"minutos": 75, "rpe": 7.5},
        "MD-2": {"minutos": 55, "rpe": 5.0},
        "MD-1": {"minutos": 45, "rpe": 4.0},
        "MD+1C": {"minutos": 60, "rpe": 6.5},
        "Personalizado": {"minutos": 65, "rpe": 6.0},
    }
    perfil = str(md_perfil or "MD-4").strip()
    if perfil not in defaults_md:
        perfil = "Personalizado"

    baremos = _sanitizar_baremos_dict(baremos_xmd) if baremos_xmd is not None else obtener_baremos_xmd(config_mapeo)
    md_bar_key = normalizar_md_baremo("MD-5" if perfil == "Personalizado" else perfil)
    bar_md = baremos.get(md_bar_key, DEFAULT_BAREMOS_XMD["MD-4"])

    def _mid_baremo(k_m):
        rng = bar_md.get(k_m, [20, 40])
        return int(max(0, min(150, round((safe_float(rng[0]) + safe_float(rng[1])) / 10.0) * 5)))

    min_def = defaults_md[perfil]["minutos"]
    rpe_def = defaults_md[perfil]["rpe"]
    pct_hsr_def = _mid_baremo("HSR")
    pct_spr_def = _mid_baremo("SPRINT")
    pct_mec_def = _mid_baremo("ACC_DCC")

    if perfil == "Personalizado" or df_hist_real is None or df_hist_real.empty:
        return {
            "md": perfil,
            "minutos": int(min_def),
            "rpe": float(rpe_def),
            "pct_hsr": int(pct_hsr_def),
            "pct_sprint": int(pct_spr_def),
            "pct_acc_dcc": int(pct_mec_def),
            "origen": "baremos",
            "n_sesiones": 0,
        }

    df = _preparar_df_temporada_base(df_hist_real)
    if df.empty or "MD" not in df.columns:
        return {
            "md": perfil,
            "minutos": int(min_def),
            "rpe": float(rpe_def),
            "pct_hsr": int(pct_hsr_def),
            "pct_sprint": int(pct_spr_def),
            "pct_acc_dcc": int(pct_mec_def),
            "origen": "baremos",
            "n_sesiones": 0,
        }

    df["MD_NORM"] = df["MD"].map(_normalizar_md_ondulacion)
    df_md = df[(~df["ES_PARTIDO"]) & (df["ES_ACTIVO"]) & (df["POS_CLEAN"] != "POR") & (df["MD_NORM"] == perfil)].copy()
    if "GPS_VIRTUAL" in df_md.columns:
        df_md = df_md[df_md["ES_GPS_REAL"]].copy()

    df_md_valid = df_md[(df_md["MIN_EF"] > 0) | (df_md["CARGA_VAL"] > 0)].copy()
    if df_md_valid.empty:
        return {
            "md": perfil,
            "minutos": int(min_def),
            "rpe": float(rpe_def),
            "pct_hsr": int(pct_hsr_def),
            "pct_sprint": int(pct_spr_def),
            "pct_acc_dcc": int(pct_mec_def),
            "origen": "baremos",
            "n_sesiones": 0,
        }

    n_ses = int(df_md_valid["FECHA_STR"].nunique())
    mins_s = df_md_valid[df_md_valid["MIN_EF"] > 0]["MIN_EF"]
    min_val = int(max(10, min(120, round(float(mins_s.mean()) / 5.0) * 5))) if not mins_s.empty else min_def

    rpe_s = _num_series(df_md_valid, "RPE")
    rpe_pos = rpe_s[rpe_s > 0]
    rpe_val = float(max(1.0, min(10.0, round(float(rpe_pos.mean()) * 2.0) / 2.0))) if not rpe_pos.empty else rpe_def

    pct_hsr, pct_spr, pct_mec = pct_hsr_def, pct_spr_def, pct_mec_def
    if refs_90 and refs_90.get("tiene_referencias"):
        l_h, l_s, l_m = [], [], []
        for _, r_h in df_md_valid[df_md_valid["TD_TOT"] > 0].iterrows():
            rj = obtener_ref_partido_jugador_90(refs_90, r_h["JUG_CLEAN"], pos=r_h["POS_CLEAN"])
            if rj.get("HSR", 0.0) > 0:
                l_h.append(r_h["HSR_TOT"] / rj["HSR"] * 100.0)
            if rj.get("SPRINT", 0.0) > 0:
                l_s.append(r_h["SPRINT_TOT"] / rj["SPRINT"] * 100.0)
            if rj.get("ACC_DCC", 0.0) > 0:
                l_m.append(r_h["ACC_DCC_TOT"] / rj["ACC_DCC"] * 100.0)
        if l_h:
            pct_hsr = int(max(0, min(150, round(float(np.mean(l_h)) / 5.0) * 5)))
        if l_s:
            pct_spr = int(max(0, min(150, round(float(np.mean(l_s)) / 5.0) * 5)))
        if l_m:
            pct_mec = int(max(0, min(150, round(float(np.mean(l_m)) / 5.0) * 5)))

    return {
        "md": perfil,
        "minutos": int(min_val),
        "rpe": float(rpe_val),
        "pct_hsr": int(pct_hsr),
        "pct_sprint": int(pct_spr),
        "pct_acc_dcc": int(pct_mec),
        "origen": "historial",
        "n_sesiones": n_ses,
    }


# ==============================================================================
# FASE 11: PERFILES INDIVIDUALES DE PLANTILLA Y EVOLUCIÓN MENSUAL DE LESIONES
# ==============================================================================


def calcular_exposicion_vmax_jugador(df_master, jugador, umbral_pct=0.90, fecha_ref=None):
    """
    Calcula la VMax histórica real (excluyendo GPS_VIRTUAL == True) de un jugador
    y los días transcurridos desde su última exposición >= umbral_pct * VMax.
    """
    vacio = {
        "tiene_gps": False,
        "vmax_hist": 0.0,
        "umbral_kmh": 0.0,
        "dias_desde_ultimo": None,
        "ultima_fecha": None,
        "exposiciones_temporada": 0,
    }
    jug_clean = limpiar_nombre(jugador)
    if not jug_clean or df_master is None or df_master.empty:
        return vacio

    fecha_ref_dt = _to_date_safe(fecha_ref)
    fecha_ref_ts = pd.Timestamp(fecha_ref_dt)

    df = df_master.copy()
    df["JUG_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    df = df[df["JUG_CLEAN"] == jug_clean].copy()
    if df.empty:
        return vacio

    df["FECHA_DT"] = pd.to_datetime(df["FECHA"], errors="coerce").dt.normalize()
    df = df[df["FECHA_DT"].notna() & (df["FECHA_DT"] <= fecha_ref_ts)].copy()
    if df.empty:
        return vacio

    if "GPS_VIRTUAL" in df.columns:
        df = df[~df["GPS_VIRTUAL"].map(lambda x: safe_bool(x, False))].copy()
    if df.empty:
        return vacio

    vmax_s = _num_series(df, "VMAX")
    if "V_Max" in df.columns:
        vmax_s = vmax_s.where(vmax_s > 0, _num_series(df, "V_Max"))
    df["VMAX_REAL"] = vmax_s
    df = df[df["VMAX_REAL"] > 0.0].copy()
    if df.empty:
        return vacio

    vmax_hist = float(df["VMAX_REAL"].max())
    umbral_kmh = vmax_hist * float(umbral_pct)
    df_exp = df[df["VMAX_REAL"] >= umbral_kmh].copy()
    if df_exp.empty:
        return {
            **vacio,
            "tiene_gps": True,
            "vmax_hist": round(vmax_hist, 1),
            "umbral_kmh": round(umbral_kmh, 1),
        }

    ult_dt = df_exp["FECHA_DT"].max().date()
    dias_desde = max((fecha_ref_dt - ult_dt).days, 0)
    return {
        "tiene_gps": True,
        "vmax_hist": round(vmax_hist, 1),
        "umbral_kmh": round(umbral_kmh, 1),
        "dias_desde_ultimo": int(dias_desde),
        "ultima_fecha": ult_dt.strftime("%Y-%m-%d"),
        "exposiciones_temporada": int(df_exp["FECHA_DT"].dt.strftime("%Y-%m-%d").nunique()),
    }


def calcular_microciclo_jugador_90(
    df_master,
    jugador,
    pos="DEF",
    plantilla=None,
    fecha_ref=None,
    baremos_xmd=None,
    config_mapeo=None,
):
    """
    Calcula el acumulado de entrenamientos del microciclo actual (lunes a domingo)
    de un jugador individual en % de partido normalizado a 90' frente a los baremos configurables.
    """
    fecha_ref_dt = _to_date_safe(fecha_ref)
    lunes_dt = fecha_ref_dt - timedelta(days=fecha_ref_dt.weekday())
    domingo_dt = lunes_dt + timedelta(days=6)
    lunes_str = lunes_dt.strftime("%Y-%m-%d")
    domingo_str = domingo_dt.strftime("%Y-%m-%d")

    min_ref_int = obtener_minutos_ref_partido(config_mapeo)
    pos_u = str(pos or "DEF").upper()
    es_portero = pos_u == "POR"
    baremos_all = _sanitizar_baremos_dict(baremos_xmd) if baremos_xmd is not None else obtener_baremos_xmd(config_mapeo)
    baremo_sem = baremos_all.get("SEMANAL", DEFAULT_BAREMOS_XMD["SEMANAL"])

    vacio = {
        "tiene_datos": False,
        "tiene_referencia": False,
        "es_portero": es_portero,
        "n_sesiones": 0,
        "lunes": lunes_str,
        "domingo": domingo_str,
        "minutos_ref_partido": min_ref_int,
        "ref_90": {"TD": 0.0, "HSR": 0.0, "SPRINT": 0.0, "ACC_DCC": 0.0, "origen": "sin_datos", "n_partidos": 0},
        "metricas": [],
    }
    jug_clean = limpiar_nombre(jugador)
    if es_portero or not jug_clean or df_master is None or df_master.empty:
        return vacio

    refs_90 = calcular_referencias_partido_90(
        df_master, plantilla=plantilla, fecha_hasta=domingo_str, config_mapeo=config_mapeo
    )
    ref_j = obtener_ref_partido_jugador_90(refs_90, jug_clean, pos=pos_u)
    tiene_ref = bool(refs_90.get("tiene_referencias") and safe_float(ref_j.get("TD", 0.0)) > 0.0)

    df = _extraer_metricas_carga_df(df_master)
    df["JUG_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    df["FECHA_STR"] = df["FECHA"].astype(str).str.slice(0, 10)
    tipo_col = df["TIPO_SESION"].astype(str) if "TIPO_SESION" in df.columns else pd.Series("", index=df.index)

    df_sem = df[
        (df["JUG_CLEAN"] == jug_clean)
        & (df["FECHA_STR"] >= lunes_str)
        & (df["FECHA_STR"] <= domingo_str)
        & (~tipo_col.str.contains("Partido", na=False))
        & (df["TD_VAL"] > 0)
    ].copy()

    if df_sem.empty:
        return {**vacio, "tiene_referencia": tiene_ref, "ref_90": ref_j}

    td_tot = float((df_sem["TD_VAL"] + _num_series(df_sem, "COMP_DIS").clip(lower=0.0)).sum())
    hsr_tot = float((df_sem["HSR_VAL"] + _num_series(df_sem, "COMP_DIS_AI").clip(lower=0.0)).sum())
    spr_tot = float((df_sem["SPRINT_VAL"] + _num_series(df_sem, "COMP_SPR").clip(lower=0.0)).sum())
    mec_tot = float(
        (
            df_sem["ACC_DCC_VAL"]
            + _num_series(df_sem, "COMP_ACC").clip(lower=0.0)
            + _num_series(df_sem, "COMP_DCC").clip(lower=0.0)
        ).sum()
    )

    valores_act = {"TD": td_tot, "HSR": hsr_tot, "SPRINT": spr_tot, "ACC_DCC": mec_tot}
    metricas_out = []
    for m_cfg in OBJETIVOS_MICROCICLO_90:
        m_key = m_cfg["key"]
        obj_rng = baremo_sem.get(m_key, [m_cfg["obj_min"], m_cfg["obj_max"]])
        val_act = float(valores_act.get(m_key, 0.0))
        val_ref = float(ref_j.get(m_key, 0.0)) if tiene_ref else 0.0
        pct_val = (val_act / val_ref * 100.0) if val_ref > 0.0 else 0.0
        dec = m_cfg["dec"]
        unidad = m_cfg["unidad"]
        metricas_out.append({
            "key": m_key,
            "titulo": m_cfg["titulo"],
            "icono": m_cfg["icono"],
            "pct": round(pct_val, 1),
            "obj_min": int(obj_rng[0]),
            "obj_max": int(obj_rng[1]),
            "valor_actual": val_act,
            "valor_ref": val_ref,
            "actual_txt": f"{val_act:.{dec}f} {unidad}",
            "ref_txt": f"{val_ref:.{dec}f} {unidad}" if val_ref > 0.0 else "S/D",
        })

    return {
        "tiene_datos": True,
        "tiene_referencia": tiene_ref,
        "es_portero": False,
        "n_sesiones": int(df_sem["FECHA_STR"].nunique()),
        "lunes": lunes_str,
        "domingo": domingo_str,
        "minutos_ref_partido": min_ref_int,
        "ref_90": ref_j,
        "metricas": metricas_out,
    }


def calcular_serie_28d_jugador(df_master, jugador, fecha_ref=None):
    """
    Construye la serie cronológica diaria de los últimos 28 días de un jugador:
    sRPE (CARGA sumada por día) y Wellness / Dolor / TQR promediados sin ceros ni contaminación.
    """
    fecha_ref_dt = _to_date_safe(fecha_ref)
    inicio_dt = fecha_ref_dt - timedelta(days=27)
    grid_fechas = pd.date_range(start=inicio_dt, end=fecha_ref_dt, freq="D")

    df_vacio = pd.DataFrame({
        "FECHA_DT": grid_fechas,
        "FECHA": grid_fechas.strftime("%Y-%m-%d"),
        "sRPE": 0.0,
        "WELLNESS": np.nan,
        "W_Dolor": np.nan,
        "TQR": np.nan,
    })
    jug_clean = limpiar_nombre(jugador)
    if not jug_clean or df_master is None or df_master.empty:
        return {"tiene_datos": False, "df_28d": df_vacio}

    df = df_master.copy()
    df["JUG_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    df["FECHA_DT"] = pd.to_datetime(df["FECHA"], errors="coerce").dt.normalize()
    df = df[
        (df["JUG_CLEAN"] == jug_clean)
        & (df["FECHA_DT"].notna())
        & (df["FECHA_DT"] >= pd.Timestamp(inicio_dt))
        & (df["FECHA_DT"] <= pd.Timestamp(fecha_ref_dt))
    ].copy()
    if df.empty:
        return {"tiene_datos": False, "df_28d": df_vacio}

    df["CARGA_NUM"] = _num_series(df, "CARGA").clip(lower=0.0)
    for col_w in ("WELLNESS", "W_Dolor", "TQR"):
        if col_w in df.columns:
            num_w = pd.to_numeric(df[col_w], errors="coerce")
            df[col_w] = num_w.where(num_w > 0.0, np.nan)
        else:
            df[col_w] = np.nan

    carga_d = df.groupby("FECHA_DT")["CARGA_NUM"].sum()
    well_d = df.groupby("FECHA_DT")[["WELLNESS", "W_Dolor", "TQR"]].mean()

    out = pd.DataFrame(index=grid_fechas)
    out["sRPE"] = carga_d.reindex(grid_fechas, fill_value=0.0).astype(float)
    for col_w in ("WELLNESS", "W_Dolor", "TQR"):
        out[col_w] = well_d[col_w].reindex(grid_fechas).astype(float)

    out = out.reset_index().rename(columns={"index": "FECHA_DT"})
    out["FECHA"] = out["FECHA_DT"].dt.strftime("%Y-%m-%d")

    tiene_datos = bool(
        (out["sRPE"] > 0.0).any()
        or out["WELLNESS"].notna().any()
        or out["W_Dolor"].notna().any()
        or out["TQR"].notna().any()
    )
    return {"tiene_datos": tiene_datos, "df_28d": out[["FECHA_DT", "FECHA", "sRPE", "WELLNESS", "W_Dolor", "TQR"]]}


def calcular_densidades_gps_vs_demarcacion(
    df_master,
    jugador,
    pos_esp="",
    pos_macro="DEF",
    plantilla=None,
    filtro_tipo="TODOS",
    filtro_md="TODOS",
):
    """
    Calcula densidades reales GPS (m/min, HSR/min, Sprint/min, ACC+DCC/min) con fallback MIN_GPS -> MIN
    excluyendo GPS_VIRTUAL == True, y las compara contra la media de la demarcación del jugador.
    """
    vacio_dens = {"m_min": 0.0, "hsr_min": 0.0, "sprint_min": 0.0, "acc_dcc_min": 0.0}
    vacio = {
        "tiene_datos_jugador": False,
        "tiene_demarcacion": False,
        "etiqueta_demarcacion": pos_esp or pos_macro or "Plantilla",
        "n_sesiones_jug": 0,
        "n_companeros": 0,
        "jugador": dict(vacio_dens),
        "demarcacion": dict(vacio_dens),
        "df_jug_filtrado": pd.DataFrame(),
    }
    jug_clean = limpiar_nombre(jugador)
    if not jug_clean or df_master is None or df_master.empty:
        return vacio

    df = _extraer_metricas_carga_df(df_master)
    df["JUG_CLEAN"] = df["JUGADOR"].map(limpiar_nombre)
    if "GPS_VIRTUAL" in df.columns:
        df = df[~df["GPS_VIRTUAL"].map(lambda x: safe_bool(x, False))].copy()

    df = df[(df["TD_VAL"] > 0.0) & (df["MIN_EF"] > 0.0)].copy()
    if df.empty:
        return vacio

    tipo_col = df["TIPO_SESION"].astype(str) if "TIPO_SESION" in df.columns else pd.Series("", index=df.index)
    if filtro_tipo == "Partido":
        df = df[tipo_col.isin(["Partido", "Partido Oficial", "Partido Amistoso"])].copy()
    elif filtro_tipo != "TODOS":
        df = df[tipo_col == str(filtro_tipo)].copy()

    if filtro_tipo == "Entrenamiento" and filtro_md != "TODOS" and "MD" in df.columns:
        df = df[df["MD"].astype(str) == str(filtro_md)].copy()

    if df.empty:
        return vacio

    df["M_MIN"] = (df["TD_VAL"] * 1000.0) / df["MIN_EF"]
    df["HSR_MIN"] = df["HSR_VAL"] / df["MIN_EF"]
    df["SPRINT_MIN"] = df["SPRINT_VAL"] / df["MIN_EF"]
    df["ACC_DCC_MIN"] = df["ACC_DCC_VAL"] / df["MIN_EF"]

    df_jug = df[df["JUG_CLEAN"] == jug_clean].copy()
    if df_jug.empty:
        return vacio

    dens_jug = {
        "m_min": round(float(df_jug["M_MIN"].mean()), 1),
        "hsr_min": round(float(df_jug["HSR_MIN"].mean()), 2),
        "sprint_min": round(float(df_jug["SPRINT_MIN"].mean()), 2),
        "acc_dcc_min": round(float(df_jug["ACC_DCC_MIN"].mean()), 2),
    }

    pos_esp_map = {}
    pos_macro_map = {}
    for p in (plantilla or []):
        jc = limpiar_nombre(p.get("JUGADOR", ""))
        if not jc:
            continue
        pos_esp_map[jc] = str(p.get("pos_1") or "").strip()
        pos_macro_map[jc] = str(p.get("POS") or "DEF").upper()

    df["POS_ESP_P"] = df["JUG_CLEAN"].map(lambda jc: pos_esp_map.get(jc, ""))
    if "POS" in df.columns:
        df["POS_MACRO_P"] = df.apply(
            lambda r: pos_macro_map.get(r["JUG_CLEAN"], str(r["POS"] or "DEF").upper()),
            axis=1,
        )
    else:
        df["POS_MACRO_P"] = df["JUG_CLEAN"].map(lambda jc: pos_macro_map.get(jc, "DEF"))

    df_otros = df[df["JUG_CLEAN"] != jug_clean].copy()
    pos_esp_clean = str(pos_esp or "").strip()
    pos_macro_u = str(pos_macro or "DEF").upper()

    df_dem = pd.DataFrame()
    etiqueta_dem = pos_esp_clean or pos_macro_u
    if pos_esp_clean:
        cand_esp = df_otros[df_otros["POS_ESP_P"] == pos_esp_clean]
        if not cand_esp.empty:
            df_dem = cand_esp
            etiqueta_dem = pos_esp_clean
    if df_dem.empty and pos_macro_u:
        cand_macro = df_otros[df_otros["POS_MACRO_P"] == pos_macro_u]
        if not cand_macro.empty:
            df_dem = cand_macro
            etiqueta_dem = f"Demarcación {pos_macro_u}"

    if df_dem.empty:
        return {
            "tiene_datos_jugador": True,
            "tiene_demarcacion": False,
            "etiqueta_demarcacion": etiqueta_dem,
            "n_sesiones_jug": int(len(df_jug)),
            "n_companeros": 0,
            "jugador": dens_jug,
            "demarcacion": dict(vacio_dens),
            "df_jug_filtrado": df_jug,
        }

    dens_dem = {
        "m_min": round(float(df_dem["M_MIN"].mean()), 1),
        "hsr_min": round(float(df_dem["HSR_MIN"].mean()), 2),
        "sprint_min": round(float(df_dem["SPRINT_MIN"].mean()), 2),
        "acc_dcc_min": round(float(df_dem["ACC_DCC_MIN"].mean()), 2),
    }

    return {
        "tiene_datos_jugador": True,
        "tiene_demarcacion": True,
        "etiqueta_demarcacion": etiqueta_dem,
        "n_sesiones_jug": int(len(df_jug)),
        "n_companeros": int(df_dem["JUG_CLEAN"].nunique()),
        "jugador": dens_jug,
        "demarcacion": dens_dem,
        "df_jug_filtrado": df_jug,
    }


def construir_evolucion_mensual_lesiones(df_les_filtrada, df_les_rango_base=None, fecha_ref=None):
    """
    Agrupa lesiones nuevas iniciadas y días totales perdidos (Burden) por Año-Mes (YYYY-MM)
    en orden cronológico estricto, rellenando con 0 los meses intermedios de la temporada.
    """
    cols = ["Anio_Mes", "Lesiones", "Burden_Dias"]
    if df_les_filtrada is None or df_les_filtrada.empty:
        return pd.DataFrame(columns=cols)

    hoy_dt = _to_date_safe(fecha_ref)
    lesiones_por_mes = {}
    burden_por_mes = {}

    for _, row in df_les_filtrada.iterrows():
        fecha_dt = pd.to_datetime(row.get("id_sesion"), errors="coerce")
        if pd.isna(fecha_dt):
            continue
        f_ini = fecha_dt.date()
        mes_ini = f_ini.strftime("%Y-%m")
        lesiones_por_mes[mes_ini] = lesiones_por_mes.get(mes_ini, 0) + 1

        dias_tot = int(calcular_dias_baja_lesion(row, hoy=hoy_dt))
        for d_off in range(max(dias_tot, 0)):
            mes_b = (f_ini + timedelta(days=d_off)).strftime("%Y-%m")
            burden_por_mes[mes_b] = burden_por_mes.get(mes_b, 0) + 1

    meses_activos = set(lesiones_por_mes.keys()) | set(burden_por_mes.keys())
    if not meses_activos:
        return pd.DataFrame(columns=cols)

    meses_rango = set(meses_activos)
    if df_les_rango_base is not None and not df_les_rango_base.empty:
        fechas_base = pd.to_datetime(df_les_rango_base["id_sesion"], errors="coerce").dropna()
        if not fechas_base.empty:
            meses_rango.update(fechas_base.dt.strftime("%Y-%m").tolist())

    periodos = [pd.Period(m, freq="M") for m in meses_rango]
    rango_continuo = pd.period_range(start=min(periodos), end=max(periodos), freq="M")

    filas = []
    for p in rango_continuo:
        ym = p.strftime("%Y-%m")
        filas.append({
            "Anio_Mes": ym,
            "Lesiones": int(lesiones_por_mes.get(ym, 0)),
            "Burden_Dias": int(burden_por_mes.get(ym, 0)),
        })
    return pd.DataFrame(filas, columns=cols)


# ==============================================================================
# FASE 14: METADATOS RETROCOMPATIBLES DE LESIONES, RTP INDEPENDIENTE Y TARJETAS DE ANTROPOMETRÍA
# ==============================================================================

_LESION_META_RE = re.compile(r"\s*\[LL_META\](\{.*?\})\[/LL_META\]\s*$", re.DOTALL)


def extraer_meta_lesion(comentarios_raw):
    """Separa el texto visible del bloque JSON retrocompatible [LL_META]...[/LL_META] en `comentarios`."""
    if comentarios_raw is None:
        return "", {}
    try:
        if pd.isna(comentarios_raw):
            return "", {}
    except Exception:
        pass
    txt = str(comentarios_raw)
    match = _LESION_META_RE.search(txt)
    if not match:
        return txt.strip(), {}
    texto_visible = txt[:match.start()].strip()
    meta_dict = {}
    try:
        parsed = json.loads(match.group(1))
        if isinstance(parsed, dict):
            meta_dict = parsed
    except Exception:
        meta_dict = {}
    return texto_visible, meta_dict


def _limpiar_meta_vacia(meta):
    if not isinstance(meta, dict):
        return {}
    out = {}
    for k, v in meta.items():
        if v is None or v == "" or v == {} or v == []:
            continue
        if isinstance(v, dict):
            sub = _limpiar_meta_vacia(v)
            if sub:
                out[str(k)] = sub
        else:
            out[str(k)] = v
    return out


def serializar_comentarios_lesion(texto_visible, meta):
    """Combina el texto visible con metadatos compactos sin crear columnas nuevas en Supabase."""
    txt = str(texto_visible or "").strip()
    # Evitar duplicar etiquetas si el usuario las pegase manualmente
    txt = _LESION_META_RE.sub("", txt).strip()
    meta_clean = _limpiar_meta_vacia(meta)
    if not meta_clean:
        return txt
    meta_json = json.dumps(meta_clean, ensure_ascii=False, separators=(",", ":"))
    if txt:
        return f"{txt}\n\n[LL_META]{meta_json}[/LL_META]"
    return f"[LL_META]{meta_json}[/LL_META]"


def obtener_estado_rtp_manual(lesion):
    """Lee las decisiones manuales del entrenador en RTP almacenadas en la lesión."""
    _, meta = extraer_meta_lesion((lesion or {}).get("comentarios", ""))
    rtp_raw = meta.get("rtp", {}) if isinstance(meta.get("rtp"), dict) else {}
    extra_raw = rtp_raw.get("extra_sesiones", {}) if isinstance(rtp_raw.get("extra_sesiones"), dict) else {}
    extra_sesiones = {}
    for idx in range(4):
        try:
            extra_sesiones[idx] = max(int(extra_raw.get(str(idx), extra_raw.get(idx, 0)) or 0), 0)
        except Exception:
            extra_sesiones[idx] = 0

    fase_manual = rtp_raw.get("fase_manual")
    if fase_manual is not None:
        try:
            fase_manual = max(0, min(3, int(fase_manual)))
        except Exception:
            fase_manual = None

    ses_base = rtp_raw.get("sesiones_base_ajuste")
    if ses_base is not None:
        try:
            ses_base = max(0, int(ses_base))
        except Exception:
            ses_base = None

    revisiones = rtp_raw.get("revisiones", [])
    if not isinstance(revisiones, list):
        revisiones = []

    return {
        "extra_sesiones": extra_sesiones,
        "fase_manual": fase_manual,
        "sesiones_base_ajuste": ses_base,
        "ultima_revision_ref": str(rtp_raw.get("ultima_revision_ref") or ""),
        "revisiones": revisiones,
    }


def calcular_progresion_rtp_manual(req_base, sesiones_rehab_count, rtp_manual=None):
    """
    Calcula la fase actual y sesiones completadas/requeridas aplicando ÚNICAMENTE
    los ajustes manuales decididos por el entrenador (nunca regresiones ni +1 automáticos).
    """
    req_b = [max(int(x or 0), 0) for x in (list(req_base) + [0, 0, 0])[:3]]
    manual = rtp_manual or {}
    extra = manual.get("extra_sesiones", {}) if isinstance(manual.get("extra_sesiones"), dict) else {}
    extra_norm = {idx: max(int(extra.get(idx, extra.get(str(idx), 0)) or 0), 0) for idx in range(4)}

    req_fases = [req_b[0] + extra_norm[0], req_b[1] + extra_norm[1], req_b[2] + extra_norm[2], 999]
    consolidacion_f4 = extra_norm[3]
    total_ses = max(int(sesiones_rehab_count or 0), 0)

    fase_manual = manual.get("fase_manual")
    comp_fases = [0, 0, 0, 0]

    if fase_manual is None:
        fase_actual = 0
        while fase_actual < 3 and comp_fases[fase_actual] >= req_fases[fase_actual]:
            fase_actual += 1
        for _ in range(total_ses):
            comp_fases[fase_actual] += 1
            while fase_actual < 3 and comp_fases[fase_actual] >= req_fases[fase_actual]:
                fase_actual += 1
    else:
        fase_ini = max(0, min(3, int(fase_manual)))
        ses_base = manual.get("sesiones_base_ajuste")
        ses_post = max(total_ses - int(ses_base or 0), 0)
        for prev_f in range(fase_ini):
            comp_fases[prev_f] = req_fases[prev_f]
        fase_actual = fase_ini
        for _ in range(ses_post):
            comp_fases[fase_actual] += 1
            while fase_actual < 3 and comp_fases[fase_actual] >= req_fases[fase_actual]:
                fase_actual += 1

    return {
        "fase_actual": fase_actual,
        "req_fases": req_fases,
        "comp_fases": comp_fases,
        "extra_sesiones": extra_norm,
        "consolidacion_f4": consolidacion_f4,
    }


def aplicar_decision_rtp_manual(
    lesion,
    accion,
    fase_actual,
    sesiones_rehab_count,
    alerta_ref="",
    motivo="",
    fecha_str=None,
    fase_destino=None,
):
    """Registra una decisión manual del entrenador en `lesion['comentarios']` preservando `_db_id` e `id`."""
    texto_vis, meta = extraer_meta_lesion(lesion.get("comentarios", ""))
    rtp_estado = obtener_estado_rtp_manual(lesion)

    fase_act = max(0, min(3, int(fase_actual or 0)))
    ses_cnt = max(0, int(sesiones_rehab_count or 0))
    extra_dict = {str(k): int(v) for k, v in rtp_estado["extra_sesiones"].items() if int(v) > 0}
    fase_manual = rtp_estado["fase_manual"]
    ses_base = rtp_estado["sesiones_base_ajuste"]
    ultima_ref = str(alerta_ref or rtp_estado["ultima_revision_ref"] or "")
    revisiones = list(rtp_estado["revisiones"])

    fase_log = fase_act + 1
    if accion == "consolidar":
        k_f = str(fase_act)
        extra_dict[k_f] = extra_dict.get(k_f, 0) + 1
    elif accion == "retroceder":
        if fase_act > 0:
            fase_manual = fase_act - 1
            ses_base = ses_cnt
            fase_log = fase_manual + 1
    elif accion == "ajustar_fase":
        destino = max(0, min(3, int(fase_destino if fase_destino is not None else fase_act)))
        fase_manual = destino
        ses_base = ses_cnt
        fase_log = destino + 1
    elif accion == "mantener":
        pass
    elif accion == "restablecer":
        extra_dict = {}
        fase_manual = None
        ses_base = None
        ultima_ref = ""
    else:
        raise ValueError(f"Acción RTP manual no reconocida: {accion}")

    f_log = str(fecha_str or date.today().strftime("%Y-%m-%d"))
    revisiones.append({
        "fecha": f_log,
        "accion": str(accion),
        "fase": int(fase_log),
        "alerta_ref": str(alerta_ref or "")[:120],
        "motivo": str(motivo or "")[:160],
    })
    revisiones = revisiones[-12:]

    if accion == "restablecer" and not revisiones:
        meta.pop("rtp", None)
    else:
        nuevo_rtp = {"revisiones": revisiones}
        if extra_dict:
            nuevo_rtp["extra_sesiones"] = extra_dict
        if fase_manual is not None:
            nuevo_rtp["fase_manual"] = int(fase_manual)
            nuevo_rtp["sesiones_base_ajuste"] = int(ses_base or 0)
        if ultima_ref:
            nuevo_rtp["ultima_revision_ref"] = ultima_ref
        meta["rtp"] = nuevo_rtp

    lesion["comentarios"] = serializar_comentarios_lesion(texto_vis, meta)
    return lesion


def evaluar_criterios_independientes_rtp(
    avg_eq_7d,
    min_j_7d,
    fallos_demanda,
    vmax_hist,
    vmax_reciente_14d,
    dolores_7d,
    fatigas_7d,
    max_dolor_post_7d,
    eval_acwr_actual,
    ratio_ac_actual,
    ewma_cronica_actual,
    cronica_pre_lesion,
    exposiciones_vmax,
    req_exposiciones,
):
    """
    Evalúa cada criterio RTP de forma estrictamente independiente:
    un pico de dolor o un ACWR elevado marca en alerta ÚNICAMENTE su propio criterio,
    sin reiniciar ni invalidar el cumplimiento del resto.
    """
    avg_eq = safe_float(avg_eq_7d)
    min_7d = safe_float(min_j_7d)
    crit_microciclo = (avg_eq > 0.0) and (min_7d >= avg_eq * 0.85)

    fallos_list = list(fallos_demanda or [])
    crit_demandas_90 = (min_7d > 0.0) and (len(fallos_list) == 0)

    v_hist = safe_float(vmax_hist)
    v_rec = safe_float(vmax_reciente_14d)
    crit_vmax = (v_hist > 0.0) and (v_rec >= v_hist * 0.90)

    dolores = [safe_float(x) for x in (dolores_7d or []) if safe_float(x) > 0.0]
    fatigas = [safe_float(x) for x in (fatigas_7d or []) if safe_float(x) > 0.0]
    avg_dolor = float(np.mean(dolores)) if dolores else 0.0
    avg_fatiga = float(np.mean(fatigas)) if fatigas else 0.0
    ult_dolor = dolores[-1] if dolores else 0.0
    ult_fatiga = fatigas[-1] if fatigas else 0.0
    max_dol_post = safe_float(max_dolor_post_7d)
    pico_dolor_7d = (avg_dolor >= 4.0) or (ult_dolor >= 4.0) or (max_dol_post >= 4.0)
    crit_dolor_fatiga = (
        bool(dolores)
        and bool(fatigas)
        and (avg_dolor < 4.0)
        and (avg_fatiga < 4.0)
        and (ult_dolor < 4.0)
        and (ult_fatiga < 4.0)
        and (max_dol_post < 4.0)
    )

    ev_ac = eval_acwr_actual if isinstance(eval_acwr_actual, dict) else {}
    acwr_alerta = bool(ev_ac.get("penalizado", False))
    crit_acwr = not acwr_alerta
    r_ac = safe_float(ratio_ac_actual)
    if acwr_alerta:
        det_acwr = str(ev_ac.get("motivo") or f"Ratio A/C elevado ({r_ac:.2f})")
    elif ev_ac.get("motivo"):
        det_acwr = str(ev_ac.get("motivo"))
    else:
        det_acwr = f"Ratio A/C actual: {r_ac:.2f} (Crónica: {safe_float(ewma_cronica_actual):.0f} UA)"

    c_pre = safe_float(cronica_pre_lesion)
    c_act = safe_float(ewma_cronica_actual)
    crit_cronica = (c_pre > 0.0) and (c_act >= c_pre * 0.90)

    exp_v = max(int(exposiciones_vmax or 0), 0)
    req_e = max(int(req_exposiciones or 1), 1)
    crit_exposiciones = exp_v >= req_e

    avisos = []
    if pico_dolor_7d:
        det_d_al = f"Último: {ult_dolor:.0f}/7 | Media 7d: {avg_dolor:.1f}/7"
        if max_dol_post >= 4.0:
            det_d_al += f" | Post-sesión máx: {max_dol_post:.0f}/7"
        avisos.append({"tipo": "dolor", "desc": "Dolor muscular elevado detectado", "metric": det_d_al, "lvl": "rojo"})
    if acwr_alerta:
        avisos.append({
            "tipo": "acwr",
            "desc": "Pico de Ratio A/C / sobrecarga semanal detectado",
            "metric": det_acwr,
            "lvl": "amarillo",
        })

    return {
        "crit_microciclo": crit_microciclo,
        "crit_demandas_90": crit_demandas_90,
        "crit_vmax": crit_vmax,
        "crit_dolor_fatiga": crit_dolor_fatiga,
        "crit_acwr": crit_acwr,
        "crit_cronica": crit_cronica,
        "crit_exposiciones": crit_exposiciones,
        "avg_dolor": avg_dolor,
        "avg_fatiga": avg_fatiga,
        "ult_dolor": ult_dolor,
        "ult_fatiga": ult_fatiga,
        "has_dolor_fatiga": bool(dolores and fatigas),
        "det_acwr": det_acwr,
        "avisos_entrenador": avisos,
    }


def resolver_edicion_lesion(
    lesion_actual,
    nueva_fecha_les,
    nueva_fecha_alta,
    nuevo_tipo,
    nueva_zona,
    nuevo_mecanismo,
    nuevo_grado,
    nuevo_estado,
    nuevo_comentario_visible,
    sesiones=None,
    hoy=None,
):
    """
    Aplica una edición completa sobre un registro de lesión existente *in-place*,
    preservando `_db_id`/`id`, metadatos RTP y la regla de que 'Readaptación' cuenta como alta médica.
    """
    if not isinstance(lesion_actual, dict):
        raise ValueError("Registro de lesión inválido.")

    f_les = _to_date_safe(nueva_fecha_les)
    f_alta = _to_date_safe(nueva_fecha_alta) if nueva_fecha_alta is not None else None
    hoy_dt = _to_date_safe(hoy) if hoy is not None else date.today()

    if f_alta is not None and f_alta < f_les:
        raise ValueError("La fecha de alta no puede ser anterior a la fecha de lesión.")

    _, meta = extraer_meta_lesion(lesion_actual.get("comentarios", ""))
    meta = dict(meta) if isinstance(meta, dict) else {}

    estado_final = str(nuevo_estado or "Activa").strip() or "Activa"
    dias_baja_final = None

    if f_alta is not None:
        dias_baja_final = max((f_alta - f_les).days, 0)
        meta["fecha_alta"] = f_alta.strftime("%Y-%m-%d")
        if estado_final == "Activa":
            estado_final = "Recuperado"
    else:
        if estado_final == "Activa":
            meta.pop("fecha_alta", None)
            dias_baja_final = None
        else:
            # Respeta la regla de que "Readaptación" cuenta como alta médica
            jug_clean = limpiar_nombre(lesion_actual.get("jugador", ""))
            fecha_auto = None
            for s in sorted(sesiones or [], key=lambda x: str(x.get("fecha", ""))):
                try:
                    s_dt = datetime.strptime(str(s.get("fecha", ""))[:10], "%Y-%m-%d").date()
                except Exception:
                    continue
                if s_dt > f_les:
                    disp_map = {limpiar_nombre(k): v for k, v in (s.get("disponibilidad") or {}).items()}
                    if disp_map.get(jug_clean) in ("Disponible", "Readaptación", "Titular", "Suplente"):
                        fecha_auto = s_dt
                        break
            if fecha_auto is not None:
                dias_baja_final = max((fecha_auto - f_les).days, 0)
                meta["fecha_alta"] = fecha_auto.strftime("%Y-%m-%d")
            else:
                meta.pop("fecha_alta", None)
                dias_prev = int(round(safe_float(lesion_actual.get("dias_baja", 0.0))))
                dias_baja_final = dias_prev if dias_prev > 0 else max((hoy_dt - f_les).days, 0)

    grado_txt = str(nuevo_grado or "").strip()
    if not grado_txt or grado_txt == "Automática (por días)":
        meta.pop("grado", None)
    else:
        meta["grado"] = grado_txt

    mec_txt = str(nuevo_mecanismo or "Sin contacto").strip()
    contacto_val = "Sí" if mec_txt.lower() in ("contacto", "sí", "si") else "No"

    lesion_actual["id_sesion"] = f_les.strftime("%Y-%m-%d")
    lesion_actual["tipo"] = str(nuevo_tipo or lesion_actual.get("tipo", "")).strip()
    lesion_actual["zona"] = str(nueva_zona or lesion_actual.get("zona", "")).strip()
    lesion_actual["contacto"] = contacto_val
    lesion_actual["estado"] = estado_final
    lesion_actual["dias_baja"] = dias_baja_final
    lesion_actual["comentarios"] = serializar_comentarios_lesion(nuevo_comentario_visible, meta)
    return lesion_actual


def calcular_composicion_antropometria_df(df):
    """
    Calcula sumatorio 4 pliegues, % Graso (Faulkner 1968: 0.153), Kg Magros y asimetrías bilaterales
    manteniendo las protecciones de Fase 5 (NaN si suma_pliegues <= 0 y NaN si falta un lado).
    """
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()

    df_out = df.copy()
    for col in ("Peso", "P_Tricipital", "P_Subescapular", "P_Suprailiaco", "P_Abdominal"):
        if col in df_out.columns:
            df_out[col] = pd.to_numeric(df_out[col], errors="coerce").fillna(0.0)
        else:
            df_out[col] = 0.0

    suma_raw = (
        df_out["P_Tricipital"]
        + df_out["P_Subescapular"]
        + df_out["P_Suprailiaco"]
        + df_out["P_Abdominal"]
    )
    df_out["Suma_Pliegues"] = np.where(suma_raw > 0.0, suma_raw, np.nan)
    df_out["% Graso"] = np.where(suma_raw > 0.0, (suma_raw * 0.153) + 5.783, np.nan)
    df_out["Peso"] = np.where(df_out["Peso"] > 0.0, df_out["Peso"], np.nan)
    df_out["Kg Magros"] = np.where(
        (suma_raw > 0.0) & pd.notna(df_out["Peso"]),
        df_out["Peso"] * (1.0 - (df_out["% Graso"] / 100.0)),
        np.nan,
    )

    for part, col_d, col_i in (
        ("Bíceps", "Per_Biceps_D", "Per_Biceps_I"),
        ("Muslo", "Per_Muslo_D", "Per_Muslo_I"),
        ("Pierna", "Per_Pierna_D", "Per_Pierna_I"),
    ):
        val_d = pd.to_numeric(df_out[col_d], errors="coerce") if col_d in df_out.columns else pd.Series(np.nan, index=df_out.index)
        val_i = pd.to_numeric(df_out[col_i], errors="coerce") if col_i in df_out.columns else pd.Series(np.nan, index=df_out.index)
        ambos_validos = val_d.notna() & val_i.notna() & (val_d > 0.0) & (val_i > 0.0)
        df_out[f"Asimetría {part}"] = np.where(
            ambos_validos,
            (np.abs(val_d - val_i) / np.maximum(val_d, val_i)) * 100.0,
            np.nan,
        )
    return df_out


def construir_resumen_valoraciones_antro(df_antro):
    """Agrupa registros antropométricos por fecha de valoración (más reciente primero) respetando NaN."""
    if df_antro is None or df_antro.empty or "fecha" not in df_antro.columns:
        return []

    df_calc = calcular_composicion_antropometria_df(df_antro)
    df_calc["_fecha_str"] = df_calc["fecha"].astype(str).str.slice(0, 10)
    df_calc = df_calc[df_calc["_fecha_str"].str.len() >= 10].copy()
    if df_calc.empty:
        return []

    res = []
    fechas_ord = sorted(df_calc["_fecha_str"].dropna().unique().tolist(), reverse=True)
    for f_str in fechas_ord:
        sub = df_calc[df_calc["_fecha_str"] == f_str]
        n_jug = int(sub["jugador"].nunique()) if "jugador" in sub.columns else len(sub)
        n_plieg = int(sub["Suma_Pliegues"].notna().sum())
        peso_m = sub["Peso"].mean()
        plieg_m = sub["Suma_Pliegues"].mean()
        grasa_m = sub["% Graso"].mean()
        magra_m = sub["Kg Magros"].mean()
        res.append({
            "fecha": f_str,
            "anio_mes": f_str[:7],
            "n_jugadores": n_jug,
            "n_con_pliegues": n_plieg,
            "solo_pesaje": n_plieg == 0,
            "peso_medio": float(peso_m) if pd.notna(peso_m) else np.nan,
            "pliegues_medio": float(plieg_m) if pd.notna(plieg_m) else np.nan,
            "grasa_media": float(grasa_m) if pd.notna(grasa_m) else np.nan,
            "magra_media": float(magra_m) if pd.notna(magra_m) else np.nan,
        })
    return res


def construir_tarjetas_jugador_antro(df_jug):
    """
    Construye la lista cronológica inversa (más reciente primero) de tarjetas de valoración
    para un jugador, calculando deltas respecto a la medición anterior válida y evitando 100% falsos.
    """
    if df_jug is None or df_jug.empty:
        return []

    df_calc = calcular_composicion_antropometria_df(df_jug)
    df_calc["_fecha_str"] = df_calc["fecha"].astype(str).str.slice(0, 10)
    df_calc["_fecha_dt"] = pd.to_datetime(df_calc["_fecha_str"], errors="coerce")
    df_calc = df_calc.sort_values("_fecha_dt", ascending=True).reset_index(drop=True)

    prev_peso = np.nan
    prev_plieg = np.nan
    prev_grasa = np.nan
    tarjetas_asc = []

    def _opt_float(v):
        return float(v) if pd.notna(v) else np.nan

    for _, row in df_calc.iterrows():
        peso = _opt_float(row.get("Peso"))
        plieg = _opt_float(row.get("Suma_Pliegues"))
        grasa = _opt_float(row.get("% Graso"))
        magra = _opt_float(row.get("Kg Magros"))

        delta_peso = (peso - prev_peso) if (pd.notna(peso) and pd.notna(prev_peso)) else np.nan
        delta_plieg = (plieg - prev_plieg) if (pd.notna(plieg) and pd.notna(prev_plieg)) else np.nan
        delta_grasa = (grasa - prev_grasa) if (pd.notna(grasa) and pd.notna(prev_grasa)) else np.nan

        if pd.notna(peso):
            prev_peso = peso
        if pd.notna(plieg):
            prev_plieg = plieg
        if pd.notna(grasa):
            prev_grasa = grasa

        tarjetas_asc.append({
            "fecha": str(row.get("_fecha_str", "")),
            "solo_pesaje": pd.isna(plieg),
            "peso": peso,
            "suma_pliegues": plieg,
            "pct_graso": grasa,
            "kg_magros": magra,
            "delta_peso": delta_peso,
            "delta_pliegues": delta_plieg,
            "delta_grasa": delta_grasa,
            "asim_muslo": _opt_float(row.get("Asimetría Muslo")),
            "asim_pierna": _opt_float(row.get("Asimetría Pierna")),
            "asim_biceps": _opt_float(row.get("Asimetría Bíceps")),
        })

    return list(reversed(tarjetas_asc))
