import streamlit as st
import pandas as pd
import numpy as np
from datetime import date, datetime, timedelta
import plotly.express as px
import plotly.graph_objects as go
from collections import Counter

# Importar nuestras herramientas y base de datos compartida
from utils.auth_guard import verificar_acceso_pagina
from utils.load_engine import (
    VETO_DOLOR_AMARILLO,
    VETO_DOLOR_ROJO,
    calcular_densidades_gps_vs_demarcacion,
    calcular_dias_baja_lesion,
    calcular_exposicion_vmax_jugador,
    calcular_microciclo_jugador_90,
    calcular_monotonia_7d,
    calcular_readiness,
    calcular_referencias_partido_90,
    calcular_serie_28d_jugador,
    clasificar_disponibilidad_actual,
    color_readiness,
    evaluar_panel_banderas_riesgo,
    limpiar_nombre,
    obtener_ewma_fecha,
    obtener_fecha_evaluacion_ewma,
    obtener_minutos_ref_partido,
    obtener_ref_partido_jugador_90,
    safe_bool,
    safe_float,
)
from utils.math_helpers import esc_html, get_base64_of_bin_file, mostrar_tabla_moderna, render_estado_vacio
from utils.ui_components import (
    material_icon,
    render_alert_card,
    render_empty_state,
    render_kpi_card,
    render_kpi_dual_card,
    render_microcycle_progress_bar,
    render_section_header,
)
from database.db_manager import guardar_datos, resolver_url_media

# --- COMPROBACIÓN DE SEGURIDAD Y SESIÓN ---
verificar_acceso_pagina()

if "vista_plantilla" not in st.session_state:
    st.session_state.vista_plantilla = ":material/groups: Plantilla"

plantilla_ordenada = sorted(st.session_state.plantilla, key=lambda x: int(x.get("dorsal", 99)))
nombres_jugadores = [j["JUGADOR"] for j in plantilla_ordenada]
opciones_vista = [":material/groups: Plantilla", ":material/settings: Modificar Plantilla"] + [f":material/person: {nombre}" for nombre in nombres_jugadores]

if st.session_state.vista_plantilla not in opciones_vista:
    st.session_state.vista_plantilla = ":material/groups: Plantilla"

if st.session_state.vista_plantilla == ":material/groups: Plantilla":
    if not st.session_state.plantilla:
        render_estado_vacio(
            icono=":material/groups:", 
            titulo="Tu plantilla está vacía", 
            descripcion="El primer paso para dominar LoadLab es registrar a tus deportistas. Esto habilitará el control de cargas, estadísticas y análisis de riesgo lesional.",
            accion_sugerida="Haz clic en el botón 'Modificar' inferior para añadir tu primer jugador."
        )
    else:
        st.markdown("### :material/grid_view: Cuadro de Plantilla")
        st.caption("Haz clic en el botón de perfil de cualquier jugador para acceder directamente a sus datos detallados.")
        
        if "index_pestana_activa" not in st.session_state:
            st.session_state.index_pestana_activa = 0

        jugadores_lista = plantilla_ordenada
        hoy_pl_str = str(date.today())
        
        # Pre-cálculo de Estado en Vivo y último Readiness por jugador
        ses_pasadas_pl = sorted([s for s in st.session_state.sesiones if s["fecha"] <= hoy_pl_str], key=lambda x: x["fecha"])
        entrenos_pasados_pl = [s for s in ses_pasadas_pl if s.get("tipo") == "Entrenamiento"]
        disp_ult_pl = {limpiar_nombre(k): v for k, v in ses_pasadas_pl[-1].get("disponibilidad", {}).items()} if ses_pasadas_pl else {}
        disp_ent_pl = {limpiar_nombre(k): v for k, v in entrenos_pasados_pl[-1].get("disponibilidad", {}).items()} if entrenos_pasados_pl else {}
        les_activas_pl = {limpiar_nombre(l["jugador"]) for l in st.session_state.get("lesiones", []) if l.get("estado") == "Activa"}
        
        ult_readiness_pl = {}
        for s_pl in ses_pasadas_pl:
            if s_pl.get("informe_generado") and s_pl.get("datos_informe"):
                for d_pl in s_pl["datos_informe"]:
                    rd_det_pl = calcular_readiness(d_pl, devolver_detalle=True)
                    if rd_det_pl["readiness"] is not None:
                        ult_readiness_pl[limpiar_nombre(d_pl["JUGADOR"])] = rd_det_pl

        for i in range(0, len(jugadores_lista), 6):
            cols = st.columns(6)
            for j in range(6):
                idx_global = i + j
                if idx_global < len(jugadores_lista):
                    jug = jugadores_lista[idx_global]
                    with cols[j]:
                        nombre = jug['JUGADOR']
                        j_clean = limpiar_nombre(nombre)
                        dorsal = jug.get("dorsal", "-")
                        pos_esp = jug.get("pos_1", jug.get("POS", "JUG"))
                        
                        # Estado en vivo
                        est_gen = disp_ult_pl.get(j_clean, "Disponible")
                        est_ent = disp_ent_pl.get(j_clean, "Disponible")
                        if j_clean in les_activas_pl or est_gen == "Lesionado" or est_ent == "Lesionado":
                            est_txt, est_col = "BAJA", "#ef4444"
                        elif est_ent == "Readaptación":
                            est_txt, est_col = "RTP", "#f59e0b"
                        else:
                            est_txt, est_col = "DISP", "#10b981"
                            
                        # Readiness Bar (Fórmula unificada + veto dolor >= 5)
                        rd_info = ult_readiness_pl.get(j_clean)
                        rd_val = rd_info["readiness"] if rd_info else 0.0
                        rd_col = color_readiness(rd_val, rd_info["w_dolor"]) if rd_info else "#334155"
                        rd_txt = f"{rd_val:.0f}%" if rd_info else "S/D"
                        
                        ico_person_avatar = material_icon("person", size="34px", color="#64748b")
                        avatar_fallback_html = f'<div style="height: 58px; width: 58px; margin: 4px auto 6px auto; border-radius: 50%; border: 2px solid {est_col}; display: flex; align-items: center; justify-content: center; background: #0b0e14;">{ico_person_avatar}</div>'
                        if jug.get("foto"):
                            try:
                                img_src = resolver_url_media(jug["foto"])
                                if img_src:
                                    img_html = f'<img src="{esc_html(img_src)}" style="border-color: {est_col};">'
                                else:
                                    img_html = avatar_fallback_html
                            except Exception:
                                img_html = avatar_fallback_html
                        else:
                            img_html = avatar_fallback_html
                        
                        nombre_esc = esc_html(nombre)
                        dorsal_esc = esc_html(dorsal)
                        est_txt_esc = esc_html(est_txt)
                        pos_esp_esc = esc_html(pos_esp)
                        tarjeta_html = f"""
                        <div class="card-elite">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 2px;">
                                <span class="font-mono-hud" style="font-size: 0.78rem; font-weight: 800; color: #C5A059;">#{dorsal_esc}</span>
                                <span style="font-size: 0.6rem; font-weight: 800; color: {est_col}; background: {est_col}18; border: 1px solid {est_col}40; padding: 1px 5px; border-radius: 4px; letter-spacing: 0.4px;">{est_txt_esc}</span>
                            </div>
                            {img_html}
                            <h4 title="{nombre_esc}">{nombre_esc}</h4>
                            <span style="font-size: 0.68rem; color: #94a3b8; font-weight: 700; text-transform: uppercase; display: block; margin-bottom: 6px;">{pos_esp_esc}</span>
                            <div style="background: #0b0e14; border-radius: 4px; padding: 3px 6px; border: 1px solid rgba(255,255,255,0.04);">
                                <div style="display: flex; justify-content: space-between; font-size: 0.6rem; color: #94a3b8; font-weight: 700; margin-bottom: 2px;">
                                    <span>READINESS</span>
                                    <span class="font-mono-hud" style="color: {rd_col}; font-weight: 800;">{rd_txt}</span>
                                </div>
                                <div style="background: #1c1f26; height: 4px; border-radius: 2px; overflow: hidden;">
                                    <div style="background: {rd_col}; width: {min(rd_val, 100):.0f}%; height: 100%;"></div>
                                </div>
                            </div>
                        </div>
                        """
                        st.markdown(tarjeta_html, unsafe_allow_html=True)
                        
                        if st.button(":material/search: Perfil", key=f"btn_ver_perfil_{idx_global}", type="secondary", use_container_width=True):
                            st.session_state.vista_plantilla = f":material/person: {nombre}"
                            st.rerun()

        # --- BOTÓN INFERIOR DERECHO PARA MODIFICAR PLANTILLA ---
        st.markdown("---")
        c_vacio, c_btn_mod = st.columns([6, 1])
        with c_btn_mod:
            if st.button(":material/settings: Modificar", type="secondary", use_container_width=True):
                st.session_state.vista_plantilla = ":material/settings: Modificar Plantilla"
                st.rerun()
        
