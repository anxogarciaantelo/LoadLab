import streamlit as st
import pandas as pd
import numpy as np
from datetime import date, datetime, timedelta
import calendar
import re
from collections import Counter
import plotly.express as px
import plotly.graph_objects as go

# Importar nuestras herramientas y base de datos compartida
from utils.auth_guard import verificar_acceso_pagina
from utils.load_engine import (
    ACWR_DANGER,
    ACWR_LOW,
    ACWR_SWEET_MAX,
    analizar_ondulacion_md_temporada,
    calcular_auto_md_semana,
    calcular_eficiencia_media_df,
    calcular_microciclo_vivo_90,
    calcular_monotonia_7d,
    calcular_readiness_df,
    calcular_referencias_partido_90,
    calcular_resumen_temporada,
    calcular_zscore_wellness,
    calcular_zscores_eficiencia,
    color_ratio_ac,
    color_readiness,
    es_microciclo_visible,
    evaluar_alertas_carga,
    evaluar_alertas_eficiencia,
    evaluar_alertas_readiness,
    evaluar_estado_baremo_pct,
    extraer_distancia_sprint_df,
    limpiar_nombre,
    normalizar_md_baremo,
    obtener_baremos_xmd,
    obtener_estado_simulador_ewma,
    obtener_ewma_fecha,
    obtener_minutos_ref_partido,
    obtener_perfil_simulador_md,
    obtener_ref_partido_jugador_90,
    proyectar_sesion_ewma,
    safe_bool,
    safe_float,
)
from utils.math_helpers import (
    aplicar_imputacion_gps_global,
    construir_mapa_columnas,
    detectar_factores_gps,
    emparejar_nombre,
    esc_html,
    extraer_minutos,
    get_default_config_mapeo,
    leer_archivo_tabular,
    obtener_clima,
    obtener_firma_datos_sesion,
    obtener_numero_semana,
    obtener_rango_fechas_semana,
    obtener_valor_col,
    render_estado_vacio,
    render_kpi_elite,
    resolver_columna,
    validar_columnas_excel,
)
from utils.pdf_generator import generar_pdf_completo, generar_pdf_microciclo
from utils.ui_components import (
    material_icon,
    render_alert_card,
    render_empty_state,
    render_kpi_card,
    render_section_header,
)
from database.db_manager import guardar_datos, reconstruir_dataframes_globales

# --- COMPROBACIÓN DE SEGURIDAD Y SESIÓN ---
verificar_acceso_pagina()

sesiones_crono = sorted(st.session_state.sesiones, key=lambda x: x["fecha"])
conteo_entrenos = 0
conteo_amistosos = 0
conteo_liga = 0
conteo_copa = 0

for s in sesiones_crono:
    if s["tipo"] == "Entrenamiento":
        conteo_entrenos += 1
        s["nombre_dinamico"] = f"Sesión {conteo_entrenos}"
        turno_s = str(s.get("competicion") or "").strip()
        desc_s = s.get("descripcion", "")
        s["subtitulo_dinamico"] = f"{desc_s} · {turno_s}" if turno_s else desc_s
    elif s["tipo"] == "Partido Amistoso":
        conteo_amistosos += 1
        s["nombre_dinamico"] = f"Partido Amistoso {conteo_amistosos}"
        s["subtitulo_dinamico"] = f"vs {s.get('rival', 'Rival')}"
    elif s["tipo"] == "Partido Oficial":
        comp = s.get("competicion", "Liga")
        if comp == "Liga":
            conteo_liga += 1
            s["nombre_dinamico"] = f"Jornada {conteo_liga}"
        elif comp == "Copa":
            conteo_copa += 1
            s["nombre_dinamico"] = f"Ronda {conteo_copa}"
        s["subtitulo_dinamico"] = f"vs {s.get('rival', 'Rival')}"
 
st.subheader(":material/calendar_month: Entrenamiento")

vistas_ent = [
    ":material/calendar_view_month: Calendario",
    ":material/emoji_events: Temporada",
    ":material/sync: Microciclos",
    ":material/list_alt: Sesiones",
    ":material/science: Simulador de Carga",
]
if st.session_state.get("ent_vista_selector") not in vistas_ent:
    st.session_state["ent_vista_selector"] = vistas_ent[0]
vista_ent_sel = st.segmented_control(
    "Sección de Entrenamiento",
    vistas_ent,
    default=vistas_ent[0],
    selection_mode="single",
    required=True,
    label_visibility="collapsed",
    width="stretch",
    key="ent_vista_selector",
) or vistas_ent[0]
min_ref_ent = obtener_minutos_ref_partido(st.session_state.get("config_mapeo"))

if vista_ent_sel == vistas_ent[0]:
    @st.fragment
    def _render_calendario_entreno_fragment():
        # 1. ESTADO DE NAVEGACIÓN DEL CALENDARIO
        if 'cal_offset' not in st.session_state:
            st.session_state.cal_offset = 0

        hoy = date.today()
        mes_actual = hoy.month - 1 + st.session_state.cal_offset
        year = hoy.year + mes_actual // 12
        month = mes_actual % 12 + 1
        
        meses_nombres = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
        
        # Botones de navegación del mes
        c_nav1, c_nav2, c_nav3 = st.columns([1, 3, 1])
        if c_nav1.button(":material/chevron_left:", type="secondary", use_container_width=True, key="cal_prev_mes"):
            st.session_state.cal_offset -= 1
            st.rerun(scope="fragment")
        with c_nav2:
            ico_cal = material_icon("calendar_month", size="1.2rem", color="#C5A059")
            st.markdown(
                f"<h4 style='text-align: center; color: #f8fafc; margin-top: 0; margin-bottom: 10px; font-size: 1.15rem; text-transform: uppercase; font-weight: 800; letter-spacing: 1px; display: flex; align-items: center; justify-content: center; gap: 7px;'>{ico_cal}<span>{meses_nombres[month]} {year}</span></h4>",
                unsafe_allow_html=True,
            )
        if c_nav3.button(":material/chevron_right:", type="secondary", use_container_width=True, key="cal_next_mes"):
            st.session_state.cal_offset += 1
            st.rerun(scope="fragment")
        
        cal = calendar.monthcalendar(year, month)
        dias_semana = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        hoy_str = str(date.today())
        
        # --- ESTRUCTURA CSS Y CABECERAS ---
        html_cal = """
        <style>
        .cal-week-row { background-color: #0b0e14; border: 1px solid #1c1f26; border-radius: 10px; padding: 6px; margin-bottom: 6px; box-shadow: 0 2px 6px rgba(0,0,0,0.2); display: grid; grid-template-columns: 45px repeat(7, 1fr); gap: 6px; }
        .cal-micro { display: flex; flex-direction: column; align-items: center; justify-content: center; border-right: 1px solid #1c1f26; padding-right: 4px; }
        .cal-day { background-color: #111318; padding: 6px; border-radius: 6px; min-height: 80px; display: flex; flex-direction: column; align-items: center; border: 1px solid transparent; transition: border-color 0.2s; }
        .cal-day:hover { border-color: #334155; }
        .cal-day.hoy { border-color: #C5A059; background-color: #161922; }
        .cal-day-num { color: #f8fafc; font-weight: 800; font-size: 1rem; margin-bottom: 4px; }
        .cal-badge { color: white; font-size: 0.7rem; font-weight: 800; padding: 4px; border-radius: 4px; margin-top: 4px; width: 100%; box-sizing: border-box; line-height: 1.1; box-shadow: 0 2px 4px rgba(0,0,0,0.2); display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; }
        .cal-badge span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; width: 100%; }
        .cal-badge-sub { font-size: 0.6rem; font-weight: 600; margin-top: 2px; }
        </style>
        <div style='display: grid; grid-template-columns: 45px repeat(7, 1fr); gap: 6px; text-align: center; margin-bottom: 6px; align-items: end;'>
        """
        html_cal += "<div></div>" # Espacio vacío sobre la columna de microciclos
        for d in dias_semana:
            html_cal += f"<div style='color: #C5A059; font-weight: 800; font-size: 0.75rem; text-transform: uppercase; padding-bottom: 6px; border-bottom: 1px solid #1c1f26;'>{d}</div>"
        html_cal += "</div>"
        
        # --- MAPA CRONOLÓGICO DE MICROCICLOS ---
        semanas_unicas_cal = set()
        for s in st.session_state.sesiones:
            semanas_unicas_cal.add(obtener_numero_semana(s["fecha"]))
        mapa_micros_cal = {n_sem: i + 1 for i, n_sem in enumerate(sorted(list(semanas_unicas_cal)))}
        
        # --- FILAS DE SEMANAS ---
        for week in cal:
            dia_sem = next((d for d in week if d != 0), None)
            num_sem = obtener_numero_semana(f"{year}-{month:02d}-{dia_sem:02d}") if dia_sem else 0
            micro_relativo = mapa_micros_cal.get(num_sem)
            
            html_cal += "<div class='cal-week-row'>"
            
            if micro_relativo is not None:
                html_cal += f"<div class='cal-micro'><span style='font-size: 0.6rem; font-weight: 800; text-transform: uppercase; color: #94a3b8; margin-bottom: 2px;'>Micro</span><span style='font-size: 1.3rem; font-weight: 900; color: #C5A059; line-height: 1;'>{micro_relativo}</span></div>"
            else:
                html_cal += "<div></div>"

            for day in week:
                if day == 0:
                    html_cal += "<div style='background-color: transparent;'></div>"
                else:
                    fecha_str = f"{year}-{month:02d}-{day:02d}"
                    clase_hoy = " hoy" if fecha_str == hoy_str else ""
                    
                    sesiones_dia = [s for s in st.session_state.sesiones if s["fecha"] == fecha_str]
                    contenido_extra = ""
                    
                    if sesiones_dia:
                        for s in sesiones_dia:
                            nom = s.get("nombre_dinamico", s.get("tipo", ""))
                            if "Partido" in s.get("tipo", ""):
                                color_badge = "#dc2626" 
                                sub = s.get('rival', 'Rival')
                            else:
                                color_badge = "#10b981" 
                                turno_s = str(s.get("competicion") or "").strip()
                                sub = f"{s.get('descripcion', 'TD')} · {turno_s}" if turno_s else s.get('descripcion', 'TD')
                                
                            nom_esc = esc_html(nom)
                            sub_esc = esc_html(sub)
                            contenido_extra += f"<div class='cal-badge' style='background-color: {color_badge};' title='{nom_esc} | {sub_esc}'><span>{nom_esc}</span><span class='cal-badge-sub'>{sub_esc}</span></div>"
                    
                    html_cal += f"<div class='cal-day{clase_hoy}'><span class='cal-day-num'>{day}</span>{contenido_extra}</div>"
            
            html_cal += "</div>" 
            
        st.markdown(html_cal, unsafe_allow_html=True)

    _render_calendario_entreno_fragment()

    st.markdown("---")
    with st.expander(":material/date_range: Planificar semana", expanded=False):
        hoy_plan = date.today()
        if "plan_sem_fecha_ref" not in st.session_state:
            st.session_state["plan_sem_fecha_ref"] = hoy_plan

        c_ps1, c_ps2, c_ps3 = st.columns([2.0, 1.0, 1.0])
        if c_ps2.button(":material/today: Semana actual", type="secondary", use_container_width=True, key="btn_plan_sem_actual"):
            st.session_state["plan_sem_fecha_ref"] = hoy_plan
            st.rerun()
        if c_ps3.button(":material/event_upcoming: Próxima semana", type="secondary", use_container_width=True, key="btn_plan_sem_prox"):
            st.session_state["plan_sem_fecha_ref"] = hoy_plan + timedelta(days=7)
            st.rerun()
        fecha_ref_plan = c_ps1.date_input(
            "Semana a planificar (selecciona cualquier día de la semana):",
            key="plan_sem_fecha_ref",
        )

        lunes_plan = fecha_ref_plan - timedelta(days=fecha_ref_plan.weekday())
        domingo_plan = lunes_plan + timedelta(days=6)
        lunes_plan_str = lunes_plan.strftime("%Y-%m-%d")
        st.caption(
            f"Microciclo seleccionado: **Lunes {lunes_plan.strftime('%d/%m/%Y')}** – **Domingo {domingo_plan.strftime('%d/%m/%Y')}**"
        )

        dias_sem_plan = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        mds_plan_opts = ["MD+1", "MD+2", "MD-5", "MD-4", "MD-3", "MD-2", "MD-1", "TD", "MD-6", "Post-Partido"]
        tipos_plan_opts = ["Entrenamiento", "Partido Oficial", "Partido Amistoso", "Descanso"]

        ses_por_fecha_plan = {}
        fechas_partidos_plan = []
        for s_ex in st.session_state.sesiones:
            f_ex = str(s_ex.get("fecha", ""))[:10]
            ses_por_fecha_plan.setdefault(f_ex, []).append(s_ex)
            if "Partido" in str(s_ex.get("tipo", "")):
                fechas_partidos_plan.append(f_ex)

        tipos_actuales_plan = []
        for i_d in range(7):
            d_obj = lunes_plan + timedelta(days=i_d)
            d_str = d_obj.strftime("%Y-%m-%d")
            k_tipo = f"plan_tipo_{lunes_plan_str}_{i_d}"
            if k_tipo not in st.session_state:
                ses_ex_d = ses_por_fecha_plan.get(d_str, [])
                if ses_ex_d:
                    if any(sx.get("tipo") == "Partido Oficial" for sx in ses_ex_d):
                        def_t = "Partido Oficial"
                    elif any(sx.get("tipo") == "Partido Amistoso" for sx in ses_ex_d):
                        def_t = "Partido Amistoso"
                    else:
                        def_t = "Entrenamiento"
                else:
                    def_t = "Descanso" if i_d == 0 else ("Partido Oficial" if i_d == 6 else "Entrenamiento")
                st.session_state[k_tipo] = def_t
            tipos_actuales_plan.append(st.session_state[k_tipo])

        auto_mds_plan = calcular_auto_md_semana(lunes_plan, tipos_actuales_plan, fechas_partidos_plan)
        sig_plan = (lunes_plan_str, tuple(tipos_actuales_plan))
        if st.session_state.get("_plan_sem_last_sig") != sig_plan:
            for i_d in range(7):
                md_auto_raw = "MD+1" if auto_mds_plan[i_d] == "MD+1C" else auto_mds_plan[i_d]
                md_auto = md_auto_raw if md_auto_raw in mds_plan_opts else "TD"
                st.session_state[f"plan_md_{lunes_plan_str}_{i_d}"] = md_auto
                st.session_state[f"plan_md2_{lunes_plan_str}_{i_d}"] = md_auto
            st.session_state["_plan_sem_last_sig"] = sig_plan

        for i_d in range(7):
            k_md = f"plan_md_{lunes_plan_str}_{i_d}"
            k_md2 = f"plan_md2_{lunes_plan_str}_{i_d}"
            md_auto_raw = "MD+1" if auto_mds_plan[i_d] == "MD+1C" else auto_mds_plan[i_d]
            md_auto = md_auto_raw if md_auto_raw in mds_plan_opts else "TD"
            if k_md not in st.session_state or st.session_state[k_md] not in mds_plan_opts:
                st.session_state[k_md] = md_auto
            if k_md2 not in st.session_state or st.session_state[k_md2] not in mds_plan_opts:
                st.session_state[k_md2] = md_auto

        # Vista previa horizontal en tiempo real de los 7 días y su etiqueta MD
        html_prev = "<div style='display:grid; grid-template-columns:repeat(7,1fr); gap:6px; margin:8px 0 14px 0;'>"
        for i_d in range(7):
            d_obj = lunes_plan + timedelta(days=i_d)
            t_cur = tipos_actuales_plan[i_d]
            if t_cur == "Descanso":
                chip_txt, chip_col = "Descanso", "#475569"
            elif "Partido" in t_cur:
                riv_cur = str(st.session_state.get(f"plan_rival_{lunes_plan_str}_{i_d}", "") or "").strip()
                chip_txt = f"MD · {riv_cur}" if riv_cur else "MD (Partido)"
                chip_col = "#dc2626"
            else:
                md_cur = st.session_state.get(f"plan_md_{lunes_plan_str}_{i_d}", auto_mds_plan[i_d])
                dob_cur = st.session_state.get(f"plan_doble_{lunes_plan_str}_{i_d}", False)
                md2_cur = st.session_state.get(f"plan_md2_{lunes_plan_str}_{i_d}", md_cur)
                chip_txt = f"{md_cur} / {md2_cur}" if dob_cur else md_cur
                chip_col = "#10b981"
            html_prev += (
                f"<div style='background:#111318; border:1px solid rgba(255,255,255,0.08); border-top:3px solid {chip_col}; "
                f"border-radius:8px; padding:6px 4px; text-align:center;'>"
                f"<div style='font-size:0.65rem; color:#94a3b8; font-weight:800; text-transform:uppercase;'>{dias_sem_plan[i_d][:3]} {d_obj.strftime('%d/%m')}</div>"
                f"<div style='font-size:0.74rem; color:#f8fafc; font-weight:800; margin-top:3px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;'>{esc_html(chip_txt)}</div>"
                f"</div>"
            )
        html_prev += "</div>"
        st.markdown(html_prev, unsafe_allow_html=True)

        # Rejilla vertical compacta de 7 filas (Lunes a Domingo)
        ch_d, ch_t, ch_m, ch_e = st.columns([1.15, 1.35, 1.30, 2.20])
        lbl_hdr_css = "font-size:0.7rem; font-weight:800; color:#94a3b8; text-transform:uppercase; letter-spacing:0.5px; padding-bottom:4px;"
        ch_d.markdown(f"<div style='{lbl_hdr_css}'>Día / Fecha</div>", unsafe_allow_html=True)
        ch_t.markdown(f"<div style='{lbl_hdr_css}'>Tipo de sesión</div>", unsafe_allow_html=True)
        ch_m.markdown(f"<div style='{lbl_hdr_css}'>Match Day / Rival</div>", unsafe_allow_html=True)
        ch_e.markdown(f"<div style='{lbl_hdr_css}'>Detalles</div>", unsafe_allow_html=True)

        for i_d in range(7):
            d_obj = lunes_plan + timedelta(days=i_d)
            d_str = d_obj.strftime("%Y-%m-%d")
            ses_ex_d = ses_por_fecha_plan.get(d_str, [])
            c_dia, c_tipo, c_md, c_extra = st.columns([1.15, 1.35, 1.30, 2.20], vertical_alignment="center")

            with c_dia:
                badge_ex = (
                    f"<span style='font-size:0.68rem; color:#C5A059; font-weight:700; margin-left:4px;'>· {len(ses_ex_d)} reg.</span>"
                    if ses_ex_d
                    else ""
                )
                st.markdown(
                    f"<div style='line-height:1.25;'><strong style='color:#f8fafc; font-size:0.86rem;'>{esc_html(dias_sem_plan[i_d])}</strong> "
                    f"<span class='font-mono-hud' style='color:#94a3b8; font-size:0.78rem;'>· {esc_html(d_obj.strftime('%d/%m'))}</span>{badge_ex}</div>",
                    unsafe_allow_html=True,
                )

            with c_tipo:
                t_sel = st.selectbox(
                    "Tipo de sesión:",
                    tipos_plan_opts,
                    key=f"plan_tipo_{lunes_plan_str}_{i_d}",
                    label_visibility="collapsed",
                )

            with c_md:
                if t_sel == "Entrenamiento":
                    st.selectbox(
                        "Match Day:",
                        mds_plan_opts,
                        key=f"plan_md_{lunes_plan_str}_{i_d}",
                        label_visibility="collapsed",
                    )
                elif "Partido" in t_sel:
                    st.text_input(
                        "Rival:",
                        key=f"plan_rival_{lunes_plan_str}_{i_d}",
                        placeholder="Nombre del rival",
                        label_visibility="collapsed",
                    )
                else:
                    st.markdown("<span style='color:#64748b; font-size:0.82rem;'>—</span>", unsafe_allow_html=True)

            with c_extra:
                if t_sel == "Entrenamiento":
                    c_d1, c_d2 = st.columns([0.95, 1.25], vertical_alignment="center")
                    doble_on = c_d1.checkbox("Doble sesión", key=f"plan_doble_{lunes_plan_str}_{i_d}")
                    if doble_on:
                        c_d2.selectbox(
                            "Match Day:",
                            mds_plan_opts,
                            key=f"plan_md2_{lunes_plan_str}_{i_d}",
                            label_visibility="collapsed",
                        )
                elif t_sel == "Partido Oficial":
                    c_p1, c_p2 = st.columns([0.95, 1.25], vertical_alignment="center")
                    c_p1.selectbox(
                        "Competición:",
                        ["Liga", "Copa"],
                        key=f"plan_comp_{lunes_plan_str}_{i_d}",
                        label_visibility="collapsed",
                    )
                    c_p2.radio(
                        "Condición:",
                        ["Casa", "Fuera"],
                        horizontal=True,
                        key=f"plan_cond_{lunes_plan_str}_{i_d}",
                        label_visibility="collapsed",
                    )
                elif t_sel == "Partido Amistoso":
                    st.radio(
                        "Condición:",
                        ["Casa", "Fuera"],
                        horizontal=True,
                        key=f"plan_cond_{lunes_plan_str}_{i_d}",
                        label_visibility="collapsed",
                    )
                else:
                    st.markdown("<span style='color:#64748b; font-size:0.78rem;'>Día de descanso</span>", unsafe_allow_html=True)

            if i_d < 6:
                st.markdown("<div style='border-bottom:1px solid rgba(255,255,255,0.05); margin:3px 0 5px 0;'></div>", unsafe_allow_html=True)

        if st.button(":material/event_available: Crear sesiones de la semana", type="primary", use_container_width=True, key=f"btn_crear_sem_{lunes_plan_str}"):
            ses_a_crear = []
            omitidas_dup = 0
            rivales_db_p = st.session_state.get("rivales_guardados", {})
            ciudad_local_p = st.session_state.get("ubicacion_local", "")

            for i_d in range(7):
                d_obj = lunes_plan + timedelta(days=i_d)
                d_str = d_obj.strftime("%Y-%m-%d")
                t_sel = st.session_state.get(f"plan_tipo_{lunes_plan_str}_{i_d}", "Descanso")
                if t_sel == "Descanso":
                    continue

                ses_ex_d = [s for s in st.session_state.sesiones if str(s.get("fecha", ""))[:10] == d_str]
                if t_sel == "Entrenamiento":
                    md_1 = st.session_state.get(f"plan_md_{lunes_plan_str}_{i_d}", "TD")
                    doble_on = bool(st.session_state.get(f"plan_doble_{lunes_plan_str}_{i_d}", False))
                    turnos_ex = {
                        str(s.get("competicion") or "").strip()
                        for s in ses_ex_d
                        if s.get("tipo") == "Entrenamiento"
                    }
                    if not doble_on:
                        if ses_ex_d and any(s.get("tipo") == "Entrenamiento" for s in ses_ex_d) and "" in turnos_ex:
                            omitidas_dup += 1
                        elif any(s.get("tipo") == "Entrenamiento" and str(s.get("descripcion") or "").strip() == md_1 and str(s.get("competicion") or "").strip() == "" for s in ses_ex_d):
                            omitidas_dup += 1
                        else:
                            ses_a_crear.append({
                                "fecha": d_str, "tipo": "Entrenamiento", "descripcion": md_1,
                                "competicion": "", "rival": "", "condicion": "Casa", "ciudad_manual": "",
                            })
                    else:
                        md_2 = st.session_state.get(f"plan_md2_{lunes_plan_str}_{i_d}", md_1)
                        for turno_lbl, md_t in (("Mañana", md_1), ("Tarde", md_2)):
                            if turno_lbl in turnos_ex:
                                omitidas_dup += 1
                            else:
                                ses_a_crear.append({
                                    "fecha": d_str, "tipo": "Entrenamiento", "descripcion": md_t,
                                    "competicion": turno_lbl, "rival": "", "condicion": "Casa", "ciudad_manual": "",
                                })
                else:
                    if any("Partido" in str(s.get("tipo", "")) for s in ses_ex_d):
                        omitidas_dup += 1
                        continue
                    riv_s = str(st.session_state.get(f"plan_rival_{lunes_plan_str}_{i_d}", "") or "").strip()
                    comp_s = st.session_state.get(f"plan_comp_{lunes_plan_str}_{i_d}", "Liga") if t_sel == "Partido Oficial" else ""
                    cond_s = st.session_state.get(f"plan_cond_{lunes_plan_str}_{i_d}", "Casa")
                    ses_a_crear.append({
                        "fecha": d_str, "tipo": t_sel, "descripcion": "",
                        "competicion": comp_s, "rival": riv_s, "condicion": cond_s, "ciudad_manual": "",
                    })

            if ses_a_crear:
                with st.spinner("Sincronizando clima y guardando sesiones de la semana..."):
                    for s_new in ses_a_crear:
                        ciudad_obj = ciudad_local_p
                        if s_new["tipo"] != "Entrenamiento" and s_new["condicion"] == "Fuera":
                            r_info = rivales_db_p.get(s_new["rival"], {})
                            if isinstance(r_info, dict) and r_info.get("ciudad"):
                                ciudad_obj = r_info.get("ciudad")
                        clima_d = obtener_clima(ciudad_obj, s_new["fecha"]) if ciudad_obj else None
                        st.session_state.sesiones.append({
                            "fecha": s_new["fecha"],
                            "tipo": s_new["tipo"],
                            "descripcion": s_new["descripcion"],
                            "competicion": s_new["competicion"],
                            "rival": s_new["rival"],
                            "condicion": s_new["condicion"],
                            "ciudad_manual": s_new["ciudad_manual"],
                            "clima": clima_d,
                            "disponibilidad": {},
                            "informe_generado": False,
                            "datos_informe": [],
                        })
                    guardar_datos(modulo="sesiones")
                msg_ok = f":material/check_circle: {len(ses_a_crear)} sesión(es) creada(s) en la semana."
                if omitidas_dup:
                    msg_ok += f" ({omitidas_dup} omitida(s) por ya existir en esa fecha/turno)."
                st.success(msg_ok)
                st.rerun()
            else:
                st.info(":material/info: No se crearon sesiones nuevas (todos los días son Descanso o ya existían en esas fechas).")

    with st.expander(":material/add_circle: Añadir o editar sesión individual", expanded=False):
        st.caption("Añade un evento individual a la izquierda o modifica/elimina los existentes a la derecha.")
        col_izq_add, col_der_edit = st.columns(2, gap="large")

        with col_izq_add:
            with st.container(border=True):
                st.markdown("#### :material/calendar_month: 1. Fecha del Evento")
                dia_clicado = st.date_input("Selecciona una fecha:", date.today(), key="add_ind_fecha")
                fecha_formateada = dia_clicado.strftime("%d-%m-%Y")

                sesiones_en_fecha = [s for s in st.session_state.sesiones if s["fecha"] == str(dia_clicado)]
                if sesiones_en_fecha:
                    st.info(f":material/info: Ya hay {len(sesiones_en_fecha)} evento(s) el {fecha_formateada}.")
                else:
                    st.success(f":material/check_circle: Día libre el {fecha_formateada}. Listo para programar.")

            with st.container(border=True):
                st.markdown("#### :material/settings: 2. Detalles de la Sesión")
                tipo_nuevo = st.selectbox("Tipo de Evento:", ["Entrenamiento", "Partido Oficial", "Partido Amistoso"], key="add_ind_tipo")

                desc_nuevo = ""
                comp_nuevo = ""
                rival_nuevo = ""
                condicion_nuevo = "Casa"
                ciudad_manual_nuevo = ""

                if tipo_nuevo == "Entrenamiento":
                    col_t1, col_t2 = st.columns(2)
                    desc_nuevo = col_t1.selectbox(
                        "Match Day:",
                        ["MD-6", "MD-5", "MD-4", "MD-3", "MD-2", "MD-1", "MD+1", "MD+2", "TD", "Post-Partido"],
                        key="add_ind_md",
                    )
                    turnos_ocupados = {
                        str(s.get("competicion") or "").strip()
                        for s in sesiones_en_fecha
                        if s.get("tipo") == "Entrenamiento"
                    }
                    idx_turno_def = 0
                    if sesiones_en_fecha:
                        if "Mañana" in turnos_ocupados and "Tarde" not in turnos_ocupados:
                            idx_turno_def = 2
                        elif "Tarde" in turnos_ocupados and "Mañana" not in turnos_ocupados:
                            idx_turno_def = 1
                        elif "" in turnos_ocupados:
                            idx_turno_def = 2 if "Tarde" not in turnos_ocupados else 1
                    turno_nuevo = col_t2.selectbox("Turno (dobles sesiones):", ["Única", "Mañana", "Tarde"], index=idx_turno_def, key="add_ind_turno")
                    comp_nuevo = "" if turno_nuevo == "Única" else turno_nuevo
                    if sesiones_en_fecha:
                        st.caption("Si es una doble sesión en el mismo día, elige Mañana o Tarde para diferenciarlas.")
                else:
                    if tipo_nuevo == "Partido Oficial":
                        comp_nuevo = st.selectbox("Competición:", ["Liga", "Copa"], key="add_ind_comp")

                    col_r1, col_r2 = st.columns(2)
                    rival_nuevo = col_r1.text_input("Rival:", key="add_ind_rival")
                    condicion_nuevo = col_r2.radio("Condición:", ["Casa", "Fuera"], horizontal=True, key="add_ind_cond")

                    if condicion_nuevo == "Fuera":
                        rivales_db = st.session_state.get("rivales_guardados", {})
                        if rival_nuevo and rival_nuevo not in rivales_db:
                            st.info(":material/info: Rival no guardado en la BBDD.")
                            ciudad_manual_nuevo = st.text_input("Ciudad (Necesario para clima autom.):", key="add_ind_ciudad")

                if st.button(":material/save: Guardar Sesión", use_container_width=True, type="primary", key="btn_save_ind_ses"):
                    if tipo_nuevo == "Entrenamiento":
                        claves_existentes = {
                            (str(s.get("descripcion") or "").strip(), str(s.get("competicion") or "").strip())
                            for s in st.session_state.sesiones
                            if s.get("fecha") == str(dia_clicado) and s.get("tipo") == "Entrenamiento"
                        }
                        if (desc_nuevo, comp_nuevo) in claves_existentes:
                            for cand_turno in ("Tarde", "Mañana", "Sesión 2", "Sesión 3"):
                                if (desc_nuevo, cand_turno) not in claves_existentes:
                                    comp_nuevo = cand_turno
                                    st.info(f":material/info: Ya existía un entrenamiento igual en esta fecha; se asignó el turno '{comp_nuevo}' para no sobrescribirlo.")
                                    break

                    ciudad_objetivo = st.session_state.get("ubicacion_local", "")

                    if tipo_nuevo != "Entrenamiento" and condicion_nuevo == "Fuera":
                        rival_info = st.session_state.get("rivales_guardados", {}).get(rival_nuevo, {})
                        if isinstance(rival_info, dict) and rival_info.get("ciudad"):
                            ciudad_objetivo = rival_info.get("ciudad")
                        elif ciudad_manual_nuevo:
                            ciudad_objetivo = ciudad_manual_nuevo

                    clima_data = None
                    if ciudad_objetivo:
                        with st.spinner(f"Sincronizando clima para {ciudad_objetivo}..."):
                            clima_data = obtener_clima(ciudad_objetivo, str(dia_clicado))

                    st.session_state.sesiones.append({
                        "fecha": str(dia_clicado),
                        "tipo": tipo_nuevo,
                        "descripcion": desc_nuevo,
                        "competicion": comp_nuevo,
                        "rival": rival_nuevo,
                        "condicion": condicion_nuevo,
                        "ciudad_manual": ciudad_manual_nuevo,
                        "clima": clima_data,
                        "disponibilidad": {},
                        "informe_generado": False,
                        "datos_informe": []
                    })
                    guardar_datos(modulo="sesiones")
                    st.success("¡Evento creado en el calendario!")
                    st.rerun()

        with col_der_edit:
            if st.session_state.sesiones:
                with st.container(border=True):
                    st.markdown("#### :material/edit_calendar: 3. Modificar o Eliminar Sesión Existente")
                    sesiones_ordenadas_ed = sorted(
                        enumerate(st.session_state.sesiones),
                        key=lambda x: x[1]["fecha"],
                        reverse=True
                    )
                    opciones_ed = {
                        idx_s: (
                            f"{s_obj['fecha']} | {s_obj.get('nombre_dinamico', s_obj['tipo'])} "
                            f"({s_obj.get('rival') if 'Partido' in s_obj['tipo'] else s_obj.get('subtitulo_dinamico', s_obj.get('descripcion', 'TD'))})"
                        )
                        for idx_s, s_obj in sesiones_ordenadas_ed
                    }
                    idx_sel_ed = st.selectbox(
                        "Selecciona el evento a gestionar:",
                        options=list(opciones_ed.keys()),
                        format_func=lambda x: opciones_ed[x],
                        key="sel_edit_sesion_add"
                    )
                    ses_ed = st.session_state.sesiones[idx_sel_ed]

                    fecha_ed_actual = datetime.strptime(ses_ed["fecha"], "%Y-%m-%d").date()
                    nueva_fecha_ed = st.date_input("Fecha del Evento:", value=fecha_ed_actual, key=f"f_ed_{idx_sel_ed}")

                    tipos_lista = ["Entrenamiento", "Partido Oficial", "Partido Amistoso"]
                    idx_t = tipos_lista.index(ses_ed["tipo"]) if ses_ed.get("tipo") in tipos_lista else 0
                    nuevo_tipo_ed = st.selectbox("Tipo de Evento:", tipos_lista, index=idx_t, key=f"t_ed_{idx_sel_ed}")

                    nueva_desc_ed = ""
                    nueva_comp_ed = ""
                    nuevo_rival_ed = ""
                    nueva_cond_ed = "Casa"
                    nueva_ciudad_ed = ses_ed.get("ciudad_manual", "")

                    if nuevo_tipo_ed == "Entrenamiento":
                        mds_lista = ["MD-6", "MD-5", "MD-4", "MD-3", "MD-2", "MD-1", "MD+1", "MD+2", "TD", "Post-Partido"]
                        desc_actual_ed = "MD+1" if ses_ed.get("descripcion") == "MD+1C" else ses_ed.get("descripcion")
                        idx_md = mds_lista.index(desc_actual_ed) if desc_actual_ed in mds_lista else 8
                        col_emd1, col_emd2 = st.columns(2)
                        nueva_desc_ed = col_emd1.selectbox("Match Day:", mds_lista, index=idx_md, key=f"md_ed_{idx_sel_ed}")
                        turno_actual_ed = str(ses_ed.get("competicion") or "").strip()
                        turnos_ed = ["Única", "Mañana", "Tarde"]
                        if turno_actual_ed and turno_actual_ed not in turnos_ed:
                            turnos_ed.append(turno_actual_ed)
                        idx_turno_ed = turnos_ed.index(turno_actual_ed) if turno_actual_ed in turnos_ed else 0
                        turno_sel_ed = col_emd2.selectbox("Turno:", turnos_ed, index=idx_turno_ed, key=f"turno_ed_{idx_sel_ed}")
                        nueva_comp_ed = "" if turno_sel_ed == "Única" else turno_sel_ed
                    else:
                        if nuevo_tipo_ed == "Partido Oficial":
                            comps_lista = ["Liga", "Copa"]
                            idx_c = comps_lista.index(ses_ed.get("competicion")) if ses_ed.get("competicion") in comps_lista else 0
                            nueva_comp_ed = st.selectbox("Competición:", comps_lista, index=idx_c, key=f"comp_ed_{idx_sel_ed}")
                        c_er1, c_er2 = st.columns(2)
                        nuevo_rival_ed = c_er1.text_input("Rival:", value=ses_ed.get("rival", ""), key=f"riv_ed_{idx_sel_ed}")
                        conds_lista = ["Casa", "Fuera"]
                        idx_cond = conds_lista.index(ses_ed.get("condicion")) if ses_ed.get("condicion") in conds_lista else 0
                        nueva_cond_ed = c_er2.radio("Condición:", conds_lista, index=idx_cond, horizontal=True, key=f"cond_ed_{idx_sel_ed}")
                        if nueva_cond_ed == "Fuera":
                            nueva_ciudad_ed = st.text_input("Ciudad (Opcional):", value=ses_ed.get("ciudad_manual", ""), key=f"ciu_ed_{idx_sel_ed}")

                    c_btn_ed, c_btn_del = st.columns(2)
                    if c_btn_ed.button(":material/save: Guardar Cambios", type="primary", use_container_width=True, key=f"btn_save_ed_{idx_sel_ed}"):
                        st.session_state.sesiones[idx_sel_ed]["fecha"] = str(nueva_fecha_ed)
                        st.session_state.sesiones[idx_sel_ed]["tipo"] = nuevo_tipo_ed
                        st.session_state.sesiones[idx_sel_ed]["descripcion"] = nueva_desc_ed
                        st.session_state.sesiones[idx_sel_ed]["competicion"] = nueva_comp_ed
                        st.session_state.sesiones[idx_sel_ed]["rival"] = nuevo_rival_ed
                        st.session_state.sesiones[idx_sel_ed]["condicion"] = nueva_cond_ed
                        st.session_state.sesiones[idx_sel_ed]["ciudad_manual"] = nueva_ciudad_ed
                        guardar_datos(modulo="sesiones")
                        st.success("¡Sesión actualizada correctamente!")
                        st.rerun()

                    if c_btn_del.button(":material/delete_forever: Eliminar Sesión", type="secondary", use_container_width=True, key=f"btn_del_ed_{idx_sel_ed}"):
                        if st.session_state.get("ses_activa_idx") == idx_sel_ed:
                            st.session_state.ses_activa_idx = None
                            st.session_state.ses_activa_view = None
                        del st.session_state.sesiones[idx_sel_ed]
                        guardar_datos(modulo="sesiones")
                        st.warning("Sesión eliminada del calendario.")
                        st.rerun()

