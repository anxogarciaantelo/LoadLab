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


def _safe_bool(val, default=False):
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
    fechas_pendientes_carga = carga_eq[(carga_eq == 0.0) & (dis_eq == 0.0)].index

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
            aguda_df.loc[fechas_pendientes] = np.nan
            cronica_df.loc[fechas_pendientes] = np.nan
            ready_float_df.loc[fechas_pendientes] = np.nan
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
    ready = _safe_bool(estado_metrica.get("ready", False), False)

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
    if _es_vacio(row) or _safe_bool(row.get("GPS_VIRTUAL", False), False):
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
    if _es_vacio(row) or _es_vacio(stats_zscore) or not _safe_bool(stats_zscore.get("baseline_ok", False), False):
        return []

    alertas = []
    tqr = safe_float(row.get("TQR", 0.0))
    well = safe_float(row.get("WELLNESS", 0.0))
    w_dolor = safe_float(row.get("W_Dolor", 0.0))
    w_fatiga = safe_float(row.get("W_Fatiga", 0.0))

    b_well_ok = _safe_bool(stats_zscore.get("baseline_well_ok", False), False)
    b_dolor_ok = _safe_bool(stats_zscore.get("baseline_dolor_ok", False), False)
    b_fatiga_ok = _safe_bool(stats_zscore.get("baseline_fatiga_ok", False), False)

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


def evaluar_alertas_carga(ewma_vals, monot=0.0, strain=0.0, incluir_moderado=False):
    """
    Evalúa alertas unificadas de EWMA/ACWR (Carga, HSR, ACC, DCC, Sprint) con suelos mínimos absolutos
    y riesgo de Burnout de Foster (monotonía/strain sobre CARGA).
    Acepta tanto dict como pandas.Series.
    """
    if _es_vacio(ewma_vals):
        return []

    alertas = []

    # 1. Carga interna
    ag_int = safe_float(ewma_vals.get("EWMA AGUDA", 0.0))
    cr_int = safe_float(ewma_vals.get("EWMA CRÓNICA", 0.0))
    rt_int = safe_float(ewma_vals.get("RATIO A/C", 1.0))
    rd_int = _safe_bool(ewma_vals.get("EWMA_READY", cr_int > 0), cr_int > 0)

    if rd_int:
        if ag_int >= MIN_AGUDA_CARGA:
            if rt_int >= ACWR_DANGER:
                alertas.append({"lvl": "rojo", "txt": f"Spike Carga: {rt_int:.2f} ({ag_int:.0f} UA)"})
            elif incluir_moderado and rt_int >= ACWR_WARN_MIN:
                alertas.append({"lvl": "amarillo", "txt": f"Ratio A/C moderado: {rt_int:.2f}"})
        if cr_int >= MIN_AGUDA_CARGA and rt_int <= ACWR_LOW:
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
        rd_m = _safe_bool(ewma_vals.get(cfg["ready_col"], cr_m > 0), cr_m > 0)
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
        st_c = st_md if _safe_bool(st_md.get("cardio_ok"), False) else (st_gen if _safe_bool(st_gen.get("cardio_ok"), False) else None)
        if not _es_vacio(st_c) and safe_float(st_c.get("cardio_std", 0.0)) > 0:
            z_c = (efi_c - st_c["cardio_mean"]) / st_c["cardio_std"]

    z_n = None
    if efi_n is not None:
        st_n = st_md if _safe_bool(st_md.get("neuro_ok"), False) else (st_gen if _safe_bool(st_gen.get("neuro_ok"), False) else None)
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