elif st.session_state.vista_plantilla == ":material/settings: Modificar Plantilla":
    if st.button(":material/arrow_back: Volver a la Plantilla", type="secondary", key="btn_volver_mod"):
        st.session_state.vista_plantilla = ":material/groups: Plantilla"
        st.rerun()
        
    with st.expander(":material/person_add: Añadir Jugador"):
        with st.form("form_alta_jugador"):
            c_m1, c_m2, c_m3 = st.columns(3)
            with c_m1:
                nombre_j = st.text_input("Nombre y Apellidos:")
                edad_j = st.number_input("Edad:", min_value=5, max_value=45, value=19)
            with c_m2:
                pos_pri = st.selectbox("Posición Primaria:", ["Portero", "Central", "Lateral", "Mediocentro", "Mediapunta", "Extremo", "Delantero"])
                pos_sec = st.selectbox("Posición Secundaria:", ["Ninguna", "Portero", "Central", "Lateral", "Mediocentro", "Mediapunta", "Extremo", "Delantero"])
            with c_m3:
                dorsal_j = st.number_input("Dorsal:", min_value=1, max_value=99, value=10)
                altura_j = st.number_input("Altura (cm):", min_value=120, max_value=220, value=178)
                
            c_m4, c_m5 = st.columns(2)
            with c_m4:
                lateralidad_j = st.selectbox("Lateralidad:", ["Diestro", "Zurdo", "Ambidiestro"])
            with c_m5:
                foto_up = st.file_uploader("Foto de Perfil (Opcional):", type=["jpg", "png", "jpeg"])
                
            if st.form_submit_button(":material/save: Guardar Jugador", type="primary", use_container_width=True) and nombre_j:
                st.session_state.plantilla.append({
                    "JUGADOR": nombre_j,
                    "POS": "POR" if pos_pri=="Portero" else ("DEF" if pos_pri in ["Central", "Lateral"] else ("MED" if pos_pri in ["Mediocentro", "Mediapunta"] else "ATA")),
                    "edad": edad_j, "pos_1": pos_pri, "pos_2": pos_sec, "dorsal": dorsal_j, "altura": altura_j,
                    "lateralidad": lateralidad_j,
                    "foto": get_base64_of_bin_file(foto_up)
                })
                guardar_datos(modulo="plantilla")
                st.success(f"¡{nombre_j} añadido!")
                st.rerun()

    st.markdown("---")
    
    with st.expander(":material/person_remove: Eliminar Jugador"):
        # Recopilar todos los nombres que existan en cualquier parte de la base de datos (Actuales y Fantasmas)
        nombres_historicos = set([j["JUGADOR"] for j in st.session_state.plantilla])
        for s in st.session_state.sesiones:
            if s.get("datos_informe"):
                for d in s["datos_informe"]: nombres_historicos.add(d["JUGADOR"])
            if s.get("estadisticas_partido"):
                for k in s["estadisticas_partido"].keys(): nombres_historicos.add(k)
        for l in st.session_state.lesiones: nombres_historicos.add(l["jugador"])
        for a in st.session_state.antropometria: nombres_historicos.add(a["jugador"])
        for v in st.session_state.val_rom: nombres_historicos.add(v.get("jugador", ""))
        
        nombres_historicos.discard("")
        lista_borrar = sorted(list(nombres_historicos))

        if lista_borrar:
            with st.form("form_baja_jugador"):
                jugador_a_borrar = st.selectbox("Selecciona el jugador a eliminar (Histórico o Actual):", lista_borrar)
                st.warning(":material/warning: Cuidado: Se borrarán TODOS sus registros históricos (Plantilla, Sesiones, GPS, Lesiones, Antropometría y Valoraciones). Esta acción es irreversible.")
                
                if st.form_submit_button(":material/delete_forever: Confirmar Eliminación Global", type="secondary", use_container_width=True):
                    # 1. Borrar de Plantilla
                    st.session_state.plantilla = [j for j in st.session_state.plantilla if j["JUGADOR"] != jugador_a_borrar]
                    
                    # 2. Borrar de Lesiones y Antropometría
                    st.session_state.lesiones = [l for l in st.session_state.lesiones if l['jugador'] != jugador_a_borrar]
                    st.session_state.antropometria = [a for a in st.session_state.antropometria if a['jugador'] != jugador_a_borrar]
                    
                    # 3. Borrar de Valoraciones (Configuración)
                    st.session_state.val_rom = [v for v in st.session_state.val_rom if v.get('jugador') != jugador_a_borrar]
                    
                    # 4. Purgar de Sesiones (Disponibilidad, Informes, Estadísticas)
                    jugador_limpio = limpiar_nombre(jugador_a_borrar)
                    for s in st.session_state.sesiones:
                        if "disponibilidad" in s:
                            keys_to_delete = [k for k in s["disponibilidad"].keys() if limpiar_nombre(k) == jugador_limpio]
                            for k in keys_to_delete:
                                del s["disponibilidad"][k]
                        
                        if s.get("datos_informe"):
                            s["datos_informe"] = [d for d in s["datos_informe"] if d["JUGADOR"] != jugador_a_borrar]
                            # Seguridad: Si la sesión se queda vacía de jugadores, desactivar el informe
                            if not s["datos_informe"]:
                                s["informe_generado"] = False
                                
                        if "estadisticas_partido" in s:
                            s["estadisticas_partido"].pop(jugador_a_borrar, None)
                            
                        if "estadisticas_invitados" in s:
                            s["estadisticas_invitados"] = [inv for inv in s["estadisticas_invitados"] if inv["JUGADOR"] != jugador_a_borrar]
                    
                    # 5. Volcar la limpieza a Supabase
                    guardar_datos(modulo="todo")
                    st.success(f"¡Los datos y el rastro histórico de {jugador_a_borrar} han sido eliminados por completo!")
                    st.rerun()
        else:
            st.info("No hay jugadores en la base de datos.")
        