elif vista_ent_sel == vistas_ent[1]:
    if not st.session_state.sesiones:
        render_empty_state(
            "monitoring",
            "Sin datos de temporada",
            "Procesa informes en las sesiones para analizar la evolución semanal, la ondulación por Match Day y el acumulado de la plantilla.",
        )
    else:
        df_master_temp = st.session_state.get("df_master_informes", pd.DataFrame())
        baremos_temp = obtener_baremos_xmd(st.session_state.get("config_mapeo"))
        firma_temp = obtener_firma_datos_sesion()
        cache_temp = st.session_state.get("_cache_temporada_f10")

        if (
            isinstance(cache_temp, dict)
            and cache_temp.get("firma") == firma_temp
            and cache_temp.get("baremos") == baremos_temp
            and cache_temp.get("min_ref") == min_ref_ent
        ):
            resumen_temp = cache_temp["resumen"]
            ondulacion_temp = cache_temp["ondulacion"]
        else:
            resumen_temp = calcular_resumen_temporada(
                df_master_temp,
                st.session_state.sesiones,
                st.session_state.plantilla,
                baremos_xmd=baremos_temp,
                config_mapeo=st.session_state.get("config_mapeo"),
            )
            ondulacion_temp = analizar_ondulacion_md_temporada(
                df_master_temp,
                st.session_state.plantilla,
                baremos_xmd=baremos_temp,
                config_mapeo=st.session_state.get("config_mapeo"),
            )
            st.session_state["_cache_temporada_f10"] = {
                "firma": firma_temp,
                "baremos": baremos_temp,
                "min_ref": min_ref_ent,
                "resumen": resumen_temp,
                "ondulacion": ondulacion_temp,
            }

        if not resumen_temp.get("tiene_datos"):
            render_empty_state(
                "monitoring",
                "Sin datos de temporada",
                "Debes generar informes en al menos una sesión para visualizar la evolución semanal y el acumulado de la plantilla.",
            )
        else:
            df_sem_t = resumen_temp["df_semanas"]
            df_jug_t = resumen_temp["df_jugadores"]
            kpis_t = resumen_temp["kpis"]
            tiene_refs_t = bool(resumen_temp.get("tiene_referencias_90"))

            # ------------------------------------------------------------------
            # BLOQUE 1 — EVOLUCIÓN MACRO SEMANAL (CARGA × DISPONIBILIDAD)
            # ------------------------------------------------------------------
            render_section_header(
                "Evolución Macro Semanal (Carga × Disponibilidad)",
                icono="monitoring",
                subtitulo="Progresión cronológica de la carga semanal media frente a la disponibilidad de plantilla",
            )

            ses_inf_t = [s for s in st.session_state.sesiones if s.get("informe_generado")] or st.session_state.sesiones
            n_part_t = sum(1 for s in ses_inf_t if "Partido" in str(s.get("tipo", "")))
            n_ent_t = len(ses_inf_t) - n_part_t
            disp_k = kpis_t.get("disponibilidad_media")

            kt1, kt2, kt3, kt4 = st.columns(4)
            with kt1:
                render_kpi_card(
                    "Semanas",
                    f"{int(kpis_t.get('semanas_con_datos', 0))}",
                    subtitulo="Microciclos con datos",
                    icono="calendar_month",
                    color_borde="#C5A059",
                )
            with kt2:
                render_kpi_card(
                    "Sesiones",
                    f"{len(ses_inf_t)}",
                    subtitulo=f"{n_ent_t} entrenos · {n_part_t} partidos",
                    icono="fitness_center",
                    color_borde="#0ea5e9",
                )
            with kt3:
                render_kpi_card(
                    "Disponibilidad media",
                    f"{disp_k:.0f}%" if disp_k is not None else "S/D",
                    subtitulo="Plantilla disponible",
                    icono="groups",
                    color_borde="#10b981",
                )
            with kt4:
                render_kpi_card(
                    "Carga interna semanal",
                    f"{kpis_t.get('srpe_semanal_medio', 0.0):.0f} UA",
                    subtitulo="Media semanal (sRPE)",
                    icono="local_fire_department",
                    color_borde="#f59e0b",
                )

            st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
            cb1_1, cb1_2 = st.columns([1.5, 1.2])
            metricas_b1 = ["sRPE", "TD", "HSR", "Sprint", "ACC+DCC"]
            met_b1 = cb1_1.selectbox("Métrica semanal:", metricas_b1, key="temp_b1_metrica")
            es_ext_b1 = met_b1 != "sRPE"
            modo_b1 = cb1_2.radio(
                "Escala de carga:",
                ["Valor absoluto", "% vs partido"],
                horizontal=True,
                key="temp_b1_modo",
                disabled=not (es_ext_b1 and tiene_refs_t),
            )
            modo_eff_b1 = "% vs partido" if (es_ext_b1 and tiene_refs_t and modo_b1 == "% vs partido") else "Valor absoluto"
            if es_ext_b1 and not tiene_refs_t:
                st.caption("Sin partidos con GPS real para calcular el % vs partido; mostrando valor absoluto.")

            cfg_b1 = {
                "sRPE": ("sRPE", None, None, "UA", "Carga interna semanal (UA)"),
                "TD": ("TD", "TD_pct90", "TD", "km", "Distancia total semanal"),
                "HSR": ("HSR", "HSR_pct90", "HSR", "m", "HSR (>21 km/h) semanal"),
                "Sprint": ("Sprint", "Sprint_pct90", "SPRINT", "m", "Sprint (>24 km/h) semanal"),
                "ACC+DCC": ("ACC+DCC", "ACC_DCC_pct90", "ACC_DCC", "acc", "ACC + DCC (>3 m/s²) semanal"),
            }
            col_abs_1, col_pct_1, bar_key_1, unit_1, tit_1 = cfg_b1[met_b1]
            y_col_1 = col_pct_1 if modo_eff_b1 == "% vs partido" else col_abs_1
            y_unit_1 = "% vs partido" if modo_eff_b1 == "% vs partido" else unit_1

            fig_b1 = go.Figure()
            fig_b1.add_trace(
                go.Bar(
                    x=df_sem_t["Semana"],
                    y=df_sem_t[y_col_1].fillna(0.0),
                    name=f"{met_b1} ({y_unit_1})",
                    marker_color="#C5A059",
                    opacity=0.88,
                    yaxis="y",
                    hovertemplate="%{x}<br>" + esc_html(met_b1) + ": %{y:.1f} " + esc_html(y_unit_1) + "<extra></extra>",
                )
            )
            if modo_eff_b1 == "% vs partido" and bar_key_1 and bar_key_1 in baremos_temp.get("SEMANAL", {}):
                lo_s, hi_s = baremos_temp["SEMANAL"][bar_key_1]
                fig_b1.add_hrect(
                    y0=lo_s,
                    y1=hi_s,
                    fillcolor="rgba(16, 185, 129, 0.14)",
                    line_width=1,
                    line_color="rgba(16, 185, 129, 0.45)",
                    annotation_text=f"Objetivo semanal entrenos ({lo_s}–{hi_s}%)",
                    annotation_position="top left",
                )

            if df_sem_t["Disponibilidad"].notna().any():
                fig_b1.add_trace(
                    go.Scatter(
                        x=df_sem_t["Semana"],
                        y=df_sem_t["Disponibilidad"],
                        name="% Disponibilidad",
                        mode="lines+markers",
                        line=dict(color="#10b981", width=3),
                        marker=dict(size=7, color="#10b981", line=dict(width=1.5, color="#0b0e14")),
                        connectgaps=False,
                        yaxis="y2",
                        hovertemplate="%{x}<br>Disponibilidad: %{y:.0f}%<extra></extra>",
                    )
                )

            fig_b1.update_xaxes(
                type="category",
                categoryorder="array",
                categoryarray=df_sem_t["Semana"].tolist(),
                title="Semana (orden cronológico)",
            )
            fig_b1.update_layout(
                title=f"{tit_1} ({y_unit_1}) vs % Disponibilidad de Plantilla",
                yaxis=dict(title=f"{met_b1} ({y_unit_1})", rangemode="tozero"),
                yaxis2=dict(
                    title="% Disponibilidad",
                    overlaying="y",
                    side="right",
                    range=[0, 105],
                    showgrid=False,
                ),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                height=390,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                margin=dict(l=20, r=20, t=55, b=30),
            )
            st.plotly_chart(fig_b1, use_container_width=True, key="temp_macro_semanal")

            st.markdown("---")

            # ------------------------------------------------------------------
            # BLOQUE 2 — ONDULACIÓN POR MATCH DAY + INTERPRETACIÓN AUTOMÁTICA
            # ------------------------------------------------------------------
            render_section_header(
                "Ondulación y Distribución por Match Day (Cajas y Violín)",
                icono="bar_chart",
                subtitulo="Diferenciación entre días de carga, tapering pre-partido y baremos configurados",
            )

            if not ondulacion_temp.get("tiene_datos"):
                render_empty_state(
                    "bar_chart",
                    "Sin sesiones de entrenamiento por Match Day",
                    "Registra entrenamientos con datos de carga y etiqueta MD para analizar la ondulación del microciclo.",
                )
            else:
                df_md_t = ondulacion_temp["df_md"]
                mds_disp_t = ondulacion_temp["mds_disponibles"]
                tiene_refs_md = bool(ondulacion_temp.get("tiene_referencias_90"))

                cb2_1, cb2_2 = st.columns([1.5, 1.2])
                met_b2 = cb2_1.selectbox("Métrica por Match Day:", metricas_b1, key="temp_b2_metrica")
                es_ext_b2 = met_b2 != "sRPE"
                modo_b2 = cb2_2.radio(
                    "Escala Match Day:",
                    ["Valor absoluto", "% vs partido"],
                    horizontal=True,
                    key="temp_b2_modo",
                    disabled=not (es_ext_b2 and tiene_refs_md),
                )
                modo_eff_b2 = "% vs partido" if (es_ext_b2 and tiene_refs_md and modo_b2 == "% vs partido") else "Valor absoluto"

                col_abs_2, col_pct_2, bar_key_2, unit_2, _ = cfg_b1[met_b2]
                y_col_2 = col_pct_2 if modo_eff_b2 == "% vs partido" else col_abs_2
                y_unit_2 = "% vs partido" if modo_eff_b2 == "% vs partido" else unit_2

                fig_md = go.Figure()
                colores_md = {
                    "MD+1": "#64748b",
                    "MD+1C": "#0ea5e9",
                    "MD+2": "#38bdf8",
                    "MD-5": "#a855f7",
                    "MD-4": "#f59e0b",
                    "MD-3": "#ef4444",
                    "MD-2": "#10b981",
                    "MD-1": "#22c55e",
                    "TD": "#C5A059",
                }

                if modo_eff_b2 == "% vs partido" and bar_key_2:
                    los_b, his_b = [], []
                    for md_l in mds_disp_t:
                        rng_m = baremos_temp.get(normalizar_md_baremo(md_l), {}).get(bar_key_2, [0, 0])
                        los_b.append(float(rng_m[0]))
                        his_b.append(float(rng_m[1]))
                    fig_md.add_trace(
                        go.Bar(
                            x=mds_disp_t,
                            y=[max(0.0, hi_v - lo_v) for lo_v, hi_v in zip(los_b, his_b)],
                            base=los_b,
                            name="Banda objetivo (% vs partido)",
                            marker_color="rgba(16, 185, 129, 0.18)",
                            marker_line=dict(color="rgba(16, 185, 129, 0.55)", width=1),
                            width=0.72,
                            customdata=his_b,
                            hovertemplate="<b>%{x}</b><br>Objetivo Fase 9: %{base:.0f}% – %{customdata:.0f}%<extra></extra>",
                        )
                    )

                hay_traza_md = False
                for md_l in mds_disp_t:
                    sub_md = df_md_t[(df_md_t["MD_LABEL"] == md_l) & (df_md_t[y_col_2].notna()) & (df_md_t[y_col_2] > 0)][y_col_2]
                    if sub_md.empty:
                        continue
                    hay_traza_md = True
                    col_m = colores_md.get(md_l, "#C5A059")
                    fig_md.add_trace(
                        go.Violin(
                            x=[md_l] * len(sub_md),
                            y=sub_md,
                            name=md_l,
                            box_visible=True,
                            meanline_visible=True,
                            points="outliers",
                            line_color=col_m,
                            fillcolor=col_m,
                            opacity=0.55,
                            showlegend=False,
                        )
                    )

                if not hay_traza_md:
                    st.info(f"No hay registros positivos válidos de {met_b2} para los Match Days de la temporada.")
                else:
                    fig_md.update_xaxes(type="category", categoryorder="array", categoryarray=mds_disp_t, title="Match Day")
                    fig_md.update_yaxes(title=f"{met_b2} ({y_unit_2})", rangemode="tozero")
                    fig_md.update_layout(
                        title=f"Distribución por Match Day — {met_b2} ({y_unit_2})",
                        height=380,
                        plot_bgcolor="rgba(0,0,0,0)",
                        paper_bgcolor="rgba(0,0,0,0)",
                        barmode="overlay",
                        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                        margin=dict(l=20, r=20, t=55, b=30),
                    )
                    st.plotly_chart(fig_md, use_container_width=True, key="temp_ondulacion_md")

                # Panel de Interpretación Automática (cuadrícula simétrica 2x2 con ui_components)
                render_section_header(
                    "Panel de Interpretación Automática",
                    icono="psychology",
                    subtitulo="Lectura rápida de picos, descarga, baremos y dispersión por Match Day",
                    compact=True,
                )

                def _mediana_md_t(md_lbl, col_m):
                    sub_m = df_md_t[(df_md_t["MD_LABEL"] == md_lbl) & (df_md_t[col_m].notna()) & (df_md_t[col_m] > 0)][col_m]
                    return float(sub_m.median()) if not sub_m.empty else None

                def _md_lbl_ui(md_lbl):
                    return "MD+1" if md_lbl == "MD+1C" else str(md_lbl)

                # 1) Picos MD-4 / MD-3
                mds_carga_t = [m for m in mds_disp_t if m in ("MD-5", "MD-4", "MD-3", "MD-2", "MD-1", "TD", "MD+1C")]
                med_mec_t = {m: _mediana_md_t(m, "ACC+DCC") for m in mds_carga_t}
                med_mec_t = {k: v for k, v in med_mec_t.items() if v is not None}
                med_hsr_t = {m: _mediana_md_t(m, "HSR") for m in mds_carga_t}
                med_hsr_t = {k: v for k, v in med_hsr_t.items() if v is not None}
                med_td_t = {m: _mediana_md_t(m, "TD") for m in mds_carga_t}
                med_td_t = {k: v for k, v in med_td_t.items() if v is not None}

                pico_mec_t = max(med_mec_t, key=med_mec_t.get) if med_mec_t else None
                pico_ext_dict_t = med_hsr_t if med_hsr_t else med_td_t
                pico_ext_lbl_t = "HSR" if med_hsr_t else "TD"
                pico_ext_unit_t = "m" if pico_ext_lbl_t == "HSR" else "km"
                pico_ext_t = max(pico_ext_dict_t, key=pico_ext_dict_t.get) if pico_ext_dict_t else None

                if pico_mec_t is None or pico_ext_t is None:
                    card_picos = {
                        "titulo": "Picos MD-4 / MD-3",
                        "nivel": "amarillo",
                        "badge": "Sin datos",
                        "icono": "bolt",
                        "col": "#94a3b8",
                        "items": [
                            {"desc": "Faltan registros GPS por Match Day", "metric": "GPS", "lvl": "contexto"},
                            {"desc": "Requiere días con ACC+DCC y HSR/TD", "metric": "Pendiente", "lvl": "contexto"},
                        ],
                    }
                elif "MD-4" not in med_mec_t or "MD-3" not in pico_ext_dict_t:
                    card_picos = {
                        "titulo": "Picos MD-4 / MD-3",
                        "nivel": "amarillo",
                        "badge": "Sin datos",
                        "icono": "bolt",
                        "col": "#94a3b8",
                        "items": [
                            {"desc": "Muestra parcial sin MD-4 y MD-3 completos", "metric": "Parcial", "lvl": "contexto"},
                            {"desc": "Pico mecánico (ACC+DCC)", "metric": f"{_md_lbl_ui(pico_mec_t)} · {med_mec_t[pico_mec_t]:.0f}", "lvl": "contexto"},
                            {"desc": f"Pico extensivo ({pico_ext_lbl_t})", "metric": f"{_md_lbl_ui(pico_ext_t)} · {pico_ext_dict_t[pico_ext_t]:.0f} {pico_ext_unit_t}", "lvl": "contexto"},
                        ],
                    }
                elif pico_mec_t == "MD-4" and pico_ext_t == "MD-3":
                    card_picos = {
                        "titulo": "Picos MD-4 / MD-3",
                        "nivel": "verde",
                        "badge": "Óptimo",
                        "icono": "bolt",
                        "col": "#10b981",
                        "items": [
                            {"desc": "Ondulación clásica MD-4 / MD-3", "metric": "Validado", "lvl": "verde"},
                            {"desc": "Tensión (ACC+DCC)", "metric": f"MD-4 · {med_mec_t['MD-4']:.0f}", "lvl": "verde"},
                            {"desc": f"Extensivo ({pico_ext_lbl_t})", "metric": f"MD-3 · {pico_ext_dict_t['MD-3']:.0f} {pico_ext_unit_t}", "lvl": "verde"},
                        ],
                    }
                else:
                    card_picos = {
                        "titulo": "Picos MD-4 / MD-3",
                        "nivel": "amarillo",
                        "badge": "Revisar",
                        "icono": "bolt",
                        "col": "#f59e0b",
                        "items": [
                            {"desc": "Picos desplazados del patrón", "metric": "MD-4 / MD-3", "lvl": "amarillo"},
                            {"desc": "Pico mecánico (ACC+DCC)", "metric": f"{_md_lbl_ui(pico_mec_t)} · {med_mec_t[pico_mec_t]:.0f}", "lvl": "verde" if pico_mec_t == "MD-4" else "amarillo"},
                            {"desc": f"Pico extensivo ({pico_ext_lbl_t})", "metric": f"{_md_lbl_ui(pico_ext_t)} · {pico_ext_dict_t[pico_ext_t]:.0f} {pico_ext_unit_t}", "lvl": "verde" if pico_ext_t == "MD-3" else "amarillo"},
                        ],
                    }

                # 2) Descarga pre-partido (Tapering)
                med_srpe_t = {m: _mediana_md_t(m, "sRPE") for m in mds_disp_t}
                med_srpe_t = {k: v for k, v in med_srpe_t.items() if v is not None}
                dias_pico_t = {k: v for k, v in med_srpe_t.items() if k not in ("MD-2", "MD-1", "MD+1", "MD+1C")} or med_srpe_t

                if not dias_pico_t or ("MD-1" not in med_srpe_t and "MD-2" not in med_srpe_t):
                    card_taper = {
                        "titulo": "Descarga pre-partido",
                        "nivel": "amarillo",
                        "badge": "Sin datos",
                        "icono": "route",
                        "col": "#94a3b8",
                        "items": [
                            {"desc": "Sin datos en MD-2 / MD-1", "metric": "Tapering", "lvl": "contexto"},
                            {"desc": "Registra sesiones pre-partido", "metric": "Pendiente", "lvl": "contexto"},
                        ],
                    }
                else:
                    dia_pico_s = max(dias_pico_t, key=dias_pico_t.get)
                    val_pico_s = dias_pico_t[dia_pico_s]
                    if val_pico_s <= 0.0:
                        card_taper = {
                            "titulo": "Descarga pre-partido",
                            "nivel": "amarillo",
                            "badge": "Sin datos",
                            "icono": "route",
                            "col": "#94a3b8",
                            "items": [
                                {"desc": "Carga pico igual a 0 UA", "metric": "Tapering", "lvl": "contexto"},
                                {"desc": "Revisa RPE y duración", "metric": "sRPE", "lvl": "contexto"},
                            ],
                        }
                    else:
                        baj_md2 = ((val_pico_s - med_srpe_t["MD-2"]) / val_pico_s * 100.0) if "MD-2" in med_srpe_t else None
                        baj_md1 = ((val_pico_s - med_srpe_t["MD-1"]) / val_pico_s * 100.0) if "MD-1" in med_srpe_t else None
                        ref_baj = baj_md1 if baj_md1 is not None else baj_md2
                        if ref_baj < 25.0:
                            lvl_tap, bdg_tap, col_tap, ver_tap = "amarillo", "Revisar", "#f59e0b", "Descarga escasa pre-partido"
                        elif ref_baj > 75.0:
                            lvl_tap, bdg_tap, col_tap, ver_tap = "amarillo", "Revisar", "#f59e0b", "Descarga muy pronunciada"
                        else:
                            lvl_tap, bdg_tap, col_tap, ver_tap = "verde", "Óptimo", "#10b981", "Tapering adecuado pre-partido"

                        items_tap = [
                            {"desc": ver_tap, "metric": f"Pico {_md_lbl_ui(dia_pico_s)} · {val_pico_s:.0f} UA", "lvl": lvl_tap},
                        ]
                        if baj_md2 is not None:
                            items_tap.append({"desc": f"MD-2 vs {_md_lbl_ui(dia_pico_s)}", "metric": f"-{baj_md2:.0f}% · {med_srpe_t['MD-2']:.0f} UA", "lvl": "contexto"})
                        if baj_md1 is not None:
                            items_tap.append({"desc": f"MD-1 vs {_md_lbl_ui(dia_pico_s)}", "metric": f"-{baj_md1:.0f}% · {med_srpe_t['MD-1']:.0f} UA", "lvl": "contexto"})
                        card_taper = {
                            "titulo": "Descarga pre-partido",
                            "nivel": lvl_tap,
                            "badge": bdg_tap,
                            "icono": "route",
                            "col": col_tap,
                            "items": items_tap,
                        }

                # 3) Cumplimiento de baremos (% vs partido)
                if not tiene_refs_md or df_md_t["HSR_pct90"].dropna().empty:
                    card_baremo = {
                        "titulo": "Cumplimiento de baremos",
                        "nivel": "amarillo",
                        "badge": "Sin datos",
                        "icono": "flag",
                        "col": "#94a3b8",
                        "items": [
                            {"desc": "Sin referencias de partido GPS", "metric": "% vs partido", "lvl": "contexto"},
                            {"desc": "Requiere partidos con GPS real", "metric": "Pendiente", "lvl": "contexto"},
                        ],
                    }
                else:
                    ok_chips_t = []
                    desv_chips_t = []
                    n_desv_mds_t = 0
                    n_eval_mds_t = 0
                    for md_l_b in mds_disp_t:
                        md_b_key = normalizar_md_baremo(md_l_b)
                        rng_b = baremos_temp.get(md_b_key, {})
                        desvs_m = []
                        n_m_b = 0
                        for m_lbl_b, col_pct_b, k_bar_b in (
                            ("TD", "TD_pct90", "TD"),
                            ("HSR", "HSR_pct90", "HSR"),
                            ("Sprint", "Sprint_pct90", "SPRINT"),
                            ("ACC+DCC", "ACC_DCC_pct90", "ACC_DCC"),
                        ):
                            med_b = _mediana_md_t(md_l_b, col_pct_b)
                            if med_b is None:
                                continue
                            lo_b, hi_b = rng_b.get(k_bar_b, [0, 100])
                            n_m_b += 1
                            if med_b < float(lo_b):
                                desvs_m.append((m_lbl_b, "Bajo", med_b, int(lo_b)))
                            elif med_b > float(hi_b):
                                desvs_m.append((m_lbl_b, "Alto", med_b, int(hi_b)))
                        if n_m_b > 0:
                            n_eval_mds_t += 1
                            md_ui_b = _md_lbl_ui(md_l_b)
                            if not desvs_m:
                                ok_chips_t.append(f"{md_ui_b} OK")
                            else:
                                n_desv_mds_t += 1
                                for m_lbl_b, dir_b, med_b, lim_b in desvs_m:
                                    sign_b = "<" if dir_b == "Bajo" else ">"
                                    desv_chips_t.append({
                                        "desc": f"{md_ui_b} {dir_b} en {m_lbl_b}",
                                        "metric": f"{med_b:.0f}% ({sign_b}{lim_b}%)",
                                        "lvl": "amarillo" if dir_b == "Bajo" else "rojo",
                                    })

                    if not desv_chips_t:
                        items_bar = [{"desc": "Todos los MDs dentro de baremo", "metric": f"{len(ok_chips_t)}/{n_eval_mds_t} OK", "lvl": "verde"}]
                        if ok_chips_t:
                            items_bar.append({"desc": " · ".join(ok_chips_t[:4]), "metric": "En rango", "lvl": "verde"})
                        if len(ok_chips_t) > 4:
                            items_bar.append({"desc": " · ".join(ok_chips_t[4:8]), "metric": "En rango", "lvl": "verde"})
                        card_baremo = {
                            "titulo": "Cumplimiento de baremos",
                            "nivel": "verde",
                            "badge": "Óptimo",
                            "icono": "verified",
                            "col": "#10b981",
                            "items": items_bar,
                        }
                    else:
                        lvl_bar = "amarillo" if n_desv_mds_t <= 2 else "rojo"
                        bdg_bar = "Revisar" if lvl_bar == "amarillo" else "Atención"
                        col_bar = "#f59e0b" if lvl_bar == "amarillo" else "#ef4444"
                        items_bar = [
                            {"desc": f"{len(ok_chips_t)}/{n_eval_mds_t} MDs en rango", "metric": f"{n_desv_mds_t} con desvío", "lvl": lvl_bar},
                        ]
                        if ok_chips_t:
                            items_bar.append({"desc": " · ".join(ok_chips_t[:4]), "metric": "En rango", "lvl": "verde"})
                            items_bar.extend(desv_chips_t[:2])
                        else:
                            items_bar.extend(desv_chips_t[:3])
                        card_baremo = {
                            "titulo": "Cumplimiento de baremos",
                            "nivel": lvl_bar,
                            "badge": bdg_bar,
                            "icono": "flag",
                            "col": col_bar,
                            "items": items_bar,
                        }

                # 4) Variabilidad interna (IQR en sRPE)
                iqr_md_t = {}
                for md_l_v in mds_disp_t:
                    sub_v = df_md_t[(df_md_t["MD_LABEL"] == md_l_v) & (df_md_t["sRPE"] > 0)]["sRPE"]
                    if len(sub_v) >= 3:
                        q25_v, q50_v, q75_v = np.percentile(sub_v, [25, 50, 75])
                        iqr_md_t[md_l_v] = {"iqr": float(q75_v - q25_v), "q25": float(q25_v), "q50": float(q50_v), "q75": float(q75_v)}

                if not iqr_md_t:
                    card_var = {
                        "titulo": "Variabilidad interna",
                        "nivel": "amarillo",
                        "badge": "Sin datos",
                        "icono": "groups",
                        "col": "#94a3b8",
                        "items": [
                            {"desc": "Mínimo 3 registros sRPE por MD", "metric": "Dispersión", "lvl": "contexto"},
                            {"desc": "Acumula sesiones para medir IQR", "metric": "Pendiente", "lvl": "contexto"},
                        ],
                    }
                else:
                    md_top_v = max(iqr_md_t, key=lambda k: iqr_md_t[k]["iqr"])
                    inf_v = iqr_md_t[md_top_v]
                    ratio_v = (inf_v["iqr"] / inf_v["q50"] * 100.0) if inf_v["q50"] > 0 else 0.0
                    es_alta_v = ratio_v >= 45.0
                    lvl_v = "amarillo" if es_alta_v else "verde"
                    card_var = {
                        "titulo": "Variabilidad interna",
                        "nivel": lvl_v,
                        "badge": "Revisar" if es_alta_v else "Óptimo",
                        "icono": "groups",
                        "col": "#f59e0b" if es_alta_v else "#10b981",
                        "items": [
                            {"desc": f"Mayor dispersión: {_md_lbl_ui(md_top_v)}", "metric": f"IQR {inf_v['iqr']:.0f} UA ({ratio_v:.0f}%)", "lvl": lvl_v},
                            {"desc": "Rango central (P25–P75)", "metric": f"{inf_v['q25']:.0f}–{inf_v['q75']:.0f} UA", "lvl": "contexto"},
                            {"desc": "Mediana del grupo", "metric": f"{inf_v['q50']:.0f} UA", "lvl": "contexto"},
                        ],
                    }

                cards_ins_2x2 = [card_picos, card_taper, card_baremo, card_var]
                for i_row in range(0, 4, 2):
                    cols_ins = st.columns(2, gap="medium")
                    for j_col, c_ins in enumerate(cards_ins_2x2[i_row:i_row + 2]):
                        with cols_ins[j_col]:
                            render_alert_card(
                                c_ins["titulo"],
                                c_ins["nivel"],
                                c_ins["items"],
                                avatar_html=material_icon(c_ins["icono"], size="1.15rem", color=c_ins["col"]),
                                meta_txt=c_ins["badge"],
                            )

            st.markdown("---")

            # ------------------------------------------------------------------
            # BLOQUE 3 — ACUMULADO DE TEMPORADA POR JUGADOR Y DEMARCACIÓN
            # ------------------------------------------------------------------
            render_section_header(
                "Acumulado de Temporada por Jugador y Demarcación",
                icono="groups",
                subtitulo=f"Media semanal de carga interna, % vs partido en entrenamientos (Ref. {min_ref_ent}') y exposiciones >90% VMax",
            )

            pos_disp_b3 = ["Todas"] + [p for p in ("POR", "DEF", "MED", "ATA") if p in set(df_jug_t["POS"].astype(str))]
            pos_sel_b3 = st.segmented_control(
                "Filtrar por demarcación:",
                pos_disp_b3,
                default="Todas",
                selection_mode="single",
                required=True,
                key="temp_b3_pos",
            ) or "Todas"

            df_jug_show = df_jug_t if pos_sel_b3 == "Todas" else df_jug_t[df_jug_t["POS"] == pos_sel_b3].copy()
            if df_jug_show.empty:
                st.info("No hay jugadores para la demarcación seleccionada.")
            else:
                df_jug_show = df_jug_show.sort_values(["Sesiones", "Media Sem. sRPE"], ascending=[False, False]).reset_index(drop=True)

                def _fmt_num_t(val, suf="", dec=0):
                    if pd.isna(val):
                        return "—"
                    return f"{float(val):.{dec}f}{suf}"

                estilo_jug_t = (
                    df_jug_show.style.hide(axis="index")
                    .format(escape="html")
                    .format({
                        "Sesiones": lambda x: f"{int(x)}" if pd.notna(x) else "0",
                        "Disponibilidad (%)": lambda x: _fmt_num_t(x, "%", 0),
                        "Media Sem. sRPE": lambda x: _fmt_num_t(x, " UA", 0),
                        "Sem. % TD": lambda x: _fmt_num_t(x, "%", 0),
                        "Sem. % HSR": lambda x: _fmt_num_t(x, "%", 0),
                        "Sem. % Sprint": lambda x: _fmt_num_t(x, "%", 0),
                        "Sem. % ACC+DCC": lambda x: _fmt_num_t(x, "%", 0),
                        "Exp. >90% VMax": lambda x: f"{int(x)}" if pd.notna(x) else "0",
                    })
                    .format_index(escape="html", axis=1)
                    .set_table_attributes('class="modern-dark-table"')
                )
                st.markdown(estilo_jug_t.to_html(), unsafe_allow_html=True)


elif vista_ent_sel == vistas_ent[2]:
    if not st.session_state.sesiones:
        st.info("Genera sesiones en el calendario para calcular los microciclos automáticamente.")
    else:
        hoy_micro = date.today()
        micros_all_dict = {}
        for s_m in st.session_state.sesiones:
            num_sem_m = obtener_numero_semana(s_m["fecha"])
            micros_all_dict.setdefault(num_sem_m, []).append(s_m)

        mapa_micros_num = {n_s: i + 1 for i, n_s in enumerate(sorted(micros_all_dict.keys()))}
        lista_micro_visibles = []
        for num_sem_m, ses_list_m in micros_all_dict.items():
            _, _, lunes_m, domingo_m = obtener_rango_fechas_semana(ses_list_m[0]["fecha"])
            lunes_d_m = lunes_m.date() if isinstance(lunes_m, datetime) else lunes_m
            domingo_d_m = domingo_m.date() if isinstance(domingo_m, datetime) else domingo_m
            tiene_inf_m = any(bool(s_x.get("informe_generado", False)) for s_x in ses_list_m)
            if es_microciclo_visible(lunes_d_m, hoy=hoy_micro, tiene_informe=tiene_inf_m):
                lista_micro_visibles.append({
                    "num_semana": num_sem_m,
                    "Micro_Num": mapa_micros_num[num_sem_m],
                    "ini": lunes_d_m.strftime("%d/%m"),
                    "fin": domingo_d_m.strftime("%d/%m"),
                    "lunes_dt": lunes_m,
                    "domingo_dt": domingo_m,
                    "tiene_informe": tiene_inf_m,
                    "sesiones_sem": ses_list_m,
                })

        if not lista_micro_visibles:
            st.info(":material/info: Los microciclos planificados aparecerán automáticamente aquí el domingo previo al inicio de la semana.")
        else:
            lista_micro_visibles.sort(key=lambda x: x["lunes_dt"], reverse=True)
            dict_micros_vis = {m["num_semana"]: m for m in lista_micro_visibles}
            if st.session_state.get("micro_activo_num_sem") not in dict_micros_vis:
                st.session_state["micro_activo_num_sem"] = None

            micro_sel_num = st.session_state.get("micro_activo_num_sem")

            if micro_sel_num is None:
                st.markdown("### :material/sync: Microciclos")
                st.caption("Vista resumen de cada semana (los microciclos planificados aparecen automáticamente el domingo previo). Pulsa **Abrir informe** para ver el análisis completo.")

                df_master_m = st.session_state.get("df_master_informes", pd.DataFrame())
                n_plantilla_m = len(st.session_state.get("plantilla", []))

                for i_chunk in range(0, len(lista_micro_visibles), 2):
                    chunk_m = lista_micro_visibles[i_chunk:i_chunk + 2]
                    cols_cards = st.columns(2, gap="medium")
                    for j_c, m_info in enumerate(chunk_m):
                        num_sem_c = m_info["num_semana"]
                        ses_sem_c = sorted(m_info["sesiones_sem"], key=lambda x: x["fecha"])
                        lunes_dt_c = m_info["lunes_dt"]
                        domingo_dt_c = m_info["domingo_dt"]
                        lunes_c_str = lunes_dt_c.strftime("%Y-%m-%d")
                        domingo_c_str = domingo_dt_c.strftime("%Y-%m-%d")

                        # 1. Rival(es) y resultado si existe
                        partidos_c = [s for s in ses_sem_c if "Partido" in str(s.get("tipo", ""))]
                        rivales_badges = []
                        for p_c in partidos_c:
                            riv_nom = esc_html(p_c.get("rival") or "Rival")
                            gf_c = p_c.get("goles_favor")
                            gc_c = p_c.get("goles_contra")
                            tiene_marc_c = (
                                gf_c is not None and gc_c is not None
                                and (p_c.get("estadisticas_partido") or str(p_c.get("fecha", ""))[:10] < str(hoy_micro))
                            )
                            if tiene_marc_c:
                                gf_i, gc_i = int(safe_float(gf_c)), int(safe_float(gc_c))
                                col_r_p = "#10b981" if gf_i > gc_i else ("#ef4444" if gf_i < gc_i else "#f59e0b")
                                res_txt = f"<strong style='color:{col_r_p}; margin-left:4px;'>{gf_i}:{gc_i}</strong>"
                            else:
                                cond_txt = "CASA" if p_c.get("condicion", "Casa") == "Casa" else "FUERA"
                                res_txt = f"<span style='color:#C5A059; margin-left:4px; font-size:0.65rem;'>{cond_txt}</span>"
                            rivales_badges.append(f"vs {riv_nom} {res_txt}")
                        rival_html = " · ".join(rivales_badges) if rivales_badges else "<span style='color:#64748b;'>Sin partido en la semana</span>"

                        # 2. Mini-calendario 7 días con chips de MD
                        letras_c = ["L", "M", "X", "J", "V", "S", "D"]
                        mini_cal_html = "<div style='display:grid; grid-template-columns:repeat(7,1fr); gap:5px; margin:10px 0 12px 0;'>"
                        for off_c in range(7):
                            d_c = lunes_dt_c + timedelta(days=off_c)
                            d_c_str = d_c.strftime("%Y-%m-%d")
                            ses_d_c = [s for s in ses_sem_c if str(s.get("fecha", ""))[:10] == d_c_str]
                            if any("Partido" in str(s.get("tipo", "")) for s in ses_d_c):
                                chip_md = "MD"
                                chip_bg, chip_bd = "rgba(220,38,38,0.22)", "#dc2626"
                            elif ses_d_c:
                                descs_d = [
                                    "MD+1" if str(s.get("descripcion") or "TD").strip() == "MD+1C" else str(s.get("descripcion") or "TD").strip()
                                    for s in ses_d_c
                                ]
                                chip_md = descs_d[0] if len(descs_d) == 1 else f"{descs_d[0]}+"
                                chip_bg, chip_bd = "rgba(16,185,129,0.18)", "#10b981"
                            else:
                                chip_md = "OFF"
                                chip_bg, chip_bd = "rgba(71,85,105,0.16)", "#475569"
                            mini_cal_html += (
                                f"<div style='background:#0b0e14; border:1px solid rgba(255,255,255,0.06); border-bottom:3px solid {chip_bd}; "
                                f"border-radius:6px; padding:4px 2px; text-align:center;'>"
                                f"<div style='font-size:0.58rem; color:#94a3b8; font-weight:800;'>{letras_c[off_c]} {d_c.day}</div>"
                                f"<div style='font-size:0.64rem; color:#f8fafc; font-weight:800; background:{chip_bg}; border-radius:4px; "
                                f"padding:1px 2px; margin-top:3px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;'>{esc_html(chip_md)}</div>"
                                f"</div>"
                            )
                        mini_cal_html += "</div>"

                        # 3. 4 KPIs clave del microciclo
                        carga_sem_txt = "Planif."
                        dis_sem_txt = "—"
                        disp_med_txt = "—"
                        n_part_c = len(partidos_c)
                        n_ent_c = len(ses_sem_c) - n_part_c
                        if n_ent_c > 0 and n_part_c > 0:
                            ses_res_txt = f"{n_ent_c} entr. + {n_part_c} part."
                        elif n_ent_c > 0:
                            ses_res_txt = f"{n_ent_c} entr."
                        elif n_part_c > 0:
                            ses_res_txt = f"{n_part_c} part."
                        else:
                            ses_res_txt = "0 ses."

                        # Disponibilidad media de sesiones con disponibilidad registrada
                        pcts_disp_c = []
                        if n_plantilla_m > 0:
                            for s_d_c in ses_sem_c:
                                d_map_c = s_d_c.get("disponibilidad") or {}
                                if d_map_c:
                                    bajas_c = sum(
                                        1 for v_c in d_map_c.values()
                                        if str(v_c) in ("Lesionado", "Enfermo", "No disponible", "Falta", "Selección")
                                    )
                                    pcts_disp_c.append(max(0.0, ((n_plantilla_m - bajas_c) / n_plantilla_m) * 100.0))
                        if pcts_disp_c:
                            disp_med_txt = f"{np.mean(pcts_disp_c):.0f}%"

                        if m_info["tiene_informe"] and df_master_m is not None and not df_master_m.empty:
                            df_m_sem = df_master_m[
                                (df_master_m["FECHA"] >= lunes_c_str)
                                & (df_master_m["FECHA"] <= domingo_c_str)
                                & (df_master_m["ESTADO"].isin(["Disponible", "Titular", "Suplente", "Recuperación Post-Partido"]))
                                & (df_master_m["POS"] != "POR")
                            ].copy()
                            if not df_m_sem.empty:
                                df_m_sem_c = df_m_sem[df_m_sem["CARGA"] > 0]
                                if not df_m_sem_c.empty:
                                    carga_sem_val = float(df_m_sem_c.groupby("FECHA")["CARGA"].mean().sum())
                                    carga_sem_txt = f"{carga_sem_val:.0f} UA"

                                dis_base_c = pd.to_numeric(df_m_sem.get("DIS", 0.0), errors="coerce").fillna(0.0)
                                dis_comp_c = pd.to_numeric(df_m_sem.get("COMP_DIS", 0.0), errors="coerce").fillna(0.0)
                                df_m_sem["_DIS_TOT"] = dis_base_c + dis_comp_c
                                df_m_sem_dis = df_m_sem[df_m_sem["_DIS_TOT"] > 0]
                                if not df_m_sem_dis.empty:
                                    dis_sem_val = float(df_m_sem_dis.groupby("FECHA")["_DIS_TOT"].mean().sum())
                                    dis_sem_txt = f"{dis_sem_val:.1f} km"

                        ico_micro_card = material_icon("sync", size="1rem", color="#C5A059")
                        ico_riv_card = material_icon("sports_score", size="0.95rem", color="#94a3b8")

                        with cols_cards[j_c]:
                            card_micro_html = (
                                f"<div style='background: radial-gradient(120% 100% at 50% 0%, rgba(197,160,89,0.10) 0%, #111318 75%); "
                                f"border:1px solid rgba(255,255,255,0.08); border-top:3px solid #C5A059; border-radius:12px; "
                                f"padding:14px 16px; margin-bottom:10px; box-shadow:0 8px 20px rgba(0,0,0,0.35);'>"
                                f"<div style='display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:4px;'>"
                                f"<span style='display:inline-flex; align-items:center; gap:6px; color:#f8fafc; font-size:1.02rem; font-weight:800; text-transform:uppercase;'>{ico_micro_card}<span>Microciclo {int(m_info['Micro_Num'])}</span></span>"
                                f"<span class='font-mono-hud' style='color:#C5A059; font-size:0.78rem; font-weight:800;'>{esc_html(m_info['ini'])} – {esc_html(m_info['fin'])}</span>"
                                f"</div>"
                                f"<div style='display:inline-flex; align-items:center; gap:6px; color:#cbd5e1; font-size:0.8rem; font-weight:700;'>{ico_riv_card}<span>{rival_html}</span></div>"
                                f"{mini_cal_html}"
                                f"<div style='display:grid; grid-template-columns:repeat(4,1fr); gap:6px; background:#0b0e14; border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:8px 6px; text-align:center;'>"
                                f"<div><span style='display:block; font-size:0.58rem; color:#94a3b8; font-weight:800; text-transform:uppercase;'>Carga interna</span><strong class='font-mono-hud' style='font-size:0.85rem; color:#f8fafc;'>{esc_html(carga_sem_txt)}</strong></div>"
                                f"<div><span style='display:block; font-size:0.58rem; color:#94a3b8; font-weight:800; text-transform:uppercase;'>Disponibilidad</span><strong class='font-mono-hud' style='font-size:0.85rem; color:#10b981;'>{esc_html(disp_med_txt)}</strong></div>"
                                f"<div><span style='display:block; font-size:0.58rem; color:#94a3b8; font-weight:800; text-transform:uppercase;'>Distancia total</span><strong class='font-mono-hud' style='font-size:0.85rem; color:#0ea5e9;'>{esc_html(dis_sem_txt)}</strong></div>"
                                f"<div><span style='display:block; font-size:0.58rem; color:#94a3b8; font-weight:800; text-transform:uppercase;'>Sesiones</span><strong class='font-mono-hud' style='font-size:0.82rem; color:#e2e8f0;'>{esc_html(ses_res_txt)}</strong></div>"
                                f"</div>"
                                f"</div>"
                            )
                            st.markdown(card_micro_html, unsafe_allow_html=True)
                            if m_info["tiene_informe"]:
                                if st.button(":material/analytics: Abrir informe", key=f"btn_open_micro_{num_sem_c}", type="secondary", use_container_width=True):
                                    st.session_state["micro_activo_num_sem"] = num_sem_c
                                    st.rerun()
                            else:
                                st.button(":material/event_upcoming: Planificado (sin informes)", key=f"btn_open_micro_{num_sem_c}", type="secondary", disabled=True, use_container_width=True)
            else:
                row = dict_micros_vis[micro_sel_num]
                num_sem = row["num_semana"]
                idx_real = row["Micro_Num"] - 1
                nombre_etiqueta = f"Microciclo {row['Micro_Num']} | Semana del {row['ini']} al {row['fin']}"

                c_back_m, c_tit_m = st.columns([1.2, 4.8])
                with c_back_m:
                    if st.button(":material/arrow_back: Volver a Microciclos", type="secondary", use_container_width=True, key="btn_back_micros_cards"):
                        st.session_state["micro_activo_num_sem"] = None
                        st.rerun()
                with c_tit_m:
                    st.markdown(f"### :material/sync: {esc_html(nombre_etiqueta)}")

                c_sel2 = st.container()
                # --- AQUÍ EMPIEZA TU LÓGICA MATEMÁTICA EXACTA ORIGINAL ---
                sesiones_semana = [s for s in st.session_state.sesiones if obtener_numero_semana(s["fecha"]) == num_sem and s.get("informe_generado", False)]
                rol_semanal = {j["JUGADOR"]: "Sin Partido" for j in st.session_state.plantilla}
                hubo_partido = any("Partido" in s.get("tipo", "") for s in sesiones_semana)
                estados_baja_rol = {"Lesionado", "Enfermo", "Readaptación", "No disponible", "Selección", "Falta"}

                if hubo_partido:
                    partidos_sem = [s for s in sesiones_semana if "Partido" in s.get("tipo", "")]
                    entrenos_sem = [s for s in sesiones_semana if "Partido" not in s.get("tipo", "")]
                    les_act_micro = {limpiar_nombre(l.get("jugador", "")) for l in st.session_state.get("lesiones", []) if l.get("estado") == "Activa"}

                    for j in st.session_state.plantilla:
                        j_nom = j["JUGADOR"]
                        j_clean = limpiar_nombre(j_nom)
                        pos_j = j.get("POS", "DEF")

                        estados_partido_j = []
                        for sp in partidos_sem:
                            disp_clean = {limpiar_nombre(k): v for k, v in sp.get("disponibilidad", {}).items()}
                            estados_partido_j.append(disp_clean.get(j_clean, "No convocado"))

                        if pos_j == "POR":
                            est_baja_p = next((e for e in estados_partido_j if e in estados_baja_rol), None)
                            rol_semanal[j_nom] = est_baja_p if est_baja_p else "Portero"
                        elif "Titular" in estados_partido_j:
                            rol_semanal[j_nom] = "Titular"
                        elif "Suplente" in estados_partido_j:
                            rol_semanal[j_nom] = "Suplente"
                        else:
                            est_baja_p = next((e for e in estados_partido_j if e in estados_baja_rol), None)
                            if est_baja_p:
                                rol_semanal[j_nom] = est_baja_p
                            else:
                                est_baja_ent = None
                                for se in reversed(entrenos_sem):
                                    disp_e_clean = {limpiar_nombre(k): v for k, v in se.get("disponibilidad", {}).items()}
                                    est_e = disp_e_clean.get(j_clean, "")
                                    if est_e in estados_baja_rol:
                                        est_baja_ent = est_e
                                        break
                                if est_baja_ent:
                                    rol_semanal[j_nom] = est_baja_ent
                                elif j_clean in les_act_micro:
                                    rol_semanal[j_nom] = "Lesionado"
                                else:
                                    rol_semanal[j_nom] = "No convocado"

                datos_7_dias = []
                for offset in range(7):
                    dia_actual = row["lunes_dt"] + timedelta(days=offset)
                    fecha_str = dia_actual.strftime("%Y-%m-%d")
                    dia_semana_nombre = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"][offset]
                    sesiones_dia = [s for s in sesiones_semana if s["fecha"] == fecha_str]

                    for j in st.session_state.plantilla:
                        jugador = j["JUGADOR"]
                        jug_clean = limpiar_nombre(jugador)
                        if sesiones_dia:
                            regs_dia = []
                            estados_dia = []
                            for ses_d in sesiones_dia:
                                disp_s = ses_d.get("disponibilidad", {})
                                disp_s_clean = {limpiar_nombre(k): v for k, v in disp_s.items()}
                                def_est_d = "No convocado" if "Partido" in ses_d.get("tipo", "") else "Disponible"
                                estados_dia.append(disp_s_clean.get(jug_clean, def_est_d))
                                d_jug = next((d for d in ses_d.get("datos_informe", []) if limpiar_nombre(d.get("JUGADOR", "")) == jug_clean), None)
                                if d_jug:
                                    regs_dia.append(d_jug)

                            est_jug = next(
                                (e for e in estados_dia if e in ["Titular", "Suplente", "Disponible", "Recuperación Post-Partido"]),
                                estados_dia[-1]
                            )

                            if regs_dia:
                                tqr_vals = [safe_float(d.get("TQR")) for d in regs_dia if safe_float(d.get("TQR")) > 0]
                                well_vals = [safe_float(d.get("WELLNESS")) for d in regs_dia if safe_float(d.get("WELLNESS")) > 0]

                                rpe_pond_num = 0.0
                                rpe_pond_den = 0.0
                                rpe_raw_vals = []
                                for d in regs_dia:
                                    rpe_v = safe_float(d.get("RPE"))
                                    if rpe_v > 0:
                                        rpe_raw_vals.append(rpe_v)
                                        min_eff = safe_float(d.get("MIN")) + safe_float(d.get("COMP_MIN", 0))
                                        if min_eff > 0:
                                            rpe_pond_num += rpe_v * min_eff
                                            rpe_pond_den += min_eff

                                if rpe_pond_den > 0:
                                    rpe_dia = rpe_pond_num / rpe_pond_den
                                elif rpe_raw_vals:
                                    rpe_dia = float(np.mean(rpe_raw_vals))
                                else:
                                    rpe_dia = 0.0

                                datos_7_dias.append({
                                    "JUGADOR": jugador, "POS": j["POS"], "ROL": rol_semanal[jugador],
                                    "FECHA": fecha_str, "DIA": dia_semana_nombre, "ESTADO": est_jug,
                                    "TQR": float(np.mean(tqr_vals)) if tqr_vals else 0.0,
                                    "WELLNESS": float(np.mean(well_vals)) if well_vals else 0.0,
                                    "RPE": rpe_dia,
                                    "MIN": sum(safe_float(d.get("MIN")) + safe_float(d.get("COMP_MIN", 0)) for d in regs_dia),
                                    "CARGA": sum(safe_float(d.get("CARGA")) for d in regs_dia),
                                    "DIS": sum(safe_float(d.get("DIS")) + safe_float(d.get("COMP_DIS", 0)) for d in regs_dia),
                                    "DIS AI": sum(safe_float(d.get("HID >21", d.get("DIS AI", 0))) + safe_float(d.get("COMP_DIS_AI", 0)) for d in regs_dia),
                                    "Nº SPR": sum(safe_float(d.get("SPR >24", d.get("Nº SPR", 0))) + safe_float(d.get("COMP_SPR", 0)) for d in regs_dia),
                                    "ACC": sum(safe_float(d.get("ACC >3", d.get("ACC", 0))) + safe_float(d.get("COMP_ACC", 0)) for d in regs_dia),
                                    "DCC": sum(safe_float(d.get("DCC >3", d.get("DCC", 0))) + safe_float(d.get("COMP_DCC", 0)) for d in regs_dia),
                                    "VMAX": max((safe_float(d.get("V_Max", d.get("VMAX", 0))) for d in regs_dia), default=0.0),
                                    "ENTRENO": 1
                                })
                            else:
                                datos_7_dias.append({"JUGADOR": jugador, "POS": j["POS"], "ROL": rol_semanal[jugador], "FECHA": fecha_str, "DIA": dia_semana_nombre, "ESTADO": est_jug, "TQR": 0, "WELLNESS": 0, "RPE": 0, "MIN": 0, "CARGA": 0, "DIS": 0, "DIS AI": 0, "Nº SPR": 0, "ACC": 0, "DCC": 0, "VMAX": 0, "ENTRENO": 0})
                        else:
                            datos_7_dias.append({"JUGADOR": jugador, "POS": j["POS"], "ROL": rol_semanal[jugador], "FECHA": fecha_str, "DIA": dia_semana_nombre, "ESTADO": "Sin Sesión", "TQR": 0, "WELLNESS": 0, "RPE": 0, "MIN": 0, "CARGA": 0, "DIS": 0, "DIS AI": 0, "Nº SPR": 0, "ACC": 0, "DCC": 0, "VMAX": 0, "ENTRENO": 0})

                df_semana = pd.DataFrame(datos_7_dias)

                with c_sel2:
                    col_f1, col_f2 = st.columns(2)
                    with col_f1: pos_filtro = st.radio("Filtrar Posición:", ["TODOS", "POR", "DEF", "MED", "ATA"], horizontal=True, key=f"fw_p_{num_sem}")
                    with col_f2: rol_filtro = st.radio("Filtrar Rol:", ["TODOS", "Titular", "Suplente"], horizontal=True, key=f"fw_r_{num_sem}")
            
                df_filtrado = df_semana.copy()
                if pos_filtro != "TODOS": df_filtrado = df_filtrado[df_filtrado["POS"] == pos_filtro]
                if rol_filtro != "TODOS": df_filtrado = df_filtrado[df_filtrado["ROL"] == rol_filtro]

                if df_filtrado.empty:
                    st.warning("No hay jugadores que coincidan con estos filtros en esta semana.")
                else:
                    df_disp = df_filtrado[(df_filtrado['ESTADO'].isin(["Disponible", "Titular", "Suplente", "Recuperación Post-Partido"])) & (df_filtrado['ENTRENO'] == 1)].copy()
                    df_disp['TQR'] = df_disp['TQR'].replace(0, np.nan)
                    df_disp['WELLNESS'] = df_disp['WELLNESS'].replace(0, np.nan)
                    df_disp['RPE'] = df_disp['RPE'].replace(0, np.nan)
                
                    if not df_disp.empty:
                        df_diario_int = df_disp.groupby('DIA', sort=False)[['WELLNESS', 'TQR', 'RPE', 'MIN', 'CARGA']].mean().reset_index()
                        df_disp_gps = df_disp[df_disp['DIS'] > 0]
                        if not df_disp_gps.empty:
                            df_diario_ext = df_disp_gps.groupby('DIA', sort=False)[['DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC']].mean().reset_index()
                        else:
                            df_diario_ext = pd.DataFrame(columns=['DIA', 'DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC'])
                        df_diario = pd.merge(df_diario_int, df_diario_ext, on='DIA', how='left').fillna(0)
                    else:
                        df_diario = pd.DataFrame(columns=['DIA', 'WELLNESS', 'TQR', 'RPE', 'MIN', 'CARGA', 'DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC'])

                    orden_dias = {"Lunes":1, "Martes":2, "Miércoles":3, "Jueves":4, "Viernes":5, "Sábado":6, "Domingo":7}
                    df_diario["Orden"] = df_diario["DIA"].map(orden_dias)
                    df_diario = df_diario.sort_values("Orden").drop(columns=["Orden"])

                    st.markdown("---")
                
                    # --- NUEVOS KPIS DE DISEÑO ÉLITE EN UNA FILA ---
                    st.markdown(f"#### :material/track_changes: Resumen Acumulado del Microciclo")
                    cols_kpi = st.columns(10)
                    with cols_kpi[0]: render_kpi_elite("Wellness", f"{df_diario['WELLNESS'].replace(0, np.nan).mean():.1f}" if not df_diario.empty else "0")
                    with cols_kpi[1]: render_kpi_elite("TQR", f"{df_diario['TQR'].replace(0, np.nan).mean():.1f}" if not df_diario.empty else "0")
                    with cols_kpi[2]: render_kpi_elite("RPE", f"{df_diario['RPE'].replace(0, np.nan).mean():.1f}" if not df_diario.empty else "0")
                    with cols_kpi[3]: render_kpi_elite("Minutos", f"{df_diario['MIN'].sum():.0f}" if not df_diario.empty else "0")
                    with cols_kpi[4]: render_kpi_elite("Carga", f"{df_diario['CARGA'].sum():.0f}" if not df_diario.empty else "0")
                    with cols_kpi[5]: render_kpi_elite("DIS (km)", f"{df_diario['DIS'].sum():.1f}" if not df_diario.empty else "0")
                    with cols_kpi[6]: render_kpi_elite("HSR (m)", f"{df_diario['DIS AI'].sum():.0f}" if not df_diario.empty else "0")
                    with cols_kpi[7]: render_kpi_elite("Sprints", f"{df_diario['Nº SPR'].sum():.1f}" if not df_diario.empty else "0")
                    with cols_kpi[8]: render_kpi_elite("ACC", f"{df_diario['ACC'].sum():.0f}" if not df_diario.empty else "0")
                    with cols_kpi[9]: render_kpi_elite("DCC", f"{df_diario['DCC'].sum():.0f}" if not df_diario.empty else "0")

                    st.markdown("---")
                    st.markdown("#### :material/list_alt: Resumen por Día")
                    if not df_diario.empty:
                        estilo_diario = (df_diario.style.hide(axis="index").format(precision=2, escape="html")
                            .format_index(escape="html", axis=1)
                            .background_gradient(subset=['WELLNESS'], cmap='Reds', vmin=5, vmax=35)
                            .background_gradient(subset=['TQR'], cmap='RdYlGn', vmin=1, vmax=10)
                            .background_gradient(subset=['RPE'], cmap='Reds', vmin=1, vmax=10)
                            .background_gradient(subset=['MIN', 'CARGA', 'DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC'], cmap='Blues')
                            .set_table_attributes('class="modern-dark-table"'))
                        st.markdown(estilo_diario.to_html(), unsafe_allow_html=True)

                    st.markdown("---")
                    st.markdown("#### :material/psychology: Bienestar")
                    cg_b1, cg_b2 = st.columns(2)
                    with cg_b1:
                        df_tqr_plot = df_diario.set_index('DIA').reindex(["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]).reset_index()
                        fig_tqr = px.bar(df_tqr_plot, x='DIA', y='TQR', color='TQR', color_continuous_scale="RdYlGn", range_color=[1, 10], title="Calidad de Recuperación (TQR)")
                        fig_tqr.update_xaxes(categoryorder='array', categoryarray=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"])
                        fig_tqr.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                        fig_tqr.update_yaxes(range=[1, 10])
                        st.plotly_chart(fig_tqr, use_container_width=True, key=f"micro_tqr_{num_sem}_{idx_real}")
                    with cg_b2:
                        datos_w = []
                        for offset in range(7):
                            dia_n = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"][offset]
                            f_str = (row["lunes_dt"] + timedelta(days=offset)).strftime("%Y-%m-%d")
                            sesiones_dia_w = [s for s in sesiones_semana if s["fecha"] == f_str]

                            f_val = s_val = d_val = e_val = h_val = 0.0
                            if sesiones_dia_w:
                                j_validos = {limpiar_nombre(jn) for jn in df_disp[df_disp['DIA'] == dia_n]['JUGADOR'].tolist()}
                                d_validos_map = {}
                                for ses_w in sesiones_dia_w:
                                    for d in ses_w.get("datos_informe", []):
                                        jc = limpiar_nombre(d.get("JUGADOR", ""))
                                        if jc in j_validos and safe_float(d.get("WELLNESS")) > 0:
                                            d_validos_map[jc] = d
                                d_validos = list(d_validos_map.values())

                                if d_validos:
                                    f_val = np.mean([safe_float(d.get("W_Fatiga")) for d in d_validos])
                                    s_val = np.mean([safe_float(d.get("W_Sueño")) for d in d_validos])
                                    d_val = np.mean([safe_float(d.get("W_Dolor")) for d in d_validos])
                                    e_val = np.mean([safe_float(d.get("W_Estres")) for d in d_validos])
                                    h_val = np.mean([safe_float(d.get("W_Humor")) for d in d_validos])
                                
                            datos_w.append({"DIA": dia_n, "Fatiga": f_val, "Sueño": s_val, "Dolor": d_val, "Estrés": e_val, "Humor": h_val})
                    
                        fig_well = go.Figure()
                        colores_w = px.colors.qualitative.Set2
                        factores = ['Fatiga', 'Sueño', 'Dolor', 'Estrés', 'Humor']
                        df_w_plot = pd.DataFrame(datos_w)
                    
                        for i, factor in enumerate(factores):
                            fig_well.add_trace(go.Bar(x=df_w_plot['DIA'], y=df_w_plot[factor], name=factor, marker_color=colores_w[i]))
                    
                        fig_well.update_layout(title="Evolución Wellness Diario", barmode='stack', yaxis_title="Puntos", legend_title_text="Factor", yaxis_range=[0, 35], hovermode="x unified", plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                        fig_well.update_xaxes(categoryorder='array', categoryarray=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"])
                        fig_well.add_hline(y=18, line_dash="dot", line_color="orange", annotation_text="Moderado (18)", annotation_position="bottom right")
                        fig_well.add_hline(y=24, line_dash="dash", line_color="red", annotation_text="Crítico (24)", annotation_position="top right")
                        st.plotly_chart(fig_well, use_container_width=True, key=f"micro_well_{num_sem}_{idx_real}")

                    st.markdown("---")
                    st.markdown("#### :material/local_fire_department: Carga Interna")
                    cg_i1, cg_i2, cg_i3 = st.columns(3)
                    with cg_i1:
                        fig_min = px.bar(df_diario, x='DIA', y='MIN', title="Evolución Minutos")
                        fig_min.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                        st.plotly_chart(fig_min, use_container_width=True, key=f"micro_min_{num_sem}_{idx_real}")
                    with cg_i2:
                        df_rpe_plot = df_diario.set_index('DIA').reindex(["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]).reset_index()
                        fig_rpe = px.bar(df_rpe_plot, x='DIA', y='RPE', title="Evolución RPE", color='RPE', color_continuous_scale="Reds", range_color=[0, 10])
                        fig_rpe.update_xaxes(categoryorder='array', categoryarray=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"])
                        fig_rpe.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                        fig_rpe.update_yaxes(range=[1, 10])
                        st.plotly_chart(fig_rpe, use_container_width=True, key=f"micro_rpe_{num_sem}_{idx_real}")
                    with cg_i3:
                        df_carga_plot = df_diario.set_index('DIA').reindex(["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]).reset_index()
                    
                        min_c_temp = 0.0
                        max_c_temp = 1000.0
                        todas_cargas_temp = []
                        for s_t in st.session_state.sesiones:
                            if s_t.get("informe_generado", False) and s_t.get("datos_informe"):
                                for d in s_t["datos_informe"]:
                                    val_c = safe_float(d.get("CARGA"))
                                    if val_c > 0:
                                        todas_cargas_temp.append(val_c)
                                    
                        if todas_cargas_temp:
                            min_c_temp = min(todas_cargas_temp)
                            max_c_temp = max(todas_cargas_temp) * 1.1

                        fig_carga = px.bar(
                            df_carga_plot, x='DIA', y='CARGA', 
                            color='CARGA', color_continuous_scale="Reds", 
                            range_color=[min_c_temp, max_c_temp],
                            title="Evolución Carga"
                        )
                        fig_carga.update_xaxes(categoryorder='array', categoryarray=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"])
                        fig_carga.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                        fig_carga.update_yaxes(range=[0, max_c_temp])
                    
                        media_equipo_semana = df_diario['CARGA'].mean()
                        if media_equipo_semana > 0:
                            fig_carga.add_hline(
                                y=media_equipo_semana, 
                                line_dash="dot", 
                                line_color="gray", 
                                annotation_text=f"Media Semana: {media_equipo_semana:.0f} UA", 
                                annotation_position="top right"
                            )
                        
                        st.plotly_chart(fig_carga, use_container_width=True, key=f"micro_carga_{num_sem}_{idx_real}")

                    st.markdown("---")
                    st.markdown("#### :material/directions_run: Carga Externa (Solo datos GPS > 0m)")
                
                    df_diario_plot = df_diario.set_index('DIA').reindex(["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]).reset_index().fillna(0)
                
                    cg_e1, cg_e2, cg_e3 = st.columns(3)
                    with cg_e1:
                        fig_accdcc = go.Figure()
                        fig_accdcc.add_trace(go.Scatter(x=df_diario_plot['DIA'], y=df_diario_plot['ACC'], mode='lines+markers', name='ACC (>3)', line=dict(color='blue')))
                        fig_accdcc.add_trace(go.Scatter(x=df_diario_plot['DIA'], y=df_diario_plot['DCC'], mode='lines+markers', name='DCC (>3)', line=dict(color='red')))
                        fig_accdcc.update_xaxes(categoryorder='array', categoryarray=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"])
                        fig_accdcc.update_layout(title="Evolución ACC vs DCC", plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                        st.plotly_chart(fig_accdcc, use_container_width=True, key=f"micro_accdcc_{num_sem}_{idx_real}")
                    with cg_e2:
                        fig_dis = px.bar(df_diario_plot, x='DIA', y='DIS', title="Evolución DIS (km)", color_discrete_sequence=['#00b4d8'])
                        fig_dis.update_xaxes(categoryorder='array', categoryarray=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"])
                        fig_dis.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                        st.plotly_chart(fig_dis, use_container_width=True, key=f"micro_dis_{num_sem}_{idx_real}")
                    with cg_e3:
                        fig_disai = px.bar(df_diario_plot, x='DIA', y='DIS AI', title="Evolución HSR (>21 km/h)", color_discrete_sequence=['#f50057'])
                        fig_disai.update_xaxes(categoryorder='array', categoryarray=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"])
                        fig_disai.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                        st.plotly_chart(fig_disai, use_container_width=True, key=f"micro_disai_{num_sem}_{idx_real}")

                    st.markdown("---")
                    st.markdown("#### :material/track_changes: Microciclo Vivo (% vs partido)")
                    micro_vivo = calcular_microciclo_vivo_90(
                        df_master=st.session_state.df_master_informes,
                        sesiones=st.session_state.sesiones,
                        plantilla=st.session_state.plantilla,
                        lunes_dt=row["lunes_dt"],
                        domingo_dt=row["domingo_dt"],
                        config_mapeo=st.session_state.get("config_mapeo"),
                    )
                    b_sem = micro_vivo["baremo_sem"]
                    min_ref_mv = micro_vivo.get("minutos_ref_partido", min_ref_ent)
                    st.caption(
                        f"Acumulado de entrenamientos frente a referencia individual (Ref. {min_ref_mv}') · "
                        f"Objetivo semanal: **TD** {b_sem['TD'][0]}-{b_sem['TD'][1]}% · "
                        f"**HSR** {b_sem['HSR'][0]}-{b_sem['HSR'][1]}% · "
                        f"**Sprint** {b_sem['SPRINT'][0]}-{b_sem['SPRINT'][1]}% · "
                        f"**ACC+DCC** {b_sem['ACC_DCC'][0]}-{b_sem['ACC_DCC'][1]}% · "
                        f"Ref. rol: {micro_vivo['origen_rol']}"
                    )
                    if not micro_vivo.get("tiene_datos"):
                        st.info(":material/info: Aún no hay datos de entrenamiento GPS o referencias de partido en este microciclo.")
                    else:
                        grupos_mostrar = ["Titulares", "Suplentes", "RTP"]
                        if rol_filtro == "Titular":
                            grupos_mostrar = ["Titulares"]
                        elif rol_filtro == "Suplente":
                            grupos_mostrar = ["Suplentes"]

                        def _color_pct_sem(val, rng):
                            if not isinstance(val, (int, float)):
                                return ""
                            est_v = evaluar_estado_baremo_pct(val, rng[0], rng[1])
                            if est_v == "optimo":
                                return "background-color: rgba(16, 185, 129, 0.22); color: #10b981; font-weight: 800;"
                            if est_v == "alto":
                                return "background-color: rgba(239, 68, 68, 0.22); color: #ef4444; font-weight: 800;"
                            if est_v == "bajo":
                                return "background-color: rgba(245, 158, 11, 0.20); color: #f59e0b; font-weight: 800;"
                            return "color: #94a3b8;"

                        def _color_vmax_90(val):
                            if val == "Sí":
                                return "background-color: rgba(16, 185, 129, 0.22); color: #10b981; font-weight: 800;"
                            if val == "No":
                                return "background-color: rgba(245, 158, 11, 0.20); color: #f59e0b; font-weight: 800;"
                            return "color: #94a3b8;"

                        for grp_nom in grupos_mostrar:
                            rows_grp = micro_vivo["grupos"].get(grp_nom, [])
                            if pos_filtro != "TODOS":
                                rows_grp = [r_g for r_g in rows_grp if r_g.get("POS") == pos_filtro]
                            if not rows_grp:
                                continue
                            st.markdown(f"##### {grp_nom} ({len(rows_grp)})")
                            df_grp = pd.DataFrame(rows_grp)
                            estilo_grp = (
                                df_grp.style.hide(axis="index")
                                .format(escape="html")
                                .format({
                                    "Sesiones": "{:.0f}",
                                    "TD (km)": "{:.2f}",
                                    "% TD": "{:.0f}%",
                                    "HSR (m)": "{:.0f}",
                                    "% HSR": "{:.0f}%",
                                    "Sprint (m)": "{:.0f}",
                                    "% Sprint": "{:.0f}%",
                                    "ACC+DCC": "{:.0f}",
                                    "% ACC+DCC": "{:.0f}%",
                                    "% VMax Sem": "{:.1f}%",
                                })
                                .format_index(escape="html", axis=1)
                                .map(lambda x: _color_pct_sem(x, b_sem["TD"]), subset=["% TD"])
                                .map(lambda x: _color_pct_sem(x, b_sem["HSR"]), subset=["% HSR"])
                                .map(lambda x: _color_pct_sem(x, b_sem["SPRINT"]), subset=["% Sprint"])
                                .map(lambda x: _color_pct_sem(x, b_sem["ACC_DCC"]), subset=["% ACC+DCC"])
                                .map(_color_vmax_90, subset=[">90% VMax"])
                                .set_table_attributes('class="modern-dark-table"')
                            )
                            st.markdown(estilo_grp.to_html(), unsafe_allow_html=True)

                    st.markdown("---")
                    st.markdown("#### :material/person: Resumen Semanal por Jugador")
                
                    df_jug_sum_int = df_filtrado.groupby('JUGADOR')[['MIN', 'CARGA']].sum().reset_index()
                    df_filtrado_gps = df_filtrado[df_filtrado['DIS'] > 0]
                    df_jug_sum_ext = df_filtrado_gps.groupby('JUGADOR')[['DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC']].sum().reset_index() if not df_filtrado_gps.empty else pd.DataFrame(columns=['JUGADOR', 'DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC'])
                
                    df_jug_sum = pd.merge(df_jug_sum_int, df_jug_sum_ext, on='JUGADOR', how='left').fillna(0)
                
                    # --- MÚLTIPLOS DE PARTIDO (Motor centralizado M_Ref configurable) Y RATIO DCC/ACC ---
                    refs_90_micro = calcular_referencias_partido_90(
                        st.session_state.df_master_informes,
                        plantilla=st.session_state.plantilla,
                        fecha_hasta=row["domingo_dt"].strftime("%Y-%m-%d"),
                        config_mapeo=st.session_state.get("config_mapeo"),
                    )
                    pos_map_micro = {limpiar_nombre(p.get("JUGADOR", "")): p.get("POS", "DEF") for p in st.session_state.plantilla}

                    def calc_xmatch(row_j, metrica_val, metrica_key):
                        ref_j = obtener_ref_partido_jugador_90(
                            refs_90_micro,
                            row_j['JUGADOR'],
                            pos=pos_map_micro.get(limpiar_nombre(row_j['JUGADOR']), "DEF"),
                        )
                        ref_v = ref_j.get(metrica_key, 0.0)
                        return (metrica_val / ref_v) if ref_v > 0 else 0.0

                    df_jug_sum['xPartido DIS'] = df_jug_sum.apply(lambda r: calc_xmatch(r, r['DIS'], 'TD'), axis=1)
                    df_jug_sum['xPartido HSR'] = df_jug_sum.apply(lambda r: calc_xmatch(r, r['DIS AI'], 'HSR'), axis=1)
                    df_jug_sum['xPartido MEC'] = df_jug_sum.apply(lambda r: calc_xmatch(r, r['ACC'] + r['DCC'], 'ACC_DCC'), axis=1)
                    df_jug_sum['DCC:ACC'] = (df_jug_sum['DCC'] / df_jug_sum['ACC'].replace(0, np.nan)).fillna(0)

                    # --- VACUNA DE VELOCIDAD ---
                    df_master_vac = st.session_state.df_master_informes.copy()
                    if 'GPS_VIRTUAL' in df_master_vac.columns:
                        df_master_vac = df_master_vac[df_master_vac['GPS_VIRTUAL'] != True]
                    
                    vmax_hist_dict = df_master_vac.groupby('JUGADOR')['VMAX'].max().to_dict() if 'VMAX' in df_master_vac.columns else {}
                
                    # Obtener el último día con sesión real en este microciclo para no calcular contra el domingo vacío
                    fecha_micro_activa = df_filtrado[df_filtrado['ENTRENO'] == 1]['FECHA'].max()
                    fecha_ref_str = fecha_micro_activa if not pd.isna(fecha_micro_activa) else df_filtrado['FECHA'].max()
                    fecha_ref_dt = pd.to_datetime(fecha_ref_str).date()
                
                    def dias_sin_vmax(jug):
                        if vmax_hist_dict.get(jug, 0) > 25.0:
                            df_picos = df_master_vac[(df_master_vac['JUGADOR'] == jug) & (df_master_vac['FECHA'] <= fecha_ref_str) & (df_master_vac['VMAX'] >= vmax_hist_dict[jug] * 0.85)]
                            if not df_picos.empty:
                                ult_fecha = pd.to_datetime(df_picos['FECHA'].max()).date()
                                return (fecha_ref_dt - ult_fecha).days
                        return 0
                
                    df_jug_sum['Días >85% VMax'] = df_jug_sum['JUGADOR'].apply(dias_sin_vmax)

                    df_no_ceros = df_filtrado.replace({'TQR': 0, 'WELLNESS': 0, 'RPE': 0}, np.nan)
                    df_jug_mean = df_no_ceros.groupby('JUGADOR')[['TQR', 'WELLNESS', 'RPE']].mean().reset_index().fillna(0)
                    df_indiv = df_jug_sum.merge(df_jug_mean, on='JUGADOR')
    
                    df_info_extra = df_filtrado[['JUGADOR', 'POS', 'ROL']].drop_duplicates()
                    df_indiv = df_indiv.merge(df_info_extra, on='JUGADOR')
                    cols_ordenadas = ['JUGADOR', 'POS', 'ROL', 'MIN', 'WELLNESS', 'RPE', 'DIS', 'xPartido DIS', 'DIS AI', 'xPartido HSR', 'DCC:ACC', 'xPartido MEC', 'Días >85% VMax']
                    df_indiv = df_indiv[cols_ordenadas]
    
                    estilo_indiv = (df_indiv.style.hide(axis="index")
                        .format(escape="html")
                        .format({
                            "MIN": "{:.0f}", "WELLNESS": "{:.1f}", "RPE": "{:.1f}", "DIS": "{:.1f}",
                            "xPartido DIS": "{:.1f}x", "xPartido HSR": "{:.1f}x", "xPartido MEC": "{:.1f}x",
                            "DCC:ACC": "{:.1f}", "DIS AI": "{:.0f}", "Días >85% VMax": "{:.0f}"
                        })
                        .format_index(escape="html", axis=1)
                        .background_gradient(subset=['WELLNESS'], cmap='Reds', vmin=5, vmax=35)
                        .background_gradient(subset=['RPE'], cmap='Reds', vmin=1, vmax=10)
                        .background_gradient(subset=['MIN', 'DIS', 'DIS AI'], cmap='Blues')
                        .map(lambda x: "color: #ef4444; font-weight: bold;" if isinstance(x, (int, float)) and x > 1.3 else "", subset=['DCC:ACC'])
                        .map(lambda x: "background-color: #ef4444; color: white; font-weight: bold;" if isinstance(x, (int, float)) and x > 8 else "", subset=['Días >85% VMax'])
                        .set_table_attributes('class="modern-dark-table"'))
                
                    st.markdown(estilo_indiv.to_html(), unsafe_allow_html=True)
                
                    kpis_micro = {
                        "Wellness": df_diario['WELLNESS'].replace(0, np.nan).mean() if not df_diario.empty else 0,
                        "TQR": df_diario['TQR'].replace(0, np.nan).mean() if not df_diario.empty else 0,
                        "RPE": df_diario['RPE'].replace(0, np.nan).mean() if not df_diario.empty else 0,
                        "Minutos": df_diario['MIN'].sum() if not df_diario.empty else 0,
                        "Carga": df_diario['CARGA'].sum() if not df_diario.empty else 0,
                        "DIS": df_diario['DIS'].sum() if not df_diario.empty else 0,
                        "HSR": df_diario['DIS AI'].sum() if not df_diario.empty else 0,
                        "SPR": df_diario['Nº SPR'].sum() if not df_diario.empty else 0,
                        "ACC": df_diario['ACC'].sum() if not df_diario.empty else 0,
                        "DCC": df_diario['DCC'].sum() if not df_diario.empty else 0
                    }

                    diccionario_figuras_micro = {
                        "TQR": fig_tqr, "Wellness": fig_well, "Minutos": fig_min, "RPE": fig_rpe, 
                        "Carga": fig_carga, "ACC_DCC": fig_accdcc, "DIS": fig_dis, "DIS_AI": fig_disai
                    }

                    st.markdown("---")
                    pdf_key = f"pdf_listo_{num_sem}_{idx_real}"

                    if pdf_key not in st.session_state:
                        if st.button(":material/settings: Generar PDF del Microciclo", type="secondary", use_container_width=True, key=f"btn_prepara_pdf_{num_sem}_{idx_real}"):
                            with st.spinner("Procesando gráficos y PDF (esto puede tardar unos segundos)..."):
                                st.session_state[pdf_key] = generar_pdf_microciclo(nombre_etiqueta, df_diario, df_indiv, kpis_micro, diccionario_figuras_micro, st.session_state.get('escudo_equipo'))
                            st.rerun()
                    else:
                        col_pdf1, col_pdf2 = st.columns(2)
                        with col_pdf1:
                            st.download_button(
                                label=":material/download: Descargar PDF",
                                data=st.session_state[pdf_key],
                                file_name=f"M{int(row['Micro_Num'])}.pdf",
                                mime="application/pdf",
                                use_container_width=True,
                                key=f"btn_descarga_pdf_{num_sem}_{idx_real}"
                            )
                        with col_pdf2:
                            if st.button(":material/delete: Descartar PDF", type="secondary", key=f"btn_borrar_pdf_ses_{idx_real}", use_container_width=True):
                                del st.session_state[pdf_key]
                                st.rerun()

elif vista_ent_sel == vistas_ent[3]:
    if not st.session_state.sesiones:
        render_estado_vacio(
            icono=":material/calendar_month:", 
            titulo="Sin sesiones registradas", 
            descripcion="Aún no has planificado ningún entrenamiento o partido. LoadLab necesita este calendario para mapear la fatiga del equipo.",
            accion_sugerida="Ve a la pestaña 'Calendario' (Planificar semana o Añadir sesión) para generar tu primer evento."
        )
    else:
        if "ses_activa_idx" not in st.session_state:
            st.session_state.ses_activa_idx = None
        if "ses_activa_view" not in st.session_state:
            st.session_state.ses_activa_view = None

        def toggle_view(target_idx, target_view):
            st.session_state.ses_activa_idx = target_idx
            st.session_state.ses_activa_view = target_view

        active_idx = st.session_state.ses_activa_idx
        active_view = st.session_state.ses_activa_view

        # =======================================================
        # VISTA 1: LISTADO DE MICROCICLOS Y SESIONES (CALENDARIO COMPRIMIDO)
        # =======================================================
        if active_idx is None:
            # --- CSS ESPECÍFICO PARA BOTONES DE ICONO DE LA LISTA DE SESIONES ---
            st.markdown("""
            <style>
            div[data-testid="stHorizontalBlock"] button:not([data-testid*="segmented_control"]) {
                min-height: 48px !important;
                padding: 0 !important;
                display: flex;
                align-items: center;
                justify-content: center;
            }
            div[data-testid="stHorizontalBlock"] button:not([data-testid*="segmented_control"]) p {
                font-size: 1.5rem !important;
                margin: 0 !important;
            }
            </style>
            """, unsafe_allow_html=True)
            hoy_ses_vis = date.today()
            micros_dict = {}
            semanas_unicas = set()
            for s in st.session_state.sesiones:
                num_sem = obtener_numero_semana(s["fecha"])
                semanas_unicas.add(num_sem)
                if num_sem not in micros_dict:
                    micros_dict[num_sem] = []
                micros_dict[num_sem].append(s)
                
            mapa_micros = {num_sem: i + 1 for i, num_sem in enumerate(sorted(list(semanas_unicas)))}
            micros_sorted = []
            for num_sem in sorted(micros_dict.keys(), reverse=True):
                ses_chk = micros_dict[num_sem]
                _, _, lunes_chk, _ = obtener_rango_fechas_semana(ses_chk[0]["fecha"])
                tiene_inf_chk = any(bool(sx.get("informe_generado", False)) for sx in ses_chk)
                if es_microciclo_visible(lunes_chk, hoy=hoy_ses_vis, tiene_informe=tiene_inf_chk):
                    micros_sorted.append(num_sem)

            if not micros_sorted:
                st.info(":material/info: Las semanas planificadas aparecerán automáticamente el domingo previo al inicio del microciclo.")

            # Agrupar en filas de 2 microciclos
            for i in range(0, len(micros_sorted), 2):
                micros_chunk = micros_sorted[i:i+2]
                cols_micro = st.columns(len(micros_chunk))
                
                for j, num_sem in enumerate(micros_chunk):
                    with cols_micro[j]:
                        sesiones_sem = sorted(micros_dict[num_sem], key=lambda x: x["fecha"], reverse=True)
                        _, _, lunes, domingo = obtener_rango_fechas_semana(sesiones_sem[0]["fecha"])
                        micro_relativo = mapa_micros[num_sem]
                        
                        # --- GENERADOR DEL MINI-CALENDARIO SEMANAL ---
                        html_mini_cal = "<div style='display: grid; grid-template-columns: repeat(7, 1fr); gap: 4px; margin-top: 8px;'>"
                        letras_semana = ["L", "M", "X", "J", "V", "S", "D"]
                        for d_offset in range(7):
                            dia_actual = lunes + timedelta(days=d_offset)
                            dia_str = dia_actual.strftime("%Y-%m-%d")
                            ses_dia = next((s for s in sesiones_sem if s["fecha"] == dia_str), None)
                            
                            if ses_dia:
                                color_ind = "#dc2626" if "Partido" in ses_dia["tipo"] else "#10b981"
                                color_text = "#f8fafc"
                            else:
                                color_ind = "transparent"
                                color_text = "#475569"
                                
                            html_mini_cal += f"<div style='background-color: #0b0e14; border-radius: 4px; padding: 3px 0; border-bottom: 3px solid {color_ind}; display: flex; flex-direction: column; align-items: center;'><span style='color: #64748b; font-size: 0.55rem; font-weight: 800; line-height: 1;'>{letras_semana[d_offset]}</span><span style='color: {color_text}; font-size: 0.8rem; font-weight: 800; line-height: 1.2;'>{dia_actual.day}</span></div>"
                        html_mini_cal += "</div>"
                        
                        st.markdown(f"""
                        <div style='background-color: #111318; padding: 8px 12px; border-radius: 6px; border-top: 3px solid #C5A059; margin-top: 15px; margin-bottom: 10px; box-shadow: 0 2px 4px rgba(0,0,0,0.2); text-align: center;'>
                            <h4 style='margin: 0; color: #f8fafc; font-weight: 800; font-size: 0.95rem; text-transform: uppercase;'> Micro {micro_relativo} <span style='font-size: 0.75rem; color: #94a3b8; font-weight: 700;'>({lunes.strftime('%d/%m')} - {domingo.strftime('%d/%m')})</span></h4>
                            {html_mini_cal}
                        </div>
                        """, unsafe_allow_html=True)
                        
                        for sesion in sesiones_sem:
                            idx_real = st.session_state.sesiones.index(sesion)
                            es_partido = "Partido" in sesion['tipo']
                            color_borde = "#dc2626" if es_partido else "#10b981"
                            
                            f_dt = datetime.strptime(sesion["fecha"], "%Y-%m-%d")
                            f_str = f"{f_dt.strftime('%d/%m')}"
                            
                            nom_dyn = sesion.get("nombre_dinamico", "")
                            num = ''.join(filter(str.isdigit, nom_dyn))
                            
                            if es_partido: 
                                sub = sesion.get('rival', 'Rival')
                                prefix = "J" if "Jornada" in nom_dyn else ("R" if "Ronda" in nom_dyn else ("A" if "Amistoso" in nom_dyn else "P"))
                                tipo_str = f"{prefix}{num} - {f_str}"
                            else: 
                                turno_s = str(sesion.get("competicion") or "").strip()
                                sub = f"{sesion.get('descripcion', 'TD')} · {turno_s}" if turno_s else sesion.get('descripcion', 'TD')
                                tipo_str = f"S{num} - {f_str}"
                                
                            # 6 columnas estrictas para igualar anchuras en entrenos y partidos. 
                            # La tarjeta ocupa un ratio de 3.2 frente al 1 de los botones (ajuste milimétrico)
                            col_card, c_b1, c_b2, c_b3, c_b4, c_b5 = st.columns([3.2, 1, 1, 1, 1, 1])
                            
                            with col_card:
                                tipo_str_esc = esc_html(tipo_str)
                                sub_esc = esc_html(sub)
                                if es_partido:
                                    gf_s = sesion.get("goles_favor")
                                    gc_s = sesion.get("goles_contra")
                                    cond_s = esc_html("CASA" if sesion.get("condicion", "Casa") == "Casa" else "FUERA")
                                    tiene_marcador = gf_s is not None and gc_s is not None and (sesion.get("estadisticas_partido") or sesion.get("fecha", "9999") < str(date.today()))
                                    score_pill = f"<span class='font-mono-hud' style='background:#111318; border:1px solid rgba(197,160,89,0.35); padding:2px 6px; border-radius:4px; color:#f8fafc; font-size:0.78rem; font-weight:800;'>{int(safe_float(gf_s))}:{int(safe_float(gc_s))}</span>" if tiene_marcador else f"<span style='font-size:0.62rem; color:#C5A059; font-weight:800;'>{cond_s}</span>"
                                    card_s_html = f"<div style='background: linear-gradient(90deg, rgba(220,38,38,0.12) 0%, #0b0e14 60%); border: 1px solid rgba(255,255,255,0.07); border-left: 3px solid {color_borde}; border-radius: 6px; padding: 4px 8px; height: 48px; display: flex; justify-content: space-between; align-items: center; box-shadow: 0 2px 6px rgba(0,0,0,0.25); margin-bottom: 8px;'><div style='overflow:hidden;'><strong class='font-mono-hud' style='color: #f8fafc; font-size: 0.85rem; line-height: 1; display:block;'>{tipo_str_esc}</strong><span style='color: #cbd5e1; font-size: 0.68rem; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; display:block; margin-top: 2px;'>vs {sub_esc}</span></div>{score_pill}</div>"
                                else:
                                    clima_s = sesion.get("clima") or {}
                                    temp_pill = f"<span class='font-mono-hud' style='font-size:0.65rem; color:#94a3b8;'>{clima_s.get('temp'):.0f}°C</span>" if isinstance(clima_s, dict) and clima_s.get("temp") is not None else ""
                                    card_s_html = f"<div style='background: linear-gradient(90deg, rgba(16,185,129,0.10) 0%, #0b0e14 60%); border: 1px solid rgba(255,255,255,0.07); border-left: 3px solid {color_borde}; border-radius: 6px; padding: 4px 8px; height: 48px; display: flex; justify-content: space-between; align-items: center; box-shadow: 0 2px 6px rgba(0,0,0,0.25); margin-bottom: 8px;'><div><strong class='font-mono-hud' style='color: #f8fafc; font-size: 0.85rem; line-height: 1; display:block;'>{tipo_str_esc}</strong><span class='status-pill pill-green' style='margin-top:3px; padding:1px 6px; font-size:0.6rem;'>{sub_esc}</span></div>{temp_pill}</div>"
                                st.markdown(card_s_html, unsafe_allow_html=True)
                                
                            if c_b1.button(":material/local_hospital:", key=f"bd_{idx_real}", help="Disponibilidad", type="secondary", use_container_width=True): toggle_view(idx_real, "disp"); st.rerun()
                            if c_b2.button(":material/bar_chart:", key=f"bi_{idx_real}", help="Informe", type="secondary", use_container_width=True): toggle_view(idx_real, "inf"); st.rerun()
                            if c_b3.button(":material/folder_open:", key=f"bc_{idx_real}", help="Cargar Datos", type="secondary", use_container_width=True): toggle_view(idx_real, "datos"); st.rerun()
                            if c_b4.button(":material/emergency:", key=f"bl_{idx_real}", help="Lesión", type="secondary", use_container_width=True): toggle_view(idx_real, "les"); st.rerun()
                            if es_partido:
                                if c_b5.button(":material/bolt:", key=f"bs_{idx_real}", help="Stats Partido", type="secondary", use_container_width=True): toggle_view(idx_real, "stats"); st.rerun()

        # =======================================================
        # VISTA 2: PANTALLA COMPLETA PARA HERRAMIENTAS (ROUTER)
        # =======================================================
        else:
            sesion = st.session_state.sesiones[active_idx]
            idx_real = active_idx
            es_partido = "Partido" in sesion['tipo']
            
            # Barra superior de navegación nativa
            col_back, col_title = st.columns([1, 5])
            with col_back:
                if st.button(":material/arrow_back: Volver", type="secondary", use_container_width=True):
                    toggle_view(None, None)
                    st.rerun()
            with col_title:
                nom_h = sesion.get("nombre_dinamico", sesion["tipo"])
                if es_partido:
                    sub_h = sesion.get('rival', 'Rival')
                else:
                    turno_h = str(sesion.get("competicion") or "").strip()
                    sub_h = f"{sesion.get('descripcion', 'TD')} · {turno_h}" if turno_h else sesion.get('descripcion', 'TD')
                st.markdown(f"<h4 style='margin-top: 5px; color: #f8fafc;'>Gestión: {esc_html(nom_h)} ({esc_html(sub_h)}) | {esc_html(sesion['fecha'])}</h4>", unsafe_allow_html=True)

            st.markdown("---")
            
                                               
            # ---------------------------------------------------------
            # HERRAMIENTA 1: DISPONIBILIDAD (MULTIFILTRO OPTIMIZADO)
            # ---------------------------------------------------------
            if active_view == "disp":
                st.markdown(f"#### :material/local_hospital: CONTROL DE DISPONIBILIDAD | {sesion['fecha']}")
                if es_partido:
                    opciones_disp = ["Titular", "Suplente", "Lesionado", "Enfermo", "Selección", "No disponible"]
                    default_disp = "No convocado"
                else:
                    opciones_disp = ["Recuperación Post-Partido", "Lesionado", "Readaptación", "Enfermo", "Falta", "Selección", "No disponible"]
                    default_disp = "Disponible"

                disp_dict_clean = {limpiar_nombre(k): v for k, v in sesion.get("disponibilidad", {}).items()}
                jugs_plantilla = [p["JUGADOR"] for p in st.session_state.plantilla]
                jugs_set_disp = set(jugs_plantilla)

                jugadores_por_estado = {est: [] for est in opciones_disp}
                for j in jugs_plantilla:
                    est = disp_dict_clean.get(limpiar_nombre(j), default_disp)
                    if est in opciones_disp:
                        jugadores_por_estado[est].append(j)

                disp_sig = (
                    idx_real,
                    sesion.get("fecha"),
                    sesion.get("tipo"),
                    sesion.get("competicion", ""),
                    tuple(sorted(disp_dict_clean.items())),
                    tuple(jugs_plantilla),
                )
                if st.session_state.get(f"_disp_sig_{idx_real}") != disp_sig:
                    vistos_init = set()
                    for est in opciones_disp:
                        k_ms = f"disp_ms_{idx_real}_{est}"
                        vals_init = []
                        for j in jugadores_por_estado[est]:
                            if j in jugs_set_disp and j not in vistos_init:
                                vals_init.append(j)
                                vistos_init.add(j)
                        st.session_state[k_ms] = vals_init
                    st.session_state[f"_disp_sig_{idx_real}"] = disp_sig

                # Garantizar unicidad en memoria antes de pintar widgets
                vistos_disp = set()
                for est in opciones_disp:
                    k_ms = f"disp_ms_{idx_real}_{est}"
                    vals_cur = st.session_state.get(k_ms, [])
                    vals_limpios = []
                    for j in vals_cur:
                        if j in jugs_set_disp and j not in vistos_disp:
                            vals_limpios.append(j)
                            vistos_disp.add(j)
                    if vals_limpios != list(vals_cur):
                        st.session_state[k_ms] = vals_limpios

                # --- RENDERIZAR KPIs EN VIVO EN UNA SOLA FILA ---
                todas_opciones = [default_disp] + opciones_disp
                conteos_live = {est: len(st.session_state.get(f"disp_ms_{idx_real}_{est}", [])) for est in opciones_disp}
                asignados_pre = sum(conteos_live.values())
                conteos_live[default_disp] = max(0, len(jugs_plantilla) - asignados_pre)

                cols_m = st.columns(len(todas_opciones))
                for i, opc in enumerate(todas_opciones):
                    cols_m[i].metric(opc, conteos_live.get(opc, 0))
                st.markdown("---")

                selecciones = {}
                filas_disp = [opciones_disp[:3], opciones_disp[3:]] if es_partido else [opciones_disp[:4], opciones_disp[4:]]
                for fila_ests in filas_disp:
                    cols_disp = st.columns(len(fila_ests))
                    for col_i, est in enumerate(fila_ests):
                        k_ms = f"disp_ms_{idx_real}_{est}"
                        ocupados_otros = {
                            p
                            for e_o in opciones_disp
                            if e_o != est
                            for p in st.session_state.get(f"disp_ms_{idx_real}_{e_o}", [])
                        }
                        opts_est = [j for j in jugs_plantilla if j not in ocupados_otros]
                        with cols_disp[col_i]:
                            selecciones[est] = st.multiselect(f"{est}", options=opts_est, key=k_ms)

                asignados_set = {p for lst in selecciones.values() for p in lst}
                sin_asignar = [j for j in jugs_plantilla if j not in asignados_set]
                if sin_asignar:
                    ico_pend = material_icon("info", size="0.95rem", color="#C5A059")
                    detalle_pend = (
                        f": <span style='color:#e2e8f0;'>{', '.join(esc_html(j) for j in sin_asignar)}</span>"
                        if len(sin_asignar) <= 6
                        else ""
                    )
                    st.markdown(
                        f"<div style='background:rgba(197,160,89,0.08); border:1px solid rgba(197,160,89,0.22); "
                        f"border-radius:8px; padding:8px 12px; margin:8px 0 10px 0; font-size:0.8rem; color:#cbd5e1; "
                        f"display:flex; align-items:center; gap:7px; flex-wrap:wrap;'>"
                        f"{ico_pend}<span><strong>{len(sin_asignar)} de {len(jugs_plantilla)}</strong> sin estado asignado "
                        f"(quedarán como <strong>{esc_html(default_disp)}</strong>){detalle_pend}</span></div>",
                        unsafe_allow_html=True,
                    )
                elif jugs_plantilla:
                    ico_ok_d = material_icon("check_circle", size="0.95rem", color="#10b981")
                    st.markdown(
                        f"<div style='background:rgba(16,185,129,0.08); border:1px solid rgba(16,185,129,0.22); "
                        f"border-radius:8px; padding:8px 12px; margin:8px 0 10px 0; font-size:0.8rem; color:#cbd5e1; "
                        f"display:flex; align-items:center; gap:7px;'>"
                        f"{ico_ok_d}<span>Plantilla completa asignada (<strong>{len(jugs_plantilla)}/{len(jugs_plantilla)}</strong>).</span></div>",
                        unsafe_allow_html=True,
                    )

                if st.button(":material/save: Guardar Disponibilidad", type="primary", use_container_width=True, key=f"btn_save_disp_{idx_real}"):
                    disp_final = {}
                    for j in jugs_plantilla:
                        asignado = False
                        for est, lista_jugs in selecciones.items():
                            if j in lista_jugs:
                                disp_final[j] = est
                                asignado = True
                                break
                        if not asignado:
                            disp_final[j] = default_disp

                    st.session_state.sesiones[idx_real]["disponibilidad"] = disp_final

                    # NUEVO: Recalcular imputación al cambiar la disponibilidad
                    if st.session_state.sesiones[idx_real].get("informe_generado") and st.session_state.sesiones[idx_real].get("datos_informe"):
                        st.session_state.sesiones[idx_real]["datos_informe"] = aplicar_imputacion_gps_global(
                            st.session_state.sesiones[idx_real]["datos_informe"],
                            st.session_state.sesiones[idx_real],
                            st.session_state.plantilla,
                        )

                    st.session_state.pop(f"_disp_sig_{idx_real}", None)
                    guardar_datos(modulo="sesiones")
                    st.success("Disponibilidad guardada y datos GPS re-imputados correctamente.")
                    st.rerun()

            # ---------------------------------------------------------
            # HERRAMIENTA 2: INFORME MAESTRO
            # ---------------------------------------------------------
            elif active_view == "inf":
                if sesion.get("informe_generado", False) and sesion.get("datos_informe"):
                    df_informe = pd.DataFrame(sesion["datos_informe"])
                    cols_metricas = ['TQR', 'WELLNESS', 'W_Humor', 'W_Sueño', 'W_Fatiga', 'W_Dolor', 'W_Estres', 'RPE', 'MIN', 'CARGA', 'DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC', 'VMAX', 'HID >21', 'SPR >24', 'ACC >3', 'DCC >3', 'V_Max']
                    for c in cols_metricas:
                        if c in df_informe.columns: df_informe[c] = pd.to_numeric(df_informe[c], errors='coerce').fillna(0.0)
                    
                    if 'HID >21' in df_informe.columns: df_informe['DIS AI'] = df_informe['HID >21']
                    if 'SPR >24' in df_informe.columns: df_informe['Nº SPR'] = df_informe['SPR >24']
                    if 'ACC >3' in df_informe.columns:  df_informe['ACC'] = df_informe['ACC >3']
                    if 'DCC >3' in df_informe.columns:  df_informe['DCC'] = df_informe['DCC >3']
                    if 'V_Max' in df_informe.columns:   df_informe['VMAX'] = df_informe['V_Max']
                    
                    disp_dict = sesion.get("disponibilidad", {})
                    disp_dict_clean = {limpiar_nombre(k): v for k, v in disp_dict.items()}
                    default_disp = "No convocado" if es_partido else "Disponible"
                    df_informe['ESTADO'] = df_informe['JUGADOR'].map(lambda j: disp_dict_clean.get(limpiar_nombre(j), default_disp))

                    df_master_sesion = st.session_state.df_master_informes[st.session_state.df_master_informes['FECHA'] == sesion["fecha"]]
                    df_master_sesion = df_master_sesion.drop_duplicates(subset=['JUGADOR'], keep='last')
                    cols_ewma = [
                        c for c in [
                            'EWMA AGUDA', 'EWMA CRÓNICA', 'RATIO A/C', 'EWMA_READY',
                            'EWMA AGUDA HSR', 'EWMA CRÓNICA HSR', 'RATIO A/C HSR', 'EWMA_READY_HSR',
                            'EWMA AGUDA ACC', 'EWMA CRÓNICA ACC', 'RATIO A/C ACC', 'EWMA_READY_ACC',
                            'EWMA AGUDA DCC', 'EWMA CRÓNICA DCC', 'RATIO A/C DCC', 'EWMA_READY_DCC',
                            'EWMA AGUDA SPRINT', 'EWMA CRÓNICA SPRINT', 'RATIO A/C SPRINT', 'EWMA_READY_SPRINT',
                        ] if c in df_master_sesion.columns
                    ]
                    dic_ewma = df_master_sesion.set_index('JUGADOR')[cols_ewma].to_dict('index') if not df_master_sesion.empty else {}
                    
                    for col_ew in ['EWMA AGUDA', 'EWMA CRÓNICA', 'EWMA AGUDA HSR', 'EWMA CRÓNICA HSR', 'EWMA AGUDA ACC', 'EWMA CRÓNICA ACC', 'EWMA AGUDA DCC', 'EWMA CRÓNICA DCC', 'EWMA AGUDA SPRINT', 'EWMA CRÓNICA SPRINT']:
                        df_informe[col_ew] = df_informe['JUGADOR'].map(lambda j, ce=col_ew: dic_ewma.get(j, {}).get(ce, 0.0))
                    for col_rt in ['RATIO A/C', 'RATIO A/C HSR', 'RATIO A/C ACC', 'RATIO A/C DCC', 'RATIO A/C SPRINT']:
                        df_informe[col_rt] = df_informe['JUGADOR'].map(lambda j, cr=col_rt: dic_ewma.get(j, {}).get(cr, 1.0))
                    for col_rd in ['EWMA_READY', 'EWMA_READY_HSR', 'EWMA_READY_ACC', 'EWMA_READY_DCC', 'EWMA_READY_SPRINT']:
                        df_informe[col_rd] = df_informe['JUGADOR'].map(lambda j, crd=col_rd: dic_ewma.get(j, {}).get(crd, False))

                    col_filt1, col_filt2 = st.columns([1, 2])
                    with col_filt1:
                        filtro_pos = st.multiselect("Posición:", ["POR", "DEF", "MED", "ATA"], default=["POR", "DEF", "MED", "ATA"], key=f"rp_{idx_real}")
                        if filtro_pos: df_informe = df_informe[df_informe["POS"].isin(filtro_pos)]
                    with col_filt2:
                        opcs_est = ["Titular", "Suplente", "No convocado", "Lesionado", "Enfermo", "Selección", "No disponible"] if es_partido else ["Disponible", "Recuperación Post-Partido", "Readaptación", "Lesionado", "Enfermo", "Falta", "Selección", "No disponible"]
                        if es_partido:
                            hay_convocados_inf = df_informe['ESTADO'].isin(["Titular", "Suplente"]).any()
                            def_est = ["Titular", "Suplente"] if hay_convocados_inf else ["No convocado"]
                        else:
                            def_est = ["Disponible", "Recuperación Post-Partido"]
                        def_est = [e for e in def_est if e in opcs_est]
                        filtro_est = st.multiselect("Disponibilidad:", opcs_est, default=def_est, key=f"re_{idx_real}")
                        if filtro_est: df_informe = df_informe[df_informe["ESTADO"].isin(filtro_est)]
                    if es_partido and not disp_dict:
                        st.info(":material/info: Aún no se han asignado Titulares/Suplentes en Disponibilidad para este partido (por defecto figuran como 'No convocado').")

                    # En sesiones globales (y MD+1/MD+2) contamos Disponible y Recuperación Post-Partido para medias de equipo.
                    # Readaptación NUNCA entra en las medias del equipo (solo análisis individual).
                    estados_validos_medias = ["Titular", "Suplente"] if es_partido else ["Disponible", "Recuperación Post-Partido"]
                    df_graficos = df_informe[df_informe['JUGADOR'] != ""].copy()
                    fig_well = fig_tqr = fig2 = fig3 = fig5 = fig4 = None

                    if not df_informe.empty:
                        # --- 1. CÁLCULO DE % V. MÁX HISTÓRICA ---
                        df_master_hist = st.session_state.df_master_informes[st.session_state.df_master_informes['FECHA'] <= sesion["fecha"]].copy()
                        if 'GPS_VIRTUAL' in df_master_hist.columns:
                            df_master_hist = df_master_hist[df_master_hist['GPS_VIRTUAL'] != True]
                            
                        vmax_historica = df_master_hist.groupby('JUGADOR')['VMAX'].max().to_dict()
                        df_informe['VMAX_HIST'] = df_informe['JUGADOR'].map(lambda j: vmax_historica.get(j, 0.0))
                        df_informe['% VMAX'] = np.where(df_informe['VMAX_HIST'] > 0, (df_informe['VMAX'] / df_informe['VMAX_HIST']) * 100, 0.0)

                        # Filtrar medias de equipo excluyendo siempre a Porteros y a jugadores en Readaptación
                        df_para_medias = df_informe[(df_informe['ESTADO'].isin(estados_validos_medias)) & (df_informe['POS'] != "POR")].copy()
                        df_para_medias['TQR'] = df_para_medias['TQR'].replace(0, np.nan)
                        df_para_medias['WELLNESS'] = df_para_medias['WELLNESS'].replace(0, np.nan)
                        df_para_medias['RPE'] = df_para_medias['RPE'].replace(0, np.nan)
                        df_para_medias_gps = df_para_medias[df_para_medias['DIS'] > 0].copy()
                        df_graficos = df_informe[df_informe['JUGADOR'] != ""].copy()

                        # --- 2. CÁLCULO DE ALERTAS (Incluye Recuperación y Readaptación a nivel individual) ---
                        media_carga = df_para_medias['CARGA'].mean() if not df_para_medias.empty else 0
                        std_carga = df_para_medias['CARGA'].std(ddof=0) if not df_para_medias.empty else 0
                        umbral_carga = media_carga + (2.0 * std_carga) if std_carga > 0 else media_carga * 1.4

                        dict_zscore = calcular_zscore_wellness(st.session_state.df_master_informes, sesion["fecha"])
                        dict_zscore_efi = calcular_zscores_eficiencia(st.session_state.df_master_informes, sesion["fecha"])
                        sesion_contexto = sesion.get('descripcion', 'TD') if not es_partido else "Partido"
                        alertas_jugadores = {}
                        activos = df_informe[df_informe['ESTADO'].isin(["Disponible", "Titular", "Suplente", "Recuperación Post-Partido", "Readaptación"])]
                        for _, row in activos.iterrows():
                            jug = row['JUGADOR']
                            alertas_jugadores[jug] = {'recuperacion': [], 'carga': [], 'total': 0}

                            # --- 1. ALERTAS DE READINESS Y DAÑO TISULAR (Motor único Z-Score) ---
                            for al_r in evaluar_alertas_readiness(row, dict_zscore.get(jug)):
                                ico_r = ":material/error:" if al_r["lvl"] == "rojo" else ":material/warning:"
                                alertas_jugadores[jug]['recuperacion'].append(f"{ico_r} **{al_r['titulo']}:** {al_r['txt']}")
                                alertas_jugadores[jug]['total'] += 1

                            # --- 2. ALERTAS DE CARGA (Interna, HSR, ACC, DCC, Sprint) + MONOTONÍA/STRAIN (Foster ddof=0) ---
                            monot, strain = calcular_monotonia_7d(
                                st.session_state.sesiones,
                                jug,
                                sesion['fecha'],
                                devolver_strain=True,
                                df_master=st.session_state.df_master_informes,
                            )
                            for al_c in evaluar_alertas_carga(row, monot=monot, strain=strain):
                                ico_c = ":material/error:" if al_c["lvl"] == "rojo" else ":material/warning:"
                                alertas_jugadores[jug]['carga'].append(f"{ico_c} {al_c['txt']}")
                                alertas_jugadores[jug]['total'] += 1

                            # --- 3. EFICIENCIA METABÓLICA Y NEUROMUSCULAR (Consumiendo función centralizada, sin GPS virtual) ---
                            for al_e in evaluar_alertas_eficiencia(row, sesion_contexto, dict_zscore_efi):
                                ico_e = ":material/error:" if al_e["lvl"] == "rojo" else ":material/warning:"
                                alertas_jugadores[jug]['carga'].append(f"{ico_e} {al_e['txt']}")
                                alertas_jugadores[jug]['total'] += 1
                                
                        # --- AÑADE ESTO JUSTO AQUÍ (Alineado con el for _, row in activos.iterrows():) ---
                        alertas_multi, alertas_rec, alertas_car = [], [], []
                        for jug, data in alertas_jugadores.items():
                            if data['total'] >= 2: 
                                alertas_multi.append(f"**{jug}**: " + " | ".join(data['recuperacion'] + data['carga']))
                            elif data['total'] == 1:
                                if data['recuperacion']: alertas_rec.append(f"**{jug}**: {data['recuperacion'][0]}")
                                if data['carga']: alertas_car.append(f"**{jug}**: {data['carga'][0]}")
                        # --- 3. RENDERIZADO DE KPIs GLOBALES EN UNA SOLA FILA ---
                        tqr_m = df_para_medias['TQR'].mean() if pd.notna(df_para_medias['TQR'].mean()) else 0.0
                        well_m = df_para_medias['WELLNESS'].mean() if pd.notna(df_para_medias['WELLNESS'].mean()) else 0.0
                        rpe_m = df_para_medias['RPE'].mean() if pd.notna(df_para_medias['RPE'].mean()) else 0.0
                        pct_vmax_m = df_para_medias_gps['% VMAX'].mean() if pd.notna(df_para_medias_gps['% VMAX'].mean()) else 0.0
                        
                        if es_partido:
                            # En partido normalizamos a la duración de referencia configurada (sin calentamiento)
                            min_tot_ci = df_para_medias[df_para_medias['MIN'] > 0]['MIN'].sum() if not df_para_medias.empty else 0.0
                            carga_m = (df_para_medias['CARGA'].sum() / min_tot_ci) * float(min_ref_ent) if min_tot_ci > 0 else 0.0
                            min_m = float(min_ref_ent) if min_tot_ci > 0 else 0.0
                            
                            if not df_para_medias_gps.empty:
                                min_ef_gps = np.where(df_para_medias_gps.get('MIN_GPS', df_para_medias_gps['MIN']) > 0, df_para_medias_gps.get('MIN_GPS', df_para_medias_gps['MIN']), df_para_medias_gps['MIN'])
                                min_tot_gps = min_ef_gps.sum()
                            else:
                                min_tot_gps = 0.0
                                
                            dis_m = (df_para_medias_gps['DIS'].sum() / min_tot_gps) * float(min_ref_ent) if min_tot_gps > 0 else 0.0
                            hsr_m = (df_para_medias_gps['DIS AI'].sum() / min_tot_gps) * float(min_ref_ent) if min_tot_gps > 0 else 0.0
                            spr_m = (df_para_medias_gps['Nº SPR'].sum() / min_tot_gps) * float(min_ref_ent) if min_tot_gps > 0 else 0.0
                            acc_m = (df_para_medias_gps['ACC'].sum() / min_tot_gps) * float(min_ref_ent) if min_tot_gps > 0 else 0.0
                            dcc_m = (df_para_medias_gps['DCC'].sum() / min_tot_gps) * float(min_ref_ent) if min_tot_gps > 0 else 0.0
                        else:
                            carga_m = df_para_medias['CARGA'].mean() if pd.notna(df_para_medias['CARGA'].mean()) else 0.0
                            min_m = df_para_medias['MIN'].mean() if pd.notna(df_para_medias['MIN'].mean()) else 0.0
                            dis_m = df_para_medias_gps['DIS'].mean() if pd.notna(df_para_medias_gps['DIS'].mean()) else 0.0
                            hsr_m = df_para_medias_gps['DIS AI'].mean() if pd.notna(df_para_medias_gps['DIS AI'].mean()) else 0.0
                            spr_m = df_para_medias_gps['Nº SPR'].mean() if pd.notna(df_para_medias_gps['Nº SPR'].mean()) else 0.0
                            acc_m = df_para_medias_gps['ACC'].mean() if pd.notna(df_para_medias_gps['ACC'].mean()) else 0.0
                            dcc_m = df_para_medias_gps['DCC'].mean() if pd.notna(df_para_medias_gps['DCC'].mean()) else 0.0

                        # --- CÁLCULO DE REFERENCIAS HISTÓRICAS (MD) PARA TENDENCIAS ---
                        ses_md_tend = sesion.get('descripcion', 'TD') if not es_partido else "Partido"
                        df_hist_tend = st.session_state.df_master_informes[st.session_state.df_master_informes['FECHA'] < sesion["fecha"]].copy()
                        
                        if not es_partido:
                            df_hist_tend = df_hist_tend[(df_hist_tend['TIPO_SESION'] == "Entrenamiento") & (df_hist_tend['MD'] == ses_md_tend)]
                        else:
                            df_hist_tend = df_hist_tend[df_hist_tend['TIPO_SESION'].str.contains("Partido", na=False)]
                            
                        if 'filtro_est' in locals() and filtro_est:
                            df_hist_tend = df_hist_tend[df_hist_tend['ESTADO'].isin(filtro_est)]
                            
                        hist_rpe_m = df_hist_tend['RPE'].replace(0, np.nan).mean() if not df_hist_tend.empty else 0
                        if es_partido and not df_hist_tend.empty and df_hist_tend['MIN'].sum() > 0:
                            hist_carga_m = (df_hist_tend['CARGA'].sum() / df_hist_tend['MIN'].sum()) * 90.0
                        else:
                            hist_carga_m = df_hist_tend['CARGA'].replace(0, np.nan).mean() if not df_hist_tend.empty else 0
                        
                        rd_hist_s = calcular_readiness_df(df_hist_tend).dropna() if not df_hist_tend.empty else pd.Series(dtype=float)
                        hist_readiness_m = float(rd_hist_s.mean()) if not rd_hist_s.empty else 0.0
                            
                        hist_efi_c, hist_efi_n = calcular_eficiencia_media_df(df_hist_tend)

                        # --- CÁLCULO ACTUAL DE EFICIENCIAS Y READINESS ---
                        efi_c_media, efi_n_media = calcular_eficiencia_media_df(df_para_medias)
                        rd_act_s = calcular_readiness_df(df_para_medias).dropna()
                        readiness_m = float(rd_act_s.mean()) if not rd_act_s.empty else 0.0

                        # --- FUNCIÓN TENDENCIA HTML ---
                        def calc_tend_html(actual, historico, inverso=False):
                            if pd.isna(historico) or historico == 0: return "<span style='color: #94a3b8; font-size: 0.85rem;'>▬ N/A</span>"
                            diff = ((actual - historico) / historico) * 100
                            if abs(diff) < 2: return "<span style='color: #94a3b8; font-size: 0.85rem;'>▬ 0%</span>"
                            if diff > 0:
                                color = "#ef4444" if inverso else "#10b981"
                                return f"<span style='color: {color}; font-size: 0.85rem;'>▲ {abs(diff):.0f}%</span>"
                            else:
                                color = "#10b981" if inverso else "#ef4444"
                                return f"<span style='color: {color}; font-size: 0.85rem;'>▼ {abs(diff):.0f}%</span>"

                        t_readiness = calc_tend_html(readiness_m, hist_readiness_m, inverso=False)
                        t_carga = calc_tend_html(carga_m, hist_carga_m, inverso=True)
                        t_rpe = calc_tend_html(rpe_m, hist_rpe_m, inverso=True)
                        t_efic = calc_tend_html(efi_c_media, hist_efi_c, inverso=True)
                        t_efin = calc_tend_html(efi_n_media, hist_efi_n, inverso=True)

                        # --- ESTRUCTURAS HTML DE TARJETAS ---
                        def html_card_readiness(valor, tendencia_html):
                            color = color_readiness(valor)
                            return f"""
                            <div style="background: #111318; border: 1px solid #1c1f26; border-top: 3px solid {color}; border-radius: 8px; padding: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.15); display: flex; flex-direction: column; justify-content: center; height: 100%; min-height: 110px;">
                                <span style="font-size: 0.9rem; color: #94a3b8; font-weight: 800; text-transform: uppercase; text-align: center; margin-bottom: 2px;">Readiness</span>
                                <div style="display: flex; justify-content: center; align-items: center; margin: 8px 0;">
                                    <svg viewBox="0 0 36 36" style="width: 65px; height: 65px;">
                                      <path d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831" fill="none" stroke="#1c1f26" stroke-width="3" />
                                      <path stroke="{color}" stroke-dasharray="{valor:.0f}, 100" d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831" fill="none" stroke-width="3" stroke-linecap="round" />
                                      <text x="18" y="22.5" fill="{color}" font-size="12" font-weight="900" text-anchor="middle">{valor:.0f}</text>
                                    </svg>
                                </div>
                                <div style="text-align: center;">{tendencia_html}</div>
                            </div>
                            """

                        def html_card_basic(color, title, v1, l1, t1, v2, l2, t2):
                            return f"""
                            <div style="background: #111318; border: 1px solid #1c1f26; border-top: 3px solid {color}; border-radius: 8px; padding: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.15); display: flex; flex-direction: column; justify-content: center; height: 100%; min-height: 110px;">
                                <span style="font-size: 0.9rem; color: #94a3b8; font-weight: 800; text-transform: uppercase; text-align: center; margin-bottom: 10px;">{title}</span>
                                <div style="display: flex; justify-content: space-around; align-items: center; flex: 1;">
                                    <div style="text-align: center;">
                                        <span style="font-size: 1.6rem; font-weight: 900; color: #f8fafc;">{v1}</span><br>
                                        <span style="font-size: 0.8rem; color: #94a3b8; font-weight: 800; text-transform: uppercase;">{l1}</span><br>
                                        <div style="margin-top: 4px;">{t1}</div>
                                    </div>
                                    <div style="width: 1px; height: 40px; background: #1c1f26;"></div>
                                    <div style="text-align: center;">
                                        <span style="font-size: 1.6rem; font-weight: 900; color: #f8fafc;">{v2}</span><br>
                                        <span style="font-size: 0.8rem; color: #94a3b8; font-weight: 800; text-transform: uppercase;">{l2}</span><br>
                                        <div style="margin-top: 4px;">{t2}</div>
                                    </div>
                                </div>
                            </div>
                            """

                        def html_card_triple(color, title, v1, l1, p1, v2, l2, p2, v3, l3, p3):
                            return f"""
                            <div style="background: #111318; border: 1px solid #1c1f26; border-top: 3px solid {color}; border-radius: 8px; padding: 10px 14px; box-shadow: 0 4px 6px rgba(0,0,0,0.15); display: flex; flex-direction: column; justify-content: center; margin-bottom: 8px; min-height: 85px;">
                                <span style="font-size: 0.85rem; color: #94a3b8; font-weight: 800; text-transform: uppercase; margin-bottom: 6px;">{title}</span>
                                <div style="display: flex; justify-content: space-between; align-items: center;">
                                    <div style='flex: 1; text-align: left;'>
                                        <span style='font-size: 1.4rem; font-weight: 800; color: #f8fafc;'>{v1} <span style='font-size:0.75em; color:#94a3b8;'>({p1:.0f}%)</span></span><br>
                                        <span style='font-size: 0.8rem; color: #94a3b8; font-weight: 800; text-transform: uppercase;'>{l1}</span>
                                    </div>
                                    <div style='width: 1px; height: 35px; background: #1c1f26; margin: 0 10px;'></div>
                                    <div style='flex: 1; text-align: center;'>
                                        <span style='font-size: 1.4rem; font-weight: 800; color: #f8fafc;'>{v2} <span style='font-size:0.75em; color:#94a3b8;'>({p2:.0f}%)</span></span><br>
                                        <span style='font-size: 0.8rem; color: #94a3b8; font-weight: 800; text-transform: uppercase;'>{l2}</span>
                                    </div>
                                    <div style='width: 1px; height: 35px; background: #1c1f26; margin: 0 10px;'></div>
                                    <div style='flex: 1; text-align: right;'>
                                        <span style='font-size: 1.4rem; font-weight: 800; color: #f8fafc;'>{v3} <span style='font-size:0.75em; color:#94a3b8;'>({p3:.0f}%)</span></span><br>
                                        <span style='font-size: 0.8rem; color: #94a3b8; font-weight: 800; text-transform: uppercase;'>{l3}</span>
                                    </div>
                                </div>
                            </div>
                            """

                        # --- REFERENCIAS 100% PARTIDO (MOTOR CENTRALIZADO M_Ref configurable) Y BAREMOS CONFIGURABLES ---
                        baremos_eq = obtener_baremos_xmd(st.session_state.get("config_mapeo"))
                        refs_90 = calcular_referencias_partido_90(
                            st.session_state.df_master_informes,
                            plantilla=st.session_state.plantilla,
                            fecha_hasta=sesion["fecha"],
                            config_mapeo=st.session_state.get("config_mapeo"),
                        )
                        eq_ref_90 = refs_90.get("equipo", {})
                        dis_100_eq = eq_ref_90.get("TD", 0.0) or 10.0
                        hsr_100_eq = eq_ref_90.get("HSR", 0.0) or 600.0
                        spr_100_eq = eq_ref_90.get("SPRINT", 0.0) or 150.0
                        acc_100_eq = eq_ref_90.get("ACC", 0.0) or 40.0
                        dcc_100_eq = eq_ref_90.get("DCC", 0.0) or 40.0
                        accdcc_100_eq = eq_ref_90.get("ACC_DCC", 0.0) or (acc_100_eq + dcc_100_eq)

                        ses_md_raw = sesion.get('descripcion', 'TD')
                        md_key = "Partido" if es_partido else normalizar_md_baremo(ses_md_raw)
                        baremo_md = (
                            {"TD": [75, 120], "HSR": [75, 120], "SPRINT": [75, 120], "ACC_DCC": [75, 120]}
                            if es_partido
                            else baremos_eq.get(md_key, baremos_eq["MD-5"])
                        )

                        # Volúmenes
                        pct_dis_eq = (dis_m / dis_100_eq) * 100 if dis_100_eq > 0 else 0
                        pct_hsr_eq = (hsr_m / hsr_100_eq) * 100 if hsr_100_eq > 0 else 0
                        pct_acc_eq = ((acc_m + dcc_m) / (acc_100_eq + dcc_100_eq)) * 100 if (acc_100_eq + dcc_100_eq) > 0 else 0
                        
                        # Densidades (m/min o acc/min)
                        den_dis_100 = (dis_100_eq * 1000) / float(min_ref_ent)
                        den_hsr_100 = hsr_100_eq / float(min_ref_ent)
                        den_mec_100 = (acc_100_eq + dcc_100_eq) / float(min_ref_ent)
                        
                        den_dis_act = (dis_m * 1000) / min_m if min_m > 0 else 0
                        den_hsr_act = hsr_m / min_m if min_m > 0 else 0
                        den_mec_act = (acc_m + dcc_m) / min_m if min_m > 0 else 0
                        
                        pct_den_dis = (den_dis_act / den_dis_100) * 100 if den_dis_100 > 0 else 0
                        pct_den_hsr = (den_hsr_act / den_hsr_100) * 100 if den_hsr_100 > 0 else 0
                        pct_den_mec = (den_mec_act / den_mec_100) * 100 if den_mec_100 > 0 else 0

                        # --- RENDERIZADO GRID ---
                        col_r, col_c, col_co, col_e = st.columns([0.8, 1.2, 1.2, 2.5])
                        
                        with col_r:
                            st.markdown(html_card_readiness(readiness_m, t_readiness), unsafe_allow_html=True)
                            
                        with col_c:
                            st.markdown(html_card_basic("#f59e0b", "Carga Interna", f"{carga_m:.0f}", "Carga (UA)", t_carga, f"{rpe_m:.1f}", "RPE Medio", t_rpe), unsafe_allow_html=True)
                                
                        with col_co:
                            st.markdown(html_card_basic("#8b5cf6", "Eficiencia", f"{efi_c_media:.2f}", "Coste Cardio", t_efic, f"{efi_n_media:.2f}", "Coste Neuro", t_efin), unsafe_allow_html=True)
                            
                        with col_e:
                            st.markdown(html_card_triple("#C5A059", "Carga Externa: Volúmenes", f"{dis_m:.2f}k", "Distancia", pct_dis_eq, f"{hsr_m:.0f}m", "HSR (>21)", pct_hsr_eq, f"{(acc_m + dcc_m):.0f}", "ACC+DCC", pct_acc_eq), unsafe_allow_html=True)
                            st.markdown(html_card_triple("#0ea5e9", "Carga Externa: Densidades", f"{den_dis_act:.0f}", "m / min", pct_den_dis, f"{den_hsr_act:.1f}", "HSR / min", pct_den_hsr, f"{den_mec_act:.1f}", "MEC / min", pct_den_mec), unsafe_allow_html=True)
                        st.markdown("---")
                        
                        # --- 4. ALERTAS DE RIESGO MOVIDAS ARRIBA (EN 3 COLUMNAS) ---
                        st.markdown("#### :material/warning: Alertas de Rendimiento y Riesgo Lesivo")
                        if not alertas_multi and not alertas_rec and not alertas_car:
                            st.success(":material/check_circle: Todos los marcadores de fatiga y riesgo del equipo están dentro de los parámetros normales.")
                        else:
                            c_al_rec, c_al_car, c_al_mul = st.columns(3)
                            with c_al_rec:
                                st.markdown("##### :material/psychology: Recuperación")
                                if alertas_rec:
                                    for al in alertas_rec: st.warning(al)
                                else: st.info(":material/check_circle: Sin alertas.")
                            with c_al_car:
                                st.markdown("##### :material/local_fire_department: Carga")
                                if alertas_car:
                                    for al in alertas_car: st.warning(al)
                                else: st.info(":material/check_circle: Sin alertas.")
                            with c_al_mul:
                                st.markdown("##### :material/emergency: Riesgo Multifactorial")
                                if alertas_multi:
                                    for al in alertas_multi: st.error(al)
                                else: st.success(":material/check_circle: Sin alertas críticas.")

                        st.markdown("---")

                        # --- 5. GRÁFICOS DE BIENESTAR ---
                        st.markdown("#### :material/psychology: 1. Bienestar y Recuperación")
                        
                        # --- GRÁFICO PANORÁMICO DE READINESS INDIVIDUAL ---
                        if 'TQR' in df_graficos.columns and 'WELLNESS' in df_graficos.columns:
                            df_graficos['READINESS'] = calcular_readiness_df(df_graficos)
                            df_rd = df_graficos[df_graficos['READINESS'].notna() & (df_graficos['READINESS'] > 0)].sort_values('READINESS', ascending=False)
                            if not df_rd.empty:
                                colores_rd = [color_readiness(r_v, w_d) for r_v, w_d in zip(df_rd['READINESS'], df_rd.get('W_Dolor', pd.Series(0.0, index=df_rd.index)))]
                                fig_rd = go.Figure(data=[
                                    go.Bar(
                                        x=df_rd['JUGADOR'],
                                        y=df_rd['READINESS'],
                                        text=df_rd['READINESS'],
                                        texttemplate='%{text:.0f}',
                                        textposition='outside',
                                        marker=dict(color=colores_rd, line=dict(color='#1c1f26', width=1)),
                                    )
                                ])
                                fig_rd.update_layout(
                                    title="<b>Índice de Readiness Individual</b> (TQR + Wellness)",
                                    height=250, plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)', 
                                    margin=dict(t=40, b=20, l=40, r=40), showlegend=False,
                                    xaxis_title="", yaxis_title="Puntos (0-100)",
                                    yaxis_range=[0, 115] # Espacio adicional para el texto superior
                                )
                                fig_rd.add_hline(y=75, line_dash="dot", line_color="#10b981", annotation_text="Óptimo (>75)", annotation_position="bottom right")
                                fig_rd.add_hline(y=60, line_dash="dash", line_color="#ef4444", annotation_text="Riesgo (<60)", annotation_position="top right")
                                st.plotly_chart(fig_rd, use_container_width=True, key=f"ses_rd_{idx_real}")

                        cg1, cg2 = st.columns(2)
                        with cg1:
                            if df_graficos['WELLNESS'].sum() > 0:
                                df_well = df_graficos[df_graficos['WELLNESS'] > 0].sort_values('WELLNESS', ascending=False).copy()
                                nombres_limpios = {'W_Sueño': 'Sueño', 'W_Fatiga': 'Fatiga', 'W_Dolor': 'Dolor', 'W_Estres': 'Estrés', 'W_Humor': 'Humor'}
                                df_well = df_well.rename(columns=nombres_limpios)
                                fig_well = go.Figure()
                                for i, factor in enumerate(list(nombres_limpios.values())):
                                    fig_well.add_trace(go.Bar(x=df_well['JUGADOR'], y=df_well[factor], name=factor, marker_color=px.colors.qualitative.Set2[i]))
                                fig_well.update_layout(title="<b>Desglose de Wellness</b>", barmode='stack', yaxis_title="Puntos", legend=dict(orientation="h", yanchor="bottom", y=-0.3, xanchor="center", x=0.5, title=""), yaxis_range=[0, 35], plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)', margin=dict(t=40, b=60, l=40, r=40), hovermode="x unified")
                                
                                umbrales_z = []
                                for jug_bar in df_well['JUGADOR']:
                                    st_j = dict_zscore.get(jug_bar, {})
                                    umbrales_z.append(st_j['media'] + (1.5 * st_j['std']) if st_j.get('baseline_well_ok') and st_j.get('media', 0) > 0 else 24)
                                    
                                fig_well.add_trace(go.Scatter(x=df_well['JUGADOR'], y=umbrales_z, mode='lines+markers', name='Límite Z-Score (+1.5)', line=dict(color='red', width=2, dash='dot'), marker=dict(symbol='diamond-open', size=8)))
                                
                                st.plotly_chart(fig_well, use_container_width=True, key=f"ses_w_{idx_real}")
                        with cg2:
                            if df_graficos['TQR'].sum() > 0:
                                df_tqr = df_graficos[df_graficos['TQR'] > 0].sort_values('TQR')
                                fig_tqr = px.bar(df_tqr, x='JUGADOR', y='TQR', color='TQR', color_continuous_scale="RdYlGn", range_color=[1, 10], title="Calidad de Recuperación (TQR)")
                                fig_tqr.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                                fig_tqr.update_yaxes(range=[1, 10])
                                st.plotly_chart(fig_tqr, use_container_width=True, key=f"ses_t_{idx_real}")

                        st.markdown("---")

                        # --- 6. CARGA INTERNA (GRÁFICOS PRIMERO, TABLA DESPUÉS) ---
                        st.markdown("#### :material/local_fire_department: 2. Carga Interna")
                        
                        cg3, cg4 = st.columns(2)
                        with cg3:
                            if df_graficos['CARGA'].sum() > 0:
                                df_ci = df_graficos[df_graficos['CARGA'] > 0].sort_values('CARGA', ascending=False)
                                fig2 = px.bar(df_ci, x='JUGADOR', y='CARGA', color='RPE', color_continuous_scale="Reds", range_color=[0, 10], title="Carga de Sesión (Min * RPE)")
                                fig2.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                                if not df_para_medias.empty:
                                    fig2.add_hline(y=df_para_medias['CARGA'].mean(), line_dash="dot", line_color="gray", annotation_text=f"Media Equipo", annotation_position="top right")
                                st.plotly_chart(fig2, use_container_width=True, key=f"ses_c_{idx_real}")
                        with cg4:
                            if df_graficos['RATIO A/C'].sum() > 0:
                                df_ac = df_graficos[df_graficos['RATIO A/C'] > 0].copy()
                                df_ac = df_ac.sort_values('RATIO A/C', ascending=False)
                                
                                cols_ac_heat = ['RATIO A/C', 'RATIO A/C HSR', 'RATIO A/C ACC', 'RATIO A/C DCC']
                                x_labels = ['A/C INT', 'A/C HSR', 'A/C ACC', 'A/C DCC']
                                tiene_sprint_ac = (df_ac.get('EWMA AGUDA SPRINT', pd.Series(0.0)).sum() > 0) or (df_ac.get('EWMA CRÓNICA SPRINT', pd.Series(0.0)).sum() > 0)
                                if tiene_sprint_ac:
                                    cols_ac_heat.append('RATIO A/C SPRINT')
                                    x_labels.append('A/C SPR')

                                z_data = df_ac[cols_ac_heat].values
                                y_labels = df_ac['JUGADOR'].tolist()
                                
                                # Escala de colores estricta adaptada al Sweet Spot Model (0.8 - 1.3)
                                colorscale = [
                                    [0.0, "#C5A059"], [0.44, "#C5A059"],  # 0.0 a ~0.8 (Azul - Under-loading)
                                    [0.44, "#10b981"], [0.72, "#10b981"], # ~0.8 a ~1.3 (Verde - Sweet Spot)
                                    [0.72, "#f59e0b"], [0.83, "#f59e0b"], # ~1.3 a ~1.5 (Amarillo - Danger Zone)
                                    [0.83, "#ef4444"], [1.0, "#ef4444"]   # > 1.5 (Rojo - Riesgo Crítico)
                                ]
                                
                                fig3 = go.Figure(data=go.Heatmap(
                                    z=z_data, x=x_labels, y=y_labels,
                                    colorscale=colorscale, zmin=0.0, zmax=1.8,
                                    text=np.round(z_data, 2), texttemplate="%{text}",
                                    textfont={"color": "white", "weight": "bold", "size": 12},
                                    hoverongaps=False, showscale=False,
                                    xgap=2, ygap=2
                                ))
                                
                                fig3.update_layout(
                                    title="Riesgo Multidimensional (ACWR)", 
                                    plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)', 
                                    margin=dict(l=10, r=10, t=40, b=10), 
                                    yaxis={'autorange': 'reversed', 'tickfont': {'size': 11}},
                                    xaxis={'tickfont': {'size': 11}}
                                )
                                st.plotly_chart(fig3, use_container_width=True, key=f"ses_ac_{idx_real}")
                        
                        with st.expander(":material/list_alt: Ver Tabla Detallada de Carga Interna"):
                            tiene_spr_tab = (df_informe.get('EWMA AGUDA SPRINT', pd.Series(0.0)).sum() > 0) or (df_informe.get('EWMA CRÓNICA SPRINT', pd.Series(0.0)).sum() > 0)
                            cols_ver_ci = ['JUGADOR', 'ESTADO', 'MIN', 'RPE', 'CARGA', 'EWMA AGUDA', 'EWMA CRÓNICA', 'RATIO A/C', 'RATIO A/C HSR', 'RATIO A/C ACC', 'RATIO A/C DCC']
                            rename_ci = {'RATIO A/C': 'A/C INT', 'RATIO A/C HSR': 'A/C HSR', 'RATIO A/C ACC': 'A/C ACC', 'RATIO A/C DCC': 'A/C DCC'}
                            if tiene_spr_tab:
                                cols_ver_ci.append('RATIO A/C SPRINT')
                                rename_ci['RATIO A/C SPRINT'] = 'A/C SPR'
                            df_tabla_riesgo = df_informe[cols_ver_ci].rename(columns=rename_ci)
                            
                            def fmt_estado_pill(val):
                                v = str(val)
                                if v in ["Disponible", "Titular"]: return f"<span class='status-pill pill-green'>{esc_html(v)}</span>"
                                if v == "Suplente": return f"<span class='status-pill pill-blue'>{esc_html(v)}</span>"
                                if "Recuperación" in v: return f"<span class='status-pill pill-purple'>Recup. Post</span>"
                                if v == "Readaptación": return f"<span class='status-pill pill-amber'>RTP</span>"
                                return f"<span class='status-pill pill-red'>{esc_html(v)}</span>"

                            cols_ac_fmt = ['A/C INT', 'A/C HSR', 'A/C ACC', 'A/C DCC'] + (['A/C SPR'] if tiene_spr_tab else [])
                            fmt_dict_ci = {"ESTADO": fmt_estado_pill, "MIN": "{:.0f}'", "RPE": "{:.0f}", "CARGA": "{:.0f}", "EWMA AGUDA": "{:.0f}", "EWMA CRÓNICA": "{:.0f}"}
                            for c_ac in cols_ac_fmt:
                                fmt_dict_ci[c_ac] = "{:.2f}"

                            estilo_ci = (df_tabla_riesgo.style.hide(axis="index")
                                         .format(escape="html")
                                         .format(fmt_dict_ci)
                                         .format_index(escape="html", axis=1)
                                         .map(lambda x: f"background-color: {color_ratio_ac(x)}; color: black; font-weight: bold;" if isinstance(x, (int, float)) else "", subset=cols_ac_fmt)
                                         .set_table_attributes('class="modern-dark-table"'))
                            st.markdown(estilo_ci.to_html(), unsafe_allow_html=True)
                        
                        st.markdown("---")

                        # --- 7. CARGA EXTERNA (GRÁFICOS PRIMERO, TABLA DESPUÉS, CON % VMAX) ---
                        st.markdown("#### :material/directions_run: 3. Carga Externa (GPS)")
                        
                        # --- HUELLA DACTILAR DE LA SESIÓN ---
                        if es_partido:
                            # Normalizamos el rendimiento global de ESTE partido a la referencia configurada para compararlo con justeza
                            min_efectivo_sesion = np.where(df_para_medias_gps.get('MIN_GPS', df_para_medias_gps['MIN']) > 0, df_para_medias_gps.get('MIN_GPS', df_para_medias_gps['MIN']), df_para_medias_gps['MIN'])
                            min_totales = min_efectivo_sesion.sum()
                            
                            if min_totales > 0:
                                vol_actual = (df_para_medias_gps['DIS'].sum() / min_totales) * float(min_ref_ent) * 1000
                                int_actual = (df_para_medias_gps['DIS AI'].sum() / min_totales) * float(min_ref_ent)
                                ten_actual = ((df_para_medias_gps['ACC'].sum() + df_para_medias_gps['DCC'].sum()) / min_totales) * float(min_ref_ent)
                            else:
                                vol_actual, int_actual, ten_actual = 0, 0, 0
                        else:
                            # En entrenamientos usamos valores absolutos (la referencia también es absoluta)
                            vol_actual = dis_m * 1000
                            int_actual = hsr_m
                            ten_actual = acc_m + dcc_m
                        
                        df_historico = st.session_state.df_master_informes
                        # Exclusión estricta de porteros y de registros sin GPS real para no falsear medias
                        df_hist_campo = df_historico[(df_historico['POS'] != "POR") & (df_historico['DIS'] > 0)].copy()
                        
                        # REFERENCIA 1: PARTIDO (Normalizado a la referencia configurada desde motor centralizado)
                        v_ref_partido = dis_100_eq * 1000.0
                        i_ref_partido = hsr_100_eq
                        t_ref_partido = accdcc_100_eq
                            
                        # REFERENCIA 2: ENTRENAMIENTO MD (Promedio Absoluto de Disponibles)
                        ses_md = sesion.get('descripcion', 'TD')
                        df_md = df_hist_campo[(df_hist_campo['TIPO_SESION'] == "Entrenamiento") & (df_hist_campo['MD'] == ses_md) & (df_hist_campo['ESTADO'] == "Disponible")]
                        if not df_md.empty:
                            # Sin normalizar: buscamos el volumen físico real histórico de esta sesión
                            v_ref_md = df_md['DIS'].mean() * 1000
                            i_ref_md = df_md['DIS AI'].mean()
                            t_ref_md = df_md['ACC'].mean() + df_md['DCC'].mean()
                        else:
                            v_ref_md = vol_actual if vol_actual > 0 else 1
                            i_ref_md = int_actual if int_actual > 0 else 1
                            t_ref_md = ten_actual if ten_actual > 0 else 1
                            
                        c_hd1, c_hd2 = st.columns([1, 2.2])
                        with c_hd1:
                            st.markdown("##### :material/fingerprint: Huella Dactilar")
                            st.caption("Identifica de un vistazo la morfología de la carga y el enfoque físico-táctico de la sesión.")
                            tipo_ref = st.radio("Referencia (100%):", ["Orientación (vs Partido)", f"Cumplimiento (vs {ses_md})"], key=f"rad_ref_{idx_real}")
                            
                            v_ref = v_ref_partido if "Partido" in tipo_ref else v_ref_md
                            i_ref = i_ref_partido if "Partido" in tipo_ref else i_ref_md
                            t_ref = t_ref_partido if "Partido" in tipo_ref else t_ref_md
                            
                            v_ref = v_ref if v_ref > 0 else 1
                            i_ref = i_ref if i_ref > 0 else 1
                            t_ref = t_ref if t_ref > 0 else 1
                            
                            p_vol = (vol_actual / v_ref) * 100
                            p_int = (int_actual / i_ref) * 100
                            p_ten = (ten_actual / t_ref) * 100
                            
                            if p_ten > p_vol and p_ten > p_int: insight = ":material/local_fire_department: **Predominancia de Tensión:** Espacios reducidos y transiciones cortas."
                            elif p_vol >= p_ten and p_vol >= p_int: insight = ":material/directions_run: **Predominancia de Volumen:** Sesión extensiva y carga aeróbica."
                            else: insight = ":material/bolt: **Predominancia de Intensidad:** Alta velocidad y transiciones largas."
                                
                            st.info(insight)
                            
                        with c_hd2:
                            fig_hd = go.Figure()
                            cats = ['Volumen<br>(Distancia)', 'Intensidad<br>(HSR)', 'Tensión<br>(ACC+DCC)']
                            
                            # Línea base de referencia (100%)
                            fig_hd.add_trace(go.Scatterpolar(
                                r=[100, 100, 100, 100], theta=cats + [cats[0]], mode='lines', 
                                line=dict(color='#94a3b8', dash='dot', width=2), name='100% Ref.'
                            ))
                            max_rad_hd = max(120, p_vol, p_int, p_ten)
                            if (not es_partido) and ("Partido" in tipo_ref):
                                r_min_md = [baremo_md["TD"][0], baremo_md["HSR"][0], baremo_md["ACC_DCC"][0], baremo_md["TD"][0]]
                                r_max_md = [baremo_md["TD"][1], baremo_md["HSR"][1], baremo_md["ACC_DCC"][1], baremo_md["TD"][1]]
                                max_rad_hd = max(max_rad_hd, max(r_max_md))
                                fig_hd.add_trace(go.Scatterpolar(
                                    r=r_min_md, theta=cats + [cats[0]], mode='lines',
                                    line=dict(color='#10b981', dash='dash', width=1.5), name=f'Mín {md_key}'
                                ))
                                fig_hd.add_trace(go.Scatterpolar(
                                    r=r_max_md, theta=cats + [cats[0]], mode='lines',
                                    line=dict(color='#10b981', dash='dash', width=1.5), fill='tonext',
                                    fillcolor='rgba(16, 185, 129, 0.12)', name=f'Máx {md_key}'
                                ))
                            # Polígono de la sesión
                            fig_hd.add_trace(go.Scatterpolar(
                                r=[p_vol, p_int, p_ten, p_vol], theta=cats + [cats[0]], fill='toself', 
                                name='Sesión', line=dict(color='#0ea5e9', width=3), fillcolor='rgba(14, 165, 233, 0.4)'
                            ))
                            
                            # Forzamos la transparencia de la telaraña (bgcolor) y adaptamos los colores de los ejes
                            fig_hd.update_layout(
                                polar=dict(
                                    bgcolor='rgba(0,0,0,0)', 
                                    radialaxis=dict(
                                        visible=True, range=[0, max_rad_hd], 
                                        gridcolor="#1c1f26", linecolor="#1c1f26", tickfont=dict(color='#94a3b8')
                                    ),
                                    angularaxis=dict(
                                        gridcolor="#1c1f26", linecolor="#1c1f26", tickfont=dict(color='#f8fafc', size=11, weight='bold')
                                    )
                                ),
                                showlegend=True, 
                                paper_bgcolor='rgba(0,0,0,0)', 
                                plot_bgcolor='rgba(0,0,0,0)', 
                                font=dict(color='#f8fafc'), 
                                margin=dict(t=30, b=30, l=60, r=60), 
                                height=360
                            )
                            st.plotly_chart(fig_hd, use_container_width=True, key=f"hd_fig_{idx_real}")
                            
                        st.markdown("---")
                        
                        cg5, cg6 = st.columns(2)
                        
                        # --- MOTOR DE PERIODIZACIÓN TÁCTICA (CONECTADO A BAREMOS CONFIGURABLES POR MD) ---
                        zona_obj = {
                            "DIS": [baremo_md["TD"][0] / 100.0, baremo_md["TD"][1] / 100.0],
                            "HSR": [baremo_md["HSR"][0] / 100.0, baremo_md["HSR"][1] / 100.0],
                            "ACC": [baremo_md["ACC_DCC"][0] / 100.0, baremo_md["ACC_DCC"][1] / 100.0],
                            "DCC": [baremo_md["ACC_DCC"][0] / 100.0, baremo_md["ACC_DCC"][1] / 100.0],
                        }
                        
                        with cg5:
                            if df_graficos['DIS'].sum() > 0:
                                df_gps_sesion = df_graficos[df_graficos['DIS'] > 0].copy()
                                
                                # Evaluar Cumplimiento Individual/Grupal (Verde, Amarillo, Rojo)
                                def eval_cump_vol_int(r):
                                    if es_partido:
                                        ref_j = obtener_ref_partido_jugador_90(refs_90, r['JUGADOR'], pos=r.get('POS', 'DEF'))
                                        ref_d = ref_j.get('TD', dis_100_eq) or dis_100_eq
                                        ref_h = ref_j.get('HSR', hsr_100_eq) or hsr_100_eq
                                    else:
                                        ref_d, ref_h = dis_100_eq, hsr_100_eq
                                        
                                    ref_d = ref_d if ref_d > 0 else 10.0
                                    ref_h = ref_h if ref_h > 0 else 600.0
                                    
                                    val_h = r.get('DIS AI', r.get('HID >21', 0))
                                    d_ok = zona_obj["DIS"][0] * ref_d <= r['DIS'] <= zona_obj["DIS"][1] * ref_d
                                    h_ok = zona_obj["HSR"][0] * ref_h <= val_h <= zona_obj["HSR"][1] * ref_h
                                    
                                    if d_ok and h_ok: return "Óptimo (En Objetivo)"
                                    elif r['DIS'] > zona_obj["DIS"][1] * ref_d or val_h > zona_obj["HSR"][1] * ref_h: return "Excesivo"
                                    else: return "Deficiente"
                                
                                df_gps_sesion['DIS AI'] = df_gps_sesion.get('DIS AI', df_gps_sesion.get('HID >21', 0))
                                df_gps_sesion['Cumplimiento'] = df_gps_sesion.apply(eval_cump_vol_int, axis=1)
                                
                                tit_v = (
                                    "Vol. vs Int. (Banda Obj. Individual)"
                                    if es_partido
                                    else f"Vol. vs Int. (Obj {md_key}: TD {baremo_md['TD'][0]}-{baremo_md['TD'][1]}% · HSR {baremo_md['HSR'][0]}-{baremo_md['HSR'][1]}%)"
                                )
                                fig5 = px.scatter(df_gps_sesion, x='DIS', y='DIS AI', color='Cumplimiento', hover_name='JUGADOR', text='JUGADOR', title=tit_v, color_discrete_map={"Óptimo (En Objetivo)": "#10b981", "Excesivo": "#ef4444", "Deficiente": "#f59e0b"})
                                fig5.update_traces(textposition='top center', marker=dict(size=12, opacity=0.8, line=dict(width=1, color='DarkSlateGrey')))
                                fig5.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)', legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
                                
                                # La zona objetivo global solo se dibuja en entrenamientos (en partidos es individual para cada punto)
                                if not es_partido:
                                    fig5.add_shape(type="rect", x0=zona_obj["DIS"][0]*dis_100_eq, x1=zona_obj["DIS"][1]*dis_100_eq, y0=zona_obj["HSR"][0]*hsr_100_eq, y1=zona_obj["HSR"][1]*hsr_100_eq, fillcolor="green", opacity=0.15, line_width=2, line_color="green", layer="below")
                                    fig5.add_annotation(x=zona_obj["DIS"][1]*dis_100_eq, y=zona_obj["HSR"][1]*hsr_100_eq, text=f"OBJ {md_key}", showarrow=False, font=dict(color="#10b981", size=10), xanchor="right", yanchor="bottom")
                                
                                st.plotly_chart(fig5, use_container_width=True, key=f"ses_h_{idx_real}")
                                
                        with cg6:
                            if df_graficos['ACC'].sum() > 0 or df_graficos['DCC'].sum() > 0:
                                df_accdcc = df_graficos[df_graficos['DIS'] > 0].copy()
                                
                                def eval_cump_ten(r):
                                    if es_partido:
                                        ref_j = obtener_ref_partido_jugador_90(refs_90, r['JUGADOR'], pos=r.get('POS', 'DEF'))
                                        ref_a = ref_j.get('ACC', acc_100_eq) or acc_100_eq
                                        ref_d = ref_j.get('DCC', dcc_100_eq) or dcc_100_eq
                                    else:
                                        ref_a, ref_d = acc_100_eq, dcc_100_eq
                                        
                                    ref_a = ref_a if ref_a > 0 else 40.0
                                    ref_d = ref_d if ref_d > 0 else 40.0
                                    
                                    a_ok = zona_obj["ACC"][0] * ref_a <= r['ACC'] <= zona_obj["ACC"][1] * ref_a
                                    d_ok = zona_obj["DCC"][0] * ref_d <= r['DCC'] <= zona_obj["DCC"][1] * ref_d
                                    if a_ok and d_ok: return "Óptimo (En Objetivo)"
                                    elif r['ACC'] > zona_obj["ACC"][1] * ref_a or r['DCC'] > zona_obj["DCC"][1] * ref_d: return "Excesivo"
                                    else: return "Deficiente"
                                    
                                df_accdcc['Cumplimiento'] = df_accdcc.apply(eval_cump_ten, axis=1)
                                
                                max_val = max(df_accdcc['ACC'].max(), df_accdcc['DCC'].max(), zona_obj["ACC"][1]*acc_100_eq*1.1) if not df_accdcc.empty else 10
                                tit_t = (
                                    "Tensión Mecánica (Banda Obj. Individual)"
                                    if es_partido
                                    else f"Tensión Mecánica (Obj {md_key}: ACC+DCC {baremo_md['ACC_DCC'][0]}-{baremo_md['ACC_DCC'][1]}%)"
                                )
                                fig4 = px.scatter(df_accdcc, x='DCC', y='ACC', color='Cumplimiento', hover_name='JUGADOR', text='JUGADOR', title=tit_t, color_discrete_map={"Óptimo (En Objetivo)": "#10b981", "Excesivo": "#ef4444", "Deficiente": "#f59e0b"})
                                fig4.update_traces(textposition='top center', marker=dict(size=12, opacity=0.8, line=dict(width=1, color='DarkSlateGrey')))
                                fig4.add_shape(type="line", x0=0, y0=0, x1=max_val, y1=max_val, line=dict(color="gray", dash="dot"))
                                
                                if not es_partido:
                                    fig4.add_shape(type="rect", x0=zona_obj["DCC"][0]*dcc_100_eq, x1=zona_obj["DCC"][1]*dcc_100_eq, y0=zona_obj["ACC"][0]*acc_100_eq, y1=zona_obj["ACC"][1]*acc_100_eq, fillcolor="green", opacity=0.15, line_width=2, line_color="green", layer="below")
                                    fig4.add_annotation(x=zona_obj["DCC"][1]*dcc_100_eq, y=zona_obj["ACC"][1]*acc_100_eq, text=f"OBJ {md_key}", showarrow=False, font=dict(color="#10b981", size=10), xanchor="right", yanchor="bottom")
                                
                                fig4.update_layout(yaxis=dict(scaleanchor="x", scaleratio=1), plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)', legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
                                st.plotly_chart(fig4, use_container_width=True, key=f"ses_a_{idx_real}")

                        # --- GRÁFICOS DE DENSIDAD CRUZADA (Volumen vs Intensidad) ---
                        df_den = df_graficos[df_graficos['DIS'] > 0].copy()
                        if not df_den.empty:
                            df_den['DIS AI'] = df_den.get('DIS AI', df_den.get('HID >21', 0))
                            df_den['m/min'] = np.where(df_den['MIN'] > 0, (df_den['DIS'] * 1000) / df_den['MIN'], 0)
                            df_den['HSR/min'] = np.where(df_den['MIN'] > 0, df_den['DIS AI'] / df_den['MIN'], 0)
                            df_den['Mec/min'] = np.where(df_den['MIN'] > 0, (df_den['ACC'] + df_den['DCC']) / df_den['MIN'], 0)
                            
                            cg7, cg8 = st.columns(2)
                            with cg7:
                                fig_den_v = px.scatter(df_den, x='m/min', y='HSR/min', color='POS', size='VMAX', hover_name='JUGADOR', text='JUGADOR', title="Densidad: Volumen vs Intensidad (Burbuja = VMax)", color_discrete_map={"POR": "gray", "DEF": "#00b4d8", "MED": "#28a745", "ATA": "#ff4b4b"})
                                fig_den_v.update_traces(textposition='top center', marker=dict(opacity=0.8, line=dict(width=1, color='DarkSlateGrey')))
                                fig_den_v.update_xaxes(autorange=True)
                                fig_den_v.update_yaxes(autorange=True)
                                fig_den_v.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                                st.plotly_chart(fig_den_v, use_container_width=True, key=f"ses_den_v_{idx_real}")
                            with cg8:
                                fig_den_m = px.scatter(df_den, x='m/min', y='Mec/min', color='POS', hover_name='JUGADOR', text='JUGADOR', title="Densidad: Volumen vs Tensión Mecánica", color_discrete_map={"POR": "gray", "DEF": "#00b4d8", "MED": "#28a745", "ATA": "#ff4b4b"})
                                fig_den_m.update_traces(textposition='top center', marker=dict(size=12, opacity=0.8, line=dict(width=1, color='DarkSlateGrey')))
                                fig_den_m.update_xaxes(autorange=True)
                                fig_den_m.update_yaxes(autorange=True)
                                fig_den_m.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)')
                                st.plotly_chart(fig_den_m, use_container_width=True, key=f"ses_den_m_{idx_real}")

                        # --- BLOQUE % VS PARTIDO POR JUGADOR (CONECTADO A BAREMOS DEL MD) ---
                        df_tabla_ce = df_informe[df_informe['DIS'] > 0].copy()
                        if not df_tabla_ce.empty:
                            col_ref_ses = f"Ref. {min_ref_ent}'"
                            df_tabla_ce['DIS AI'] = df_tabla_ce.get('DIS AI', df_tabla_ce.get('HID >21', 0))
                            df_tabla_ce['SPRINT_M'] = extraer_distancia_sprint_df(df_tabla_ce)
                            df_tabla_ce['ACC_DCC'] = df_tabla_ce['ACC'] + df_tabla_ce['DCC']

                            def _calc_pct_90_row(row_j, val_m, key_ref):
                                ref_j = obtener_ref_partido_jugador_90(refs_90, row_j['JUGADOR'], pos=row_j.get('POS', 'DEF'))
                                ref_v = ref_j.get(key_ref, 0.0)
                                return (val_m / ref_v) * 100.0 if ref_v > 0 else 0.0

                            def _origen_ref_row(row_j):
                                ref_j = obtener_ref_partido_jugador_90(refs_90, row_j['JUGADOR'], pos=row_j.get('POS', 'DEF'))
                                return str(ref_j.get('origen', 'sin_datos')).capitalize()

                            df_tabla_ce['% DIS (Part)'] = df_tabla_ce.apply(lambda r: _calc_pct_90_row(r, r['DIS'], 'TD'), axis=1)
                            df_tabla_ce['% HSR (Part)'] = df_tabla_ce.apply(lambda r: _calc_pct_90_row(r, r['DIS AI'], 'HSR'), axis=1)
                            df_tabla_ce['% Sprint (Part)'] = df_tabla_ce.apply(lambda r: _calc_pct_90_row(r, r['SPRINT_M'], 'SPRINT'), axis=1)
                            df_tabla_ce['% ACC+DCC (Part)'] = df_tabla_ce.apply(lambda r: _calc_pct_90_row(r, r['ACC_DCC'], 'ACC_DCC'), axis=1)
                            df_tabla_ce['% ACC (Part)'] = df_tabla_ce.apply(lambda r: _calc_pct_90_row(r, r['ACC'], 'ACC'), axis=1)
                            df_tabla_ce['DCC:ACC'] = (df_tabla_ce['DCC'] / df_tabla_ce['ACC'].replace(0, np.nan)).fillna(0)
                            df_tabla_ce[col_ref_ses] = df_tabla_ce.apply(_origen_ref_row, axis=1)

                            def _color_celda_baremo_ses(val, rng):
                                if not isinstance(val, (int, float)):
                                    return ""
                                est_b = evaluar_estado_baremo_pct(val, rng[0], rng[1])
                                if est_b == "optimo":
                                    return "background-color: rgba(16, 185, 129, 0.22); color: #10b981; font-weight: 800;"
                                if est_b == "alto":
                                    return "background-color: rgba(239, 68, 68, 0.22); color: #ef4444; font-weight: 800;"
                                if est_b == "bajo":
                                    return "background-color: rgba(245, 158, 11, 0.20); color: #f59e0b; font-weight: 800;"
                                return "color: #94a3b8;"

                            st.markdown(f"##### :material/track_changes: Cumplimiento Individual (% vs partido) · {esc_html(md_key)}")
                            st.caption(
                                f"Horquilla objetivo {md_key} (Ref. {min_ref_ent}'): **TD** {baremo_md['TD'][0]}-{baremo_md['TD'][1]}% · "
                                f"**HSR** {baremo_md['HSR'][0]}-{baremo_md['HSR'][1]}% · "
                                f"**Sprint** {baremo_md['SPRINT'][0]}-{baremo_md['SPRINT'][1]}% · "
                                f"**ACC+DCC** {baremo_md['ACC_DCC'][0]}-{baremo_md['ACC_DCC'][1]}% "
                                "(Verde = en rango · Ámbar = por debajo · Rojo = por encima)."
                            )
                            cols_pct_90_ses = [
                                'JUGADOR', 'POS', 'DIS', '% DIS (Part)', 'DIS AI', '% HSR (Part)',
                                'SPRINT_M', '% Sprint (Part)', 'ACC_DCC', '% ACC+DCC (Part)', col_ref_ses
                            ]
                            df_pct_show = df_tabla_ce[cols_pct_90_ses].rename(columns={
                                'DIS': 'TD (km)',
                                '% DIS (Part)': "% TD",
                                'DIS AI': 'HSR (m)',
                                '% HSR (Part)': "% HSR",
                                'SPRINT_M': 'Sprint (m)',
                                '% Sprint (Part)': "% Sprint",
                                'ACC_DCC': 'ACC+DCC',
                                '% ACC+DCC (Part)': "% ACC+DCC",
                            })
                            estilo_pct_ses = (
                                df_pct_show.style.hide(axis="index")
                                .format(escape="html")
                                .format({
                                    "TD (km)": "{:.2f}",
                                    "% TD": "{:.0f}%",
                                    "HSR (m)": "{:.0f}",
                                    "% HSR": "{:.0f}%",
                                    "Sprint (m)": "{:.0f}",
                                    "% Sprint": "{:.0f}%",
                                    "ACC+DCC": "{:.0f}",
                                    "% ACC+DCC": "{:.0f}%",
                                })
                                .format_index(escape="html", axis=1)
                                .map(lambda x: _color_celda_baremo_ses(x, baremo_md["TD"]), subset=["% TD"])
                                .map(lambda x: _color_celda_baremo_ses(x, baremo_md["HSR"]), subset=["% HSR"])
                                .map(lambda x: _color_celda_baremo_ses(x, baremo_md["SPRINT"]), subset=["% Sprint"])
                                .map(lambda x: _color_celda_baremo_ses(x, baremo_md["ACC_DCC"]), subset=["% ACC+DCC"])
                                .set_table_attributes('class="modern-dark-table"')
                            )
                            st.markdown(estilo_pct_ses.to_html(), unsafe_allow_html=True)

                            # --- TABLA DE CARGA EXTERNA (CON % RELATIVO INDIVIDUAL) ---
                            with st.expander(":material/list_alt: Ver Tabla Detallada de Carga Externa"):
                                cols_ver_ce = ['JUGADOR', 'DIS', '% DIS (Part)', 'DIS AI', '% HSR (Part)', 'SPRINT_M', '% Sprint (Part)', 'ACC', 'DCC', '% ACC+DCC (Part)', 'DCC:ACC', 'VMAX', '% VMAX']

                                def fmt_barra_vmax(val):
                                    v = safe_float(val)
                                    col = "#10b981" if v >= 85 else ("#C5A059" if v >= 75 else "#64748b")
                                    w = min(max(v, 0), 100)
                                    return f"<div style='display:flex; align-items:center; gap:6px; justify-content:center;'><span style='min-width:42px;'>{v:.1f}%</span><div style='width:45px; height:5px; background:#1c1f26; border-radius:3px; overflow:hidden;'><div style='width:{w:.0f}%; height:100%; background:{col};'></div></div></div>"

                                df_ce_fmt = df_tabla_ce[cols_ver_ce].rename(columns={'SPRINT_M': 'Sprint (m)'})
                                estilo_ce = (
                                    df_ce_fmt.style.hide(axis="index")
                                    .format(escape="html")
                                    .format({
                                        "DIS": "{:.2f}", "% DIS (Part)": "{:.1f}%",
                                        "DIS AI": "{:.0f}", "% HSR (Part)": "{:.1f}%",
                                        "Sprint (m)": "{:.0f}", "% Sprint (Part)": "{:.1f}%",
                                        "ACC": "{:.0f}", "DCC": "{:.0f}", "% ACC+DCC (Part)": "{:.1f}%",
                                        "DCC:ACC": "{:.2f}", "VMAX": "{:.2f}", "% VMAX": fmt_barra_vmax,
                                    })
                                    .format_index(escape="html", axis=1)
                                    .map(lambda x: _color_celda_baremo_ses(x, baremo_md["TD"]), subset=["% DIS (Part)"])
                                    .map(lambda x: _color_celda_baremo_ses(x, baremo_md["HSR"]), subset=["% HSR (Part)"])
                                    .map(lambda x: _color_celda_baremo_ses(x, baremo_md["SPRINT"]), subset=["% Sprint (Part)"])
                                    .map(lambda x: _color_celda_baremo_ses(x, baremo_md["ACC_DCC"]), subset=["% ACC+DCC (Part)"])
                                    .map(lambda x: "color: #ef4444; font-weight: bold;" if isinstance(x, (int, float)) and x > 1.3 else "", subset=['DCC:ACC'])
                                    .set_table_attributes('class="modern-dark-table"')
                                )
                                st.markdown(estilo_ce.to_html(), unsafe_allow_html=True)
                        
                        # =========================================================================
                        # ⚡ COSTE DE INEFICIENCIA EN REVULSIVOS (PACING DE SUPLENTES EN PARTIDO)
                        # =========================================================================
                        if es_partido:
                            st.markdown("---")
                            st.markdown("#### :material/speed: Pacing y Coste de Ineficiencia en Revulsivos (Suplentes vs. Titulares)")
                            st.caption("Compara la densidad mecánica (ACC/min y ACC+DCC/min) y metabólica (m/min y HSR/min) de los suplentes frente a los titulares del partido, exigiendo una muestra mínima de minutos para evitar ruido estadístico.")

                            min_min_rev = st.slider(
                                "Mínimo de minutos efectivos (GPS real) para evaluar revulsivos:",
                                min_value=15,
                                max_value=30,
                                value=15,
                                step=5,
                                key=f"pac_min_rev_{idx_real}",
                            )

                            df_pacing = df_informe[(df_informe['DIS'] > 0) & (df_informe['POS'] != 'POR')].copy()
                            if 'GPS_VIRTUAL' in df_pacing.columns:
                                df_pacing = df_pacing[df_pacing['GPS_VIRTUAL'] != True]

                            if not df_pacing.empty:
                                min_gps_col = pd.to_numeric(df_pacing['MIN_GPS'], errors='coerce').fillna(0.0) if 'MIN_GPS' in df_pacing.columns else pd.Series(0.0, index=df_pacing.index)
                                min_ses_col = pd.to_numeric(df_pacing['MIN'], errors='coerce').fillna(0.0)
                                df_pacing['MIN_EF'] = np.where(min_gps_col > 0, min_gps_col, min_ses_col)
                                df_pacing = df_pacing[df_pacing['MIN_EF'] > 0].copy()
                                df_pacing['ACC/min'] = df_pacing['ACC'] / df_pacing['MIN_EF']
                                df_pacing['MEC/min'] = (df_pacing['ACC'] + df_pacing['DCC']) / df_pacing['MIN_EF']
                                df_pacing['m/min'] = (df_pacing['DIS'] * 1000.0) / df_pacing['MIN_EF']
                                df_pacing['HSR/min'] = df_pacing['DIS AI'] / df_pacing['MIN_EF']

                                df_tit_pac = df_pacing[(df_pacing['ESTADO'] == 'Titular') & (df_pacing['MIN_EF'] >= 30.0)]
                                df_sup_all = df_pacing[df_pacing['ESTADO'] == 'Suplente']
                                df_sup_pac = df_sup_all[df_sup_all['MIN_EF'] >= float(min_min_rev)]
                                df_sup_excl = df_sup_all[df_sup_all['MIN_EF'] < float(min_min_rev)]

                                st.caption(
                                    f"Muestra válida: **{len(df_sup_pac)}** revulsivo(s) con ≥{min_min_rev}' vs. "
                                    f"**{len(df_tit_pac)}** titular(es) con ≥30' (solo GPS real, sin imputación virtual)."
                                )

                                if not df_tit_pac.empty and not df_sup_pac.empty:
                                    ref_eq_acc = df_tit_pac['ACC/min'].mean()
                                    ref_eq_mec = df_tit_pac['MEC/min'].mean()
                                    ref_eq_m = df_tit_pac['m/min'].mean()
                                    ref_eq_hsr = df_tit_pac['HSR/min'].mean()
                                    n_tit_eq = len(df_tit_pac)
                                    ref_pos_counts = df_tit_pac.groupby('POS')['MIN_EF'].count().to_dict()
                                    ref_pos_pac = df_tit_pac.groupby('POS')[['ACC/min', 'MEC/min', 'm/min', 'HSR/min']].mean().to_dict('index')

                                    rows_revulsivos = []
                                    for _, r_sup in df_sup_pac.iterrows():
                                        pos_s = r_sup['POS']
                                        n_tit_pos = int(ref_pos_counts.get(pos_s, 0))
                                        if n_tit_pos >= 2 and pos_s in ref_pos_pac:
                                            r_ref = ref_pos_pac[pos_s]
                                            ref_label = f"{pos_s} (n={n_tit_pos})"
                                        else:
                                            r_ref = {'ACC/min': ref_eq_acc, 'MEC/min': ref_eq_mec, 'm/min': ref_eq_m, 'HSR/min': ref_eq_hsr}
                                            ref_label = f"Equipo (n={n_tit_eq})"
                                        base_acc = r_ref['ACC/min'] if r_ref['ACC/min'] > 0 else ref_eq_acc
                                        base_mec = r_ref['MEC/min'] if r_ref['MEC/min'] > 0 else ref_eq_mec
                                        base_m = r_ref['m/min'] if r_ref['m/min'] > 0 else ref_eq_m

                                        diff_acc_pct = ((r_sup['ACC/min'] - base_acc) / base_acc * 100.0) if base_acc > 0 else 0.0
                                        diff_mec_pct = ((r_sup['MEC/min'] - base_mec) / base_mec * 100.0) if base_mec > 0 else 0.0
                                        diff_m_pct = ((r_sup['m/min'] - base_m) / base_m * 100.0) if base_m > 0 else 0.0

                                        if diff_acc_pct < 0 or diff_mec_pct < 0:
                                            est_pac = "Coste de Ineficiencia (Inferior a Titulares fatigados)"
                                        elif diff_acc_pct < 10.0:
                                            est_pac = "Ritmo Neutro (Sin plus de frescura < +10%)"
                                        else:
                                            est_pac = "Revulsivo de Alto Impacto (≥ +10% ritmo mecánico)"

                                        rows_revulsivos.append({
                                            "JUGADOR": r_sup['JUGADOR'], "POS": pos_s, "Minutos": r_sup['MIN_EF'],
                                            "Ref. Titulares": ref_label,
                                            "ACC/min (Sup)": r_sup['ACC/min'], "ACC/min (Tit)": base_acc, "Δ% ACC/min": diff_acc_pct,
                                            "MEC/min (Sup)": r_sup['MEC/min'], "MEC/min (Tit)": base_mec, "Δ% MEC/min": diff_mec_pct,
                                            "m/min (Sup)": r_sup['m/min'], "Δ% m/min": diff_m_pct, "Diagnóstico Pacing": est_pac
                                        })

                                    df_rev_res = pd.DataFrame(rows_revulsivos).sort_values("Δ% ACC/min", ascending=True)
                                    ineficientes = df_rev_res[df_rev_res["Δ% ACC/min"] < 0]
                                    if not ineficientes.empty:
                                        nombres_inef = ", ".join([f"**{r['JUGADOR']}** ({r['Δ% ACC/min']:+.1f}% ACC/min en {r['Minutos']:.0f}')" for _, r in ineficientes.iterrows()])
                                        st.error(f":material/warning: **Alerta de Ineficiencia en Revulsivos:** {nombres_inef} registraron una densidad de aceleración inferior a la media de los titulares de referencia pese a entrar sin fatiga acumulada.")
                                    else:
                                        st.success(":material/bolt: Todos los suplentes evaluados superaron la densidad mecánica media de los titulares de referencia.")

                                    estilo_pac = (df_rev_res.style.hide(axis="index")
                                        .format(escape="html")
                                        .format({
                                            "Minutos": "{:.0f}'", "ACC/min (Sup)": "{:.2f}", "ACC/min (Tit)": "{:.2f}", "Δ% ACC/min": "{:+.1f}%",
                                            "MEC/min (Sup)": "{:.2f}", "MEC/min (Tit)": "{:.2f}", "Δ% MEC/min": "{:+.1f}%",
                                            "m/min (Sup)": "{:.1f}", "Δ% m/min": "{:+.1f}%"
                                        })
                                        .format_index(escape="html", axis=1)
                                        .map(lambda x: "color: #ef4444; font-weight: 800;" if isinstance(x, (int, float)) and x < 0 else ("color: #10b981; font-weight: 800;" if isinstance(x, (int, float)) and x >= 10 else "color: #f59e0b; font-weight: 800;"), subset=["Δ% ACC/min", "Δ% MEC/min"])
                                        .set_table_attributes('class="modern-dark-table"'))
                                    st.markdown(estilo_pac.to_html(), unsafe_allow_html=True)
                                else:
                                    st.info(
                                        f"Muestra insuficiente para evaluar el pacing de revulsivos: se requiere al menos 1 suplente con ≥{min_min_rev}' "
                                        f"y 1 titular con ≥30' con GPS real (no virtual)."
                                    )

                                if not df_sup_excl.empty:
                                    excl_txt = ", ".join([f"{r['JUGADOR']} ({r['MIN_EF']:.0f}')" for _, r in df_sup_excl.iterrows()])
                                    st.caption(f"Omitidos del juicio de pacing por muestra corta (<{min_min_rev}'): {excl_txt}.")
                            else:
                                st.info("No hay registros GPS reales (no virtuales) suficientes en este partido para evaluar el pacing.")

                        # --- MÓDULO DE CARGA COMPENSATORIA (MD+1 / MD+2 / Post-Partido) ---
                        es_compensatoria = not es_partido and sesion.get('descripcion') in ['MD+1', 'MD+2', 'Post-Partido']
                        
                        if es_partido or es_compensatoria:
                            st.markdown("#### :material/battery_charging_full: Carga Compensatoria (Seguimiento en Vivo)")
                            st.caption("Ajustado por posición específica (Titulares) y carga semanal acumulada en microciclo.")
                            
                            df_hist = st.session_state.df_master_informes.copy()
                            
                            if es_partido:
                                fecha_partido = sesion['fecha']
                            else:
                                df_hist_partidos = df_hist[(df_hist['TIPO_SESION'].str.contains("Partido", na=False)) & (df_hist['FECHA'] < sesion['fecha'])]
                                fecha_partido = df_hist_partidos['FECHA'].max() if not df_hist_partidos.empty else None
                                
                            if fecha_partido:
                                _, _, lunes_partido, _ = obtener_rango_fechas_semana(fecha_partido)
                                lunes_str = lunes_partido.strftime("%Y-%m-%d")
                                
                                df_partido_data = df_hist[df_hist['FECHA'] == fecha_partido].copy()
                                
                                # EXCLUSIÓN CIENTÍFICA: Eliminamos MD+1 y MD+2 del cómputo semanal 
                                # porque pertenecen fisiológicamente a la compensación del partido anterior.
                                df_sem_data = df_hist[
                                    (df_hist['FECHA'] >= lunes_str) & 
                                    (df_hist['FECHA'] < fecha_partido) & 
                                    (df_hist['TIPO_SESION'] == 'Entrenamiento') &
                                    (~df_hist['MD'].isin(['MD+1', 'MD+2']))
                                ].copy()
                                
                                if not df_partido_data.empty:
                                    df_partido_data['MIN_REAL'] = np.where(df_partido_data.get('MIN_GPS', df_partido_data['MIN']) > 0, df_partido_data.get('MIN_GPS', df_partido_data['MIN']), df_partido_data['MIN'])
                                    
                                    titulares_partido = df_partido_data[df_partido_data['ESTADO'] == 'Titular']
                                    suplentes_partido = df_partido_data[df_partido_data['ESTADO'].isin(['Suplente', 'No convocado'])]
                                    
                                    metricas_carga = ['DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC']
                                    dict_pos_esp = {limpiar_nombre(p["JUGADOR"]): p.get("pos_1", p.get("POS", "DEF")) for p in st.session_state.plantilla}
                                    
                                    titulares_densidad = {}
                                    titulares_entreno = {}
                                    
                                    # 1. Extraer densidades de partido de los Titulares por posición (Ignorando 0s)
                                    for _, t in titulares_partido.iterrows():
                                        jug, m_real = t['JUGADOR'], t['MIN_REAL']
                                        pos_e = dict_pos_esp.get(limpiar_nombre(jug), 'DEF')
                                        if pos_e not in titulares_densidad: titulares_densidad[pos_e] = {m: [] for m in metricas_carga}
                                        if m_real > 0:
                                            for m in metricas_carga: 
                                                if t.get(m, 0) > 0: # Solo si registró datos reales
                                                    titulares_densidad[pos_e][m].append(t.get(m, 0) / m_real)
                                            
                                    # Extraer "Semana Teórica Perfecta": Suma de las medias diarias por posición
                                    # EXCLUSIÓN CLÍNICA: Eliminamos "Readaptación" porque sus tareas parciales hunden el Target de exigencia del grupo sano.
                                    df_sem_valido = df_sem_data[df_sem_data['ESTADO'].isin(["Disponible", "Titular", "Suplente", "Recuperación Post-Partido"])]
                                    
                                    for pos in dict_pos_esp.values():
                                        if pos not in titulares_entreno: titulares_entreno[pos] = {m: 0.0 for m in metricas_carga}
                                        
                                    debug_diario_dis = pd.DataFrame() # NUEVO: VARIABLE PARA CAPTURAR EL CALCULO DIARIO
                                        
                                    for m in metricas_carga:
                                        # Filtramos solo a los que realmente acumularon carga ese día para no hundir la media
                                        df_metrica_valida = df_sem_valido[df_sem_valido[m] > 0].copy()
                                        if not df_metrica_valida.empty:
                                            df_metrica_valida['POS_ESP'] = df_metrica_valida['JUGADOR'].apply(lambda x: dict_pos_esp.get(limpiar_nombre(x), 'DEF'))
                                            # Media diaria de los que entrenaron
                                            medias_diarias = df_metrica_valida.groupby(['FECHA', 'POS_ESP'])[m].mean().reset_index()
                                            
                                            if m == 'DIS': debug_diario_dis = medias_diarias.copy() # GUARDAMOS LA FOTO EXACTA DEL VOLUMEN
                                            
                                            # Suma de las medias diarias para construir la semana completa
                                            suma_semanal_teorica = medias_diarias.groupby('POS_ESP')[m].sum().to_dict()
                                            
                                            for p_esp, val in suma_semanal_teorica.items():
                                                if p_esp not in titulares_entreno: titulares_entreno[p_esp] = {mx: 0.0 for mx in metricas_carga}
                                                titulares_entreno[p_esp][m] = val
                                            
                                    for pos_e in titulares_densidad:
                                        for m in metricas_carga:
                                            vals_den = titulares_densidad[pos_e][m]
                                            titulares_densidad[pos_e][m] = np.mean(vals_den) if vals_den else 0.0
                                            
                                    fallback_densidad = {m: np.mean([titulares_densidad[p][m] for p in titulares_densidad if titulares_densidad[p][m] > 0]) if any(titulares_densidad[p][m] > 0 for p in titulares_densidad) else 0 for m in metricas_carga}
                                    fallback_entreno = {m: np.mean([titulares_entreno[p][m] for p in titulares_entreno if titulares_entreno[p][m] > 0]) if any(titulares_entreno[p][m] > 0 for p in titulares_entreno) else 0 for m in metricas_carga}
                                    
                                    # Histórico para desentrenamiento (últimos 3 partidos jugados por el equipo)
                                    fechas_ultimos_3_partidos = df_hist[df_hist['TIPO_SESION'].str.contains("Partido") & (df_hist['FECHA'] <= fecha_partido)]['FECHA'].drop_duplicates().sort_values(ascending=False).head(3).tolist()
                                    
                                    # 2. Calcular déficit de los suplentes
                                    comp_data = []
                                    jugadores_cumplidos = []
                                    for _, sup in suplentes_partido.iterrows():
                                        jug = sup['JUGADOR']
                                        pos_g = sup.get('POS', 'DEF')
                                        pos_e = dict_pos_esp.get(limpiar_nombre(jug), pos_g)
                                        
                                        # EXCLUSIÓN ESTRICTA DE PORTEROS
                                        if pos_g == 'POR' or pos_e == 'Portero':
                                            continue
                                        
                                        densidad_obj = titulares_densidad.get(pos_e, fallback_densidad)
                                        entreno_obj = titulares_entreno.get(pos_e, fallback_entreno)
                                        
                                        # EVALUACIÓN DE DESENTRENAMIENTO (Target 60' o 90')
                                        minutos_objetivo_partido = 60
                                        if len(fechas_ultimos_3_partidos) == 3:
                                            lleva_3_bajos = True
                                            for f_p in fechas_ultimos_3_partidos:
                                                df_p_jug = df_hist[(df_hist['FECHA'] == f_p) & (df_hist['JUGADOR'] == jug)]
                                                min_p = safe_float(df_p_jug['MIN_GPS'].max() if not df_p_jug.empty and df_p_jug['MIN_GPS'].max() > 0 else (df_p_jug['MIN'].max() if not df_p_jug.empty else 0))
                                                if min_p >= 45.0:
                                                    lleva_3_bajos = False
                                                    break
                                            if lleva_3_bajos:
                                                minutos_objetivo_partido = 90

                                        df_sup_ent = df_sem_data[df_sem_data['JUGADOR'] == jug]
                                        mapa_comp = {'DIS': 'COMP_DIS', 'DIS AI': 'COMP_DIS_AI', 'Nº SPR': 'COMP_SPR', 'ACC': 'COMP_ACC', 'DCC': 'COMP_DCC'}
                                        df_post_prev = df_hist[(df_hist['FECHA'] > fecha_partido) & (df_hist['FECHA'] < sesion['fecha']) & (df_hist['JUGADOR'] == jug)] if not es_partido else pd.DataFrame()
                                        
                                        deficit = {}
                                        for m in metricas_carga:
                                            target_partido = densidad_obj[m] * minutos_objetivo_partido
                                            total_target = entreno_obj[m] + target_partido
                                            
                                            col_c = mapa_comp[m]
                                            val_match = safe_float(sup.get(m, 0))
                                            if not es_partido:
                                                # En sesiones MD+1/MD+2 descontamos lo que el suplente ya compensó en el post-partido
                                                val_match += safe_float(sup.get(col_c, 0))
                                                if not df_post_prev.empty and m in df_post_prev.columns:
                                                    val_match += df_post_prev[m].sum()
                                            
                                            ent_acum = (df_sup_ent[m].sum() + (df_sup_ent[col_c].sum() if col_c in df_sup_ent.columns else 0)) if not df_sup_ent.empty else 0
                                            total_actual = ent_acum + val_match
                                            deficit[m] = max(0, total_target - total_actual)
                                            
                                        if deficit['DIS'] > 0 or deficit['DIS AI'] > 0:
                                            d_hoy = next((d for d in sesion['datos_informe'] if limpiar_nombre(d['JUGADOR']) == limpiar_nombre(jug)), {})
                                            
                                            if es_partido:
                                                m_hoy = safe_float(d_hoy.get('COMP_MIN', 0))
                                                hoy_dis = safe_float(d_hoy.get('COMP_DIS', 0))
                                                hoy_hsr = safe_float(d_hoy.get('COMP_DIS_AI', 0))
                                                hoy_spr = safe_float(d_hoy.get('COMP_SPR', 0))
                                                hoy_mec = safe_float(d_hoy.get('COMP_ACC', 0)) + safe_float(d_hoy.get('COMP_DCC', 0))
                                            else:
                                                disp_hoy_dict = {limpiar_nombre(k): v for k, v in sesion.get('disponibilidad', {}).items()}
                                                estado_hoy = disp_hoy_dict.get(limpiar_nombre(jug), "Disponible")
                                                if estado_hoy not in ["Disponible", "Recuperación Post-Partido", "Titular", "Suplente"]:
                                                    continue 
                                                    
                                                m_hoy = safe_float(d_hoy.get('MIN_GPS', d_hoy.get('MIN', 0)))
                                                if not d_hoy or m_hoy == 0: continue 
                                                
                                                hoy_dis = safe_float(d_hoy.get('DIS', 0))
                                                hoy_hsr = safe_float(d_hoy.get('DIS AI', d_hoy.get('HID >21', 0)))
                                                hoy_spr = safe_float(d_hoy.get('Nº SPR', d_hoy.get('SPR >24', 0)))
                                                hoy_mec = safe_float(d_hoy.get('ACC', 0)) + safe_float(d_hoy.get('DCC', 0))

                                            min_obj_v = deficit['DIS'] / densidad_obj['DIS'] if densidad_obj['DIS'] > 0 else 0
                                            min_obj_i = deficit['DIS AI'] / densidad_obj['DIS AI'] if densidad_obj['DIS AI'] > 0 else 0
                                            min_obj_m = (deficit['ACC'] + deficit['DCC']) / (densidad_obj['ACC'] + densidad_obj['DCC']) if (densidad_obj['ACC'] + densidad_obj['DCC']) > 0 else 0
                                            min_obj_real = (min_obj_v + min_obj_i + min_obj_m) / 3

                                            comp_data.append({
                                                "JUGADOR": jug, "POS": pos_e,
                                                "Obj_DIS": deficit['DIS'], "Hoy_DIS": hoy_dis,
                                                "Obj_HSR": deficit['DIS AI'], "Hoy_HSR": hoy_hsr,
                                                "Obj_SPR": deficit['Nº SPR'], "Hoy_SPR": hoy_spr,
                                                "Obj_MEC": deficit['ACC'] + deficit['DCC'], "Hoy_MEC": hoy_mec,
                                                "MIN_Hoy": m_hoy,
                                                "Den_Obj_DIS": densidad_obj['DIS'] * 1000, "Den_Hoy_DIS": (hoy_dis*1000)/m_hoy if m_hoy>0 else 0,
                                                "Den_Obj_HSR": densidad_obj['DIS AI'], "Den_Hoy_HSR": hoy_hsr/m_hoy if m_hoy>0 else 0,
                                                "Den_Obj_MEC": densidad_obj['ACC'] + densidad_obj['DCC'],
                                                "Min_Obj_Real": min_obj_real,
                                                "Target_Base": minutos_objetivo_partido
                                            })
                                        else:
                                            if jug not in jugadores_cumplidos:
                                                jugadores_cumplidos.append(jug)

                                    if comp_data:
                                        for c in comp_data:
                                            p_dis = min(100, (c['Hoy_DIS'] / c['Obj_DIS']) * 100) if c['Obj_DIS'] > 0 else 100
                                            p_hsr = min(100, (c['Hoy_HSR'] / c['Obj_HSR']) * 100) if c['Obj_HSR'] > 0 else 100
                                            p_mec = min(100, (c['Hoy_MEC'] / c['Obj_MEC']) * 100) if c['Obj_MEC'] > 0 else 100
                                            
                                            min_comp_v = (c['Hoy_DIS'] / (c['Den_Obj_DIS']/1000)) if c['Den_Obj_DIS'] > 0 else 0
                                            min_comp_i = (c['Hoy_HSR'] / c['Den_Obj_HSR']) if c['Den_Obj_HSR'] > 0 else 0
                                            min_comp_m = (c['Hoy_MEC'] / c['Den_Obj_MEC']) if c.get('Den_Obj_MEC', 0) > 0 else 0
                                            
                                            min_comp_real = (min_comp_v + min_comp_i + min_comp_m) / 3
                                            
                                            target_90_html = ""
                                            if c.get("Target_Base", 60) == 90:
                                                ico_warn_t90 = material_icon("warning", size="1.05rem", color="#f59e0b", extra_style="margin-right: 4px;")
                                                target_90_html = f"<span style='color: #f59e0b; margin-left: 5px; display:inline-flex; align-items:center;' title='Target 90 minutos por desentrenamiento'>{ico_warn_t90} Target 90'</span>"

                                            st.markdown(f"""
                                            <div style="background: #111318; border: 1px solid #1c1f26; border-left: 4px solid #C5A059; padding: 12px; border-radius: 8px; margin-bottom: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.15);">
                                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                                                    <strong style="color: #f8fafc; font-size: 1.1rem;">{esc_html(c['JUGADOR'])} <span style="font-size: 0.8rem; color: #94a3b8;">({esc_html(c['POS'])})</span></strong>
                                                    <span style="color: #10b981; font-weight: 800; font-size: 0.9rem;">Eq. Partido: ~{min_comp_real:.0f} / {c['Min_Obj_Real']:.0f} min {target_90_html}</span>
                                                </div>
                                                <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 20px;">
                                                    <div>
                                                        <div style="display: flex; justify-content: space-between; font-size: 0.75rem; color: #94a3b8; margin-bottom: 4px; font-weight: 800;">
                                                            <span>VOLUMEN ({c['Hoy_DIS']:.1f} / {c['Obj_DIS']:.1f} km)</span>
                                                            <span style="color: #0ea5e9;">{p_dis:.0f}%</span>
                                                        </div>
                                                        <div style="background: #1c1f26; height: 6px; border-radius: 3px; overflow: hidden; margin-bottom: 4px;">
                                                            <div style="background: #0ea5e9; width: {p_dis}%; height: 100%;"></div>
                                                        </div>
                                                        <div style="font-size: 0.7rem; color: #64748b; font-weight: 600;">Densidad actual: {c['Den_Hoy_DIS']:.0f} m/m (Obj: {c['Den_Obj_DIS']:.0f})</div>
                                                    </div>
                                                    <div>
                                                        <div style="display: flex; justify-content: space-between; font-size: 0.75rem; color: #94a3b8; margin-bottom: 4px; font-weight: 800;">
                                                            <span>HSR ({c['Hoy_HSR']:.0f} / {c['Obj_HSR']:.0f} m)</span>
                                                            <span style="color: #f59e0b;">{p_hsr:.0f}%</span>
                                                        </div>
                                                        <div style="background: #1c1f26; height: 6px; border-radius: 3px; overflow: hidden; margin-bottom: 4px;">
                                                            <div style="background: #f59e0b; width: {p_hsr}%; height: 100%;"></div>
                                                        </div>
                                                        <div style="font-size: 0.7rem; color: #64748b; font-weight: 600;">Densidad actual: {c['Den_Hoy_HSR']:.1f} m/m (Obj: {c['Den_Obj_HSR']:.1f})</div>
                                                    </div>
                                                    <div>
                                                        <div style="display: flex; justify-content: space-between; font-size: 0.75rem; color: #94a3b8; margin-bottom: 4px; font-weight: 800;">
                                                            <span>TENSIÓN ({c['Hoy_MEC']:.0f} / {c['Obj_MEC']:.0f} acc)</span>
                                                            <span style="color: #ef4444;">{p_mec:.0f}%</span>
                                                        </div>
                                                        <div style="background: #1c1f26; height: 6px; border-radius: 3px; overflow: hidden; margin-bottom: 4px;">
                                                            <div style="background: #ef4444; width: {p_mec}%; height: 100%;"></div>
                                                        </div>
                                                        <div style="font-size: 0.7rem; color: #64748b; font-weight: 600;">Densidad actual: {(c['Hoy_MEC']/c['MIN_Hoy']) if c.get('MIN_Hoy',0)>0 else 0:.1f} n/m (Obj: {c['Den_Obj_MEC']:.1f})</div>
                                                    </div>
                                                </div>
                                            </div>
                                            """, unsafe_allow_html=True)
                                            
                                    if jugadores_cumplidos:
                                        st.success(f":material/check_circle: **Carga semanal cumplida:** {', '.join(jugadores_cumplidos)} ya han igualado o superado el objetivo de su posición durante la semana (no requieren compensación extra).")
                            else:
                                st.info("No hay registros de un partido previo o titulares para calcular el déficit.")

                        # --- 8. EXPORTACIÓN A PDF (INFORME MAESTRO) ---
                        st.markdown("---")
                        
                        dict_figs_sesion = {
                            "Desglose de Wellness": fig_well,
                            "Calidad de Recuperación (TQR)": fig_tqr,
                            "Carga de Sesión": fig2,
                            "Riesgo de Lesión (Ratio A/C)": fig3,
                            "Huella Dactilar": locals().get('fig_hd', None),
                            "Volumen vs Intensidad": fig5,
                            "ACC vs DCC": fig4
                        }
                        
                        pdf_key = f"pdf_inf_{idx_real}"
                        if pdf_key not in st.session_state:
                            if st.button(":material/picture_as_pdf: Generar PDF del Informe de Sesión", type="secondary", use_container_width=True, key=f"btn_pdf_inf_{idx_real}"):
                                with st.spinner("Procesando gráficos y compilando PDF (esto puede tardar unos segundos)..."):
                                    st.session_state[pdf_key] = generar_pdf_completo(
                                        sesion, df_para_medias, df_graficos, 
                                        alertas_multi, alertas_rec, alertas_car, dict_figs_sesion,
                                        st.session_state.get('escudo_equipo')
                                    )
                                st.rerun()
                        else:
                            c_pdf1, c_pdf2 = st.columns(2)
                            
                            nom_dyn = sesion.get("nombre_dinamico", "")
                            num = ''.join(filter(str.isdigit, nom_dyn)) if nom_dyn else "X"
                            fecha_f = datetime.strptime(sesion['fecha'], "%Y-%m-%d").strftime("%d-%m-%Y")
                            
                            if "Partido" in sesion.get("tipo", ""):
                                rival = sesion.get("rival", "Rival").strip()
                                pref = "J" if "Oficial" in sesion.get("tipo", "") else "A"
                                nombre_archivo_pdf = f"{pref}{num} vs {rival}.pdf"
                            else:
                                md = sesion.get("descripcion", "TD")
                                nombre_archivo_pdf = f"S{num} {md} {fecha_f}.pdf"

                            with c_pdf1:
                                st.download_button(
                                    label=":material/download: Descargar PDF",
                                    data=st.session_state[pdf_key],
                                    file_name=nombre_archivo_pdf,
                                    mime="application/pdf",
                                    use_container_width=True,
                                    key=f"btn_down_pdf_{idx_real}"
                                )
                            with c_pdf2:
                                if st.button(":material/delete: Descartar PDF", type="secondary", use_container_width=True, key=f"btn_del_pdf_{idx_real}"):
                                    del st.session_state[pdf_key]
                                    st.rerun()
                else:
                    render_estado_vacio(
                        icono=":material/bar_chart:",
                        titulo="Informe no disponible",
                        descripcion="Aún no se han procesado ni guardado datos para esta sesión.",
                        accion_sugerida="Ve a la herramienta 'Cargar Datos' para introducir o sincronizar los registros de la sesión."
                    )

            # ---------------------------------------------------------
            # HERRAMIENTA 3: CARGA DE DATOS (FORMULARIO OPTIMIZADO)
            # ---------------------------------------------------------
            elif active_view == "datos":
                st.markdown(f"#### :material/folder_open: CARGA DE DATOS | {sesion['fecha']}")
                if f'msg_sync_{idx_real}' in st.session_state:
                    for msg in st.session_state[f'msg_sync_{idx_real}']:
                        if ":material/check_circle:" in msg: st.success(msg)
                        elif ":material/warning:" in msg: st.warning(msg)
                        elif ":material/help:" in msg or ":material/info:" in msg: st.info(msg)
                    del st.session_state[f'msg_sync_{idx_real}']

                t_man, t_exc = st.tabs([":material/edit_document: Edición Manual de Tabla", ":material/upload_file: Importar desde Excel / CSV"])
                
                with t_man:
                    st.caption("Modifica la tabla a tu ritmo. Los cálculos internos y el guardado solo se ejecutarán cuando pulses el botón de abajo.")
                    if sesion.get("datos_informe"):
                        df_manual_base = pd.DataFrame(sesion["datos_informe"])
                    else:
                        rows = []
                        for p in st.session_state.plantilla:
                            rows.append({"JUGADOR": p["JUGADOR"], "POS": p["POS"], "TQR": 0.0, "W_Humor": 0.0, "W_Sueño": 0.0, "W_Fatiga": 0.0, "W_Dolor": 0.0, "W_Estres": 0.0, "RPE": 0.0, "MIN": 0.0, "MIN_GPS": 0.0, "DIS": 0.0, "HID >21": 0.0, "HID >24": 0.0, "SPR >24": 0.0, "SPR >27": 0.0, "V_Med": 0.0, "V_Max": 0.0, "ACC_Max": 0.0, "ACC >2": 0.0, "ACC >3": 0.0, "ACC >4": 0.0, "DCC >2": 0.0, "DCC >3": 0.0, "DCC >4": 0.0, "R_0_7": 0.0, "R_7_14": 0.0, "R_14_21": 0.0, "R_21_24": 0.0, "R_24_27": 0.0, "R_27_30": 0.0, "R_30_45": 0.0})
                        df_manual_base = pd.DataFrame(rows)
                        
                    if "V_Max" not in df_manual_base.columns: df_manual_base["V_Max"] = df_manual_base.get("VMAX", 0.0)
                    if "HID >21" not in df_manual_base.columns: df_manual_base["HID >21"] = df_manual_base.get("DIS AI", 0.0)
                    if "SPR >24" not in df_manual_base.columns: df_manual_base["SPR >24"] = df_manual_base.get("Nº SPR", 0.0)
                    if "ACC >3" not in df_manual_base.columns: df_manual_base["ACC >3"] = df_manual_base.get("ACC", 0.0)
                    if "DCC >3" not in df_manual_base.columns: df_manual_base["DCC >3"] = df_manual_base.get("DCC", 0.0)

                    cols_to_show = ["JUGADOR", "POS", "TQR", "W_Humor", "W_Sueño", "W_Fatiga", "W_Dolor", "W_Estres", "RPE", "MIN", "MIN_GPS"]
                    
                    if es_partido:
                        cols_to_show.extend(["COMP_MIN", "COMP_DIS", "COMP_DIS_AI", "COMP_SPR", "COMP_ACC", "COMP_DCC"])
                        
                    cols_to_show.extend(["DIS", "HID >21", "HID >24", "SPR >24", "SPR >27", "V_Med", "V_Max", "ACC_Max", "ACC >2", "ACC >3", "ACC >4", "DCC >2", "DCC >3", "DCC >4", "R_0_7", "R_7_14", "R_14_21", "R_21_24", "R_24_27", "R_27_30", "R_30_45"])
                    
                    for c in cols_to_show:
                        if c not in df_manual_base.columns: df_manual_base[c] = 0.0
                            
                    with st.form(key=f"form_manual_{idx_real}"):
                        edited_df = st.data_editor(
                            df_manual_base[cols_to_show],
                            use_container_width=True,
                            hide_index=True,
                            disabled=["JUGADOR", "POS"]
                        )
                        
                        col_btn1, col_btn2 = st.columns(2)
                        with col_btn1:
                            submit_manual = st.form_submit_button(":material/save: Guardar y Calcular Tabla", type="primary", use_container_width=True)
                        with col_btn2:
                            del_manual = st.form_submit_button(":material/delete: Vaciar Datos de Sesión", type="secondary", use_container_width=True)
                            
                        if submit_manual:
                            full_records = []
                            for idx_row, row in edited_df.iterrows():
                                suma_well = safe_float(row["W_Humor"]) + safe_float(row["W_Sueño"]) + safe_float(row["W_Fatiga"]) + safe_float(row["W_Dolor"]) + safe_float(row["W_Estres"])
                                min_ses = safe_float(row["MIN"])
                                min_gps_val = safe_float(row["MIN_GPS"])
                                
                                if min_gps_val > 0 and safe_float(row["DIS"]) > 0:
                                    dis = safe_float(row["DIS"]); dis_ai_21 = safe_float(row["HID >21"]); dis_ai_24 = safe_float(row["HID >24"]); spr_24 = safe_float(row["SPR >24"]); spr_27 = safe_float(row["SPR >27"]); v_med = safe_float(row["V_Med"]); v_max = safe_float(row["V_Max"]); acc_max = safe_float(row["ACC_Max"]); acc_2 = safe_float(row["ACC >2"]); acc_3 = safe_float(row["ACC >3"]); acc_4 = safe_float(row["ACC >4"]); dcc_2 = safe_float(row["DCC >2"]); dcc_3 = safe_float(row["DCC >3"]); dcc_4 = safe_float(row["DCC >4"]); r_0_7 = safe_float(row["R_0_7"]); r_7_14 = safe_float(row["R_7_14"]); r_14_21 = safe_float(row["R_14_21"]); r_21_24 = safe_float(row["R_21_24"]); r_24_27 = safe_float(row["R_24_27"]); r_27_30 = safe_float(row["R_27_30"]); r_30_45 = safe_float(row["R_30_45"])
                                else:
                                    dis = dis_ai_21 = dis_ai_24 = spr_24 = spr_27 = v_med = v_max = acc_max = acc_2 = acc_3 = acc_4 = dcc_2 = dcc_3 = dcc_4 = r_0_7 = r_7_14 = r_14_21 = r_21_24 = r_24_27 = r_27_30 = r_30_45 = 0.0

                                comp_min_ses = safe_float(row.get("COMP_MIN", 0.0))
                                carga_total_man = (min_ses + comp_min_ses) * safe_float(row["RPE"])
                                ewma_aguda = 0.0
                                ewma_cronica = 0.0
                                ratio_ac = 1.0
                                
                                full_records.append({
                                    "JUGADOR": row["JUGADOR"],
                                    "POS": row["POS"],
                                    "TQR": safe_float(row["TQR"]),
                                    "WELLNESS": suma_well,
                                    "W_Humor": safe_float(row["W_Humor"]),
                                    "W_Sueño": safe_float(row["W_Sueño"]),
                                    "W_Fatiga": safe_float(row["W_Fatiga"]),
                                    "W_Dolor": safe_float(row["W_Dolor"]),
                                    "W_Estres": safe_float(row["W_Estres"]),
                                    "RPE": safe_float(row["RPE"]),
                                    "MIN": min_ses,
                                    "MIN_GPS": min_gps_val,
                                    "COMP_MIN": comp_min_ses,
                                    "CARGA": carga_total_man,
                                    "EWMA AGUDA": ewma_aguda,
                                    "EWMA CRÓNICA": ewma_cronica,
                                    "RATIO A/C": ratio_ac,
                                    "DIS": dis,
                                    "COMP_DIS": safe_float(row.get("COMP_DIS", 0.0)),
                                    "DIS AI": dis_ai_21,
                                    "COMP_DIS_AI": safe_float(row.get("COMP_DIS_AI", 0.0)),
                                    "Nº SPR": spr_24,
                                    "COMP_SPR": safe_float(row.get("COMP_SPR", 0.0)),
                                    "ACC": acc_3,
                                    "COMP_ACC": safe_float(row.get("COMP_ACC", 0.0)),
                                    "DCC": dcc_3,
                                    "COMP_DCC": safe_float(row.get("COMP_DCC", 0.0)),
                                    "VMAX": v_max,
                                    "HID >21": dis_ai_21,
                                    "HID >24": dis_ai_24,
                                    "SPR >24": spr_24,
                                    "SPR >27": spr_27,
                                    "V_Med": v_med,
                                    "V_Max": v_max,
                                    "ACC_Max": acc_max,
                                    "ACC >2": acc_2,
                                    "ACC >3": acc_3,
                                    "ACC >4": acc_4,
                                    "DCC >2": dcc_2,
                                    "DCC >3": dcc_3,
                                    "DCC >4": dcc_4,
                                    "R_0_7": r_0_7,
                                    "R_7_14": r_7_14,
                                    "R_14_21": r_14_21,
                                    "R_21_24": r_21_24,
                                    "R_24_27": r_24_27,
                                    "R_27_30": r_27_30,
                                    "R_30_45": r_30_45,
                                    "Z1": r_0_7 + r_7_14,
                                    "Z2": r_14_21,
                                    "Z3": r_21_24,
                                    "Z4": r_24_27,
                                    "Z5": r_27_30,
                                    "Z6": r_30_45
                                })
                                
                            # Imputar GPS automático antes de guardar
                            full_records = aplicar_imputacion_gps_global(full_records, sesion, st.session_state.plantilla)
                            
                            st.session_state.sesiones[idx_real]['datos_informe'] = full_records
                            st.session_state.sesiones[idx_real]['informe_generado'] = True
                            
                            # Actualizar primero el DataFrame maestro en RAM una sola vez y leer EWMA en O(1)
                            reconstruir_dataframes_globales()
                            ewma_post = obtener_ewma_fecha(sesion["fecha"])
                            for reg_item in st.session_state.sesiones[idx_real]['datos_informe']:
                                d_ewma = ewma_post.get(reg_item["JUGADOR"], {})
                                reg_item["EWMA AGUDA"] = d_ewma.get("EWMA AGUDA", reg_item["CARGA"])
                                reg_item["EWMA CRÓNICA"] = d_ewma.get("EWMA CRÓNICA", reg_item["CARGA"])
                                reg_item["RATIO A/C"] = d_ewma.get("RATIO A/C", 1.0)
                                
                            guardar_datos(modulo="sesiones", reconstruir=False)
                            st.success(":material/check_circle: Datos de la sesión guardados y calculados correctamente.")
                            st.rerun()
                            
                        elif del_manual:
                            st.session_state.sesiones[idx_real]['datos_informe'] = []
                            st.session_state.sesiones[idx_real]['informe_generado'] = False
                            guardar_datos(modulo="sesiones")
                            st.warning(":material/delete: Los datos de la sesión han sido vaciados correctamente.")
                            st.rerun()

                with t_exc:
                    st.caption("Acepta archivos Excel (.xlsx) y CSV (.csv). Asegúrate de tener configurados los nombres de columnas en Configuración.")
                    if es_partido:
                        col_up1, col_up2, col_up3, col_up4 = st.columns(4)
                        with col_up1: archivo_well = st.file_uploader("1. Wellness:", type=["xlsx", "csv"], key=f"up_w_{idx_real}")
                        with col_up2: archivo_rpe = st.file_uploader("2. RPE:", type=["xlsx", "csv"], key=f"up_r_{idx_real}")
                        with col_up3: archivo_gps = st.file_uploader("3. GPS Partido:", type=["xlsx", "csv"], key=f"up_g_{idx_real}")
                        with col_up4: archivo_gps_comp = st.file_uploader("4. GPS Compensación:", type=["xlsx", "csv"], key=f"up_gc_{idx_real}")
                    else:
                        col_up1, col_up2, col_up3 = st.columns(3)
                        with col_up1: archivo_well = st.file_uploader("1. Wellness:", type=["xlsx", "csv"], key=f"up_w_{idx_real}")
                        with col_up2: archivo_rpe = st.file_uploader("2. RPE:", type=["xlsx", "csv"], key=f"up_r_{idx_real}")
                        with col_up3: archivo_gps = st.file_uploader("3. GPS:", type=["xlsx", "csv"], key=f"up_g_{idx_real}")
                        archivo_gps_comp = None
                    
                    if st.button(":material/settings: Sincronizar Archivos", type="primary", use_container_width=True):
                        try:
                            df_w_up = leer_archivo_tabular(archivo_well) if archivo_well else pd.DataFrame()
                            df_r_up = leer_archivo_tabular(archivo_rpe) if archivo_rpe else pd.DataFrame()
                            df_g_up = leer_archivo_tabular(archivo_gps) if archivo_gps else pd.DataFrame()
                            df_gc_up = leer_archivo_tabular(archivo_gps_comp) if archivo_gps_comp else pd.DataFrame()
                            
                            cfg_mapeo_default = get_default_config_mapeo()
                            cfg_mapeo_usr = st.session_state.get("config_mapeo", {})
                            cfg_w = {**cfg_mapeo_default["wellness"], **cfg_mapeo_usr.get("wellness", {})}
                            cfg_r = {**cfg_mapeo_default["rpe"], **cfg_mapeo_usr.get("rpe", {})}
                            cfg_g = {**cfg_mapeo_default["gps"], **cfg_mapeo_usr.get("gps", {})}
                            
                            errores_criticos = []
                            if not df_w_up.empty:
                                valido, err = validar_columnas_excel(df_w_up, "Wellness", [cfg_w.get("nombre", "Nombre"), cfg_w.get("fecha", "Marca temporal")])
                                if not valido: errores_criticos.append(err)
                            if not df_r_up.empty:
                                valido, err = validar_columnas_excel(df_r_up, "RPE", [cfg_r.get("nombre", "Nombre"), cfg_r.get("fecha", "Marca temporal")])
                                if not valido: errores_criticos.append(err)
                            if not df_g_up.empty:
                                valido, err = validar_columnas_excel(df_g_up, "GPS", [cfg_g.get("nombre", "Player Name"), cfg_g.get("fecha", "Activity Date"), cfg_g.get("dis", "Distance (km)")])
                                if not valido: errores_criticos.append(err)
                            if not df_gc_up.empty:
                                valido, err = validar_columnas_excel(df_gc_up, "GPS Compensación", [cfg_g.get("nombre", "Player Name"), cfg_g.get("fecha", "Activity Date"), cfg_g.get("dis", "Distance (km)")])
                                if not valido: errores_criticos.append(err)
                                    
                            if errores_criticos:
                                for error_msg in errores_criticos: st.markdown(f"<div style='background-color: #fef2f2; border-left: 4px solid #dc2626; padding: 15px; margin-bottom: 10px; border-radius: 6px; color: #991b1b;'>{error_msg}</div>", unsafe_allow_html=True)
                                st.stop() # Bloqueo crítico para impedir contaminación de datos
                            else:
                                fecha_sesion_str = pd.to_datetime(sesion['fecha']).strftime('%Y-%m-%d')
                                def filtrar_fecha_dinamico(df, col_fecha_config):
                                    if df.empty: return df
                                    col_f = resolver_columna(df, col_fecha_config)
                                    if not col_f: col_f = next((c for c in df.columns if 'marca temporal' in str(c).lower() or 'activity date' in str(c).lower() or 'date' in str(c).lower() or 'fecha' in str(c).lower()), None)
                                    if col_f:
                                        def _parsear_fecha(val):
                                            if pd.isna(val): return pd.NaT
                                            if isinstance(val, (pd.Timestamp, datetime, date)): return pd.to_datetime(val)
                                            s = str(val).strip()
                                            es_iso = len(s) >= 10 and s[:4].isdigit() and s[4] in ('-', '/')
                                            return pd.to_datetime(s, dayfirst=not es_iso, errors='coerce')

                                        df = df.copy()
                                        df['_FECHA_DT_TEMP'] = df[col_f].apply(_parsear_fecha)
                                        df['FECHA_TEMP'] = df['_FECHA_DT_TEMP'].dt.strftime('%Y-%m-%d')
                                        df_f = df[df['FECHA_TEMP'] == fecha_sesion_str].copy()
                                        if not df_f.empty and df_f['_FECHA_DT_TEMP'].notna().any():
                                            df_f = df_f.sort_values('_FECHA_DT_TEMP', kind='mergesort')
                                        return df_f.drop(columns=['FECHA_TEMP', '_FECHA_DT_TEMP'], errors='ignore')
                                    return df

                                df_w_up = filtrar_fecha_dinamico(df_w_up, cfg_w.get("fecha", "Marca temporal"))
                                df_r_up = filtrar_fecha_dinamico(df_r_up, cfg_r.get("fecha", "Marca temporal"))
                                df_g_up = filtrar_fecha_dinamico(df_g_up, cfg_g.get("fecha", "Activity Date"))
                                df_gc_up = filtrar_fecha_dinamico(df_gc_up, cfg_g.get("fecha", "Activity Date"))

                                nombres_plantilla = [p['JUGADOR'] for p in st.session_state.plantilla]
                                no_encontrados_en_app = set()

                                def _matchear_df_jugadores(df_src, col_cfg_nom):
                                    if df_src.empty:
                                        return df_src
                                    col_real = resolver_columna(df_src, col_cfg_nom)
                                    if not col_real:
                                        return df_src.iloc[0:0].copy()
                                    df_out = df_src.copy()
                                    df_out['JUGADOR_MATCH'] = df_out[col_real].apply(lambda v: emparejar_nombre(v, nombres_plantilla))
                                    sin_match = df_out[df_out['JUGADOR_MATCH'].isna()][col_real].dropna()
                                    for val_raw in sin_match.tolist():
                                        val_txt = str(val_raw).strip()
                                        if val_txt and val_txt.lower() not in {"nan", "none", "null", "-", "--"}:
                                            no_encontrados_en_app.add(val_txt)
                                    return df_out.dropna(subset=['JUGADOR_MATCH'])

                                faltan_w = []
                                if not df_w_up.empty:
                                    df_w_up = _matchear_df_jugadores(df_w_up, cfg_w.get("nombre", "Nombre"))
                                    faltan_w = [n for n in nombres_plantilla if n not in df_w_up['JUGADOR_MATCH'].tolist()]
                                elif archivo_well:
                                    faltan_w = nombres_plantilla.copy()

                                faltan_r = []
                                if not df_r_up.empty:
                                    df_r_up = _matchear_df_jugadores(df_r_up, cfg_r.get("nombre", "Nombre"))
                                    faltan_r = [n for n in nombres_plantilla if n not in df_r_up['JUGADOR_MATCH'].tolist()]
                                elif archivo_rpe:
                                    faltan_r = nombres_plantilla.copy()

                                if not df_g_up.empty:
                                    df_g_up = _matchear_df_jugadores(df_g_up, cfg_g.get("nombre", "Player Name"))

                                if not df_gc_up.empty:
                                    df_gc_up = _matchear_df_jugadores(df_gc_up, cfg_g.get("nombre", "Player Name"))

                                col_map_w = construir_mapa_columnas(df_w_up)
                                col_map_r = construir_mapa_columnas(df_r_up)
                                col_map_g = construir_mapa_columnas(df_g_up)
                                col_map_gc = construir_mapa_columnas(df_gc_up)

                                fact_g = detectar_factores_gps(df_g_up, col_map_g, cfg_g) if not df_g_up.empty else {"dis": 1.0, "hid_21": 1000.0, "hid_24": 1000.0, "zonas": 1000.0, "metros_detectados": False}
                                fact_gc = detectar_factores_gps(df_gc_up, col_map_gc, cfg_g) if not df_gc_up.empty else {"dis": 1.0, "hid_21": 1000.0, "hid_24": 1000.0, "zonas": 1000.0, "metros_detectados": False}

                                stats_partido_clean = {limpiar_nombre(k): v for k, v in sesion.get("estadisticas_partido", {}).items()}
                                jugadores_fallback_min = []
                                fallback_comp_min = []

                                datos_actuales = {d["JUGADOR"]: d for d in sesion.get("datos_informe", [])}
                                registros_sesion = []
                                for nombre_final in sorted(nombres_plantilla):
                                    match_p = next((p for p in st.session_state.plantilla if p['JUGADOR'] == nombre_final), None)
                                    pos_jug = match_p['POS'] if match_p else "DEF"

                                    reg = dict(datos_actuales.get(nombre_final, {
                                        "JUGADOR": nombre_final, "POS": pos_jug, "TQR": 0.0, "WELLNESS": 0.0, "W_Humor": 0.0, "W_Sueño": 0.0, "W_Fatiga": 0.0, "W_Dolor": 0.0, "W_Estres": 0.0, "RPE": 0.0, "MIN": 0.0, "MIN_GPS": 0.0, "COMP_MIN": 0.0, "CARGA": 0.0, "EWMA AGUDA": 0.0, "EWMA CRÓNICA": 0.0, "RATIO A/C": 0.0, "DIS": 0.0, "COMP_DIS": 0.0, "DIS AI": 0.0, "COMP_DIS_AI": 0.0, "Nº SPR": 0.0, "COMP_SPR": 0.0, "ACC": 0.0, "COMP_ACC": 0.0, "DCC": 0.0, "COMP_DCC": 0.0, "VMAX": 0.0, "Z1": 0.0, "Z2": 0.0, "Z3": 0.0, "Z4": 0.0, "Z5": 0.0, "Z6": 0.0, "HID >21": 0.0, "HID >24": 0.0, "SPR >24": 0.0, "SPR >27": 0.0, "V_Med": 0.0, "V_Max": 0.0, "ACC_Max": 0.0, "ACC >2": 0.0, "ACC >3": 0.0, "ACC >4": 0.0, "DCC >2": 0.0, "DCC >3": 0.0, "DCC >4": 0.0, "R_0_7": 0.0, "R_7_14": 0.0, "R_14_21": 0.0, "R_21_24": 0.0, "R_24_27": 0.0, "R_27_30": 0.0, "R_30_45": 0.0
                                    }))

                                    if not df_r_up.empty and cfg_r:
                                        match_r = df_r_up[df_r_up['JUGADOR_MATCH'] == nombre_final]
                                        if not match_r.empty:
                                            r_r = match_r.iloc[-1]
                                            reg["RPE"] = safe_float(obtener_valor_col(r_r, col_map_r, cfg_r.get("rpe", "RPE"), 0))
                                            min_rpe = extraer_minutos(obtener_valor_col(r_r, col_map_r, cfg_r.get("minutos", "MIN"), 0))
                                            if min_rpe > 0:
                                                reg["MIN"] = min_rpe

                                    if not df_w_up.empty and cfg_w:
                                        match_w = df_w_up[df_w_up['JUGADOR_MATCH'] == nombre_final]
                                        if not match_w.empty:
                                            r_w = match_w.iloc[-1]
                                            reg["TQR"] = safe_float(obtener_valor_col(r_w, col_map_w, cfg_w.get("tqr", "TQR"), 0))
                                            reg["W_Fatiga"] = safe_float(obtener_valor_col(r_w, col_map_w, cfg_w.get("fatiga", "W_Fatiga"), 0))
                                            reg["W_Sueño"] = safe_float(obtener_valor_col(r_w, col_map_w, cfg_w.get("sueno", "W_Sueño"), 0))
                                            reg["W_Dolor"] = safe_float(obtener_valor_col(r_w, col_map_w, cfg_w.get("dolor", "W_Dolor"), 0))
                                            reg["W_Estres"] = safe_float(obtener_valor_col(r_w, col_map_w, cfg_w.get("estres", "W_Estres"), 0))
                                            reg["W_Humor"] = safe_float(obtener_valor_col(r_w, col_map_w, cfg_w.get("humor", "W_Humor"), 0))
                                            reg["WELLNESS"] = reg["W_Fatiga"] + reg["W_Sueño"] + reg["W_Dolor"] + reg["W_Estres"] + reg["W_Humor"]

                                    if not df_g_up.empty and cfg_g:
                                        match_g = df_g_up[df_g_up['JUGADOR_MATCH'] == nombre_final]
                                        if not match_g.empty:
                                            filas_activas_g = []
                                            for _, rg in match_g.iterrows():
                                                dis_r = safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("dis", "Distance (km)"), 0)) * fact_g["dis"]
                                                min_r = extraer_minutos(obtener_valor_col(rg, col_map_g, cfg_g.get("min_gps", "Time Played"), 0))
                                                if dis_r > 0 or min_r > 0:
                                                    filas_activas_g.append((rg, dis_r, min_r))

                                            dis_sum = sum(d_r for _, d_r, _ in filas_activas_g)
                                            if dis_sum > 0:
                                                min_gps_sum = sum(m_r for _, _, m_r in filas_activas_g)
                                                if min_gps_sum > 0:
                                                    reg["MIN_GPS"] = round(min_gps_sum, 2)
                                                    reg["MIN"] = reg["MIN_GPS"]
                                                elif safe_float(reg.get("MIN", 0)) > 0:
                                                    reg["MIN_GPS"] = safe_float(reg.get("MIN", 0))

                                                reg["DIS"] = dis_sum
                                                reg["HID >21"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("hid_21", ""), 0)) * fact_g["hid_21"] for rg, _, _ in filas_activas_g)
                                                reg["DIS AI"] = reg["HID >21"]
                                                reg["HID >24"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("hid_24", ""), 0)) * fact_g["hid_24"] for rg, _, _ in filas_activas_g)
                                                reg["SPR >24"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("spr_24", ""), 0)) for rg, _, _ in filas_activas_g)
                                                reg["Nº SPR"] = reg["SPR >24"]
                                                reg["SPR >27"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("spr_27", ""), 0)) for rg, _, _ in filas_activas_g)

                                                v_med_num = 0.0
                                                v_med_den = 0.0
                                                for rg, d_r, m_r in filas_activas_g:
                                                    vm = safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("v_med", ""), 0))
                                                    if vm > 0:
                                                        peso_vm = m_r if m_r > 0 else d_r
                                                        v_med_num += vm * peso_vm
                                                        v_med_den += peso_vm
                                                reg["V_Med"] = (v_med_num / v_med_den) if v_med_den > 0 else 0.0

                                                reg["VMAX"] = max((safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("v_max", ""), 0)) for rg, _, _ in filas_activas_g), default=0.0)
                                                reg["V_Max"] = reg["VMAX"]
                                                reg["ACC_Max"] = max((safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("acc_max", ""), 0)) for rg, _, _ in filas_activas_g), default=0.0)
                                                reg["ACC >2"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("acc_2", ""), 0)) for rg, _, _ in filas_activas_g)
                                                reg["ACC >3"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("acc_3", ""), 0)) for rg, _, _ in filas_activas_g)
                                                reg["ACC"] = reg["ACC >3"]
                                                reg["ACC >4"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("acc_4", ""), 0)) for rg, _, _ in filas_activas_g)
                                                reg["DCC >2"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("dcc_2", ""), 0)) for rg, _, _ in filas_activas_g)
                                                reg["DCC >3"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("dcc_3", ""), 0)) for rg, _, _ in filas_activas_g)
                                                reg["DCC"] = reg["DCC >3"]
                                                reg["DCC >4"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("dcc_4", ""), 0)) for rg, _, _ in filas_activas_g)
                                                reg["R_0_7"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("r_0_7", ""), 0)) * fact_g["zonas"] for rg, _, _ in filas_activas_g)
                                                reg["R_7_14"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("r_7_14", ""), 0)) * fact_g["zonas"] for rg, _, _ in filas_activas_g)
                                                reg["R_14_21"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("r_14_21", ""), 0)) * fact_g["zonas"] for rg, _, _ in filas_activas_g)
                                                reg["R_21_24"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("r_21_24", ""), 0)) * fact_g["zonas"] for rg, _, _ in filas_activas_g)
                                                reg["R_24_27"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("r_24_27", ""), 0)) * fact_g["zonas"] for rg, _, _ in filas_activas_g)
                                                reg["R_27_30"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("r_27_30", ""), 0)) * fact_g["zonas"] for rg, _, _ in filas_activas_g)
                                                reg["R_30_45"] = sum(safe_float(obtener_valor_col(rg, col_map_g, cfg_g.get("r_30_45", ""), 0)) * fact_g["zonas"] for rg, _, _ in filas_activas_g)
                                                reg["Z1"] = reg["R_0_7"] + reg["R_7_14"]
                                                reg["Z2"] = reg["R_14_21"]
                                                reg["Z3"] = reg["R_21_24"]
                                                reg["Z4"] = reg["R_24_27"]
                                                reg["Z5"] = reg["R_27_30"]
                                                reg["Z6"] = reg["R_30_45"]
                                                reg["GPS_VIRTUAL"] = False

                                    # LÓGICA DE COMPENSACIÓN POST-PARTIDO
                                    if not df_gc_up.empty and cfg_g:
                                        match_gc = df_gc_up[df_gc_up['JUGADOR_MATCH'] == nombre_final]
                                        if not match_gc.empty:
                                            filas_activas_gc = []
                                            for _, rgc in match_gc.iterrows():
                                                c_dis_r = safe_float(obtener_valor_col(rgc, col_map_gc, cfg_g.get("dis", "Distance (km)"), 0)) * fact_gc["dis"]
                                                c_min_r = extraer_minutos(obtener_valor_col(rgc, col_map_gc, cfg_g.get("min_gps", "Time Played"), 0))
                                                if c_dis_r > 0 or c_min_r > 0:
                                                    filas_activas_gc.append((rgc, c_dis_r, c_min_r))

                                            comp_dis_sum = sum(d_r for _, d_r, _ in filas_activas_gc)
                                            if comp_dis_sum > 0:
                                                comp_min_sum = sum(m_r for _, _, m_r in filas_activas_gc)
                                                if comp_min_sum > 0:
                                                    reg["COMP_MIN"] = round(comp_min_sum, 2)
                                                else:
                                                    reg["COMP_MIN"] = 30.0
                                                    fallback_comp_min.append(nombre_final)
                                                reg["COMP_DIS"] = comp_dis_sum
                                                reg["COMP_DIS_AI"] = sum(safe_float(obtener_valor_col(rgc, col_map_gc, cfg_g.get("hid_21", ""), 0)) * fact_gc["hid_21"] for rgc, _, _ in filas_activas_gc)
                                                reg["COMP_SPR"] = sum(safe_float(obtener_valor_col(rgc, col_map_gc, cfg_g.get("spr_24", ""), 0)) for rgc, _, _ in filas_activas_gc)
                                                reg["COMP_ACC"] = sum(safe_float(obtener_valor_col(rgc, col_map_gc, cfg_g.get("acc_3", ""), 0)) for rgc, _, _ in filas_activas_gc)
                                                reg["COMP_DCC"] = sum(safe_float(obtener_valor_col(rgc, col_map_gc, cfg_g.get("dcc_3", ""), 0)) for rgc, _, _ in filas_activas_gc)

                                    # Fallback de minutos solo si no existe dato ni en RPE ni en GPS ni en stats de partido ni en compensación
                                    if (safe_float(reg.get("RPE", 0)) > 0 or safe_float(reg.get("DIS", 0)) > 0) and safe_float(reg.get("MIN", 0)) == 0 and safe_float(reg.get("COMP_MIN", 0)) == 0:
                                        min_stat_p = safe_float(stats_partido_clean.get(limpiar_nombre(nombre_final), {}).get("Minutos", 0)) if es_partido else 0.0
                                        if min_stat_p > 0:
                                            reg["MIN"] = min_stat_p
                                            if safe_float(reg.get("DIS", 0)) > 0 and safe_float(reg.get("MIN_GPS", 0)) == 0:
                                                reg["MIN_GPS"] = min_stat_p
                                        else:
                                            reg["MIN"] = 90.0
                                            if safe_float(reg.get("DIS", 0)) > 0 and safe_float(reg.get("MIN_GPS", 0)) == 0:
                                                reg["MIN_GPS"] = 90.0
                                            jugadores_fallback_min.append(nombre_final)

                                    # Suma de minutos de sesión y compensación para la carga interna real
                                    reg["CARGA"] = (safe_float(reg.get("MIN", 0)) + safe_float(reg.get("COMP_MIN", 0))) * safe_float(reg.get("RPE", 0))
                                    registros_sesion.append(reg)
                                    
                                # Imputar GPS automático antes de guardar
                                registros_sesion = aplicar_imputacion_gps_global(registros_sesion, sesion, st.session_state.plantilla)
                                
                                st.session_state.sesiones[idx_real]['datos_informe'] = registros_sesion
                                st.session_state.sesiones[idx_real]['informe_generado'] = True
                                
                                # Actualizar DataFrame maestro en RAM una sola pasada y asignar EWMA en O(1)
                                reconstruir_dataframes_globales()
                                ewma_post_exc = obtener_ewma_fecha(sesion["fecha"])
                                for reg_item in st.session_state.sesiones[idx_real]['datos_informe']:
                                    d_ewma = ewma_post_exc.get(reg_item["JUGADOR"], {})
                                    reg_item["EWMA AGUDA"] = d_ewma.get("EWMA AGUDA", reg_item["CARGA"])
                                    reg_item["EWMA CRÓNICA"] = d_ewma.get("EWMA CRÓNICA", reg_item["CARGA"])
                                    reg_item["RATIO A/C"] = d_ewma.get("RATIO A/C", 1.0)
                                    
                                guardar_datos(modulo="sesiones", reconstruir=False)
                                
                                msgs = [f":material/check_circle: Sincronización completada. Se generó la tabla con los {len(nombres_plantilla)} jugadores de tu plantilla."]
                                if fact_g.get("metros_detectados") or fact_gc.get("metros_detectados"):
                                    msgs.append(":material/info: **Autodetección GPS:** Se detectaron métricas de distancia ya expresadas en metros (se evitó multiplicar ×1000).")
                                if jugadores_fallback_min:
                                    msgs.append(f":material/warning: **Minutos no encontrados en RPE ni GPS (fallback 90 min aplicado):** {', '.join(jugadores_fallback_min)}")
                                if fallback_comp_min:
                                    msgs.append(f":material/warning: **Minutos de compensación no encontrados (fallback 30 min aplicado):** {', '.join(fallback_comp_min)}")
                                if archivo_well and faltan_w: msgs.append(f":material/warning: **Faltan en Wellness:** {', '.join(faltan_w)}")
                                if archivo_rpe and faltan_r: msgs.append(f":material/warning: **Faltan en RPE:** {', '.join(faltan_r)}")
                                if no_encontrados_en_app: msgs.append(f":material/help: **Están en el archivo pero NO coinciden de forma segura en tu App:** {', '.join(sorted(no_encontrados_en_app))}")
                                st.session_state[f'msg_sync_{idx_real}'] = msgs
                                st.rerun()
                        except Exception as e:
                            st.error(f"Error al procesar: {e}")

            # ---------------------------------------------------------
            # HERRAMIENTA 4: LESIONES (FORMULARIO COMPRIMIDO)
            # ---------------------------------------------------------
            elif active_view == "les":
                st.markdown(f"#### :material/emergency: PARTE MÉDICO | {sesion['fecha']}")
                if not st.session_state.plantilla:
                    st.warning("No hay jugadores en la plantilla.")
                else:
                    with st.form(key=f"form_lesion_{idx_real}"):
                        n_plan = [j["JUGADOR"] for j in st.session_state.plantilla]
                        
                        c1, c2, c3, c4 = st.columns(4)
                        les_jugador = c1.selectbox("Jugador Afectado:", n_plan)
                        les_tipo = c2.selectbox("Tipo de Lesión:", ["Muscular", "Tendinosa", "Artículo-ligamentosa", "Fractura", "Otra"])
                        les_zona = c3.selectbox("Zona Afectada:", ["Pie", "Tobillo", "Pierna", "Rodilla", "Muslo", "Cadera - Ingles", "Extremidades Superiores", "Tronco", "Cabeza"])
                        les_lado = c4.selectbox("Lado:", ["Derecha", "Izquierda", "N/A"])
                        
                        c5, c6, c7, c8 = st.columns([1.5, 1, 1, 1])
                        les_lat = c5.selectbox("Lateralidad:", ["Dominante", "No dominante", "Sin lateralidad"])
                        les_contacto = c6.radio("¿Contacto?", ["Sí", "No"], horizontal=True)
                        les_cesped = c7.radio("Superficie:", ["Natural", "Artificial"], horizontal=True)
                        les_recidiva = c8.radio("¿Recidiva?", ["No", "Sí"], horizontal=True)
                        
                        les_comentarios = st.text_input("Comentarios / Mecanismo:")
                        
                        if st.form_submit_button(":material/save: Registrar Lesión", type="primary", use_container_width=True):
                            nueva_lesion = {"id_sesion": sesion["fecha"], "tipo_sesion": "Partido" if es_partido else "Entrenamiento", "jugador": les_jugador, "tipo": les_tipo, "zona": les_zona, "lado": les_lado, "lateralidad": les_lat, "contacto": les_contacto, "cesped": les_cesped, "recidiva": les_recidiva, "comentarios": les_comentarios, "dias_baja": None, "estado": "Activa", "fecha_registro": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
                            st.session_state.lesiones.append(nueva_lesion)
                            guardar_datos(modulo="lesiones")
                            st.success(f"¡Parte médico de {les_jugador} guardado!")
                            st.rerun()

            # ---------------------------------------------------------
            # HERRAMIENTA 5: ESTADÍSTICAS DEL PARTIDO
            # ---------------------------------------------------------
            elif active_view == "stats" and es_partido:
                st.markdown(f"#### :material/bolt: ESTADÍSTICAS DE PARTIDO | vs {sesion.get('rival', 'Rival')} ({sesion['fecha']})")
                
                eventos_guardados = sesion.get("estadisticas_partido", {}).get("_eventos_goles", {})
                gf_mins_prev = ", ".join(str(m) for m in eventos_guardados.get("gf", []))
                gc_mins_prev = ", ".join(str(m) for m in eventos_guardados.get("gc", []))
                
                col_g1, col_g2, col_g3 = st.columns(3)
                condicion_actual = sesion.get("condicion", "Casa")
                nueva_condicion = col_g1.selectbox("Condición:", ["Casa", "Fuera"], index=["Casa", "Fuera"].index(condicion_actual if condicion_actual in ["Casa", "Fuera"] else "Casa"), key=f"cond_{idx_real}")
                goles_f_actual = int(safe_float(sesion.get("goles_favor", 0)))
                goles_c_actual = int(safe_float(sesion.get("goles_contra", 0)))
                nuevo_gf = col_g2.number_input("Goles a Favor (Total Equipo):", min_value=0, value=goles_f_actual, key=f"gf_{idx_real}")
                nuevo_gc = col_g3.number_input("Goles en Contra (Total Equipo):", min_value=0, value=goles_c_actual, key=f"gc_{idx_real}")
                
                col_m1, col_m2 = st.columns(2)
                str_min_gf = col_m1.text_input(":material/timer: Minutos Goles a Favor (Base 90', sep. por comas, ej: 18, 45, 82):", value=gf_mins_prev, key=f"mgf_{idx_real}", help="Si es en descuento de 1ª o 2ª parte, anota 45 o 90. Calcula automáticamente qué jugadores estaban en el césped.")
                str_min_gc = col_m2.text_input(":material/timer: Minutos Goles en Contra (Base 90', sep. por comas, ej: 34, 90):", value=gc_mins_prev, key=f"mgc_{idx_real}", help="Calcula automáticamente qué jugadores (y qué portero) estaban en el campo al encajar.")

                st.markdown("##### :material/list_alt: Rendimiento de Jugadores Convocados")
                disp_s = sesion.get("disponibilidad", {})
                disp_clean = {limpiar_nombre(k): v for k, v in disp_s.items()}
                jugadores_convocados = []
                for p in st.session_state.plantilla:
                    rol = disp_clean.get(limpiar_nombre(p["JUGADOR"]), "No convocado")
                    if rol in ["Titular", "Suplente"]:
                        st_prev = sesion.get("estadisticas_partido", {}).get(p["JUGADOR"], {})
                        jugadores_convocados.append({
                            "JUGADOR": p["JUGADOR"], "POS": p["POS"], "Rol": rol,
                            "Minutos": st_prev.get("Minutos", 90 if rol == "Titular" else 0),
                            "Goles": st_prev.get("Goles", 0),
                            "Asistencias": st_prev.get("Asistencias", 0),
                            "Amarillas": st_prev.get("Amarillas", 0),
                            "Rojas": st_prev.get("Rojas", 0),
                            "GF en Campo": st_prev.get("GF_Campo", 0),
                            "GC en Campo": st_prev.get("GC_Campo", 0)
                        })
                
                invitados_guardados = sesion.get("estadisticas_invitados", [])
                for inv in invitados_guardados:
                    jugadores_convocados.append({
                        "JUGADOR": inv["JUGADOR"], "POS": inv["POS"], "Rol": inv["Rol"],
                        "Minutos": inv.get("Minutos", 0), "Goles": inv.get("Goles", 0),
                        "Asistencias": inv.get("Asistencias", 0), "Amarillas": inv.get("Amarillas", 0),
                        "Rojas": inv.get("Rojas", 0), "GF en Campo": inv.get("GF_Campo", 0), "GC en Campo": inv.get("GC_Campo", 0)
                    })

                with st.expander(":material/add_circle: Añadir jugador del filial / juvenil / invitado"):
                    c_inv1, c_inv2, c_inv3, c_inv4 = st.columns([2, 1, 1, 1])
                    nombre_invitado = c_inv1.text_input("Nombre del Jugador Invitado:", key=f"nombre_inv_{idx_real}")
                    pos_invitado = c_inv2.selectbox("Posición:", ["POR", "DEF", "MED", "ATA"], key=f"pos_inv_{idx_real}")
                    rol_invitado = c_inv3.selectbox("Rol:", ["Suplente", "Titular"], key=f"rol_inv_{idx_real}")
                    min_invitado = c_inv4.number_input("Minutos:", min_value=0, max_value=90, value=45, key=f"min_inv_{idx_real}")
                    if st.button(":material/add_circle: Incluir en la tabla del partido", type="primary", key=f"btn_add_inv_{idx_real}"):
                        if nombre_invitado.strip():
                            if "estadisticas_invitados" not in sesion: sesion["estadisticas_invitados"] = []
                            sesion["estadisticas_invitados"].append({"JUGADOR": nombre_invitado.strip() + " (Cantera)", "POS": pos_invitado, "Rol": rol_invitado, "Minutos": min_invitado, "Goles": 0, "Goles Encajados": 0, "GF_Campo": 0, "GC_Campo": 0, "Asistencias": 0, "Amarillas": 0, "Rojas": 0})
                            guardar_datos(modulo="sesiones")
                            st.success(f":material/check_circle: {nombre_invitado} añadido al partido.")
                            st.rerun()
                        else: st.warning("Escribe un nombre válido.")

                if not jugadores_convocados:
                    st.warning(":material/warning: No hay jugadores convocados. Configura la disponibilidad o añade un jugador invitado arriba.")
                else:
                    df_stats_base = pd.DataFrame(jugadores_convocados)
                    cols_orden_stats = ["JUGADOR", "POS", "Rol", "Minutos", "Goles", "Asistencias", "Amarillas", "Rojas", "GF en Campo", "GC en Campo"]
                    for c in cols_orden_stats:
                        if c not in df_stats_base.columns: df_stats_base[c] = 0
                    
                    with st.form(f"form_stats_{idx_real}"):
                        edited_stats = st.data_editor(
                            df_stats_base[cols_orden_stats],
                            use_container_width=True,
                            hide_index=True,
                            disabled=["JUGADOR", "POS", "Rol", "GF en Campo", "GC en Campo"]
                        )
                        if st.form_submit_button(":material/save: Guardar Estadísticas de Partido", type="primary", use_container_width=True):
                            lista_gf = [min(max(int(x), 1), 90) for x in re.findall(r'\d+', str_min_gf)]
                            lista_gc = [min(max(int(x), 1), 90) for x in re.findall(r'\d+', str_min_gc)]
                            
                            gf_final = len(lista_gf) if lista_gf else int(nuevo_gf)
                            gc_final = len(lista_gc) if lista_gc else int(nuevo_gc)
                            
                            def estaba_en_campo(rol_j, min_j, min_gol):
                                if min_j <= 0: return False
                                if rol_j == "Titular":
                                    return min_gol <= min_j
                                else:
                                    return min_gol > (90 - min_j)

                            stats_dict = {"_eventos_goles": {"gf": lista_gf, "gc": lista_gc}}
                            invitados_actualizados = []
                            nombres_plantilla_oficial = [p["JUGADOR"] for p in st.session_state.plantilla]
                            
                            for _, r in edited_stats.iterrows():
                                j_nom = r["JUGADOR"]
                                rol_j = r["Rol"]
                                pos_j = r["POS"]
                                mins_j = min(safe_float(r["Minutos"]), 90.0)
                                
                                if lista_gf or lista_gc:
                                    gf_c = sum(1 for m_g in lista_gf if estaba_en_campo(rol_j, mins_j, m_g))
                                    gc_c = sum(1 for m_g in lista_gc if estaba_en_campo(rol_j, mins_j, m_g))
                                else:
                                    gf_c = gf_final if mins_j >= 45 else 0
                                    gc_c = gc_final if mins_j >= 45 else 0
                                    
                                ge_portero = gc_c if pos_j == "POR" else 0
                                
                                d_jug = {
                                    "Minutos": mins_j,
                                    "Goles": int(safe_float(r["Goles"])),
                                    "Goles Encajados": ge_portero,
                                    "GF_Campo": gf_c,
                                    "GC_Campo": gc_c,
                                    "Asistencias": int(safe_float(r["Asistencias"])),
                                    "Amarillas": int(safe_float(r["Amarillas"])),
                                    "Rojas": int(safe_float(r["Rojas"]))
                                }
                                if j_nom in nombres_plantilla_oficial:
                                    stats_dict[j_nom] = d_jug
                                else:
                                    invitados_actualizados.append({"JUGADOR": j_nom, "POS": pos_j, "Rol": rol_j, **d_jug})
                                    
                            sesion["condicion"] = nueva_condicion
                            sesion["goles_favor"] = gf_final
                            sesion["goles_contra"] = gc_final
                            sesion["estadisticas_partido"] = stats_dict
                            sesion["estadisticas_invitados"] = invitados_actualizados
                            
                            if sesion.get("informe_generado") and sesion.get("datos_informe"):
                                sesion["datos_informe"] = aplicar_imputacion_gps_global(sesion["datos_informe"], sesion, st.session_state.plantilla)

                            guardar_datos(modulo="sesiones")
                            st.success(f":material/check_circle: ¡Estadísticas guardadas! Marcador: {gf_final} - {gc_final} y presencia en goles (+/-) calculada automáticamente.")
                            st.rerun()
elif vista_ent_sel == vistas_ent[4]:
    @st.fragment
    def _render_simulador_carga_fragment():
        render_section_header(
            "Simulador de Carga Pre-Sesión (Forecasting ACWR)",
            icono="monitoring",
            subtitulo="Uncoupled EWMA causal · crónica shift(7) · techo seguro ACWR ≤ 1.30",
        )

        if not st.session_state.plantilla:
            render_empty_state(
                "groups",
                "Plantilla vacía",
                "Añade jugadores en la sección Plantilla para utilizar el simulador de carga.",
            )
            return

        hoy_sim_str = str(date.today())
        df_hist_sim = st.session_state.get("df_master_informes", pd.DataFrame()).copy()
        estados_sim, has_sprint_sim = obtener_estado_simulador_ewma(
            hoy_sim_str, df_master=df_hist_sim, sesiones=st.session_state.sesiones
        )

        if not df_hist_sim.empty and "GPS_VIRTUAL" in df_hist_sim.columns:
            df_hist_real = df_hist_sim[~df_hist_sim["GPS_VIRTUAL"].map(lambda x: safe_bool(x, False))].copy()
        else:
            df_hist_real = df_hist_sim.copy()

        refs_90_sim = calcular_referencias_partido_90(
            df_hist_sim, plantilla=st.session_state.plantilla, config_mapeo=st.session_state.get("config_mapeo")
        )
        baremos_sim = obtener_baremos_xmd(st.session_state.get("config_mapeo"))

        md_perfiles = ["MD-4", "MD-3", "MD-2", "MD-1", "MD+1", "Personalizado"]
        with st.container(border=True):
            if st.session_state.get("sim_md_perfil") == "MD+1C":
                st.session_state["sim_md_perfil"] = "MD+1"
            elif st.session_state.get("sim_md_perfil") not in md_perfiles:
                st.session_state["sim_md_perfil"] = "MD-4"

            md_perfil_sel = st.segmented_control(
                "Perfil rápido de sesión (MD):",
                md_perfiles,
                default="MD-4",
                selection_mode="single",
                required=True,
                width="stretch",
                key="sim_md_perfil",
            ) or "MD-4"

            md_perfil_query = "MD+1C" if md_perfil_sel == "MD+1" else md_perfil_sel
            perfil_precarga = obtener_perfil_simulador_md(
                md_perfil_query,
                df_hist_real,
                refs_90_sim,
                baremos_xmd=baremos_sim,
            )

            necesita_precarga = (
                st.session_state.get("_sim_md_perfil_aplicado") != md_perfil_sel
                or "sim_min" not in st.session_state
                or "sim_rpe" not in st.session_state
                or "sim_pct_hsr" not in st.session_state
                or "sim_pct_spr" not in st.session_state
                or "sim_pct_mec" not in st.session_state
            )
            if necesita_precarga:
                st.session_state["sim_min"] = int(max(10, min(120, perfil_precarga["minutos"])))
                st.session_state["sim_rpe"] = float(max(1.0, min(10.0, perfil_precarga["rpe"])))
                st.session_state["sim_pct_hsr"] = int(max(0, min(150, perfil_precarga["pct_hsr"])))
                st.session_state["sim_pct_spr"] = int(max(0, min(150, perfil_precarga["pct_sprint"])))
                st.session_state["sim_pct_mec"] = int(max(0, min(150, perfil_precarga["pct_acc_dcc"])))
                st.session_state["_sim_md_perfil_aplicado"] = md_perfil_sel
                st.session_state["_sim_md_origen_txt"] = (
                    f"Precargado con la media histórica real de {md_perfil_sel} ({perfil_precarga['n_sesiones']} sesiones)."
                    if perfil_precarga["origen"] == "historial"
                    else (
                        "Ajuste manual libre sobre los valores actuales."
                        if md_perfil_sel == "Personalizado"
                        else f"Sin historial en {md_perfil_sel}: precargado con el punto medio de tus baremos % vs partido."
                    )
                )

            origen_cap = st.session_state.get("_sim_md_origen_txt", "")
            if origen_cap:
                st.caption(origen_cap)

            cs_r1_1, cs_r1_2 = st.columns(2)
            min_sim = cs_r1_1.number_input(
                "Duración de la sesión (Minutos):",
                min_value=10,
                max_value=120,
                step=5,
                key="sim_min",
            )
            rpe_sim = cs_r1_2.slider(
                "RPE esperado (1-10):",
                min_value=1.0,
                max_value=10.0,
                step=0.5,
                key="sim_rpe",
            )

            cs_r2_1, cs_r2_2, cs_r2_3 = st.columns(3)
            pct_hsr_sim = cs_r2_1.slider(
                "% vs partido HSR (>21 km/h):",
                min_value=0,
                max_value=150,
                step=5,
                key="sim_pct_hsr",
            )
            pct_spr_sim = cs_r2_2.slider(
                "% vs partido Sprint (>24 km/h):",
                min_value=0,
                max_value=150,
                step=5,
                key="sim_pct_spr",
            )
            pct_mec_sim = cs_r2_3.slider(
                "% vs partido ACC+DCC (>3 m/s²):",
                min_value=0,
                max_value=150,
                step=5,
                key="sim_pct_mec",
            )

        les_act_sim = {
            limpiar_nombre(l.get("jugador", ""))
            for l in st.session_state.get("lesiones", [])
            if l.get("estado") == "Activa"
        }

        fallback_ref_90 = {"TD": 10.2, "HSR": 550.0, "SPRINT": 180.0, "ACC": 45.0, "DCC": 45.0, "ACC_DCC": 90.0}
        uso_ref_orientativa = False
        sim_rows = []

        for p in st.session_state.plantilla:
            j_nom = p["JUGADOR"]
            pos_j = str(p.get("POS", "DEF") or "DEF").upper()
            if limpiar_nombre(j_nom) in les_act_sim:
                continue

            est_j = estados_sim.get(j_nom, {})
            r_j = obtener_ref_partido_jugador_90(refs_90_sim, j_nom, pos=pos_j)
            if pos_j != "POR" and r_j.get("TD", 0.0) <= 0.0:
                r_j = {**fallback_ref_90, "origen": "orientativa", "n_partidos": 0}
                uso_ref_orientativa = True

            carga_proy = float(min_sim) * float(rpe_sim)
            if pos_j != "POR":
                hsr_proy = float(r_j.get("HSR", 0.0)) * (float(pct_hsr_sim) / 100.0)
                spr_proy = (float(r_j.get("SPRINT", 0.0)) * (float(pct_spr_sim) / 100.0)) if has_sprint_sim else 0.0
                acc_proy = float(r_j.get("ACC", 0.0)) * (float(pct_mec_sim) / 100.0)
                dcc_proy = float(r_j.get("DCC", 0.0)) * (float(pct_mec_sim) / 100.0)
            else:
                hsr_proy = 0.0
                spr_proy = 0.0
                acc_proy = float(min_sim) * 0.25
                dcc_proy = float(min_sim) * 0.20

            p_int = proyectar_sesion_ewma(est_j.get("CARGA", {}), carga_proy, c_min=10.0)
            p_hsr = proyectar_sesion_ewma(est_j.get("EWMA_DIS_AI", {}), hsr_proy, c_min=1.0)
            p_acc = proyectar_sesion_ewma(est_j.get("EWMA_ACC", {}), acc_proy, c_min=1.0)
            p_dcc = proyectar_sesion_ewma(est_j.get("EWMA_DCC", {}), dcc_proy, c_min=1.0)
            p_spr = proyectar_sesion_ewma(est_j.get("EWMA_SPRINT", {}), spr_proy, c_min=1.0)

            ac_int_pre = safe_float(est_j.get("CARGA", {}).get("ratio_pre", 1.0))
            ac_hsr_pre = safe_float(est_j.get("EWMA_DIS_AI", {}).get("ratio_pre", 1.0))
            ac_acc_pre = safe_float(est_j.get("EWMA_ACC", {}).get("ratio_pre", 1.0))
            ac_dcc_pre = safe_float(est_j.get("EWMA_DCC", {}).get("ratio_pre", 1.0))
            ac_spr_pre = safe_float(est_j.get("EWMA_SPRINT", {}).get("ratio_pre", 1.0))

            ac_int_post = p_int["ratio_post"]
            ac_hsr_post = p_hsr["ratio_post"] if pos_j != "POR" else 1.0
            ac_acc_post = p_acc["ratio_post"]
            ac_dcc_post = p_dcc["ratio_post"]
            ac_spr_post = p_spr["ratio_post"] if (pos_j != "POR" and has_sprint_sim) else 1.0

            # Techo máximo seguro (ACWR <= 1.30) respetando fórmulas de Fase 3
            limites_metrica = [("Cap max", 120.0)]
            if p_int["max_carga_segura"] is not None and rpe_sim > 0:
                limites_metrica.append(("Carga interna", p_int["max_carga_segura"] / float(rpe_sim)))
            if pos_j != "POR":
                if p_hsr["max_carga_segura"] is not None and hsr_proy > 0:
                    limites_metrica.append(("HSR", float(min_sim) * (p_hsr["max_carga_segura"] / hsr_proy)))
                if p_acc["max_carga_segura"] is not None and acc_proy > 0:
                    limites_metrica.append(("ACC", float(min_sim) * (p_acc["max_carga_segura"] / acc_proy)))
                if p_dcc["max_carga_segura"] is not None and dcc_proy > 0:
                    limites_metrica.append(("DCC", float(min_sim) * (p_dcc["max_carga_segura"] / dcc_proy)))
                if has_sprint_sim and p_spr["max_carga_segura"] is not None and spr_proy > 0:
                    limites_metrica.append(("Sprint", float(min_sim) * (p_spr["max_carga_segura"] / spr_proy)))

            metrica_lim, techo_min_raw = min(limites_metrica, key=lambda x: x[1])
            techo_min = max(0.0, min(120.0, float(techo_min_raw)))
            techo_carga_ua = p_int["max_carga_segura"]

            metricas_eval = [
                ("Carga interna", ac_int_post),
                ("HSR", ac_hsr_post),
                ("ACC", ac_acc_post),
                ("DCC", ac_dcc_post),
            ]
            if has_sprint_sim:
                metricas_eval.append(("Sprint", ac_spr_post))
            max_ac_post = max(v for _, v in metricas_eval)
            superadas = [(m_n, m_v) for m_n, m_v in metricas_eval if m_v > ACWR_SWEET_MAX]

            if max_ac_post > ACWR_DANGER:
                pauta = f"RIESGO (>1.50): Limitar a máx. {techo_min:.0f}' ({metrica_lim})"
            elif max_ac_post > ACWR_SWEET_MAX:
                pauta = f"PRECAUCIÓN (1.30-1.50): Techo {techo_min:.0f}' ({metrica_lim})"
            elif ac_int_post < ACWR_LOW:
                pauta = "SUBCARGA: Admite bloque compensatorio extra"
            else:
                pauta = "ZONA ÓPTIMA: Carga asimilable"

            row_sim = {
                "JUGADOR": j_nom,
                "POS": pos_j,
                "Carga Proy.": carga_proy,
                "HSR Proy. (m)": hsr_proy,
                "ACC Proy.": acc_proy,
                "DCC Proy.": dcc_proy,
                "A/C INT (Actual)": ac_int_pre,
                "A/C INT (Post)": ac_int_post,
                "A/C HSR (Actual)": ac_hsr_pre,
                "A/C HSR (Post)": ac_hsr_post,
                "A/C ACC (Actual)": ac_acc_pre,
                "A/C ACC (Post)": ac_acc_post,
                "A/C DCC (Actual)": ac_dcc_pre,
                "A/C DCC (Post)": ac_dcc_post,
                "Max A/C (Post)": max_ac_post,
                "Techo Seguro (min)": techo_min,
                "Techo Carga (UA)": techo_carga_ua if techo_carga_ua is not None else np.nan,
                "Limitante": metrica_lim,
                "Superadas": superadas,
                "Pauta Fisiológica": pauta,
            }
            if has_sprint_sim:
                row_sim["A/C SPR (Actual)"] = ac_spr_pre
                row_sim["A/C SPR (Post)"] = ac_spr_post
            sim_rows.append(row_sim)

        if uso_ref_orientativa:
            st.caption(f"Algunos jugadores aún no tienen partidos con GPS real; su proyección externa usa una referencia orientativa ({min_ref_ent}').")

        df_sim = pd.DataFrame(sim_rows)
        if df_sim.empty:
            render_empty_state(
                "healing",
                "Sin jugadores disponibles para simular",
                "Todos los futbolistas de la plantilla figuran actualmente en baja activa.",
            )
            return

        n_tot_sim = len(df_sim)
        n_opt_sim = int((df_sim["Max A/C (Post)"] <= ACWR_SWEET_MAX).sum())
        n_prec_sim = int(((df_sim["Max A/C (Post)"] > ACWR_SWEET_MAX) & (df_sim["Max A/C (Post)"] <= ACWR_DANGER)).sum())
        n_riesgo_sim = int((df_sim["Max A/C (Post)"] > ACWR_DANGER).sum())

        ks1, ks2, ks3 = st.columns(3)
        with ks1:
            render_kpi_card(
                "En zona óptima (≤ 1.30)",
                f"{n_opt_sim}/{n_tot_sim}",
                subtitulo="Asimilan la sesión sin superar 1.30",
                icono="check_circle",
                color_borde="#10b981",
            )
        with ks2:
            render_kpi_card(
                "En precaución (1.30 – 1.50)",
                f"{n_prec_sim}",
                subtitulo="Ajustar volumen o últimas series",
                icono="warning",
                color_borde="#f59e0b" if n_prec_sim > 0 else "#10b981",
            )
        with ks3:
            render_kpi_card(
                "Superan techo / riesgo (> 1.50)",
                f"{n_riesgo_sim}",
                subtitulo="Recortar minutos o adaptar tarea",
                icono="error",
                color_borde="#ef4444" if n_riesgo_sim > 0 else "#10b981",
            )

        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        render_section_header(
            "Jugadores por encima del techo seguro (ACWR > 1.30)",
            icono="shield",
            subtitulo="Límite máximo de carga y minutos para mantenerse en ≤ 1.30",
        )

        df_sobre_techo = df_sim[df_sim["Max A/C (Post)"] > ACWR_SWEET_MAX].sort_values("Max A/C (Post)", ascending=False)
        if df_sobre_techo.empty:
            st.success("Ningún futbolista rebasa el techo seguro (ACWR > 1.30) con los parámetros simulados.")
        else:
            filas_al = df_sobre_techo.to_dict("records")
            for idx_a in range(0, len(filas_al), 2):
                cols_al = st.columns(2, gap="medium")
                for col_i, r_al in enumerate(filas_al[idx_a:idx_a + 2]):
                    es_rojo = r_al["Max A/C (Post)"] > ACWR_DANGER
                    lvl_al = "rojo" if es_rojo else "amarillo"
                    det_sup = ", ".join(f"{m_n} {m_v:.2f}" for m_n, m_v in r_al["Superadas"])
                    techo_ua_txt = (
                        f" · Máx. carga interna: {r_al['Techo Carga (UA)']:.0f} UA"
                        if pd.notna(r_al["Techo Carga (UA)"])
                        else ""
                    )
                    alertas_card = [
                        {
                            "desc": f"Métricas > 1.30: {det_sup}",
                            "metric": f"Máx {r_al['Max A/C (Post)']:.2f}",
                            "lvl": lvl_al,
                        },
                        {
                            "desc": f"Techo seguro recomendado: máx. {r_al['Techo Seguro (min)']:.0f} min{techo_ua_txt}",
                            "metric": f"Limitante: {r_al['Limitante']}",
                            "lvl": "contexto",
                        },
                    ]
                    with cols_al[col_i]:
                        render_alert_card(
                            r_al["JUGADOR"],
                            lvl_al,
                            alertas_card,
                            meta_txt=f"{r_al['POS']} · A/C {r_al['Max A/C (Post)']:.2f}",
                        )

        st.markdown("---")
        df_sim_sort = df_sim.sort_values("A/C INT (Post)", ascending=True)
        fig_sim = go.Figure()
        fig_sim.add_vrect(
            x0=0.80,
            x1=1.30,
            fillcolor="rgba(16, 185, 129, 0.12)",
            line_width=0,
            annotation_text="Zona óptima (0.8-1.3)",
            annotation_position="top left",
        )
        fig_sim.add_vrect(
            x0=1.50,
            x1=max(2.0, float(df_sim_sort["A/C INT (Post)"].max()) * 1.1),
            fillcolor="rgba(239, 68, 68, 0.12)",
            line_width=0,
            annotation_text="Riesgo (>1.5)",
            annotation_position="top right",
        )
        fig_sim.add_trace(
            go.Scatter(
                x=df_sim_sort["A/C INT (Actual)"],
                y=df_sim_sort["JUGADOR"],
                mode="markers",
                name="A/C Actual (Pre-Sesión)",
                marker=dict(color="#94a3b8", size=9, symbol="circle"),
            )
        )
        fig_sim.add_trace(
            go.Scatter(
                x=df_sim_sort["A/C INT (Post)"],
                y=df_sim_sort["JUGADOR"],
                mode="markers",
                name="A/C Proyectado (Post-Sesión)",
                marker=dict(color="#C5A059", size=12, symbol="diamond", line=dict(width=1.5, color="#0b0e14")),
            )
        )
        fig_sim.update_layout(
            title="Desplazamiento Proyectado del Ratio A/C Interno (Pre → Post Sesión)",
            xaxis_title="Ratio Agudo/Crónico (ACWR)",
            yaxis_title="",
            height=max(360, len(df_sim_sort) * 24),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(fig_sim, use_container_width=True, key="sim_acwr_chart")

        cols_ver_sim = [
            "JUGADOR",
            "POS",
            "Carga Proy.",
            "HSR Proy. (m)",
            "ACC Proy.",
            "DCC Proy.",
            "A/C INT (Actual)",
            "A/C INT (Post)",
            "A/C HSR (Actual)",
            "A/C HSR (Post)",
            "A/C ACC (Actual)",
            "A/C ACC (Post)",
            "A/C DCC (Actual)",
            "A/C DCC (Post)",
        ]
        cols_post_sim = ["A/C INT (Post)", "A/C HSR (Post)", "A/C ACC (Post)", "A/C DCC (Post)"]
        fmt_sim = {
            "Carga Proy.": "{:.0f} UA",
            "HSR Proy. (m)": "{:.0f} m",
            "ACC Proy.": "{:.0f}",
            "DCC Proy.": "{:.0f}",
            "A/C INT (Actual)": "{:.2f}",
            "A/C INT (Post)": "{:.2f}",
            "A/C HSR (Actual)": "{:.2f}",
            "A/C HSR (Post)": "{:.2f}",
            "A/C ACC (Actual)": "{:.2f}",
            "A/C ACC (Post)": "{:.2f}",
            "A/C DCC (Actual)": "{:.2f}",
            "A/C DCC (Post)": "{:.2f}",
            "Techo Seguro (min)": "{:.0f}'",
            "Techo Carga (UA)": lambda x: f"{x:.0f} UA" if pd.notna(x) else "—",
        }
        if has_sprint_sim:
            cols_ver_sim.extend(["A/C SPR (Actual)", "A/C SPR (Post)"])
            cols_post_sim.append("A/C SPR (Post)")
            fmt_sim["A/C SPR (Actual)"] = "{:.2f}"
            fmt_sim["A/C SPR (Post)"] = "{:.2f}"
        cols_ver_sim.extend(["Techo Seguro (min)", "Techo Carga (UA)", "Pauta Fisiológica"])

        with st.expander("Ver tabla completa de la plantilla", expanded=False):
            cf_sim1, cf_sim2 = st.columns(2)
            filtro_est_sim = cf_sim1.selectbox(
                "Estado proyectado:",
                ["Todos", "Riesgo > 1.50", "Precaución 1.30–1.50", "Óptimo <= 1.30"],
                key="sim_tbl_filtro_estado",
            )
            pos_sim_set = set(df_sim["POS"].astype(str))
            pos_sim_opts = (
                ["Todas"]
                + [p for p in ("POR", "DEF", "MED", "ATA") if p in pos_sim_set]
                + sorted(pos_sim_set - {"POR", "DEF", "MED", "ATA"})
            )
            filtro_pos_sim = cf_sim2.selectbox(
                "Demarcación:",
                pos_sim_opts,
                key="sim_tbl_filtro_pos",
            )

            df_sim_filt = df_sim.copy()
            if filtro_est_sim == "Riesgo > 1.50":
                df_sim_filt = df_sim_filt[df_sim_filt["Max A/C (Post)"] > ACWR_DANGER]
            elif filtro_est_sim == "Precaución 1.30–1.50":
                df_sim_filt = df_sim_filt[
                    (df_sim_filt["Max A/C (Post)"] > ACWR_SWEET_MAX) & (df_sim_filt["Max A/C (Post)"] <= ACWR_DANGER)
                ]
            elif filtro_est_sim == "Óptimo <= 1.30":
                df_sim_filt = df_sim_filt[df_sim_filt["Max A/C (Post)"] <= ACWR_SWEET_MAX]

            if filtro_pos_sim != "Todas":
                df_sim_filt = df_sim_filt[df_sim_filt["POS"].astype(str) == filtro_pos_sim]

            if df_sim_filt.empty:
                st.info("No hay jugadores que coincidan con los filtros seleccionados.")
            else:
                df_sim_table = df_sim_filt.sort_values("Max A/C (Post)", ascending=False)[cols_ver_sim].reset_index(drop=True)
                estilo_sim = (
                    df_sim_table.style.hide(axis="index")
                    .format(escape="html")
                    .format(fmt_sim)
                    .format_index(escape="html", axis=1)
                    .map(
                        lambda x: f"background-color: {color_ratio_ac(x)}; color: black; font-weight: bold;"
                        if isinstance(x, (int, float))
                        else "",
                        subset=cols_post_sim,
                    )
                    .set_table_attributes('class="modern-dark-table"')
                )
                st.markdown(estilo_sim.to_html(), unsafe_allow_html=True)

    _render_simulador_carga_fragment()