else:
    nombre_jugador_actual = st.session_state.vista_plantilla.replace(":material/person: ", "")
    jugador = next((j for j in st.session_state.plantilla if j["JUGADOR"] == nombre_jugador_actual), None)

    # Salvavidas: Si el jugador no existe o hubo un error de estado, devolvemos a la vista general
    if jugador is None:
        st.session_state.vista_plantilla = ":material/groups: Plantilla"
        st.rerun()

    i = st.session_state.plantilla.index(jugador)
    jug_nombre = jugador["JUGADOR"]
    jug_clean = limpiar_nombre(jug_nombre)
    pos_macro = str(jugador.get("POS", "DEF") or "DEF").upper()
    pos_pri = str(jugador.get("pos_1") or pos_macro)
    pos_sec = str(jugador.get("pos_2") or "Ninguna")
    dorsal_val = jugador.get("dorsal", "-")
    edad_val = jugador.get("edad")
    alt_val = jugador.get("altura")
    lat_val = jugador.get("lateralidad")

    hoy_dt_pf = date.today()
    hoy_str_pf = hoy_dt_pf.strftime("%Y-%m-%d")
    sesiones_all = st.session_state.get("sesiones", [])
    lesiones_all = st.session_state.get("lesiones", [])
    plantilla_all = st.session_state.get("plantilla", [])
    df_master_all = st.session_state.get("df_master_informes", pd.DataFrame())
    ewma_cache_all = st.session_state.get("ewma_diario_cache")

    def _resolver_avatar_perfil(foto_ref, color_borde):
        ico_fb = material_icon("person", size="2.8rem", color="#64748b")
        fallback = (
            f'<div style="width:76px; height:76px; border-radius:50%; border:2.5px solid {color_borde}; '
            f'background:#0b0e14; display:flex; align-items:center; justify-content:center; flex-shrink:0;">{ico_fb}</div>'
        )
        if not foto_ref:
            return fallback
        try:
            url_foto = resolver_url_media(foto_ref)
            if url_foto:
                return (
                    f'<img src="{esc_html(url_foto)}" style="width:76px; height:76px; border-radius:50%; '
                    f'object-fit:cover; border:2.5px solid {color_borde}; flex-shrink:0; background:#0b0e14;">'
                )
        except Exception:
            pass
        return fallback

    def _estimar_1rm_valoracion(val_dict, peso_fallback=70.0):
        rm_guard = safe_float(val_dict.get("rm_sq", val_dict.get("rm_sentadilla", 0.0)))
        p_sq = val_dict.get("perfil_sq") if isinstance(val_dict.get("perfil_sq"), dict) else {}
        kgs_raw = p_sq.get("kg", []) or []
        vels_raw = p_sq.get("vel", []) or []
        validas = [
            (safe_float(k), safe_float(v))
            for k, v in zip(kgs_raw, vels_raw)
            if safe_float(k) > 0.0 and safe_float(v) > 0.0
        ]
        if len(validas) >= 2:
            kgs_arr = np.array([x[0] for x in validas], dtype=float)
            vels_arr = np.array([x[1] for x in validas], dtype=float)
            if np.ptp(kgs_arr) > 1e-6:
                slope, intercept = np.polyfit(kgs_arr, vels_arr, 1)
                ss_res = float(np.sum((vels_arr - (slope * kgs_arr + intercept)) ** 2))
                ss_tot = float(np.sum((vels_arr - np.mean(vels_arr)) ** 2))
                r2 = (1.0 - (ss_res / ss_tot)) if ss_tot > 0 else 0.0
                rango_v = float(np.max(vels_arr) - np.min(vels_arr))
                v_min = float(np.min(vels_arr))
                if slope < -1e-4 and r2 >= 0.80 and v_min <= 0.85 and rango_v >= 0.15:
                    return round(max((0.32 - float(intercept)) / float(slope), 0.0), 1), "VBT Recta"
            idx_max = int(np.argmax(kgs_arr))
            kg_m, v_m = float(kgs_arr[idx_max]), float(vels_arr[idx_max])
            pct_rm = max(min(-5.961 * (v_m ** 2) - 50.71 * v_m + 117.0, 105.0), 20.0)
            return round(kg_m / (pct_rm / 100.0), 1), "VBT Normativo"
        if len(validas) == 1:
            kg_u, v_u = validas[0]
            pct_rm = max(min(-5.961 * (v_u ** 2) - 50.71 * v_u + 117.0, 105.0), 20.0)
            return round(kg_u / (pct_rm / 100.0), 1), "VBT Normativo"
        if rm_guard > 0.0:
            return round(rm_guard, 1), "1RM Registrado"
        _ = peso_fallback
        return None, "Sin datos"

    def _calc_asi_segura(der, izq):
        d_v, i_v = safe_float(der), safe_float(izq)
        if d_v <= 0.0 or i_v <= 0.0:
            return None
        return round(abs(d_v - i_v) / max(d_v, i_v) * 100.0, 1)

    def _rango_dinamico(serie, margen_min=1.5, margen_pct=0.18, piso=0.0):
        vals = pd.to_numeric(serie, errors="coerce").dropna()
        if vals.empty:
            return None
        vmin, vmax = float(vals.min()), float(vals.max())
        pad = max((vmax - vmin) * margen_pct, margen_min)
        return [round(max(piso, vmin - pad), 2), round(vmax + pad, 2)]

    if st.button(":material/arrow_back: Volver a la Plantilla", type="secondary", key="btn_volver_plantilla"):
        st.session_state.vista_plantilla = ":material/groups: Plantilla"
        st.rerun()

    # ==========================================
    # CABECERA FIJA ("FOTO DE HOY")
    # ==========================================
    disp_actual_map = clasificar_disponibilidad_actual(plantilla_all, sesiones_all, lesiones_all, fecha_ref=hoy_dt_pf)
    cat_estado = disp_actual_map.get(jug_clean, {}).get("categoria", "Disponible")
    estado_cfg = {
        "Disponible": ("Disponible", "#10b981", "pill-green"),
        "Readaptación": ("Readaptación (RTP)", "#f59e0b", "pill-amber"),
        "Lesionado": ("Baja Médica", "#ef4444", "pill-red"),
        "No disponible": ("No disponible", "#94a3b8", "pill-amber"),
    }
    est_lbl, est_col, est_pill_cls = estado_cfg.get(cat_estado, ("Disponible", "#10b981", "pill-green"))

    # Filtrado único de datos del jugador para cabecera y vistas
    df_jug_master = pd.DataFrame()
    if df_master_all is not None and not df_master_all.empty and "JUGADOR" in df_master_all.columns:
        df_jug_master = df_master_all[df_master_all["JUGADOR"].map(limpiar_nombre) == jug_clean].copy()
        if not df_jug_master.empty:
            df_jug_master = df_jug_master.rename(columns={"TIPO_SESION": "TIPO"})

    # 1. Readiness hoy (último registro válido ordenado cronológicamente + veto dolor >= 5)
    rd_ultimo = None
    rd_fecha_txt = ""
    if not df_jug_master.empty:
        df_rd_src = df_jug_master.copy()
        df_rd_src["_f_dt"] = pd.to_datetime(df_rd_src.get("FECHA"), errors="coerce")
        df_rd_src = df_rd_src[df_rd_src["_f_dt"].notna()].sort_values("_f_dt", ascending=True)
        for _, r_w in df_rd_src.iterrows():
            det_r = calcular_readiness(r_w, devolver_detalle=True)
            if det_r.get("readiness") is not None:
                rd_ultimo = det_r
                rd_fecha_txt = str(r_w.get("FECHA", ""))[:10]

    # 2. Banderas de Riesgo (mismo motor que Inicio.py y 8_Predicción_de_lesiones.py)
    panel_banderas = evaluar_panel_banderas_riesgo(
        df_master=df_master_all,
        plantilla=plantilla_all,
        sesiones=sesiones_all,
        lesiones=lesiones_all,
        fecha_ref=hoy_dt_pf,
        ewma_cache=ewma_cache_all,
    )
    df_band_disp = panel_banderas.get("disponibles", pd.DataFrame())
    row_band_jug = None
    if df_band_disp is not None and not df_band_disp.empty:
        match_b = df_band_disp[df_band_disp["JUGADOR"].map(limpiar_nombre) == jug_clean]
        if not match_b.empty:
            row_band_jug = match_b.iloc[0]

    # 3. Exposición >90% VMax (excluyendo GPS_VIRTUAL == True)
    exp_vmax = calcular_exposicion_vmax_jugador(df_master_all, jug_nombre, umbral_pct=0.90, fecha_ref=hoy_dt_pf)

    # 4. Días de baja en temporada (coherente con 3_Lesiones.py; Readaptación ya cuenta como alta)
    les_jug = [l for l in lesiones_all if limpiar_nombre(l.get("jugador")) == jug_clean]
    dias_baja_temp = sum(int(calcular_dias_baja_lesion(l_it, hoy=hoy_dt_pf)) for l_it in les_jug)
    n_les_activas = sum(1 for l_it in les_jug if l_it.get("estado") == "Activa")

    # 5. Referencia de Partido normalizada a minutos configurados (default 95')
    min_ref_pf = obtener_minutos_ref_partido(st.session_state.get("config_mapeo"))
    refs_90_all = calcular_referencias_partido_90(
        df_master_all,
        plantilla=plantilla_all,
        fecha_hasta=hoy_str_pf,
        config_mapeo=st.session_state.get("config_mapeo"),
    )
    ref_jug_90 = obtener_ref_partido_jugador_90(refs_90_all, jug_nombre, pos=pos_macro)
    origen_ref_map = {
        "individual": f"Sus partidos ({ref_jug_90.get('n_partidos', 0)})",
        "demarcacion": f"Media demarcación ({pos_macro})",
        "equipo": "Media del equipo",
        "parcial": f"Partidos parciales ({ref_jug_90.get('n_partidos', 0)})",
        "sin_datos": "Sin referencia de partido",
    }
    origen_ref_txt = "Rol específico (POR)" if pos_macro == "POR" else origen_ref_map.get(ref_jug_90.get("origen", "sin_datos"), "Sin referencia")

    # Tarjeta de Identidad del Jugador
    avatar_html = _resolver_avatar_perfil(jugador.get("foto"), est_col)
    meta_parts = [pos_pri]
    if pos_sec and pos_sec != "Ninguna" and pos_sec != pos_pri:
        meta_parts.append(f"Alt: {pos_sec}")
    if edad_val not in (None, "", 0):
        meta_parts.append(f"{edad_val} años")
    if alt_val not in (None, "", 0):
        meta_parts.append(f"{alt_val} cm")
    if lat_val:
        meta_parts.append(str(lat_val))
    meta_str = " · ".join(meta_parts)

    hero_html = (
        f'<div style="background: radial-gradient(120% 100% at 0% 0%, rgba(197,160,89,0.14) 0%, #111318 65%); '
        f'border: 1px solid rgba(197,160,89,0.25); border-top: 3px solid #C5A059; border-radius: 12px; '
        f'padding: 14px 18px; margin-bottom: 12px; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 14px; '
        f'box-shadow: 0 8px 22px rgba(0,0,0,0.4);">'
        f'<div style="display:flex; align-items:center; gap:16px; min-width:240px;">'
        f'{avatar_html}'
        f'<div>'
        f'<div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:4px;">'
        f'<span class="font-mono-hud" style="background:rgba(197,160,89,0.16); color:#C5A059; border:1px solid rgba(197,160,89,0.4); '
        f'padding:2px 8px; border-radius:6px; font-size:0.85rem; font-weight:800;">#{esc_html(dorsal_val)}</span>'
        f'<h2 style="color:#f8fafc; font-size:1.35rem; font-weight:800; margin:0; line-height:1.15;">{esc_html(jug_nombre)}</h2>'
        f'</div>'
        f'<p style="color:#94a3b8; font-size:0.84rem; font-weight:600; margin:0;">{esc_html(meta_str)}</p>'
        f'</div>'
        f'</div>'
        f'<div style="display:flex; align-items:center; gap:10px;">'
        f'<span class="status-pill {est_pill_cls}" style="font-size:0.78rem; padding:5px 12px;">{esc_html(est_lbl)}</span>'
        f'</div>'
        f'</div>'
    )
    st.markdown(hero_html, unsafe_allow_html=True)

    with st.expander(":material/edit: Editar Perfil", expanded=False):
        with st.form(f"edit_jug_{i}"):
            pos_opc = ["Portero", "Central", "Lateral", "Mediocentro", "Mediapunta", "Extremo", "Delantero"]
            idx_p1 = pos_opc.index(pos_pri) if pos_pri in pos_opc else 1
            opciones_pos2 = ["Ninguna"] + pos_opc
            idx_pos2 = opciones_pos2.index(pos_sec) if pos_sec in opciones_pos2 else 0
            lat_opc = ["Diestro", "Zurdo", "Ambidiestro"]
            idx_lat = lat_opc.index(lat_val) if lat_val in lat_opc else 0

            ce1, ce2, ce3 = st.columns(3)
            with ce1:
                new_pos1 = st.selectbox("Posición 1:", pos_opc, index=idx_p1)
                new_pos2 = st.selectbox("Posición 2:", opciones_pos2, index=idx_pos2)
            with ce2:
                new_lat = st.selectbox("Lateralidad:", lat_opc, index=idx_lat)
                new_dorsal = st.number_input("Dorsal:", min_value=1, max_value=99, value=int(safe_float(dorsal_val) or 10))
            with ce3:
                new_edad = st.number_input("Edad:", min_value=5, max_value=45, value=int(safe_float(edad_val) or 20))
                new_alt = st.number_input("Altura (cm):", min_value=120, max_value=220, value=int(safe_float(alt_val) or 178))

            new_foto = st.file_uploader("Actualizar foto (Dejar vacío para mantener):", type=["jpg", "png", "jpeg"])
            if st.form_submit_button(":material/save: Guardar Cambios", type="primary", use_container_width=True):
                st.session_state.plantilla[i]["pos_1"] = new_pos1
                st.session_state.plantilla[i]["pos_2"] = new_pos2
                st.session_state.plantilla[i]["POS"] = (
                    "POR" if new_pos1 == "Portero"
                    else ("DEF" if new_pos1 in ["Central", "Lateral"]
                          else ("MED" if new_pos1 in ["Mediocentro", "Mediapunta"] else "ATA"))
                )
                st.session_state.plantilla[i]["lateralidad"] = new_lat
                st.session_state.plantilla[i]["edad"] = new_edad
                st.session_state.plantilla[i]["altura"] = new_alt
                st.session_state.plantilla[i]["dorsal"] = new_dorsal
                if new_foto:
                    st.session_state.plantilla[i]["foto"] = get_base64_of_bin_file(new_foto)
                guardar_datos(modulo="plantilla")
                st.rerun()

    # 4 KPIs fijos de "Foto de hoy"
    k_cab1, k_cab2, k_cab3, k_cab4 = st.columns(4)
    with k_cab1:
        if rd_ultimo is not None:
            rd_val_h = float(rd_ultimo["readiness"])
            w_dol_h = safe_float(rd_ultimo.get("w_dolor", 0.0))
            rd_col_h = color_readiness(rd_val_h, w_dol_h)
            if rd_ultimo.get("veto_dolor"):
                rd_sub = f"Veto clínico dolor ({w_dol_h:.0f}/7)"
                rd_ico = "warning"
            else:
                rd_sub = f"Último registro ({rd_fecha_txt})"
                rd_ico = "psychology"
            render_kpi_card("Readiness hoy", f"{rd_val_h:.0f}%", subtitulo=rd_sub, icono=rd_ico, color_borde=rd_col_h)
        else:
            render_kpi_card("Readiness hoy", "S/D", subtitulo="Sin encuesta Wellness", icono="psychology", color_borde="#64748b")

    with k_cab2:
        if cat_estado in ("Lesionado", "Readaptación", "No disponible"):
            b_val = est_lbl if cat_estado != "Readaptación" else "RTP"
            b_sub = "Excluido de carga de grupo"
            b_col = est_col
            b_ico = "healing"
        elif row_band_jug is not None:
            sem_j = str(row_band_jug.get("Semaforo", "Bajo"))
            n_act_b = int(safe_float(row_band_jug.get("Banderas_Activas", 0)))
            b_val = sem_j
            b_sub = f"{n_act_b}/6 banderas activas" if n_act_b > 0 else "Sin banderas activas"
            b_col = "#ef4444" if sem_j == "Alto" else ("#f59e0b" if sem_j == "Moderado" else "#10b981")
            b_ico = "flag"
        else:
            b_val = "S/D"
            b_sub = "Sin historial suficiente"
            b_col = "#64748b"
            b_ico = "flag"
        render_kpi_card("Banderas de Riesgo", b_val, subtitulo=b_sub, icono=b_ico, color_borde=b_col)

    with k_cab3:
        if exp_vmax["tiene_gps"] and exp_vmax["dias_desde_ultimo"] is not None:
            d_v = int(exp_vmax["dias_desde_ultimo"])
            v_txt = "Hoy" if d_v == 0 else f"Hace {d_v} d"
            v_col = "#ef4444" if d_v >= 14 else ("#f59e0b" if d_v >= 10 else "#10b981")
            v_sub = f"Umbral ≥ {exp_vmax['umbral_kmh']:.1f} km/h ({exp_vmax['ultima_fecha']})"
        elif exp_vmax["tiene_gps"]:
            v_txt = "Sin registro"
            v_col = "#f59e0b"
            v_sub = f"VMax {exp_vmax['vmax_hist']:.1f} km/h"
        else:
            v_txt = "Sin historial GPS"
            v_col = "#64748b"
            v_sub = "Requiere GPS real"
        render_kpi_card("Exposición >90% VMax", v_txt, subtitulo=v_sub, icono="speed", color_borde=v_col)

    with k_cab4:
        if les_jug:
            baja_col = "#ef4444" if n_les_activas > 0 else ("#f59e0b" if dias_baja_temp > 0 else "#10b981")
            baja_sub = f"{len(les_jug)} lesión(es) · {n_les_activas} activa(s)"
        else:
            baja_col = "#10b981"
            baja_sub = "Sin bajas esta temporada"
        render_kpi_card("Días de baja (temp.)", f"{dias_baja_temp} d", subtitulo=baja_sub, icono="healing", color_borde=baja_col)

    # Listado corto de Banderas de Riesgo en lenguaje de vestuario (SIN recomendaciones)
    if row_band_jug is not None:
        banderas_vest = row_band_jug.get("Banderas_Vestuario") or []
        if banderas_vest:
            sem_j = str(row_band_jug.get("Semaforo", "Bajo"))
            lvl_card_b = "rojo" if sem_j == "Alto" else ("amarillo" if sem_j == "Moderado" else "amarillo")
            n_act_b = int(safe_float(row_band_jug.get("Banderas_Activas", len(banderas_vest))))
            render_alert_card(
                jugador=f"Banderas activas · {jug_nombre}",
                nivel=lvl_card_b,
                alertas=banderas_vest[:4],
                avatar_html=material_icon("flag", size="1.15rem", color="#C5A059"),
                meta_txt=f"{sem_j} · {n_act_b}/6",
            )

    # Mini-ficha horizontal: Referencia de Partido (M_Ref configurable) + VMax histórica
    vmax_ficha_txt = f"{exp_vmax['vmax_hist']:.1f} km/h" if exp_vmax["tiene_gps"] else "S/D"
    if pos_macro == "POR" or not refs_90_all.get("tiene_referencias") or safe_float(ref_jug_90.get("TD", 0.0)) <= 0.0:
        td_ref_t, hsr_ref_t, spr_ref_t, mec_ref_t = "S/D", "S/D", "S/D", "S/D"
    else:
        td_ref_t = f"{safe_float(ref_jug_90.get('TD', 0.0)):.2f} km"
        hsr_ref_t = f"{safe_float(ref_jug_90.get('HSR', 0.0)):.0f} m"
        spr_ref_t = f"{safe_float(ref_jug_90.get('SPRINT', 0.0)):.0f} m"
        mec_ref_t = f"{safe_float(ref_jug_90.get('ACC_DCC', 0.0)):.0f}"

    ref_items_html = "".join(
        f'<div style="background:#0b0e14; border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:7px 12px; min-width:110px; flex:1;">'
        f'<div style="color:#94a3b8; font-size:0.68rem; font-weight:800; text-transform:uppercase; letter-spacing:0.4px;">{esc_html(lbl_r)}</div>'
        f'<div class="font-mono-hud" style="color:#f8fafc; font-size:1.05rem; font-weight:800; margin-top:2px;">{esc_html(val_r)}</div>'
        f'</div>'
        for lbl_r, val_r in (
            (f"TD ({min_ref_pf}')", td_ref_t),
            (f"HSR >21 ({min_ref_pf}')", hsr_ref_t),
            (f"Sprint >24 ({min_ref_pf}')", spr_ref_t),
            (f"ACC+DCC ({min_ref_pf}')", mec_ref_t),
            ("VMax Histórica", vmax_ficha_txt),
        )
    )
    ficha_ref_html = (
        f'<div style="background:#111318; border:1px solid rgba(255,255,255,0.07); border-left:3px solid #C5A059; '
        f'border-radius:10px; padding:11px 14px; margin:10px 0 14px 0;">'
        f'<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">'
        f'<span style="display:inline-flex; align-items:center; gap:6px; color:#f8fafc; font-size:0.82rem; font-weight:800; text-transform:uppercase; letter-spacing:0.4px;">'
        f'{material_icon("sports_score", size="1rem", color="#C5A059")} Referencia de Partido (Ref. {min_ref_pf}\')</span>'
        f'<span class="status-pill pill-gold">{esc_html(origen_ref_txt)}</span>'
        f'</div>'
        f'<div style="display:flex; flex-wrap:wrap; gap:8px;">{ref_items_html}</div>'
        f'</div>'
    )
    st.markdown(ficha_ref_html, unsafe_allow_html=True)

    # ==========================================
    # SELECTOR UNIFICADO DE 4 VISTAS LIMPIAS
    # ==========================================
    vistas_perfil_jug = [
        ":material/monitoring: Estado y Microciclo",
        ":material/satellite_alt: GPS y Competición",
        ":material/fitness_center: Valoraciones y Antropometría",
        ":material/healing: Historial Médico",
    ]
    vista_perfil_sel = st.segmented_control(
        "Sección del perfil",
        vistas_perfil_jug,
        default=vistas_perfil_jug[0],
        selection_mode="single",
        required=True,
        label_visibility="collapsed",
        width="stretch",
        key=f"perfil_jug_vista_{i}",
    ) or vistas_perfil_jug[0]

    # ------------------------------------------
    # VISTA 1: ESTADO Y MICROCICLO
    # ------------------------------------------
    if vista_perfil_sel == vistas_perfil_jug[0]:
        render_section_header(
            "Microciclo actual (% vs partido)",
            icono="monitoring",
            subtitulo=f"Acumulado de entrenamientos de la semana frente a baremos del equipo (Ref. {min_ref_pf}')",
            compact=True,
        )
        prog_jug = calcular_microciclo_jugador_90(
            df_master=df_master_all,
            jugador=jug_nombre,
            pos=pos_macro,
            plantilla=plantilla_all,
            fecha_ref=hoy_dt_pf,
            config_mapeo=st.session_state.get("config_mapeo"),
        )
        if prog_jug.get("es_portero"):
            st.info(f":material/info: Para porteros no aplica el reparto de carrera de partido (Ref. {min_ref_pf}'). Revisa el control diario sRPE y Wellness inferior.")
        elif not prog_jug.get("tiene_datos"):
            render_empty_state(
                icono="directions_run",
                titulo="Sin sesiones GPS esta semana",
                descripcion=f"No hay entrenamientos con distancia GPS registrada para {jug_nombre} en el microciclo actual ({prog_jug['lunes']} a {prog_jug['domingo']}).",
            )
        else:
            metricas_m = prog_jug["metricas"]
            for idx_m in range(0, len(metricas_m), 2):
                cols_m = st.columns(2)
                for off_m in range(2):
                    if idx_m + off_m < len(metricas_m):
                        m_it = metricas_m[idx_m + off_m]
                        with cols_m[off_m]:
                            render_microcycle_progress_bar(
                                titulo=m_it["titulo"],
                                pct_partido=m_it["pct"],
                                obj_min=m_it["obj_min"],
                                obj_max=m_it["obj_max"],
                                valor_actual_txt=m_it["actual_txt"],
                                ref_partido_txt=m_it["ref_txt"],
                                icono=m_it["icono"],
                                minutos_ref_partido=min_ref_pf,
                            )
            if not prog_jug.get("tiene_referencia"):
                st.caption(f":material/info: Sin referencia de partido (Ref. {min_ref_pf}') disponible todavía; se muestran los acumulados semanales.")
            else:
                st.caption(f"Microciclo {prog_jug['lunes']} al {prog_jug['domingo']} · {prog_jug['n_sesiones']} día(s) de entrenamiento · Referencia: {origen_ref_txt}.")

        st.markdown("---")
        c_28_head, c_28_ctrl = st.columns([2.1, 1.0])
        with c_28_head:
            render_section_header(
                "Últimos 28 días: Carga Interna (sRPE) y Bienestar",
                icono="bolt",
                subtitulo="Barras de sRPE diario + línea cronológica de Wellness o Dolor sin contaminar días sin registro",
                compact=True,
            )
        with c_28_ctrl:
            serie_sec_sel = st.segmented_control(
                "Métrica secundaria 28d",
                ["Wellness (5-35)", "Dolor muscular (1-7)"],
                default="Wellness (5-35)",
                selection_mode="single",
                required=True,
                label_visibility="collapsed",
                width="stretch",
                key=f"perfil_28d_sec_{i}",
            ) or "Wellness (5-35)"

        res_28d = calcular_serie_28d_jugador(df_master_all, jug_nombre, fecha_ref=hoy_dt_pf)
        df_28 = res_28d["df_28d"]
        if not res_28d["tiene_datos"]:
            render_empty_state(
                icono="bolt",
                titulo="Sin historial de carga ni bienestar en 28 días",
                descripcion="Cuando registres encuestas Wellness o cargas sRPE para este jugador verás aquí su evolución combinada.",
            )
        else:
            col_sec = "WELLNESS" if "Wellness" in serie_sec_sel else "W_Dolor"
            lbl_sec = "Wellness (5-35)" if col_sec == "WELLNESS" else "Dolor muscular (1-7)"
            col_linea = "#0ea5e9" if col_sec == "WELLNESS" else "#ef4444"
            y2_rng = [4, 36] if col_sec == "WELLNESS" else [0.5, 7.5]

            fig_28 = go.Figure()
            fig_28.add_trace(
                go.Bar(
                    x=df_28["FECHA"],
                    y=df_28["sRPE"],
                    name="sRPE (UA)",
                    marker_color="rgba(197, 160, 89, 0.72)",
                    hovertemplate="%{x}<br>sRPE: %{y:.0f} UA<extra></extra>",
                )
            )
            fig_28.add_trace(
                go.Scatter(
                    x=df_28["FECHA"],
                    y=df_28[col_sec],
                    name=lbl_sec,
                    yaxis="y2",
                    mode="lines+markers",
                    connectgaps=False,
                    line=dict(color=col_linea, width=2.5),
                    marker=dict(size=7, color=col_linea, line=dict(width=1, color="#0b0e14")),
                    hovertemplate="%{x}<br>" + lbl_sec + ": %{y:.1f}<extra></extra>",
                )
            )
            srpe_max = float(df_28["sRPE"].max()) if not df_28["sRPE"].empty else 0.0
            fig_28.update_layout(
                height=340,
                margin=dict(l=15, r=15, t=20, b=20),
                hovermode="x unified",
                xaxis=dict(type="category", categoryorder="array", categoryarray=df_28["FECHA"].tolist(), tickangle=-35, nticks=10),
                yaxis=dict(title="sRPE (UA)", range=[0, max(srpe_max * 1.18, 400.0)]),
                yaxis2=dict(title=lbl_sec, overlaying="y", side="right", range=y2_rng, showgrid=False),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig_28, use_container_width=True, key=f"perfil_28d_chart_{i}")

            # Snapshot EWMA actual (en última fecha con carga registrada si hoy no hay sesión cargada)
            fecha_ewma_pf = obtener_fecha_evaluacion_ewma(df_master=df_master_all, sesiones=sesiones_all, fecha_ref=hoy_dt_pf)
            ewma_hoy = obtener_ewma_fecha(fecha_ewma_pf, df_master=df_master_all, sesiones=sesiones_all, ewma_cache=ewma_cache_all)
            j_ewma = next((v for k, v in ewma_hoy.items() if limpiar_nombre(k) == jug_clean), {"EWMA AGUDA": 0.0, "EWMA CRÓNICA": 0.0, "RATIO A/C": 1.0})
            monot_ind, strain_ind = calcular_monotonia_7d(sesiones_all, jug_nombre, fecha_ewma_pf, devolver_strain=True, df_master=df_master_all)
            cew1, cew2, cew3, cew4 = st.columns(4)
            with cew1:
                render_kpi_card("EWMA Aguda", f"{safe_float(j_ewma.get('EWMA AGUDA', 0.0)):.0f} UA", color_borde="#C5A059")
            with cew2:
                render_kpi_card("EWMA Crónica", f"{safe_float(j_ewma.get('EWMA CRÓNICA', 0.0)):.0f} UA", color_borde="#0ea5e9")
            with cew3:
                rt_ac = safe_float(j_ewma.get("RATIO A/C", 1.0))
                col_ac = "#ef4444" if rt_ac >= 1.5 else ("#f59e0b" if rt_ac >= 1.31 else "#10b981")
                render_kpi_card("Ratio A/C", f"{rt_ac:.2f}", color_borde=col_ac)
            with cew4:
                render_kpi_card("Monotonía / Strain 7d", f"{monot_ind:.2f}", subtitulo=f"Strain: {strain_ind:.0f} UA", color_borde="#8b5cf6")
            if fecha_ewma_pf != hoy_str_pf:
                st.caption(f"Estado EWMA/ACWR evaluado a la última sesión con carga registrada ({fecha_ewma_pf}).")

            if not df_jug_master.empty:
                st.markdown("##### Últimas sesiones registradas")
                cols_ult = [c for c in ("FECHA", "TIPO", "MIN", "RPE", "CARGA", "TQR", "WELLNESS", "W_Dolor") if c in df_jug_master.columns]
                df_ult_s = df_jug_master[cols_ult].sort_values("FECHA", ascending=False).head(5).rename(columns={"W_Dolor": "DOLOR"})
                mostrar_tabla_moderna(df_ult_s.style.hide(axis="index").format(precision=1, na_rep="-"))

    # ------------------------------------------
    # VISTA 2: GPS Y COMPETICIÓN
    # ------------------------------------------
    elif vista_perfil_sel == vistas_perfil_jug[1]:
        render_section_header(
            "GPS y Competición",
            icono="speed",
            subtitulo="Densidades por minuto frente a su demarcación (solo GPS real, fallback MIN_GPS → MIN)",
            compact=True,
        )
        c_fg1, c_fg2 = st.columns(2)
        with c_fg1:
            f_tipo_g = st.selectbox("Filtrar por tipo de sesión:", ["TODOS", "Partido", "Entrenamiento"], key=f"g_t_{i}")
        with c_fg2:
            if f_tipo_g == "Entrenamiento":
                f_md_g = st.selectbox("Match Day:", ["TODOS", "MD-6", "MD-5", "MD-4", "MD-3", "MD-2", "MD-1", "MD+1", "MD+2", "TD"], key=f"g_m_{i}")
            else:
                f_md_g = "TODOS"

        # Resumen de minutos y partidos jugados
        if not df_jug_master.empty:
            df_part_j = df_jug_master[
                df_jug_master.get("TIPO", pd.Series("", index=df_jug_master.index)).isin(["Partido", "Partido Oficial", "Partido Amistoso"])
            ].copy()
            if not df_part_j.empty:
                min_g_p = pd.to_numeric(df_part_j.get("MIN_GPS", 0.0), errors="coerce").fillna(0.0)
                min_b_p = pd.to_numeric(df_part_j.get("MIN", 0.0), errors="coerce").fillna(0.0)
                df_part_j["_MIN_EFF"] = np.where(min_g_p > 0, min_g_p, min_b_p)
                df_part_j = df_part_j[(df_part_j["_MIN_EFF"] > 0) | (pd.to_numeric(df_part_j.get("DIS", 0.0), errors="coerce").fillna(0.0) > 0)]
            n_part_ofi = int((df_part_j["TIPO"] == "Partido Oficial").sum()) if not df_part_j.empty else 0
            n_part_ami = int((df_part_j["TIPO"] == "Partido Amistoso").sum()) if not df_part_j.empty else 0
            n_part_tot = int(len(df_part_j)) if not df_part_j.empty else 0
            min_part_tot = float(df_part_j["_MIN_EFF"].sum()) if not df_part_j.empty else 0.0
            med_min_part = (min_part_tot / n_part_tot) if n_part_tot > 0 else 0.0
        else:
            n_part_ofi = n_part_ami = n_part_tot = 0
            min_part_tot = med_min_part = 0.0

        dens_res = calcular_densidades_gps_vs_demarcacion(
            df_master=df_master_all,
            jugador=jug_nombre,
            pos_esp=pos_pri,
            pos_macro=pos_macro,
            plantilla=plantilla_all,
            filtro_tipo=f_tipo_g,
            filtro_md=f_md_g,
        )

        # KPIs de Competición y Volumen
        kc1, kc2, kc3, kc4 = st.columns(4)
        with kc1:
            sub_p = f"Oficial: {n_part_ofi} · Amistoso: {n_part_ami}" if n_part_tot > 0 else "Sin partidos registrados"
            render_kpi_card("Partidos Jugados", f"{n_part_tot}", subtitulo=sub_p, icono="sports_score", color_borde="#C5A059")
        with kc2:
            render_kpi_card("Minutos en Partido", f"{min_part_tot:.0f}'", subtitulo=f"Media: {med_min_part:.0f}' / partido" if n_part_tot > 0 else "Sin minutos", icono="calendar_month", color_borde="#0ea5e9")
        with kc3:
            df_jg = dens_res["df_jug_filtrado"]
            min_filt = float(df_jg["MIN_EF"].sum()) if not df_jg.empty else 0.0
            render_kpi_card("Minutos GPS (Filtro)", f"{min_filt:.0f}'", subtitulo=f"{dens_res['n_sesiones_jug']} sesión(es) reales", icono="directions_run", color_borde="#10b981")
        with kc4:
            vmax_g = f"{exp_vmax['vmax_hist']:.1f} km/h" if exp_vmax["tiene_gps"] else "S/D"
            render_kpi_card("VMax Histórica Real", vmax_g, subtitulo="Excluye GPS virtual", icono="bolt", color_borde="#8b5cf6")

        if not dens_res["tiene_datos_jugador"]:
            render_empty_state(
                icono="speed",
                titulo="Sin registros GPS reales para este filtro",
                descripcion="No hay sesiones con GPS real (distancia y minutos válidos) que coincidan con el filtro seleccionado.",
                accion_sugerida="Cambia el filtro superior o sube datos GPS en el módulo correspondiente.",
            )
        else:
            st.markdown("---")
            dem_lbl = dens_res["etiqueta_demarcacion"]
            sub_dem = (
                f"Comparativa frente a {dem_lbl} ({dens_res['n_companeros']} compañero(s) con GPS real)"
                if dens_res["tiene_demarcacion"]
                else f"Sin compañeros en {dem_lbl} con GPS real para comparar"
            )
            render_section_header("Densidades GPS vs Demarcación", icono="bar_chart", subtitulo=sub_dem, compact=True)

            dj = dens_res["jugador"]
            dd = dens_res["demarcacion"]
            tiene_dem = dens_res["tiene_demarcacion"]
            metricas_dens = [
                ("m / min", "m_min", 1, "m/min"),
                ("HSR / min", "hsr_min", 2, "m/min"),
                ("Sprint / min", "sprint_min", 2, "m/min"),
                ("ACC+DCC / min", "acc_dcc_min", 2, "acc/min"),
            ]

            cols_d = st.columns(4)
            rows_comp_dens = []
            for idx_d, (tit_d, key_d, dec_d, uni_d) in enumerate(metricas_dens):
                v_j = safe_float(dj.get(key_d, 0.0))
                v_dem = safe_float(dd.get(key_d, 0.0))
                if tiene_dem and v_dem > 0.0:
                    delta_pct = ((v_j - v_dem) / v_dem) * 100.0
                    tend_d = {"valor": delta_pct, "inverso": False, "texto": f"vs {dem_lbl} ({v_dem:.{dec_d}f})"}
                    pct_vs_dem = (v_j / v_dem) * 100.0
                else:
                    tend_d = None
                    pct_vs_dem = 100.0 if v_j > 0 else 0.0
                with cols_d[idx_d]:
                    render_kpi_card(
                        tit_d,
                        f"{v_j:.{dec_d}f}",
                        subtitulo="" if tend_d else uni_d,
                        color_borde="#C5A059",
                        tendencia=tend_d,
                    )
                rows_comp_dens.append({
                    "Métrica": tit_d,
                    "Jugador": v_j,
                    "Demarcación": v_dem,
                    "Pct_vs_Dem": round(pct_vs_dem, 1),
                    "Texto": f"{v_j:.{dec_d}f}" + (f" vs {v_dem:.{dec_d}f} ({pct_vs_dem:.0f}%)" if tiene_dem and v_dem > 0 else f" {uni_d}"),
                })

            if tiene_dem:
                df_cd = pd.DataFrame(rows_comp_dens)
                colores_cd = [
                    "#10b981" if p >= 100.0 else ("#C5A059" if p >= 85.0 else "#f59e0b")
                    for p in df_cd["Pct_vs_Dem"]
                ]
                fig_cd = go.Figure()
                fig_cd.add_trace(
                    go.Bar(
                        y=df_cd["Métrica"],
                        x=df_cd["Pct_vs_Dem"],
                        orientation="h",
                        marker_color=colores_cd,
                        text=df_cd["Texto"],
                        textposition="outside",
                        hovertemplate="<b>%{y}</b><br>%{text}<extra></extra>",
                    )
                )
                fig_cd.add_vline(x=100.0, line_dash="dash", line_color="#94a3b8", line_width=1.5)
                max_x_cd = max(float(df_cd["Pct_vs_Dem"].max()) * 1.25, 130.0)
                fig_cd.update_layout(
                    title=f"Índice de Densidad (% respecto a media de {dem_lbl} · 100% = media)",
                    xaxis=dict(title="% sobre media demarcación", range=[0, max_x_cd]),
                    yaxis=dict(autorange="reversed", title=""),
                    height=260,
                    margin=dict(l=15, r=30, t=42, b=15),
                    showlegend=False,
                    plot_bgcolor="rgba(0,0,0,0)",
                    paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_cd, use_container_width=True, key=f"jug_dens_comp_{i}")

            # Espectro de zonas Z1 - Z6
            zonas_cols = ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6"]
            zonas_vals = [float(pd.to_numeric(df_jg[z], errors="coerce").fillna(0.0).mean()) if z in df_jg.columns else 0.0 for z in zonas_cols]
            if sum(zonas_vals) > 0.0:
                st.markdown("---")
                etiquetas_z = ["Z1 (0-14 km/h)", "Z2 (14-21 km/h)", "Z3 (21-24 km/h)", "Z4 (24-27 km/h)", "Z5 (27-30 km/h)", "Z6 (>30 km/h)"]
                colores_z = ["#475569", "#0ea5e9", "#10b981", "#C5A059", "#f59e0b", "#ef4444"]
                df_z_ind = pd.DataFrame({"Zona": etiquetas_z, "Metros": zonas_vals})
                fig_z_ind = px.bar(
                    df_z_ind, x="Metros", y="Zona", orientation="h", color="Zona",
                    color_discrete_sequence=colores_z, text="Metros",
                    title="Espectro Promedio por Zona Locomotora (Z1–Z6)",
                )
                fig_z_ind.update_traces(texttemplate="%{text:.0f} m", textposition="outside")
                fig_z_ind.update_layout(showlegend=False, height=290, xaxis_title="Metros (m)", yaxis_title="", plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_z_ind, use_container_width=True, key=f"jug_zonas_{i}")

    # ------------------------------------------
    # VISTA 3: VALORACIONES Y ANTROPOMETRÍA
    # ------------------------------------------
    elif vista_perfil_sel == vistas_perfil_jug[2]:
        # --- Bloque A: Valoraciones Condicionales ---
        render_section_header(
            "Valoraciones Condicionales (Última vs Anterior)",
            icono="fitness_center",
            subtitulo="CMJ, VBT / 1RM estimado y puntos clave de ROM",
            compact=True,
        )
        vals_jug = sorted(
            [v for v in st.session_state.get("val_rom", []) if limpiar_nombre(v.get("jugador")) == jug_clean],
            key=lambda x: str(x.get("fecha", ""))[:10],
        )
        if not vals_jug:
            render_empty_state(
                icono="fitness_center",
                titulo="Sin valoraciones condicionales",
                descripcion=f"Todavía no hay registros de fuerza, salto ni movilidad ROM para {jug_nombre}.",
                accion_sugerida="Registra su primera evaluación en la página 'Valoraciones'.",
            )
        else:
            v_ult = vals_jug[-1]
            v_prev = vals_jug[-2] if len(vals_jug) >= 2 else None
            st.caption(
                f"Última valoración: **{v_ult.get('fecha', '-') }**"
                + (f" · Comparada con **{v_prev.get('fecha', '-')}**" if v_prev else " · Primera valoración registrada")
            )

            cmj_u = safe_float(v_ult.get("cmj_bi", 0.0))
            cmj_p = safe_float(v_prev.get("cmj_bi", 0.0)) if v_prev else 0.0
            tend_cmj = (
                {"valor": ((cmj_u - cmj_p) / cmj_p * 100.0), "inverso": False, "texto": f"prev: {cmj_p:.1f} cm ({cmj_u - cmj_p:+.1f})"}
                if (v_prev and cmj_u > 0 and cmj_p > 0)
                else None
            )

            rm_u, met_rm_u = _estimar_1rm_valoracion(v_ult, peso_fallback=safe_float(v_ult.get("peso_corporal", 70.0)) or 70.0)
            rm_p, _ = _estimar_1rm_valoracion(v_prev, peso_fallback=safe_float(v_prev.get("peso_corporal", 70.0)) or 70.0) if v_prev else (None, "")
            tend_rm = (
                {"valor": ((rm_u - rm_p) / rm_p * 100.0), "inverso": False, "texto": f"prev: {rm_p:.1f} kg ({rm_u - rm_p:+.1f})"}
                if (rm_u and rm_p and rm_p > 0)
                else None
            )

            asi_cmj = _calc_asi_segura(v_ult.get("cmj_uni_d"), v_ult.get("cmj_uni_i"))
            asi_flx = _calc_asi_segura(v_ult.get("iso_flx_d"), v_ult.get("iso_flx_i"))

            kv1, kv2, kv3, kv4 = st.columns(4)
            with kv1:
                render_kpi_card("CMJ Bilateral", f"{cmj_u:.1f} cm" if cmj_u > 0 else "-", subtitulo="Salto vertical" if not tend_cmj else "", icono="bolt", color_borde="#C5A059", tendencia=tend_cmj)
            with kv2:
                render_kpi_card("VBT / 1RM Sentadilla", f"{rm_u:.1f} kg" if rm_u else "-", subtitulo=met_rm_u if not tend_rm else "", icono="fitness_center", color_borde="#0ea5e9", tendencia=tend_rm)
            with kv3:
                col_acmj = "#ef4444" if (asi_cmj is not None and asi_cmj > 15) else ("#f59e0b" if (asi_cmj is not None and asi_cmj >= 10) else "#10b981")
                render_kpi_card("Asimetría CMJ Uni.", f"{asi_cmj:.1f}%" if asi_cmj is not None else "-", subtitulo="Óptimo < 10%" if asi_cmj is not None else "Falta algún lado", color_borde=col_acmj if asi_cmj is not None else "#64748b")
            with kv4:
                col_aflx = "#ef4444" if (asi_flx is not None and asi_flx > 15) else ("#f59e0b" if (asi_flx is not None and asi_flx >= 10) else "#10b981")
                render_kpi_card("Asimetría Iso Isquio", f"{asi_flx:.1f}%" if asi_flx is not None else "-", subtitulo="Óptimo < 10%" if asi_flx is not None else "Falta algún lado", color_borde=col_aflx if asi_flx is not None else "#64748b")

            # Puntos clave de ROM (Der / Izq + delta o asimetría segura)
            st.markdown("##### Puntos clave de Movilidad (ROM)")
            rom_items = [
                ("Rot. Ext. Cadera", "mov_rot_ext_d", "mov_rot_ext_i", "°"),
                ("Rot. Int. Cadera", "mov_rot_int_d", "mov_rot_int_i", "°"),
                ("Dorsiflexión Tobillo", "mov_dorsi_d", "mov_dorsi_i", ""),
            ]
            c_rom = st.columns(3)
            for idx_r, (tit_r, col_d, col_iz, uni_r) in enumerate(rom_items):
                val_d = safe_float(v_ult.get(col_d, 0.0))
                val_i = safe_float(v_ult.get(col_iz, 0.0))
                asi_r = _calc_asi_segura(val_d, val_i)
                txt_d = f"{val_d:.1f}{uni_r}" if val_d > 0 else "-"
                txt_i = f"{val_i:.1f}{uni_r}" if val_i > 0 else "-"
                tt_r = f"Asimetría: {asi_r:.1f}%" if asi_r is not None else "Asimetría: - (falta un lado)"
                if v_prev:
                    pd_prev = safe_float(v_prev.get(col_d, 0.0))
                    pi_prev = safe_float(v_prev.get(col_iz, 0.0))
                    if val_d > 0 and pd_prev > 0:
                        txt_d += f" ({val_d - pd_prev:+.1f})"
                    if val_i > 0 and pi_prev > 0:
                        txt_i += f" ({val_i - pi_prev:+.1f})"
                with c_rom[idx_r]:
                    render_kpi_dual_card(tit_r, txt_d, txt_i, tooltip=tt_r, color_borde="#8b5cf6")

        st.markdown("---")
        # --- Bloque B: Antropometría y Composición Corporal ---
        render_section_header(
            "Antropometría y Composición Corporal",
            icono="monitoring",
            subtitulo="Peso, ∑ 4 Pliegues (principal) y % Graso Faulkner secundario",
            compact=True,
        )
        ant_jug = [a for a in st.session_state.get("antropometria", []) if limpiar_nombre(a.get("jugador")) == jug_clean]
        if not ant_jug:
            render_empty_state(
                icono="monitoring",
                titulo="Sin registros antropométricos",
                descripcion=f"No hay controles de peso ni pliegues cutáneos cargados para {jug_nombre}.",
                accion_sugerida="Sube un control en el módulo 'Antropometría'.",
            )
        else:
            df_aj = pd.DataFrame(ant_jug)
            df_aj["fecha_dt"] = pd.to_datetime(df_aj["fecha"], errors="coerce")
            df_aj = df_aj.sort_values("fecha_dt", ascending=True).reset_index(drop=True)
            for col_a in ("Peso", "P_Tricipital", "P_Subescapular", "P_Suprailiaco", "P_Abdominal"):
                if col_a in df_aj.columns:
                    df_aj[col_a] = pd.to_numeric(df_aj[col_a], errors="coerce").fillna(0.0)
                else:
                    df_aj[col_a] = 0.0

            suma_raw = df_aj["P_Tricipital"] + df_aj["P_Subescapular"] + df_aj["P_Suprailiaco"] + df_aj["P_Abdominal"]
            df_aj["Suma_Pliegues"] = np.where(suma_raw > 0.0, suma_raw, np.nan)
            df_aj["% Graso"] = np.where(suma_raw > 0.0, (suma_raw * 0.153) + 5.783, np.nan)
            df_aj["Peso"] = np.where(df_aj["Peso"] > 0.0, df_aj["Peso"], np.nan)
            df_aj["Kg Magros"] = np.where(
                (suma_raw > 0.0) & pd.notna(df_aj["Peso"]),
                df_aj["Peso"] * (1.0 - (df_aj["% Graso"] / 100.0)),
                np.nan,
            )

            ult_a = df_aj.iloc[-1]
            prev_a = df_aj.iloc[-2] if len(df_aj) >= 2 else None
            st.caption(
                f"Último pesaje: **{ult_a.get('fecha', '-')}**"
                + (f" · Comparado con **{prev_a.get('fecha', '-')}**" if prev_a is not None else " · Primer control registrado")
            )

            def _tend_antro(col_m, inverso_m=False, unidad_m=""):
                if prev_a is None:
                    return None
                v_u = ult_a.get(col_m)
                v_p = prev_a.get(col_m)
                if pd.isna(v_u) or pd.isna(v_p) or float(v_p) <= 0.0:
                    return None
                diff_m = float(v_u) - float(v_p)
                pct_m = (diff_m / float(v_p)) * 100.0
                return {"valor": pct_m, "inverso": inverso_m, "texto": f"{diff_m:+.1f}{unidad_m} vs prev."}

            ka1, ka2, ka3, ka4 = st.columns(4)
            with ka1:
                peso_t = f"{ult_a['Peso']:.1f} kg" if pd.notna(ult_a["Peso"]) else "-"
                render_kpi_card("Peso Corporal", peso_t, color_borde="#0ea5e9", tendencia=_tend_antro("Peso", inverso_m=False, unidad_m=" kg"))
            with ka2:
                sum_t = f"{ult_a['Suma_Pliegues']:.1f} mm" if pd.notna(ult_a["Suma_Pliegues"]) else "-"
                render_kpi_card("∑ 4 Pliegues (Principal)", sum_t, subtitulo="Sin pliegues registrados" if pd.isna(ult_a["Suma_Pliegues"]) else "", color_borde="#C5A059", tendencia=_tend_antro("Suma_Pliegues", inverso_m=True, unidad_m=" mm"))
            with ka3:
                gr_t = f"{ult_a['% Graso']:.2f}%" if pd.notna(ult_a["% Graso"]) else "-"
                render_kpi_card("% Graso Faulkner (Sec.)", gr_t, subtitulo="Requiere 4 pliegues > 0" if pd.isna(ult_a["% Graso"]) else "", color_borde="#f59e0b", tendencia=_tend_antro("% Graso", inverso_m=True, unidad_m="%"))
            with ka4:
                mg_t = f"{ult_a['Kg Magros']:.1f} kg" if pd.notna(ult_a["Kg Magros"]) else "-"
                render_kpi_card("Masa Magra Est.", mg_t, color_borde="#10b981", tendencia=_tend_antro("Kg Magros", inverso_m=False, unidad_m=" kg"))

            df_aj["Anio_Mes"] = df_aj["fecha_dt"].dt.strftime("%Y-%m")
            orden_am_pl = sorted(df_aj["Anio_Mes"].dropna().unique().tolist())
            if orden_am_pl:
                df_evo_jug = df_aj.groupby("Anio_Mes")[["Peso", "Suma_Pliegues", "% Graso"]].mean().reindex(orden_am_pl).reset_index()
                fig_evo_jug = go.Figure()
                fig_evo_jug.add_trace(
                    go.Bar(x=df_evo_jug["Anio_Mes"], y=df_evo_jug["Peso"], name="Peso (kg)", marker_color="#0ea5e9")
                )
                if df_evo_jug["Suma_Pliegues"].notna().any():
                    fig_evo_jug.add_trace(
                        go.Scatter(
                            x=df_evo_jug["Anio_Mes"], y=df_evo_jug["Suma_Pliegues"],
                            name="∑ 4 Pliegues (mm)", yaxis="y2", mode="lines+markers",
                            line=dict(color="#f59e0b", width=3), connectgaps=False,
                        )
                    )
                rng_peso = _rango_dinamico(df_evo_jug["Peso"], margen_min=3.0, margen_pct=0.25, piso=30.0)
                rng_plieg = _rango_dinamico(df_evo_jug["Suma_Pliegues"], margen_min=4.0, margen_pct=0.25, piso=0.0)
                fig_evo_jug.update_layout(
                    title="Evolución Corporal (Año-Mes)",
                    height=310,
                    margin=dict(l=15, r=15, t=42, b=20),
                    yaxis=dict(title="Peso (kg)", range=rng_peso),
                    yaxis2=dict(title="∑ 4 Pliegues (mm)", overlaying="y", side="right", range=rng_plieg, showgrid=False),
                    xaxis=dict(type="category", categoryorder="array", categoryarray=orden_am_pl, title="Año-Mes"),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                    plot_bgcolor="rgba(0,0,0,0)",
                    paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_evo_jug, use_container_width=True, key=f"jug_antro_{i}")

    # ------------------------------------------
    # VISTA 4: HISTORIAL MÉDICO
    # ------------------------------------------
    elif vista_perfil_sel == vistas_perfil_jug[3]:
        render_section_header(
            "Historial Médico y Seguimiento RTP",
            icono="healing",
            subtitulo="Línea temporal de lesiones, días de baja e integración con Readaptación (alta médica)",
            compact=True,
        )

        # Bloque de seguimiento RTP si el jugador está actualmente en Readaptación o Lesionado
        if cat_estado in ("Readaptación", "Lesionado"):
            ult_les_rtp = sorted(les_jug, key=lambda x: str(x.get("id_sesion", "")))[-1] if les_jug else None
            ses_rehab_count = 0
            if ult_les_rtp:
                f_les_str = str(ult_les_rtp.get("id_sesion", ""))[:10]
                for s_rtp in sesiones_all:
                    f_s = str(s_rtp.get("fecha", ""))[:10]
                    if f_les_str <= f_s <= hoy_str_pf and s_rtp.get("tipo") == "Entrenamiento":
                        d_map_rtp = {limpiar_nombre(k): v for k, v in (s_rtp.get("disponibilidad") or {}).items()}
                        if d_map_rtp.get(jug_clean) == "Readaptación":
                            ses_rehab_count += 1
            detalle_rtp = (
                f"{ult_les_rtp.get('tipo', 'Lesión')} en {ult_les_rtp.get('zona', '-')} ({ult_les_rtp.get('id_sesion', '-')}) · "
                f"{calcular_dias_baja_lesion(ult_les_rtp, hoy=hoy_dt_pf)} días de baja · {ses_rehab_count} sesión(es) en Readaptación"
                if ult_les_rtp
                else "Estado actual marcado en sesiones sin lesión vinculada."
            )
            col_rtp_b = "#f59e0b" if cat_estado == "Readaptación" else "#ef4444"
            ico_rtp_b = material_icon("directions_run" if cat_estado == "Readaptación" else "healing", size="1.25rem", color=col_rtp_b)
            rtp_box = (
                f'<div style="background: radial-gradient(120% 100% at 100% 0%, {col_rtp_b}18 0%, #111318 75%); '
                f'border: 1px solid {col_rtp_b}45; border-left: 4px solid {col_rtp_b}; border-radius: 10px; padding: 12px 15px; margin-bottom: 14px;">'
                f'<div style="display:flex; align-items:center; gap:8px; color:#f8fafc; font-weight:800; font-size:0.92rem; margin-bottom:4px;">'
                f'{ico_rtp_b}<span>Seguimiento actual: {esc_html(est_lbl)}</span></div>'
                f'<div style="color:#cbd5e1; font-size:0.82rem;">{esc_html(detalle_rtp)}</div>'
                f'</div>'
            )
            st.markdown(rtp_box, unsafe_allow_html=True)
            st.page_link("pages/3_Lesiones.py", label="Abrir Protocolo RTP completo en Lesiones", icon=":material/directions_run:")

        if not les_jug:
            render_empty_state(
                icono="check_circle",
                titulo="Historial médico limpio",
                descripcion=f"{jug_nombre} no ha sufrido lesiones registradas esta temporada.",
            )
        else:
            df_l = pd.DataFrame(les_jug).copy()
            df_l["dias_baja_real"] = df_l.apply(lambda r: int(calcular_dias_baja_lesion(r, hoy=hoy_dt_pf)), axis=1)
            conteo_zonas = Counter([str(l.get("zona", "N/A")) for l in les_jug])

            total_lesiones = len(les_jug)
            dias_totales = int(df_l["dias_baja_real"].sum())
            promedio_dias = dias_totales / total_lesiones if total_lesiones > 0 else 0.0
            zona_mas_frec = conteo_zonas.most_common(1)[0] if conteo_zonas else ("N/A", 0)
            zona_str = f"{zona_mas_frec[0]} ({zona_mas_frec[1]})" if zona_mas_frec[0] != "N/A" else "N/A"

            minutos_totales = float(pd.to_numeric(df_jug_master.get("MIN", 0.0), errors="coerce").fillna(0.0).sum()) if not df_jug_master.empty else 0.0
            horas_exposicion = minutos_totales / 60.0
            incidencia = (total_lesiones / horas_exposicion * 1000.0) if horas_exposicion > 0.0 else 0.0

            cm1, cm2, cm3, cm4, cm5 = st.columns(5)
            with cm1:
                render_kpi_card("Total Lesiones", f"{total_lesiones}", color_borde="#C5A059")
            with cm2:
                render_kpi_card("Días Baja (Tot.)", f"{dias_totales} d", color_borde="#ef4444")
            with cm3:
                render_kpi_card("Días / Lesión", f"{promedio_dias:.1f} d", color_borde="#8b5cf6")
            with cm4:
                render_kpi_card("Incidencia (/1000h)", f"{incidencia:.1f}", color_borde="#f59e0b")
            with cm5:
                render_kpi_card("Zona +Frecuente", zona_str, color_borde="#0ea5e9")

            alertas_med = [zona for zona, count in conteo_zonas.items() if count >= 2]
            if alertas_med:
                st.error(f":material/error: **Riesgo Crónico:** Múltiples lesiones en: {', '.join(alertas_med)}.")

            # Línea temporal visual de lesiones (orden cronológico inverso: más reciente arriba)
            st.markdown("##### Línea temporal de lesiones")
            df_l_ord = df_l.sort_values("id_sesion", ascending=False).reset_index(drop=True)
            timeline_cards = []
            for _, r_tl in df_l_ord.iterrows():
                est_tl = str(r_tl.get("estado", "Recuperado"))
                col_tl = "#ef4444" if est_tl == "Activa" else "#10b981"
                pill_tl = "pill-red" if est_tl == "Activa" else "pill-green"
                mec_tl = "Contacto" if str(r_tl.get("contacto", "")).strip().lower() in ("sí", "si") else "Sin contacto"
                rec_badge = ' <span class="status-pill pill-amber">Recidiva</span>' if str(r_tl.get("recidiva", "")).strip().lower() in ("sí", "si") else ""
                dias_tl = int(r_tl["dias_baja_real"])
                f_tl = str(r_tl.get("id_sesion", "-"))[:10]
                tipo_tl = str(r_tl.get("tipo", "Lesión"))
                zona_tl = str(r_tl.get("zona", "-"))
                lado_tl = str(r_tl.get("lado", "-"))

                timeline_cards.append(
                    f'<div style="background:#111318; border:1px solid rgba(255,255,255,0.07); border-left:4px solid {col_tl}; '
                    f'border-radius:8px; padding:10px 14px; margin-bottom:8px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">'
                    f'<div>'
                    f'<div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">'
                    f'<span class="font-mono-hud" style="color:#C5A059; font-weight:800; font-size:0.82rem;">{esc_html(f_tl)}</span>'
                    f'<strong style="color:#f8fafc; font-size:0.9rem;">{esc_html(tipo_tl)} · {esc_html(zona_tl)}</strong>'
                    f'<span style="color:#94a3b8; font-size:0.78rem;">({esc_html(lado_tl)} · {esc_html(mec_tl)})</span>'
                    f'{rec_badge}'
                    f'</div>'
                    f'</div>'
                    f'<div style="display:flex; align-items:center; gap:8px;">'
                    f'<span class="font-mono-hud" style="color:#f8fafc; font-size:0.85rem; font-weight:800;">{dias_tl} d baja</span>'
                    f'<span class="status-pill {pill_tl}">{esc_html(est_tl)}</span>'
                    f'</div>'
                    f'</div>'
                )
            st.markdown("".join(timeline_cards), unsafe_allow_html=True)

            df_l["Mecanismo"] = df_l.get("contacto", pd.Series("", index=df_l.index)).apply(
                lambda c: "Contacto" if str(c).strip().lower() in ("sí", "si") else "Sin contacto"
            )
            df_l["dias_baja_display"] = df_l.apply(
                lambda r: f"{int(r['dias_baja_real'])} (Activa)" if r.get("estado") == "Activa" else str(int(r["dias_baja_real"])),
                axis=1,
            )
            df_mostrar_med = df_l[["id_sesion", "tipo", "zona", "lado", "Mecanismo", "estado", "dias_baja_display"]].sort_values("id_sesion", ascending=False)
            df_mostrar_med = df_mostrar_med.rename(columns={
                "id_sesion": "FECHA",
                "tipo": "TIPO DE LESIÓN",
                "zona": "ZONA",
                "lado": "LADO",
                "Mecanismo": "MECANISMO",
                "estado": "ESTADO",
                "dias_baja_display": "DÍAS DE BAJA",
            })
            mostrar_tabla_moderna(df_mostrar_med.fillna("-").style.hide(axis="index"))


