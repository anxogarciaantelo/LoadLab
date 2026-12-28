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
    aplicar_decision_rtp_manual,
    calcular_dias_baja_lesion,
    calcular_progresion_rtp_manual,
    construir_evolucion_mensual_lesiones,
    evaluar_criterios_independientes_rtp,
    evaluar_regresion_carga_rtp,
    extraer_meta_lesion,
    limpiar_nombre,
    obtener_estado_rtp_manual,
    obtener_ewma_fecha,
    resolver_edicion_lesion,
    safe_bool,
    safe_float,
)
from utils.math_helpers import categorizar_duracion, esc_html, meses_esp, mostrar_tabla_moderna
from utils.ui_components import (
    material_icon,
    render_alert_card,
    render_empty_state,
    render_kpi_card,
    render_section_header,
)
from database.db_manager import guardar_datos

# --- COMPROBACIÓN DE SEGURIDAD Y SESIÓN ---
verificar_acceso_pagina()

st.subheader(":material/healing: Lesiones")
tab_les_res, tab_gest_med, tab_les_list, tab_rtp = st.tabs([
    ":material/monitoring: Resumen", 
    ":material/medical_services: Gestión Médica", 
    ":material/list_alt: Listado de Lesiones", 
    ":material/directions_run: Protocolo RTP"
])

les_data = st.session_state.get("lesiones", [])
if not les_data:
    with tab_les_res: st.success("¡Buenas noticias! No hay ninguna lesión registrada en el historial del equipo.")
    with tab_gest_med: st.success("¡Buenas noticias! No hay ninguna lesión registrada en el historial del equipo.")
    with tab_les_list: st.success("¡Buenas noticias! No hay ninguna lesión registrada en el historial del equipo.")
    with tab_rtp: st.success("¡Buenas noticias! No hay ninguna lesión registrada en el historial del equipo.")
else:
    df_les = st.session_state.df_lesiones.copy()
    df_les["Mes_Num"] = pd.to_datetime(df_les["id_sesion"], errors="coerce").dt.month
    df_les["Mes"] = df_les["Mes_Num"].map(meses_esp)

    meta_series = df_les["comentarios"].apply(extraer_meta_lesion) if "comentarios" in df_les.columns else pd.Series([("", {})] * len(df_les), index=df_les.index)
    df_les["Comentario_Clean"] = meta_series.apply(lambda t: t[0])
    df_les["Grado_Meta"] = meta_series.apply(lambda t: str(t[1].get("grado") or "").strip())
    df_les["Fecha_Alta_Meta"] = meta_series.apply(lambda t: str(t[1].get("fecha_alta") or "").strip())

    df_les["Gravedad"] = df_les.apply(
        lambda r: r["Grado_Meta"] if r["Grado_Meta"] else categorizar_duracion(r.get("dias_baja")),
        axis=1,
    )
    df_les["Tipo_Clean"] = (
        df_les["tipo"].fillna("Sin especificar").astype(str).str.strip().replace("", "Sin especificar")
        if "tipo" in df_les.columns
        else "Sin especificar"
    )
    df_les["Zona_Clean"] = (
        df_les["zona"].fillna("Sin especificar").astype(str).str.strip().replace("", "Sin especificar")
        if "zona" in df_les.columns
        else "Sin especificar"
    )

    def _normalizar_mecanismo_les(val_c):
        txt = str(val_c or "").strip()
        low = txt.lower()
        if low in ("sí", "si", "contacto"):
            return "Contacto"
        if low in ("no", "sin contacto", ""):
            return "Sin contacto"
        return txt

    df_les["Mecanismo_Clean"] = (
        df_les["contacto"].apply(_normalizar_mecanismo_les)
        if "contacto" in df_les.columns
        else "Sin contacto"
    )

    with tab_les_res:
        # 1. BARRA DE FILTROS COMBINADOS EN LA PARTE SUPERIOR
        orden_temp = ["Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio"]
        meses_presentes = df_les["Mes"].dropna().unique()
        meses_unicos = ["TODOS"] + [m for m in orden_temp if m in meses_presentes]
        jugs_unicos = ["TODOS"] + sorted([j["JUGADOR"] for j in st.session_state.plantilla])
        tipos_disp = sorted(df_les["Tipo_Clean"].dropna().unique().tolist())
        mecs_disp = sorted(df_les["Mecanismo_Clean"].dropna().unique().tolist())
        zonas_disp = sorted(df_les["Zona_Clean"].dropna().unique().tolist())
        ses_opciones = ["TODOS", "Entrenamiento", "Partido"]

        def _reset_filtros_lesiones():
            st.session_state["les_f_tipo"] = []
            st.session_state["les_f_mec"] = []
            st.session_state["les_f_zona"] = []
            st.session_state["les_f_ses"] = "TODOS"
            st.session_state["les_f_jug"] = "TODOS"
            st.session_state["les_f_mes"] = "TODOS"

        if "les_f_tipo" not in st.session_state:
            st.session_state["les_f_tipo"] = []
        else:
            st.session_state["les_f_tipo"] = [x for x in st.session_state["les_f_tipo"] if x in tipos_disp]
        if "les_f_mec" not in st.session_state:
            st.session_state["les_f_mec"] = []
        else:
            st.session_state["les_f_mec"] = [x for x in st.session_state["les_f_mec"] if x in mecs_disp]
        if "les_f_zona" not in st.session_state:
            st.session_state["les_f_zona"] = []
        else:
            st.session_state["les_f_zona"] = [x for x in st.session_state["les_f_zona"] if x in zonas_disp]
        if st.session_state.get("les_f_ses") not in ses_opciones:
            st.session_state["les_f_ses"] = "TODOS"
        if st.session_state.get("les_f_jug") not in jugs_unicos:
            st.session_state["les_f_jug"] = "TODOS"
        if st.session_state.get("les_f_mes") not in meses_unicos:
            st.session_state["les_f_mes"] = "TODOS"

        resumen_filtros = []
        if st.session_state["les_f_tipo"]:
            resumen_filtros.append(f"Tipo: {', '.join(st.session_state['les_f_tipo'])}")
        if st.session_state["les_f_mec"]:
            resumen_filtros.append(f"Mecanismo: {', '.join(st.session_state['les_f_mec'])}")
        if st.session_state["les_f_zona"]:
            resumen_filtros.append(f"Zona: {', '.join(st.session_state['les_f_zona'])}")
        if st.session_state["les_f_ses"] != "TODOS":
            resumen_filtros.append(f"Sesión: {st.session_state['les_f_ses']}")
        if st.session_state["les_f_jug"] != "TODOS":
            resumen_filtros.append(f"Jugador: {st.session_state['les_f_jug']}")
        if st.session_state["les_f_mes"] != "TODOS":
            resumen_filtros.append(f"Mes: {st.session_state['les_f_mes']}")
        n_filt_activos = len(resumen_filtros)
        lbl_exp_filtros = (
            f":material/filter_alt: Filtros de análisis ({n_filt_activos} activo{'s' if n_filt_activos != 1 else ''})"
            if n_filt_activos > 0
            else ":material/filter_alt: Filtros de análisis"
        )

        with st.expander(lbl_exp_filtros, expanded=False):
            cf_top1, cf_top2, cf_top3 = st.columns(3)
            with cf_top1:
                filtro_tipos = st.multiselect(
                    "Tipo de lesión:",
                    options=tipos_disp,
                    key="les_f_tipo",
                    placeholder="Todos",
                )
            with cf_top2:
                filtro_mecs = st.multiselect(
                    "Mecanismo:",
                    options=mecs_disp,
                    key="les_f_mec",
                    placeholder="Todos",
                )
            with cf_top3:
                filtro_zonas = st.multiselect(
                    "Zona anatómica:",
                    options=zonas_disp,
                    key="les_f_zona",
                    placeholder="Todas",
                )

            cf_bot1, cf_bot2, cf_bot3, cf_bot4 = st.columns([1.1, 1.3, 1.1, 0.85])
            with cf_bot1:
                filtro_tipo_ses = st.selectbox("Sesión:", ses_opciones, key="les_f_ses")
            with cf_bot2:
                filtro_jugador = st.selectbox("Jugador:", jugs_unicos, key="les_f_jug")
            with cf_bot3:
                filtro_mes = st.selectbox("Mes:", meses_unicos, key="les_f_mes")
            with cf_bot4:
                st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
                st.button(
                    ":material/restart_alt: Limpiar",
                    type="secondary",
                    use_container_width=True,
                    on_click=_reset_filtros_lesiones,
                    key="les_btn_reset_filtros",
                )

        if resumen_filtros:
            st.caption("Filtros activos: " + " · ".join(resumen_filtros))

        # 2. LÓGICA DE CÁLCULO SINCRONIZADA (Con reparto mensual exacto de Días de Baja y Burden)
        def calcular_dias_reales(row):
            return calcular_dias_baja_lesion(row)

        def dias_baja_en_mes(row, mes_objetivo):
            dias_tot = int(calcular_dias_reales(row))
            if dias_tot <= 0:
                return 0
            if mes_objetivo == "TODOS":
                return dias_tot
            fecha_ini = datetime.strptime(str(row["id_sesion"])[:10], "%Y-%m-%d").date()
            return sum(1 for d_off in range(dias_tot) if meses_esp[(fecha_ini + timedelta(days=d_off)).month] == mes_objetivo)

        df_base_filtro = df_les.copy()
        if filtro_tipo_ses != "TODOS":
            df_base_filtro = df_base_filtro[df_base_filtro["tipo_sesion"] == filtro_tipo_ses]
        if filtro_jugador != "TODOS":
            df_base_filtro = df_base_filtro[df_base_filtro["jugador"] == filtro_jugador]
        if filtro_tipos:
            df_base_filtro = df_base_filtro[df_base_filtro["Tipo_Clean"].isin(filtro_tipos)]
        if filtro_mecs:
            df_base_filtro = df_base_filtro[df_base_filtro["Mecanismo_Clean"].isin(filtro_mecs)]
        if filtro_zonas:
            df_base_filtro = df_base_filtro[df_base_filtro["Zona_Clean"].isin(filtro_zonas)]

        df_filtrado = df_base_filtro.copy()
        if filtro_mes != "TODOS":
            df_filtrado = df_filtrado[df_filtrado["Mes"] == filtro_mes]

        def calcular_metricas(df_eval_nuevas, df_eval_base, mes_eval, ses_eval, jug_eval):
            t_les = len(df_eval_nuevas)
            if not df_eval_base.empty:
                t_dias = int(df_eval_base.apply(lambda r: dias_baja_en_mes(r, mes_eval), axis=1).sum())
            else:
                t_dias = 0

            if not df_eval_nuevas.empty:
                dias_totales_nuevas = df_eval_nuevas.apply(calcular_dias_reales, axis=1).sum()
                p_dias = dias_totales_nuevas / t_les if t_les > 0 else 0.0
            else:
                p_dias = 0.0

            h_tot = 0.0
            for s in st.session_state.sesiones:
                if s.get("informe_generado", False) and s.get("datos_informe"):
                    try:
                        mes_s = meses_esp[datetime.strptime(s["fecha"], "%Y-%m-%d").month]
                    except Exception:
                        continue

                    if mes_eval != "TODOS" and mes_s != mes_eval:
                        continue

                    es_partido_s = "Partido" in s["tipo"]
                    if ses_eval == "Entrenamiento" and es_partido_s:
                        continue
                    if ses_eval == "Partido" and not es_partido_s:
                        continue

                    for d in s["datos_informe"]:
                        if jug_eval == "TODOS" or d["JUGADOR"] == jug_eval:
                            h_tot += float(d.get("MIN", 0)) / 60.0

            inc = (t_les / h_tot * 1000) if h_tot > 0 else 0.0
            bur = (t_dias / h_tot * 1000) if h_tot > 0 else 0.0
            return t_les, t_dias, p_dias, inc, bur

        total_lesiones, total_dias, promedio_dias, incidencia, burden = calcular_metricas(
            df_filtrado, df_base_filtro, filtro_mes, filtro_tipo_ses, filtro_jugador
        )

        # 3. KPIs SINCRONIZADOS
        if df_filtrado.empty and total_dias == 0:
            render_empty_state(
                icono="healing",
                titulo="Sin lesiones para los filtros seleccionados",
                descripcion="No existen registros médicos ni días de baja que coincidan con la combinación de filtros activa.",
                accion_sugerida="Pulsa el botón 'Todos' arriba a la derecha para restablecer la vista completa.",
            )
        else:
            def tarjeta_kpi_lesiones(titulo, valor, subtitulo="", tooltip="", color_borde="#C5A059"):
                render_kpi_card(
                    titulo=titulo,
                    valor=valor,
                    subtitulo=subtitulo,
                    tooltip=tooltip,
                    color_borde=color_borde,
                )

            k1, k2, k3, k4, k5 = st.columns(5)
            with k1:
                tarjeta_kpi_lesiones("Lesiones Totales", f"{total_lesiones}", color_borde="#C5A059")
            with k2:
                tarjeta_kpi_lesiones("Días Baja Totales", f"{total_dias}", color_borde="#f59e0b")
            with k3:
                tarjeta_kpi_lesiones("Días / Lesión", f"{promedio_dias:.1f}", color_borde="#8b5cf6")
            with k4:
                tarjeta_kpi_lesiones("Incidencia", f"{incidencia:.1f}", tooltip="Normativa UEFA ECIS:&#10;Global: 6-8 / 1000h&#10;Entrenos: 3-4 / 1000h&#10;Partidos: 20-25 / 1000h", color_borde="#ef4444")
            with k5:
                tarjeta_kpi_lesiones("Burden", f"{burden:.0f}", tooltip="Normativa UEFA ECIS:&#10;Burden óptimo: < 150 días de baja / 1000h", color_borde="#ef4444")

        st.markdown("---")

        # 4. EVOLUCIÓN MENSUAL DE LESIONES Y BURDEN (YYYY-MM)
        render_section_header(
            "Evolución Mensual de Lesiones y Burden (YYYY-MM)",
            icono="calendar_month",
            subtitulo="Barras: lesiones nuevas iniciadas cada mes · Línea: días totales perdidos (Burden)",
            compact=True,
        )
        df_evo_mes = construir_evolucion_mensual_lesiones(
            df_filtrado,
            df_les_rango_base=(df_les if filtro_mes == "TODOS" else None),
        )
        if df_evo_mes.empty:
            render_empty_state(
                icono="calendar_month",
                titulo="Sin evolución mensual disponible",
                descripcion="No hay lesiones que coincidan con los filtros activos para construir la serie cronológica.",
            )
        else:
            fig_mes = go.Figure()
            fig_mes.add_trace(
                go.Bar(
                    x=df_evo_mes["Anio_Mes"],
                    y=df_evo_mes["Lesiones"],
                    name="Lesiones nuevas (nº)",
                    marker_color="rgba(197, 160, 89, 0.85)",
                    text=df_evo_mes["Lesiones"],
                    textposition="outside",
                    hovertemplate="<b>%{x}</b><br>Lesiones nuevas: %{y}<extra></extra>",
                )
            )
            fig_mes.add_trace(
                go.Scatter(
                    x=df_evo_mes["Anio_Mes"],
                    y=df_evo_mes["Burden_Dias"],
                    name="Burden (Días perdidos)",
                    yaxis="y2",
                    mode="lines+markers",
                    line=dict(color="#ef4444", width=3),
                    marker=dict(size=8, color="#ef4444", line=dict(width=1.5, color="#0b0e14")),
                    hovertemplate="<b>%{x}</b><br>Días perdidos (Burden): %{y} d<extra></extra>",
                )
            )
            max_les_m = int(df_evo_mes["Lesiones"].max()) if not df_evo_mes.empty else 0
            max_bur_m = int(df_evo_mes["Burden_Dias"].max()) if not df_evo_mes.empty else 0
            y1_cfg = dict(title="Nº de Lesiones", range=[0, max(max_les_m * 1.35, 2.0)])
            if max_les_m <= 10:
                y1_cfg["dtick"] = 1
            fig_mes.update_layout(
                height=320,
                margin=dict(l=15, r=15, t=25, b=20),
                hovermode="x unified",
                xaxis=dict(type="category", categoryorder="array", categoryarray=df_evo_mes["Anio_Mes"].tolist(), title="Año-Mes"),
                yaxis=y1_cfg,
                yaxis2=dict(title="Días perdidos (Burden)", overlaying="y", side="right", range=[0, max(max_bur_m * 1.25, 5.0)], showgrid=False),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig_mes, use_container_width=True, key="les_evo_mensual_ym")

        st.markdown("---")

        # 5. GRÁFICOS EPIDEMIOLÓGICOS SINCRONIZADOS (Mapa Anatómico + Gantt + Barras + Tabla Filtrada)
        if not df_filtrado.empty:
            col_anat, col_gantt = st.columns([1.05, 1.45], gap="large")
            with col_anat:
                st.markdown("#### :material/accessibility_new: Mapa Anatómico Térmico")
                conteo_z = df_filtrado["zona"].value_counts().to_dict()
                max_z = max(conteo_z.values()) if conteo_z else 1

                def color_zona_svg(nombre_z):
                    c = conteo_z.get(nombre_z, 0)
                    if c == 0:
                        return "#1e293b", "0.45", "#475569"
                    ratio = c / max_z
                    if ratio >= 0.66:
                        return "#ef4444", "0.85", "#fca5a5"
                    elif ratio >= 0.33:
                        return "#f59e0b", "0.80", "#fde68a"
                    else:
                        return "#C5A059", "0.75", "#fef08a"

                c_cab, o_cab, b_cab = color_zona_svg("Cabeza")
                c_tro, o_tro, b_tro = color_zona_svg("Tronco")
                c_exs, o_exs, b_exs = color_zona_svg("Extremidades Superiores")
                c_cad, o_cad, b_cad = color_zona_svg("Cadera - Ingles")
                c_mus, o_mus, b_mus = color_zona_svg("Muslo")
                c_rod, o_rod, b_rod = color_zona_svg("Rodilla")
                c_pie_p, o_pie_p, b_pie_p = color_zona_svg("Pierna")
                c_tob, o_tob, b_tob = color_zona_svg("Tobillo")
                c_pie, o_pie, b_pie = color_zona_svg("Pie")

                svg_body = (
                    f'<div style="background: radial-gradient(circle at 50% 35%, rgba(197,160,89,0.10), #111318 75%); border: 1px solid rgba(255,255,255,0.07); border-radius: 12px; padding: 14px; display: flex; align-items: center; justify-content: space-around;">'
                    f'<svg viewBox="0 0 220 420" width="175" height="330">'
                    f'<circle cx="110" cy="36" r="22" fill="{c_cab}" fill-opacity="{o_cab}" stroke="{b_cab}" stroke-width="2"><title>Cabeza: {conteo_z.get("Cabeza",0)}</title></circle>'
                    f'<rect x="78" y="66" width="64" height="92" rx="14" fill="{c_tro}" fill-opacity="{o_tro}" stroke="{b_tro}" stroke-width="2"><title>Tronco: {conteo_z.get("Tronco",0)}</title></rect>'
                    f'<rect x="46" y="70" width="24" height="105" rx="10" fill="{c_exs}" fill-opacity="{o_exs}" stroke="{b_exs}" stroke-width="2"><title>Ext. Superiores: {conteo_z.get("Extremidades Superiores",0)}</title></rect>'
                    f'<rect x="150" y="70" width="24" height="105" rx="10" fill="{c_exs}" fill-opacity="{o_exs}" stroke="{b_exs}" stroke-width="2"><title>Ext. Superiores: {conteo_z.get("Extremidades Superiores",0)}</title></rect>'
                    f'<rect x="76" y="162" width="68" height="34" rx="10" fill="{c_cad}" fill-opacity="{o_cad}" stroke="{b_cad}" stroke-width="2"><title>Cadera - Ingles: {conteo_z.get("Cadera - Ingles",0)}</title></rect>'
                    f'<rect x="76" y="200" width="30" height="68" rx="10" fill="{c_mus}" fill-opacity="{o_mus}" stroke="{b_mus}" stroke-width="2"><title>Muslo: {conteo_z.get("Muslo",0)}</title></rect>'
                    f'<rect x="114" y="200" width="30" height="68" rx="10" fill="{c_mus}" fill-opacity="{o_mus}" stroke="{b_mus}" stroke-width="2"><title>Muslo: {conteo_z.get("Muslo",0)}</title></rect>'
                    f'<circle cx="91" cy="282" r="12" fill="{c_rod}" fill-opacity="{o_rod}" stroke="{b_rod}" stroke-width="2"><title>Rodilla: {conteo_z.get("Rodilla",0)}</title></circle>'
                    f'<circle cx="129" cy="282" r="12" fill="{c_rod}" fill-opacity="{o_rod}" stroke="{b_rod}" stroke-width="2"><title>Rodilla: {conteo_z.get("Rodilla",0)}</title></circle>'
                    f'<rect x="79" y="298" width="24" height="62" rx="8" fill="{c_pie_p}" fill-opacity="{o_pie_p}" stroke="{b_pie_p}" stroke-width="2"><title>Pierna: {conteo_z.get("Pierna",0)}</title></rect>'
                    f'<rect x="117" y="298" width="24" height="62" rx="8" fill="{c_pie_p}" fill-opacity="{o_pie_p}" stroke="{b_pie_p}" stroke-width="2"><title>Pierna: {conteo_z.get("Pierna",0)}</title></rect>'
                    f'<circle cx="91" cy="370" r="9" fill="{c_tob}" fill-opacity="{o_tob}" stroke="{b_tob}" stroke-width="2"><title>Tobillo: {conteo_z.get("Tobillo",0)}</title></circle>'
                    f'<circle cx="129" cy="370" r="9" fill="{c_tob}" fill-opacity="{o_tob}" stroke="{b_tob}" stroke-width="2"><title>Tobillo: {conteo_z.get("Tobillo",0)}</title></circle>'
                    f'<rect x="72" y="384" width="32" height="16" rx="6" fill="{c_pie}" fill-opacity="{o_pie}" stroke="{b_pie}" stroke-width="2"><title>Pie: {conteo_z.get("Pie",0)}</title></rect>'
                    f'<rect x="116" y="384" width="32" height="16" rx="6" fill="{c_pie}" fill-opacity="{o_pie}" stroke="{b_pie}" stroke-width="2"><title>Pie: {conteo_z.get("Pie",0)}</title></rect>'
                    f'</svg>'
                    f'<div style="display:flex; flex-direction:column; gap:6px; min-width:130px;">'
                    + "".join([
                        f'<div style="display:flex; justify-content:space-between; align-items:center; background:#0b0e14; padding:4px 8px; border-radius:6px; border-left:3px solid {color_zona_svg(z_k)[0]};"><span style="font-size:0.72rem; color:#cbd5e1; font-weight:700;">{esc_html(z_k)}</span><span class="font-mono-hud" style="font-size:0.78rem; color:#f8fafc; font-weight:800;">{esc_html(z_v)}</span></div>'
                        for z_k, z_v in sorted(conteo_z.items(), key=lambda item: item[1], reverse=True)
                    ])
                    + f'</div></div>'
                )
                st.markdown(svg_body, unsafe_allow_html=True)

            with col_gantt:
                st.markdown("#### :material/view_timeline: Línea Temporal de Bajas (Gantt)")
                gantt_rows = []
                for _, r_l in df_filtrado.iterrows():
                    f_ini_dt = pd.to_datetime(r_l["id_sesion"])
                    d_real = max(int(calcular_dias_reales(r_l)), 1)
                    f_fin_dt = f_ini_dt + pd.Timedelta(days=d_real)
                    gantt_rows.append({
                        "Jugador": r_l["jugador"],
                        "Inicio": f_ini_dt,
                        "Fin": f_fin_dt,
                        "Tipo": f"{r_l['tipo']} ({r_l['zona']})",
                        "Estado": r_l.get("estado", "Activa"),
                        "Días": d_real,
                    })
                df_gantt = pd.DataFrame(gantt_rows)
                fig_gantt = px.timeline(
                    df_gantt, x_start="Inicio", x_end="Fin", y="Jugador", color="Estado",
                    hover_name="Tipo", text="Días",
                    color_discrete_map={"Activa": "#ef4444", "Readaptación": "#f59e0b", "Recuperado": "#10b981"},
                )
                fig_gantt.update_traces(texttemplate="%{text}d", textposition="inside")
                fig_gantt.update_yaxes(autorange="reversed")
                fig_gantt.update_layout(height=355, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", xaxis_title="")
                st.plotly_chart(fig_gantt, use_container_width=True)

            st.markdown("---")
            st.markdown("#### :material/insights: Incidencia y Burden por Zona y Mecanismo")

            df_graf = df_filtrado.copy()
            df_graf["dias_perdidos"] = df_graf.apply(lambda r: dias_baja_en_mes(r, filtro_mes), axis=1)
            df_graf["zona_clean"] = df_graf["Zona_Clean"]
            df_graf["Tipo_Contacto"] = df_graf["Mecanismo_Clean"]
            df_graf["Mecanismo"] = df_graf["Tipo_Clean"] + " (" + df_graf["Tipo_Contacto"] + ")"

            df_zona_agg = (
                df_graf.groupby("zona_clean", as_index=False)
                .agg(Incidencia=("jugador", "count"), Burden=("dias_perdidos", "sum"))
            )
            df_mec_agg = (
                df_graf.groupby(["Mecanismo", "Tipo_Contacto"], as_index=False)
                .agg(Incidencia=("jugador", "count"), Burden=("dias_perdidos", "sum"))
            )

            cg_z1, cg_z2 = st.columns(2)
            with cg_z1:
                df_z_inc = df_zona_agg.sort_values("Incidencia", ascending=True)
                fig_z_inc = px.bar(
                    df_z_inc, x="Incidencia", y="zona_clean", orientation="h",
                    text="Incidencia", title="Incidencia por Zona Anatómica (Nº Lesiones)",
                    color_discrete_sequence=["#C5A059"],
                )
                fig_z_inc.update_traces(texttemplate="%{text:.0f}", textposition="outside")
                fig_z_inc.update_layout(
                    height=300, margin=dict(t=42, b=15, l=10, r=25),
                    xaxis_title="Nº de Lesiones", yaxis_title="", showlegend=False,
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_z_inc, use_container_width=True, key="les_bar_zona_inc")

            with cg_z2:
                df_z_bur = df_zona_agg.sort_values("Burden", ascending=True)
                fig_z_bur = px.bar(
                    df_z_bur, x="Burden", y="zona_clean", orientation="h",
                    text="Burden", title="Burden por Zona Anatómica (Días Perdidos)",
                    color_discrete_sequence=["#ef4444"],
                )
                fig_z_bur.update_traces(texttemplate="%{text:.0f} d", textposition="outside")
                fig_z_bur.update_layout(
                    height=300, margin=dict(t=42, b=15, l=10, r=35),
                    xaxis_title="Días Perdidos", yaxis_title="", showlegend=False,
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_z_bur, use_container_width=True, key="les_bar_zona_bur")

            cg_m1, cg_m2 = st.columns(2)
            colores_contacto = {"Sin contacto": "#ef4444", "Contacto": "#f59e0b"}
            with cg_m1:
                df_m_inc = df_mec_agg.sort_values("Incidencia", ascending=True)
                fig_m_inc = px.bar(
                    df_m_inc, x="Incidencia", y="Mecanismo", orientation="h",
                    color="Tipo_Contacto", color_discrete_map=colores_contacto,
                    text="Incidencia", title="Incidencia por Mecanismo (Tipo × Contacto)",
                )
                fig_m_inc.update_traces(texttemplate="%{text:.0f}", textposition="outside")
                fig_m_inc.update_layout(
                    height=310, margin=dict(t=42, b=15, l=10, r=25),
                    xaxis_title="Nº de Lesiones", yaxis_title="", legend_title="",
                    legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1),
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_m_inc, use_container_width=True, key="les_bar_mec_inc")

            with cg_m2:
                df_m_bur = df_mec_agg.sort_values("Burden", ascending=True)
                fig_m_bur = px.bar(
                    df_m_bur, x="Burden", y="Mecanismo", orientation="h",
                    color="Tipo_Contacto", color_discrete_map=colores_contacto,
                    text="Burden", title="Burden por Mecanismo (Días Perdidos)",
                )
                fig_m_bur.update_traces(texttemplate="%{text:.0f} d", textposition="outside")
                fig_m_bur.update_layout(
                    height=310, margin=dict(t=42, b=15, l=10, r=35),
                    xaxis_title="Días Perdidos", yaxis_title="", legend_title="",
                    legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1),
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_m_bur, use_container_width=True, key="les_bar_mec_bur")

            cg_g1, cg_g2 = st.columns([1.4, 1])
            with cg_g1:
                conteo_dur = df_graf["Gravedad"].value_counts().reset_index()
                conteo_dur.columns = ["Gravedad", "Lesiones"]
                conteo_dur = conteo_dur.sort_values("Lesiones", ascending=True)
                fig_dur = px.bar(
                    conteo_dur, x="Lesiones", y="Gravedad", orientation="h",
                    text="Lesiones", title="Distribución por Gravedad (Duración)",
                    color_discrete_sequence=["#8b5cf6"],
                )
                fig_dur.update_traces(texttemplate="%{text:.0f}", textposition="outside")
                fig_dur.update_layout(
                    height=250, margin=dict(t=42, b=15, l=10, r=25),
                    xaxis_title="Nº de Lesiones", yaxis_title="", showlegend=False,
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_dur, use_container_width=True, key="les_bar_dur")

            with cg_g2:
                n_tot_g = max(len(df_graf), 1)
                n_sin_cont = int((df_graf["Tipo_Contacto"] == "Sin contacto").sum())
                n_recid = int(df_graf["recidiva"].apply(lambda x: str(x).strip().lower() in ("sí", "si")).sum())
                n_artif = int(df_graf["cesped"].apply(lambda x: "artificial" in str(x).strip().lower()).sum())
                n_nat = int(df_graf["cesped"].apply(lambda x: "natural" in str(x).strip().lower()).sum())
                n_dom = int(df_graf["lateralidad"].apply(lambda x: str(x).strip().lower() == "dominante").sum())
                st.markdown("##### :material/fact_check: Contexto Epidemiológico")
                ctx_items = [
                    ("Sin contacto", f"{n_sin_cont} ({n_sin_cont / n_tot_g * 100:.0f}%)", "#ef4444"),
                    ("Recidivas", f"{n_recid} ({n_recid / n_tot_g * 100:.0f}%)", "#f59e0b"),
                    ("Superficie (Nat / Art)", f"{n_nat} / {n_artif}", "#0ea5e9"),
                    ("Lado Dominante", f"{n_dom} ({n_dom / n_tot_g * 100:.0f}%)", "#C5A059"),
                ]
                ctx_html = "".join(
                    f'<div style="display:flex; justify-content:space-between; align-items:center; background:#111318; border:1px solid #1c1f26; border-left:3px solid {col_c}; border-radius:8px; padding:9px 12px; margin-bottom:8px;">'
                    f'<span style="color:#cbd5e1; font-size:0.82rem; font-weight:700;">{esc_html(lbl_c)}</span>'
                    f'<span class="font-mono-hud" style="color:#f8fafc; font-size:0.9rem; font-weight:800;">{esc_html(val_c)}</span>'
                    f'</div>'
                    for lbl_c, val_c, col_c in ctx_items
                )
                st.markdown(ctx_html, unsafe_allow_html=True)

            st.markdown("---")
            render_section_header(
                "Historial Filtrado de Lesiones",
                icono="bar_chart",
                subtitulo=f"{len(df_filtrado)} registro(s) acorde(s) a los filtros seleccionados",
                compact=True,
            )
            df_tab_res = df_filtrado.copy()
            df_tab_res["Días Baja"] = df_tab_res.apply(
                lambda r: f"{int(calcular_dias_reales(r))} (Activa)" if r.get("estado") == "Activa" else str(int(calcular_dias_reales(r))),
                axis=1,
            )
            cols_res_tab = [
                c for c in ("id_sesion", "tipo_sesion", "jugador", "Tipo_Clean", "Zona_Clean", "lado", "Mecanismo_Clean", "estado", "Días Baja")
                if c in df_tab_res.columns
            ]
            df_tab_show = df_tab_res[cols_res_tab].sort_values("id_sesion", ascending=False).rename(columns={
                "id_sesion": "Fecha",
                "tipo_sesion": "Sesión",
                "jugador": "Jugador",
                "Tipo_Clean": "Tipo",
                "Zona_Clean": "Zona",
                "lado": "Lado",
                "Mecanismo_Clean": "Mecanismo",
                "estado": "Estado",
            })
            mostrar_tabla_moderna(df_tab_show.fillna("-").style.hide(axis="index"))

    with tab_gest_med:
        st.markdown("#### :material/medical_services: Gestor de Altas Médicas")
        lesiones_activas = [l for l in st.session_state.lesiones if l.get("estado") == "Activa"]
        
        if not lesiones_activas:
            st.success(":material/check_circle: ¡Toda la plantilla está sana! No hay ninguna lesión activa pendiente de cerrar.")
        else:
            nombres_lesiones_activas = [f"{l['id_sesion']} | {l['jugador']} - {l['tipo']} ({l['zona']})" for l in lesiones_activas]
            les_seleccionada_idx = st.selectbox("Selecciona la lesión que deseas dar de alta:", range(len(lesiones_activas)), format_func=lambda x: nombres_lesiones_activas[x])
            les_obj = lesiones_activas[les_seleccionada_idx]
            
            fecha_lesion = datetime.strptime(les_obj["id_sesion"], "%Y-%m-%d")
            fecha_alta_sugerida = None
            dias_sugeridos = 0
            
            sesiones_ordenadas_crono = sorted(st.session_state.sesiones, key=lambda x: x["fecha"])
            for s in sesiones_ordenadas_crono:
                s_dt = datetime.strptime(s["fecha"], "%Y-%m-%d")
                if s_dt > fecha_lesion:
                    # Normalizamos la búsqueda ignorando posibles espacios o mayúsculas en el diccionario
                    disp_dict_clean = {limpiar_nombre(k): v for k, v in s.get("disponibilidad", {}).items()}
                    disp_jug = disp_dict_clean.get(limpiar_nombre(les_obj["jugador"]), "")
                    
                    # Añadido "Readaptación" como estado válido de alta médica
                    if disp_jug in ["Disponible", "Readaptación", "Titular", "Suplente"]:
                        fecha_alta_sugerida = s_dt
                        dias_sugeridos = (fecha_alta_sugerida - fecha_lesion).days
                        break
            
            with st.form("form_alta_medica"):
                st.write(f"Actualizando lesión de **{les_obj['jugador']}** (Iniciada el {les_obj['id_sesion']})")
                
                if fecha_alta_sugerida:
                    st.info(f":material/lightbulb: **Auto-Detección:** {les_obj['jugador']} volvió a estar '{disp_jug}' el **{fecha_alta_sugerida.strftime('%Y-%m-%d')}**.")
                    dias_baja_input = st.number_input("Días de Baja Totales:", min_value=1, max_value=500, value=dias_sugeridos)
                else:
                    st.warning("El jugador no ha vuelto a estar disponible en ninguna sesión registrada.")
                    dias_baja_input = st.number_input("Días de Baja Totales (Añadir manualmente):", min_value=1, max_value=500, value=7)
                    
                if st.form_submit_button(":material/check_circle: Procesar Alta Médica", type="primary", use_container_width=True):
                    # 1. Búsqueda por índice exacto en lugar de bucle
                    real_idx = st.session_state.lesiones.index(les_obj)
                    
                    # 2. Modificación directa en memoria
                    st.session_state.lesiones[real_idx]["estado"] = "Recuperado"
                    st.session_state.lesiones[real_idx]["dias_baja"] = dias_baja_input
                    
                    # 3. CRÍTICO: Forzar sincronización del DataFrame para el guardado en BBDD
                    st.session_state.df_lesiones = pd.DataFrame(st.session_state.lesiones)
                    
                    guardar_datos(modulo="lesiones")
                    st.success(f"Alta médica procesada. {les_obj['jugador']} estuvo {dias_baja_input} días de baja.")
                    st.rerun()

    with tab_les_list:
        df_mostrar_list = df_les.copy()
        
        def display_dias_tabla(row):
            if row.get('estado') == 'Activa':
                dias_actuales = max((date.today() - datetime.strptime(row['id_sesion'], "%Y-%m-%d").date()).days, 0)
                return f"{dias_actuales} (Activa)"
            return str(int(safe_float(row.get('dias_baja', 0))))
            
        df_mostrar_list['dias_baja_display'] = df_mostrar_list.apply(display_dias_tabla, axis=1)
        df_mostrar_list['fecha_alta_display'] = df_mostrar_list['Fecha_Alta_Meta'].replace("", "-")
        df_mostrar_list['grado_display'] = df_mostrar_list['Gravedad'].replace("", "-")

        cols_mostrar = [
            "id_sesion", "fecha_alta_display", "tipo_sesion", "jugador", "tipo", "zona",
            "lado", "lateralidad", "contacto", "cesped", "recidiva", "grado_display",
            "estado", "dias_baja_display", "Comentario_Clean"
        ]
        df_mostrar = df_mostrar_list[cols_mostrar].rename(columns={
            "id_sesion": "Fecha", "fecha_alta_display": "Fecha Alta", "tipo_sesion": "Sesión",
            "jugador": "Jugador", "tipo": "Tipo", "zona": "Zona", "lado": "Lado",
            "lateralidad": "Lateralidad", "contacto": "Contacto", "cesped": "Superficie",
            "recidiva": "Recidiva", "grado_display": "Gravedad/Grado", "estado": "Estado",
            "dias_baja_display": "Días Baja", "Comentario_Clean": "Comentarios"
        })
        
        st.dataframe(
            df_mostrar,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Estado": st.column_config.TextColumn("Estado", help="Indica si la lesión sigue activa, en readaptación o recuperada"),
                "Días Baja": st.column_config.TextColumn("Días Baja", help="Días acumulados"),
                "Comentarios": st.column_config.TextColumn("Comentarios", width="large")
            }
        )
        
        st.markdown("---")
        col_m1, col_m2 = st.columns([1.65, 1])

        with col_m1:
            st.markdown("#### :material/edit_note: Editar Registro de Lesión")
            lesiones_todas_ordenadas = sorted(
                st.session_state.lesiones,
                key=lambda x: (str(x.get("id_sesion", "")), str(x.get("fecha_registro", "2000-01-01"))),
                reverse=True,
            )
            nombres_les_todas = [f"{l['id_sesion']} | {l['jugador']} ({l['tipo']} - {l.get('estado', 'Activa')})" for l in lesiones_todas_ordenadas]
            
            les_edit_idx = st.selectbox(
                "Selecciona una lesión del historial:",
                range(len(lesiones_todas_ordenadas)),
                format_func=lambda x: nombres_les_todas[x],
                key="les_edit_selector",
            )
            les_edit_obj = lesiones_todas_ordenadas[les_edit_idx]
            real_idx_edit = st.session_state.lesiones.index(les_edit_obj)
            les_key = les_edit_obj.get("_db_id") or les_edit_obj.get("id") or f"{real_idx_edit}_{les_edit_obj.get('id_sesion', '')}_{limpiar_nombre(les_edit_obj.get('jugador', ''))}"

            com_vis_ed, meta_ed = extraer_meta_lesion(les_edit_obj.get("comentarios", ""))
            try:
                f_les_def = datetime.strptime(str(les_edit_obj.get("id_sesion", ""))[:10], "%Y-%m-%d").date()
            except Exception:
                f_les_def = date.today()

            f_alta_def = None
            f_alta_meta_str = str(meta_ed.get("fecha_alta") or "").strip()
            if f_alta_meta_str:
                try:
                    f_alta_def = datetime.strptime(f_alta_meta_str[:10], "%Y-%m-%d").date()
                except Exception:
                    f_alta_def = None
            elif les_edit_obj.get("estado") != "Activa" and safe_float(les_edit_obj.get("dias_baja", 0)) > 0:
                f_alta_def = f_les_def + timedelta(days=int(round(safe_float(les_edit_obj.get("dias_baja", 0)))))

            tipos_opciones = ["Muscular", "Tendinosa", "Artículo-ligamentosa", "Fractura", "Otra"]
            tipo_actual = str(les_edit_obj.get("tipo") or "Muscular").strip()
            if tipo_actual and tipo_actual not in tipos_opciones:
                tipos_opciones.append(tipo_actual)

            zonas_opciones = ["Pie", "Tobillo", "Pierna", "Rodilla", "Muslo", "Cadera - Ingles", "Extremidades Superiores", "Tronco", "Cabeza"]
            zona_actual = str(les_edit_obj.get("zona") or "Muslo").strip()
            if zona_actual and zona_actual not in zonas_opciones:
                zonas_opciones.append(zona_actual)

            mecanismo_opciones = ["Sin contacto", "Contacto"]
            mec_actual = _normalizar_mecanismo_les(les_edit_obj.get("contacto", "No"))
            if mec_actual not in mecanismo_opciones:
                mecanismo_opciones.append(mec_actual)

            grados_opciones = [
                "Automática (por días)",
                "Mínima (1-3d)",
                "Leve (4-7d)",
                "Moderada (8-28d)",
                "Grave (>28d)",
                "Grado I",
                "Grado II",
                "Grado III",
            ]
            grado_actual = str(meta_ed.get("grado") or "Automática (por días)").strip()
            if grado_actual not in grados_opciones:
                grados_opciones.append(grado_actual)

            estados_opciones = ["Activa", "Readaptación", "Recuperado"]
            estado_actual = str(les_edit_obj.get("estado") or "Activa").strip()
            if estado_actual not in estados_opciones:
                estados_opciones.append(estado_actual)

            with st.form(f"form_edit_lesion_{les_key}"):
                ce1, ce2 = st.columns(2)
                with ce1:
                    ed_fecha_les = st.date_input("Fecha de lesión:", value=f_les_def, key=f"ed_f_les_{les_key}")
                with ce2:
                    ed_fecha_alta = st.date_input(
                        "Fecha de alta (opcional):",
                        value=f_alta_def,
                        help="Déjala vacía si la lesión sigue activa. Al pasar a Readaptación o Recuperado sin fecha manual se calcula automáticamente.",
                        key=f"ed_f_alta_{les_key}",
                    )

                ce3, ce4, ce5 = st.columns(3)
                with ce3:
                    ed_tipo = st.selectbox("Tipo de lesión:", tipos_opciones, index=tipos_opciones.index(tipo_actual), key=f"ed_tipo_{les_key}")
                with ce4:
                    ed_zona = st.selectbox("Zona anatómica:", zonas_opciones, index=zonas_opciones.index(zona_actual), key=f"ed_zona_{les_key}")
                with ce5:
                    ed_mec = st.selectbox("Mecanismo:", mecanismo_opciones, index=mecanismo_opciones.index(mec_actual), key=f"ed_mec_{les_key}")

                ce6, ce7 = st.columns(2)
                with ce6:
                    ed_grado = st.selectbox("Gravedad / Grado:", grados_opciones, index=grados_opciones.index(grado_actual), key=f"ed_grado_{les_key}")
                with ce7:
                    ed_estado = st.selectbox("Estado:", estados_opciones, index=estados_opciones.index(estado_actual), key=f"ed_estado_{les_key}")

                ed_com = st.text_area("Comentario / Notas:", value=com_vis_ed, key=f"ed_com_{les_key}")

                if st.form_submit_button(":material/save: Guardar Cambios", type="primary", use_container_width=True):
                    try:
                        resolver_edicion_lesion(
                            st.session_state.lesiones[real_idx_edit],
                            nueva_fecha_les=ed_fecha_les,
                            nueva_fecha_alta=ed_fecha_alta,
                            nuevo_tipo=ed_tipo,
                            nueva_zona=ed_zona,
                            nuevo_mecanismo=ed_mec,
                            nuevo_grado=ed_grado,
                            nuevo_estado=ed_estado,
                            nuevo_comentario_visible=ed_com,
                            sesiones=st.session_state.sesiones,
                        )
                        guardar_datos(modulo="lesiones")
                        st.success(f"Registro de lesión de {les_edit_obj['jugador']} actualizado correctamente.")
                        st.rerun()
                    except ValueError as err_ed:
                        st.error(str(err_ed))
        
        with col_m2:
            st.markdown("#### :material/delete: Eliminar Registro de Lesión")
            if st.session_state.lesiones:
                lesiones_todas_del = sorted(st.session_state.lesiones, key=lambda x: x.get("fecha_registro", "2000-01-01"), reverse=True)
                nombres_les_borrar = [f"{l['id_sesion']} | {l['jugador']} ({l['tipo']} - {l['zona']})" for l in lesiones_todas_del]
                
                with st.form("form_eliminar_lesion"):
                    les_del_idx = st.selectbox("Selecciona la lesión duplicada o errónea:", range(len(lesiones_todas_del)), format_func=lambda x: nombres_les_borrar[x])
                    st.warning(":material/warning: Cuidado: Esta acción borrará el registro médico de la base de datos para siempre.")
                    
                    if st.form_submit_button(":material/delete_forever: Eliminar Lesión Definitivamente", type="secondary", use_container_width=True):
                        les_a_borrar = lesiones_todas_del[les_del_idx]
                        real_idx_del = st.session_state.lesiones.index(les_a_borrar)
                        del st.session_state.lesiones[real_idx_del]
                        
                        # CRÍTICO: Sincronizar BBDD
                        st.session_state.df_lesiones = pd.DataFrame(st.session_state.lesiones)
                        
                        guardar_datos(modulo="lesiones")
                        st.success("¡Registro de lesión eliminado correctamente!")
                        st.rerun()
            else:
                st.info("No hay lesiones en el historial para eliminar.")
                
    with tab_rtp:
        st.markdown("#### :material/directions_run: Motor Automatizado de Return To Play (RTP)")
        st.caption("Sistema inteligente de fases. Analiza automáticamente el volumen, la tolerancia a la carga (Ratio A/C ajustado), el dolor post-sesión y la exposición a alta velocidad. Evalúa los criterios de alta competitiva cruzándolos con el historial pre-lesión del jugador.")

        # 1. IDENTIFICACIÓN AUTOMÁTICA DE JUGADORES EN READAPTACIÓN (Exclusivo de Entrenamientos hasta HOY)
        jugadores_readaptacion = []
        if st.session_state.sesiones:
            hoy_str_rtp = str(date.today())
            # Ordenamos todas las sesiones para el uso general posterior del RTP
            sesiones_ordenadas = sorted(st.session_state.sesiones, key=lambda x: x["fecha"])
            
            # Filtramos solo los entrenamientos que ya han ocurrido o son de hoy
            entrenamientos_pasados = [
                s for s in st.session_state.sesiones 
                if s.get("tipo") == "Entrenamiento" and s["fecha"] <= hoy_str_rtp
            ]
            
            if entrenamientos_pasados:
                entrenamientos_ordenados = sorted(entrenamientos_pasados, key=lambda x: x["fecha"])
                ult_entreno = entrenamientos_ordenados[-1]
                disp_ult = {limpiar_nombre(k): v for k, v in ult_entreno.get("disponibilidad", {}).items()}
                
                for j in st.session_state.plantilla:
                    if disp_ult.get(limpiar_nombre(j["JUGADOR"])) == "Readaptación":
                        jugadores_readaptacion.append(j["JUGADOR"])

        if not jugadores_readaptacion:
            st.success(":material/check_circle: No hay ningún jugador en proceso de readaptación actualmente (basado en la disponibilidad de la última sesión registrada).")
        else:
            c_sel_rtp, _ = st.columns([1, 2])
            jug_rtp = c_sel_rtp.selectbox("Selecciona al deportista en proceso RTP:", sorted(jugadores_readaptacion))
            
            jug_rtp_clean = limpiar_nombre(jug_rtp)
            lesiones_jugador_mem = [l for l in st.session_state.lesiones if limpiar_nombre(l.get('jugador')) == jug_rtp_clean]
            
            if not lesiones_jugador_mem:
                st.warning(f":material/warning: {jug_rtp} está marcado como 'Readaptación', pero no tiene registros de lesiones previas en la base de datos.")
            else:
                l_rtp = sorted(lesiones_jugador_mem, key=lambda x: str(x.get('id_sesion', '')))[-1]
                real_idx_rtp = st.session_state.lesiones.index(l_rtp)
                fecha_lesion_dt = datetime.strptime(str(l_rtp['id_sesion'])[:10], "%Y-%m-%d").date()
                
                # Calcular días de baja
                dias_rtp = calcular_dias_baja_lesion(l_rtp)
                
                # 2. DETERMINAR GRAVEDAD Y FASES BASE
                if dias_rtp <= 4: grav_rtp = "Mínima"
                elif dias_rtp <= 7: grav_rtp = "Leve"
                elif dias_rtp <= 14: grav_rtp = "Moderada I"
                elif dias_rtp <= 28: grav_rtp = "Moderada II"
                else: grav_rtp = "Grave"

                s1, s2, s3 = 0, 0, 0
                if grav_rtp == "Leve": s3 = 1
                elif grav_rtp == "Moderada I": s1, s2, s3 = 1, 1, 1
                elif grav_rtp == "Moderada II": s1, s2, s3 = 2, 2, 2
                elif grav_rtp == "Grave": s1, s2, s3 = 3, 3, 3

                # Penalización inicial por tejido o recidiva
                es_tend_o_recidiva = (l_rtp.get('recidiva') == "Sí" or l_rtp.get('tipo') == "Tendinosa")
                if es_tend_o_recidiva:
                    s1 += 1; s2 += 1; s3 += 1

                req_base = [s1, s2, s3]
                rtp_manual = obtener_estado_rtp_manual(l_rtp)
                
                st.markdown(f"**Lesión Evaluada:** {l_rtp['tipo']} en {l_rtp['zona']} ({l_rtp['id_sesion']}) | **Gravedad Base:** {grav_rtp} ({dias_rtp} días)")
                if es_tend_o_recidiva: 
                    st.warning(":material/warning: **Ajuste estructural inicial:** +1 sesión base por fase (Lesión tendinosa o recidiva).")

                # 3. BASELINE DEL JUGADOR (Vmax histórica, Carga Crónica y Demandas Posicionales)
                partidos_jug = []
                vmax_hist = 0
                
                # Variables para el fallback posicional
                jugador_datos_rtp = next((j for j in st.session_state.plantilla if limpiar_nombre(j["JUGADOR"]) == jug_rtp_clean), None)
                pos_esp_rtp = jugador_datos_rtp.get("pos_1", jugador_datos_rtp.get("POS", "DEF")) if jugador_datos_rtp else "DEF"
                partidos_posicion = []
                vmax_posicion = 0
                cargas_diarias_jug = {}
                
                for s in sesiones_ordenadas:
                    if s.get("informe_generado"):
                        es_partido = "Partido" in s.get("tipo", "")
                        f_s_str = str(s.get("fecha", ""))[:10]
                        for d in s.get("datos_informe", []):
                            j_n = limpiar_nombre(d["JUGADOR"])
                            v_actual = safe_float(d.get("VMAX", d.get("V_Max", 0)))
                            m_actual = safe_float(d.get("MIN", 0))
                            dis_actual = safe_float(d.get("DIS", 0))
                            es_virtual = safe_bool(d.get("GPS_VIRTUAL", False), False)
                            
                            # Datos propios del jugador lesionado
                            if j_n == jug_rtp_clean:
                                if f_s_str:
                                    cargas_diarias_jug[f_s_str] = cargas_diarias_jug.get(f_s_str, 0.0) + safe_float(d.get("CARGA", 0.0))
                                # EXCLUSIÓN: La VMAX histórica debe ser puramente real (no virtual)
                                if not es_virtual and v_actual > vmax_hist: 
                                    vmax_hist = v_actual
                                
                                # Para las demandas del partido, sí se permiten datos virtuales (tácticos)
                                if es_partido and m_actual > 0 and dis_actual > 0:
                                    partidos_jug.append({
                                        "DIS_pm": dis_actual / m_actual,
                                        "HSR_pm": safe_float(d.get("DIS AI", d.get("HID >21", 0))) / m_actual,
                                        "SPR_pm": safe_float(d.get("Nº SPR", d.get("SPR >24", 0))) / m_actual,
                                        "ACC_pm": safe_float(d.get("ACC", d.get("ACC >3", 0))) / m_actual,
                                        "DCC_pm": safe_float(d.get("DCC", d.get("DCC >3", 0))) / m_actual,
                                    })
                            # Datos de compañeros para herencia posicional
                            else:
                                comp_datos = next((j for j in st.session_state.plantilla if limpiar_nombre(j["JUGADOR"]) == j_n), None)
                                pos_esp_comp = comp_datos.get("pos_1", comp_datos.get("POS", "")) if comp_datos else ""
                                
                                if pos_esp_comp == pos_esp_rtp:
                                    # EXCLUSIÓN: La VMAX de la posición debe ser puramente real
                                    if not es_virtual and v_actual > vmax_posicion: 
                                        vmax_posicion = v_actual
                                    
                                    if es_partido and m_actual > 0 and dis_actual > 0:
                                        partidos_posicion.append({
                                            "DIS_pm": dis_actual / m_actual,
                                            "HSR_pm": safe_float(d.get("DIS AI", d.get("HID >21", 0))) / m_actual,
                                            "SPR_pm": safe_float(d.get("Nº SPR", d.get("SPR >24", 0))) / m_actual,
                                            "ACC_pm": safe_float(d.get("ACC", d.get("ACC >3", 0))) / m_actual,
                                            "DCC_pm": safe_float(d.get("DCC", d.get("DCC >3", 0))) / m_actual,
                                        })
                
                # Crónica Pre-Lesión
                df_master_rtp = st.session_state.get("df_master_informes")
                fecha_pre_lesion = (fecha_lesion_dt - timedelta(days=1)).strftime("%Y-%m-%d")
                ewma_pre = obtener_ewma_fecha(fecha_pre_lesion, df_master=df_master_rtp, sesiones=st.session_state.sesiones)
                ewma_pre_jug = next((v for k, v in ewma_pre.items() if limpiar_nombre(k) == jug_rtp_clean), {})
                cronica_pre_lesion = safe_float(ewma_pre_jug.get("EWMA CRÓNICA", 0.0))

                # 4. MOTOR DE PROGRESIÓN (EVALUACIÓN DE SESIONES DE ENTRENAMIENTO COMPLETADAS)
                sesiones_rehab = []
                primera_fecha_rtp = None
                fecha_recaida_medica = None
                for s in sesiones_ordenadas:
                    s_dt = datetime.strptime(s["fecha"], "%Y-%m-%d").date()
                    if s_dt < fecha_lesion_dt or s["fecha"] > hoy_str_rtp:
                        continue
                    d_disp = {limpiar_nombre(k): v for k, v in s.get("disponibilidad", {}).items()}
                    est_s = d_disp.get(jug_rtp_clean)
                    if est_s == "Readaptación" and primera_fecha_rtp is None:
                        primera_fecha_rtp = s_dt
                    elif est_s == "Lesionado" and primera_fecha_rtp is not None and s_dt > primera_fecha_rtp:
                        fecha_recaida_medica = s_dt

                    if s.get("tipo") == "Entrenamiento" and est_s == "Readaptación":
                        datos_jug = next((d for d in s.get("datos_informe", []) if limpiar_nombre(d["JUGADOR"]) == jug_rtp_clean), None)
                        if datos_jug and safe_float(datos_jug.get("MIN", 0)) > 0:
                            sesiones_rehab.append({"fecha": s["fecha"], "datos": datos_jug})

                prog_rtp = calcular_progresion_rtp_manual(req_base, len(sesiones_rehab), rtp_manual)
                fase_actual = prog_rtp["fase_actual"]
                req_fases = prog_rtp["req_fases"]
                comp_fases = prog_rtp["comp_fases"]
                extra_sesiones_rtp = prog_rtp["extra_sesiones"]

                historial_progresion = []
                sesiones_vmax_fase34 = []
                avisos_sesiones_7d = []
                max_dolor_post_7d = 0.0
                hoy_dt_eval = date.today()
                inicio_7d_eval = max(fecha_lesion_dt, hoy_dt_eval - timedelta(days=6))

                def get_dolor_siguiente_dia(fecha_actual, nombre_jug):
                    f_dt = datetime.strptime(fecha_actual, "%Y-%m-%d")
                    jug_clean = limpiar_nombre(nombre_jug)
                    for s in sesiones_ordenadas:
                        s_dt = datetime.strptime(s["fecha"], "%Y-%m-%d")
                        if 1 <= (s_dt - f_dt).days <= 3 and s.get("datos_informe"):
                            for d in s["datos_informe"]:
                                if limpiar_nombre(d["JUGADOR"]) == jug_clean:
                                    dol = safe_float(d.get("W_Dolor", 0))
                                    if dol > 0 or safe_float(d.get("WELLNESS", 0)) > 0:
                                        return dol
                    return 0.0

                def _sum_carga_ventana(fecha_fin_dt, dias_atras_ini, dias_atras_fin):
                    ini_w = (fecha_fin_dt - timedelta(days=dias_atras_ini)).strftime("%Y-%m-%d")
                    fin_w = (fecha_fin_dt - timedelta(days=dias_atras_fin)).strftime("%Y-%m-%d")
                    return sum(val for f_c, val in cargas_diarias_jug.items() if ini_w <= f_c <= fin_w)

                # Simulación informativa de la fase cursada por cada sesión (SIN regresiones ni +1 automáticos)
                fase_sim = 0
                comp_sim = [0, 0, 0, 0]
                while fase_sim < 3 and comp_sim[fase_sim] >= req_fases[fase_sim]:
                    fase_sim += 1

                for ses in sesiones_rehab:
                    ses_dt = datetime.strptime(ses["fecha"], "%Y-%m-%d").date()
                    ewma_dia = obtener_ewma_fecha(ses["fecha"], df_master=df_master_rtp, sesiones=st.session_state.sesiones)
                    ewma_j_dia = next((v for k, v in ewma_dia.items() if limpiar_nombre(k) == jug_rtp_clean), {})
                    ratio_ac = safe_float(ewma_j_dia.get("RATIO A/C", 1.0))
                    carga_aguda_sesion = safe_float(ewma_j_dia.get("EWMA AGUDA", 0.0))
                    carga_cronica_sesion = safe_float(ewma_j_dia.get("EWMA CRÓNICA", 0.0))
                    ewma_ready_sesion = safe_bool(ewma_j_dia.get("EWMA_READY", False), False)

                    carga_7d_act = _sum_carga_ventana(ses_dt, 6, 0)
                    carga_7d_prev = _sum_carga_ventana(ses_dt, 13, 7)
                    dolor_post = get_dolor_siguiente_dia(ses["fecha"], jug_rtp)

                    eval_carga_rtp = evaluar_regresion_carga_rtp(
                        ratio_ac=ratio_ac,
                        carga_aguda=carga_aguda_sesion,
                        carga_cronica=carga_cronica_sesion,
                        ewma_ready=ewma_ready_sesion,
                        cronica_pre_lesion=cronica_pre_lesion,
                        carga_7d_actual=carga_7d_act,
                        carga_7d_prev=carga_7d_prev,
                    )

                    tiene_aviso_ses = bool(eval_carga_rtp["penalizado"])
                    motivos = [eval_carga_rtp["motivo"]] if eval_carga_rtp["motivo"] else []

                    if dolor_post >= 4:
                        tiene_aviso_ses = True
                        motivos.append(f"Dolor Post-Sesión ({dolor_post:.0f}/7)")
                        if ses_dt >= inicio_7d_eval and dolor_post > max_dolor_post_7d:
                            max_dolor_post_7d = dolor_post

                    if tiene_aviso_ses and ses_dt >= inicio_7d_eval:
                        avisos_sesiones_7d.append({
                            "fecha": ses["fecha"],
                            "motivos": list(motivos),
                            "dolor": dolor_post,
                            "ratio": ratio_ac,
                        })

                    # Registro de exposiciones a Alta Velocidad en Fase 3 y 4 (solo GPS real, sin anular por alertas)
                    v_sesion = safe_float(ses["datos"].get("VMAX", ses["datos"].get("V_Max", 0)))
                    es_virt_ses = safe_bool(ses["datos"].get("GPS_VIRTUAL", False), False)
                    if fase_sim >= 2 or fase_actual >= 2:
                        sesiones_vmax_fase34.append((ses_dt, es_virt_ses, v_sesion))

                    historial_progresion.append({
                        "Fecha": ses["fecha"],
                        "Fase Cursada": f"Fase {fase_sim + 1}",
                        "Vol. 7d": f"{carga_7d_act:.0f} UA",
                        "Crónica": f"{carga_cronica_sesion:.0f} UA",
                        "Ratio A/C": f"{ratio_ac:.2f}",
                        "Dolor D+1": f"{dolor_post:.0f}",
                        "V. Máx": f"{v_sesion:.1f} km/h",
                        "Estado": "Aviso detectado" if tiene_aviso_ses else "Completada",
                        "Motivo / Notas": " | ".join(motivos) if motivos else "-"
                    })

                    comp_sim[fase_sim] += 1
                    while fase_sim < 3 and comp_sim[fase_sim] >= req_fases[fase_sim]:
                        fase_sim += 1

                # 5. RENDERIZADO VISUAL DE FASES
                st.markdown("---")
                sub_ajuste = ""
                if rtp_manual.get("fase_manual") is not None:
                    sub_ajuste = " · Ajuste manual activo"
                st.markdown(f"#### :material/stairs: Estado de Progresión: **Fase {fase_actual + 1}**{sub_ajuste}")
                
                c_p1, c_p2, c_p3, c_p4 = st.columns(4)
                fases_ui = [
                    (c_p1, "1. Analítico", "30-40% vol. tiempo"),
                    (c_p2, "2. Espacios Reducidos", "50-75% vol. ACC/DCC"),
                    (c_p3, "3. Espacios Amplios", "80-90% vol. DIS/HSR"),
                    (c_p4, "4. Entreno Completo", "100% de la sesión")
                ]
                
                for idx, (col, titulo, desc) in enumerate(fases_ui):
                    req_txt = str(req_fases[idx]) if idx < 3 else "Libre"
                    comp_txt = str(comp_fases[idx])
                    extra_n = extra_sesiones_rtp.get(idx, 0)
                    extra_tag = f" (+{extra_n} manual)" if extra_n > 0 else ""
                    
                    if idx < fase_actual: 
                        bg, border = "#064e3b", "#10b981" # Completado
                        ico_st = material_icon("check_circle", size="1rem", color="#10b981", extra_style="margin-right: 4px;")
                        estado = f"{ico_st} COMPLETADO{esc_html(extra_tag)}"
                    elif idx == fase_actual: 
                        bg, border = "#111318", "#C5A059" # En curso
                        ico_st = material_icon("sync", size="1rem", color="#C5A059", extra_style="margin-right: 4px;")
                        estado = f"{ico_st} EN CURSO ({esc_html(comp_txt)}/{esc_html(req_txt)}){esc_html(extra_tag)}"
                    else: 
                        bg, border = "#0b0e14", "#1c1f26" # Pendiente
                        ico_st = material_icon("hourglass_empty", size="1rem", color="#94a3b8", extra_style="margin-right: 4px;")
                        estado = f"{ico_st} PENDIENTE (0/{esc_html(req_txt)}){esc_html(extra_tag)}"
                        
                    col.markdown(f"""
                    <div style="background-color: {bg}; border: 1px solid {border}; border-top: 4px solid {border}; padding: 10px; border-radius: 8px; height: 100%; box-shadow: 0 4px 6px rgba(0,0,0,0.2);">
                        <p style="color: #f8fafc; font-size: 0.85rem; font-weight: 800; margin: 0 0 5px 0; text-transform: uppercase;">{esc_html(titulo)}</p>
                        <p style="color: #94a3b8; font-size: 0.7rem; margin: 0 0 10px 0;">{esc_html(desc)}</p>
                        <div style="background-color: rgba(0,0,0,0.2); padding: 4px; border-radius: 4px; text-align: center; font-size: 0.75rem; font-weight: 800; color: {border};">{estado}</div>
                    </div>
                    """, unsafe_allow_html=True)

                if historial_progresion:
                    with st.expander(":material/search: Ver Historial de Sesiones de Readaptación"):
                        df_hist = pd.DataFrame(historial_progresion)
                        mostrar_tabla_moderna(
                            df_hist.style.hide(axis="index").map(
                                lambda x: "color: #f59e0b; font-weight: 700;" if "Aviso" in str(x) else "color: #10b981;",
                                subset=["Estado"],
                            )
                        )

                # --- CONTROL MANUAL DE FASE E HISTORIAL DE DECISIONES ---
                with st.expander(":material/tune: Ajuste manual de fase e historial de decisiones", expanded=False):
                    cj_f1, cj_f2, cj_f3 = st.columns([1.4, 1.1, 1.1])
                    with cj_f1:
                        opciones_fase_man = ["Fase 1 — Analítico", "Fase 2 — Espacios Reducidos", "Fase 3 — Espacios Amplios", "Fase 4 — Entreno Completo"]
                        fase_sel_man = st.selectbox(
                            "Fijar fase manualmente:",
                            options=range(4),
                            index=fase_actual,
                            format_func=lambda x: opciones_fase_man[x],
                            key=f"rtp_sel_fase_man_{jug_rtp_clean}",
                        )
                    with cj_f2:
                        st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
                        if st.button(":material/save: Aplicar fase", type="primary", use_container_width=True, key=f"rtp_btn_fijar_fase_{jug_rtp_clean}"):
                            aplicar_decision_rtp_manual(
                                st.session_state.lesiones[real_idx_rtp],
                                accion="ajustar_fase",
                                fase_actual=fase_actual,
                                sesiones_rehab_count=len(sesiones_rehab),
                                motivo=f"Ajuste manual directo a Fase {fase_sel_man + 1}",
                                fase_destino=fase_sel_man,
                            )
                            guardar_datos(modulo="lesiones")
                            st.success(f"Fase actualizada manualmente a Fase {fase_sel_man + 1}.")
                            st.rerun()
                    with cj_f3:
                        st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
                        if st.button(":material/restart_alt: Restablecer ajustes", type="secondary", use_container_width=True, key=f"rtp_btn_reset_man_{jug_rtp_clean}"):
                            aplicar_decision_rtp_manual(
                                st.session_state.lesiones[real_idx_rtp],
                                accion="restablecer",
                                fase_actual=fase_actual,
                                sesiones_rehab_count=len(sesiones_rehab),
                                motivo="Restablecimiento de ajustes manuales RTP",
                            )
                            guardar_datos(modulo="lesiones")
                            st.success("Ajustes manuales RTP restablecidos.")
                            st.rerun()

                    if rtp_manual.get("revisiones"):
                        etiquetas_accion = {
                            "consolidar": "+1 sesión de consolidación",
                            "retroceder": "Retroceso manual de fase",
                            "mantener": "Fase mantenida tras revisión",
                            "ajustar_fase": "Ajuste manual de fase",
                            "restablecer": "Ajustes restablecidos",
                        }
                        rows_rev = [
                            {
                                "Fecha": r.get("fecha", "-"),
                                "Decisión": etiquetas_accion.get(r.get("accion"), r.get("accion", "-")),
                                "Fase": f"Fase {r.get('fase', '-')}",
                                "Motivo": r.get("motivo", "-") or "-",
                            }
                            for r in reversed(rtp_manual["revisiones"])
                        ]
                        mostrar_tabla_moderna(pd.DataFrame(rows_rev).style.hide(axis="index"))
                    else:
                        st.caption("Aún no se han registrado decisiones manuales del entrenador en esta lesión.")

                st.markdown("---")
                
                # 6. EVALUACIÓN INDEPENDIENTE DE CRITERIOS DE ALTA COMPETITIVA (RTP)
                st.markdown("#### :material/verified: Criterios de Alta Competitiva (RTP)")
                st.caption("Cada criterio se evalúa de forma independiente: un pico de dolor o de Ratio A/C alerta únicamente su propio indicador sin reiniciar el resto.")
                
                hoy_dt_rtp = date.today()
                hoy_str = hoy_dt_rtp.strftime("%Y-%m-%d")
                
                # --- Demandas en 90min de Partido del Jugador (Con Fallback Posicional) ---
                gps_90 = {"DIS_pm": 0, "HSR_pm": 0, "SPR_pm": 0, "ACC_pm": 0, "DCC_pm": 0}
                usa_fallback = False
                
                if partidos_jug:
                    df_p = pd.DataFrame(partidos_jug)
                    gps_90 = (df_p.mean() * 90).to_dict()
                elif partidos_posicion:
                    df_p_pos = pd.DataFrame(partidos_posicion)
                    gps_90 = (df_p_pos.mean() * 90).to_dict()
                    usa_fallback = True
                    if vmax_hist == 0: vmax_hist = vmax_posicion 
                else:
                    gps_90 = {"DIS_pm": 9, "HSR_pm": 400, "SPR_pm": 10, "ACC_pm": 20, "DCC_pm": 20}
                    usa_fallback = True

                # --- Ventanas recientes actuales (sin reinicios automáticos por otros criterios) ---
                sesiones_post_lesion = [
                    s for s in sesiones_ordenadas 
                    if str(fecha_lesion_dt) <= s["fecha"] <= hoy_str 
                    and s.get("tipo") == "Entrenamiento" and s.get("informe_generado")
                ]

                inicio_7d = max(fecha_lesion_dt, hoy_dt_rtp - timedelta(days=6))
                inicio_14d = max(fecha_lesion_dt, hoy_dt_rtp - timedelta(days=13))
                ses_7d = [s for s in sesiones_post_lesion if str(inicio_7d) <= s["fecha"] <= hoy_str]
                ses_14d = [s for s in sesiones_post_lesion if str(inicio_14d) <= s["fecha"] <= hoy_str]

                # Criterios 1 y 2 en la ventana actual de los últimos 7 días
                df_eq_7d = []
                min_j_7d = 0.0
                gps_j_7d = {"DIS": 0.0, "HSR": 0.0, "SPR": 0.0, "ACC": 0.0, "DCC": 0.0}

                for s in ses_7d:
                    disp = {limpiar_nombre(k): v for k, v in s.get("disponibilidad", {}).items()}
                    for d in s.get("datos_informe", []):
                        j_n = limpiar_nombre(d["JUGADOR"])
                        if j_n != jug_rtp_clean and disp.get(j_n) in ["Disponible", "Titular", "Suplente", "Recuperación Post-Partido"]:
                            df_eq_7d.append({"FECHA": s["fecha"], "MIN": safe_float(d.get("MIN", 0))})

                    d_jug = next((d for d in s.get("datos_informe", []) if limpiar_nombre(d["JUGADOR"]) == jug_rtp_clean), None)
                    if d_jug:
                        min_j_7d += safe_float(d_jug.get("MIN", 0))
                        gps_j_7d["DIS"] += safe_float(d_jug.get("DIS", 0))
                        gps_j_7d["HSR"] += safe_float(d_jug.get("DIS AI", d_jug.get("HID >21", 0)))
                        gps_j_7d["SPR"] += safe_float(d_jug.get("Nº SPR", d_jug.get("SPR >24", 0)))
                        gps_j_7d["ACC"] += safe_float(d_jug.get("ACC", d_jug.get("ACC >3", 0)))
                        gps_j_7d["DCC"] += safe_float(d_jug.get("DCC", d_jug.get("DCC >3", 0)))

                avg_eq_7d = pd.DataFrame(df_eq_7d).groupby("FECHA")["MIN"].mean().sum() if df_eq_7d else 0.0
                fallos_7d = [m_k for m_k in ["DIS", "HSR", "SPR", "ACC", "DCC"] if gps_j_7d[m_k] < gps_90.get(f"{m_k}_pm", 0)]

                # Criterio 3: VMax >= 90% en ventana reciente de 14 días (solo GPS real)
                vmax_reciente_14d = 0.0
                for s in ses_14d:
                    d_jug = next((d for d in s.get("datos_informe", []) if limpiar_nombre(d["JUGADOR"]) == jug_rtp_clean), None)
                    if d_jug and not safe_bool(d_jug.get("GPS_VIRTUAL", False), False):
                        v = safe_float(d_jug.get("VMAX", d_jug.get("V_Max", 0)))
                        if v > vmax_reciente_14d:
                            vmax_reciente_14d = v

                # Dolor y Fatiga en la ventana actual de los últimos 7 días
                dolores, fatigas = [], []
                for s in ses_7d:
                    d_jug = next((d for d in s.get("datos_informe", []) if limpiar_nombre(d["JUGADOR"]) == jug_rtp_clean), None)
                    if d_jug:
                        dol = safe_float(d_jug.get("W_Dolor", 0))
                        fat = safe_float(d_jug.get("W_Fatiga", 0))
                        if dol > 0: dolores.append(dol)
                        if fat > 0: fatigas.append(fat)

                # EWMA actual del equipo y del jugador (ACWR independiente + Tolerancia Crónica)
                ewma_hoy_eq = obtener_ewma_fecha(hoy_str, df_master=df_master_rtp, sesiones=st.session_state.sesiones)
                ewma_c_vals = [
                    safe_float(v.get("EWMA CRÓNICA", 0.0))
                    for k, v in ewma_hoy_eq.items()
                    if limpiar_nombre(k) != jug_rtp_clean and safe_float(v.get("EWMA CRÓNICA", 0.0)) > 0
                ]
                avg_ewma_c_eq = float(np.mean(ewma_c_vals)) if ewma_c_vals else 1.0
                ewma_jug = next(
                    (v for k, v in ewma_hoy_eq.items() if limpiar_nombre(k) == jug_rtp_clean),
                    {"EWMA AGUDA": 0.0, "EWMA CRÓNICA": 0.0, "RATIO A/C": 1.0, "EWMA_READY": False},
                )
                if cronica_pre_lesion == 0:
                    cronica_pre_lesion = avg_ewma_c_eq if avg_ewma_c_eq > 1 else 0.0

                eval_acwr_actual = evaluar_regresion_carga_rtp(
                    ratio_ac=safe_float(ewma_jug.get("RATIO A/C", 1.0)),
                    carga_aguda=safe_float(ewma_jug.get("EWMA AGUDA", 0.0)),
                    carga_cronica=safe_float(ewma_jug.get("EWMA CRÓNICA", 0.0)),
                    ewma_ready=safe_bool(ewma_jug.get("EWMA_READY", False), False),
                    cronica_pre_lesion=cronica_pre_lesion,
                    carga_7d_actual=_sum_carga_ventana(hoy_dt_rtp, 6, 0),
                    carga_7d_prev=_sum_carga_ventana(hoy_dt_rtp, 13, 7),
                )

                # Exposiciones VMax (>90%) en Fase 3/4 (últimos 21d, GPS real, independientes de dolor/ACWR)
                exposiciones_vmax = sum(
                    1
                    for dt_s, virt_s, v_s in sesiones_vmax_fase34
                    if (not virt_s)
                    and vmax_hist > 0
                    and v_s >= (vmax_hist * 0.90)
                    and (hoy_dt_rtp - dt_s).days <= 20
                )
                req_exposiciones = 2 if dias_rtp > 7 else 1

                eval_rtp = evaluar_criterios_independientes_rtp(
                    avg_eq_7d=avg_eq_7d,
                    min_j_7d=min_j_7d,
                    fallos_demanda=fallos_7d,
                    vmax_hist=vmax_hist,
                    vmax_reciente_14d=vmax_reciente_14d,
                    dolores_7d=dolores,
                    fatigas_7d=fatigas,
                    max_dolor_post_7d=max_dolor_post_7d,
                    eval_acwr_actual=eval_acwr_actual,
                    ratio_ac_actual=safe_float(ewma_jug.get("RATIO A/C", 1.0)),
                    ewma_cronica_actual=safe_float(ewma_jug.get("EWMA CRÓNICA", 0.0)),
                    cronica_pre_lesion=cronica_pre_lesion,
                    exposiciones_vmax=exposiciones_vmax,
                    req_exposiciones=req_exposiciones,
                )

                # --- AVISO AL ENTRENADOR + DECISIÓN MANUAL (SIN REGRESIÓN AUTOMÁTICA) ---
                avisos_ui = list(eval_rtp["avisos_entrenador"])
                if not avisos_ui and avisos_sesiones_7d:
                    ult_av = avisos_sesiones_7d[-1]
                    avisos_ui.append({
                        "tipo": "sesion",
                        "desc": f"Aviso en sesión RTP del {ult_av['fecha']}",
                        "metric": " | ".join(ult_av["motivos"]),
                        "lvl": "amarillo",
                    })

                if avisos_ui:
                    alerta_ref = f"{hoy_str}|" + "|".join(f"{a['tipo']}:{a['metric']}" for a in avisos_ui)
                    motivo_resumen = " ; ".join(f"{a['desc']} ({a['metric']})" for a in avisos_ui)
                    nivel_al = "rojo" if any(a.get("lvl") == "rojo" for a in avisos_ui) else "amarillo"
                    render_alert_card(
                        jugador=f"Aviso RTP · {jug_rtp}",
                        nivel=nivel_al,
                        alertas=avisos_ui,
                        meta_txt="Decisión manual",
                    )
                    st.caption("No se ha aplicado ninguna regresión ni sesión adicional automática. El resto de criterios RTP conservan su estado.")
                    if rtp_manual.get("ultima_revision_ref") == alerta_ref:
                        st.info(":material/check_circle: Este aviso ya fue revisado por el entrenador.")

                    cd1, cd2, cd3 = st.columns(3)
                    with cd1:
                        if st.button(":material/add_circle: Añadir sesión de consolidación", type="secondary", use_container_width=True, key=f"rtp_dec_cons_{jug_rtp_clean}"):
                            aplicar_decision_rtp_manual(
                                st.session_state.lesiones[real_idx_rtp],
                                accion="consolidar",
                                fase_actual=fase_actual,
                                sesiones_rehab_count=len(sesiones_rehab),
                                alerta_ref=alerta_ref,
                                motivo=motivo_resumen,
                            )
                            guardar_datos(modulo="lesiones")
                            st.success(f"Se añadió +1 sesión de consolidación manual en Fase {fase_actual + 1}.")
                            st.rerun()
                    with cd2:
                        if st.button(":material/undo: Retroceder fase", type="secondary", disabled=(fase_actual == 0), use_container_width=True, key=f"rtp_dec_back_{jug_rtp_clean}"):
                            aplicar_decision_rtp_manual(
                                st.session_state.lesiones[real_idx_rtp],
                                accion="retroceder",
                                fase_actual=fase_actual,
                                sesiones_rehab_count=len(sesiones_rehab),
                                alerta_ref=alerta_ref,
                                motivo=motivo_resumen,
                            )
                            guardar_datos(modulo="lesiones")
                            st.success(f"Fase retrocedida manualmente a Fase {max(fase_actual, 1)}.")
                            st.rerun()
                    with cd3:
                        if st.button(":material/check_circle: Mantener fase actual", type="primary", use_container_width=True, key=f"rtp_dec_keep_{jug_rtp_clean}"):
                            aplicar_decision_rtp_manual(
                                st.session_state.lesiones[real_idx_rtp],
                                accion="mantener",
                                fase_actual=fase_actual,
                                sesiones_rehab_count=len(sesiones_rehab),
                                alerta_ref=alerta_ref,
                                motivo=motivo_resumen,
                            )
                            guardar_datos(modulo="lesiones")
                            st.success(f"Revisión confirmada: se mantiene Fase {fase_actual + 1} sin regresión.")
                            st.rerun()

                # --- RENDERIZADO DE LOS CRITERIOS INDEPENDIENTES ---
                def render_criterio(cumple, titulo, detalle):
                    icon = "check_circle" if cumple else "cancel"
                    color = "#10b981" if cumple else "#ef4444"
                    bg = "rgba(16, 185, 129, 0.1)" if cumple else "rgba(239, 68, 68, 0.1)"
                    ico_crit = material_icon(icon, size="1.5rem", color=color, extra_style="margin-right: 12px;")
                    st.markdown(f"""
                    <div style="background-color: {bg}; border-left: 4px solid {color}; padding: 12px; margin-bottom: 8px; border-radius: 6px; display: flex; align-items: center;">
                        {ico_crit}
                        <div>
                            <strong style="color: #f8fafc; font-size: 0.9rem; display: block;">{esc_html(titulo)}</strong>
                            <span style="color: #94a3b8; font-size: 0.8rem;">{esc_html(detalle)}</span>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                crit_1_detalle = (
                    f"Últimos 7d: {min_j_7d:.0f}' completados vs {avg_eq_7d * 0.85:.0f}' req. (Media Equipo {avg_eq_7d:.0f}')"
                    if eval_rtp["crit_microciclo"]
                    else f"Últimos 7d: {min_j_7d:.0f}' vs {avg_eq_7d * 0.85:.0f}' requeridos (Media Equipo {avg_eq_7d:.0f}')"
                )
                fallos_txt = (
                    f"Pendiente en últimos 7d: {', '.join(fallos_7d)}"
                    if not eval_rtp["crit_demandas_90"]
                    else "Todas las métricas superadas en últimos 7d."
                )
                det_c2 = (
                    f"Volumen 7d >= 90' (Ref. Posición: {pos_esp_rtp}). {fallos_txt}"
                    if usa_fallback
                    else f"Volumen 7d >= a 90' de partido propio. {fallos_txt}"
                )
                det_vmax = f"Últimos 14d (GPS real): {vmax_reciente_14d:.1f} km/h vs {vmax_hist * 0.90:.1f} km/h req. (Hist: {vmax_hist:.1f} km/h)"
                det_c4 = (
                    f"Últimos 7d -> Media Dolor: {eval_rtp['avg_dolor']:.1f} (últ: {eval_rtp['ult_dolor']:.0f}) | Media Fatiga: {eval_rtp['avg_fatiga']:.1f} (últ: {eval_rtp['ult_fatiga']:.0f})"
                    if eval_rtp["has_dolor_fatiga"]
                    else "Sin registros recientes de Dolor/Fatiga en los últimos 7d"
                )
                if max_dolor_post_7d >= 4.0:
                    det_c4 += f" | Dolor D+1 máx: {max_dolor_post_7d:.0f}/7"

                c_auto1, c_auto2 = st.columns(2)
                with c_auto1:
                    render_criterio(eval_rtp["crit_microciclo"], "Microciclo Completo (>85% Minutos)", crit_1_detalle)
                    render_criterio(eval_rtp["crit_vmax"], "Velocidad Máxima Recuperada (>90%)", det_vmax)
                    render_criterio(eval_rtp["crit_cronica"], "Tolerancia Crónica Individual (>90% Pre-Lesión)", f"Crónica Actual: {safe_float(ewma_jug.get('EWMA CRÓNICA', 0.0)):.0f} UA | Crónica Pre-lesión: {cronica_pre_lesion:.0f} UA")
                    render_criterio(eval_rtp["crit_exposiciones"], "Exposiciones Vmax (>90%) en Fase 3/4", f"Conseguidas {exposiciones_vmax} de {req_exposiciones} requeridas (últimos 21d, GPS real).")
                
                with c_auto2:
                    render_criterio(eval_rtp["crit_demandas_90"], "Demandas de Partido Alcanzadas", det_c2)
                    render_criterio(eval_rtp["crit_dolor_fatiga"], "Control del Dolor y Fatiga (< 4/7)", det_c4)
                    render_criterio(eval_rtp["crit_acwr"], "Control de Ratio A/C y Sobrecarga", eval_rtp["det_acwr"])

                st.markdown("---")
                
                # 7. EVALUACIÓN MANUAL (TESTS ESPECÍFICOS)
                st.markdown("#### :material/psychology: Criterios Médicos y Neuromusculares (Inputs)")
                c_man1, c_man2 = st.columns(2)
                
                with c_man1:
                    with st.container(border=True):
                        st.markdown("**Cuestionario I-PRRS (Confianza RTP)**")
                        st.caption("Puntuación de 0 a 60. El estándar de élite exige superar los 50 puntos (aprox. 8.3/10) para asegurar la ausencia de kinesiofobia.")
                        punt_cuest = st.number_input("Puntuación (sobre 60):", min_value=0, max_value=60, value=0)
                        if punt_cuest >= 50:
                            st.success(f":material/check_circle: Apto ({punt_cuest}/60)")
                        elif punt_cuest > 0:
                            st.error(f":material/cancel: No Apto ({punt_cuest}/60) - Requiere consolidación psicológica")
                            
                with c_man2:
                    with st.container(border=True):
                        st.markdown("**Test CMJ en Fatiga (Simetría)**")
                        
                        vals_jug = [v for v in st.session_state.get('val_rom', []) if limpiar_nombre(v.get('jugador')) == limpiar_nombre(jug_rtp)]
                        cmj_base_d, cmj_base_i = 0, 0
                        asim_base = 0
                        if vals_jug:
                            v_latest = sorted(vals_jug, key=lambda x: x.get('fecha', ''))[-1]
                            cmj_base_d = safe_float(v_latest.get('cmj_uni_d', 0))
                            cmj_base_i = safe_float(v_latest.get('cmj_uni_i', 0))
                            if max(cmj_base_d, cmj_base_i) > 0:
                                asim_base = (min(cmj_base_d, cmj_base_i) / max(cmj_base_d, cmj_base_i)) * 100
                                
                        st.caption(f"Baseline Previo: DER {cmj_base_d:.1f}cm | IZQ {cmj_base_i:.1f}cm (LSI: {asim_base:.1f}%)")
                        
                        cj1, cj2 = st.columns(2)
                        cmj_d_act = cj1.number_input("CMJ Der. Actual (cm):", min_value=0.0, step=0.5)
                        cmj_i_act = cj2.number_input("CMJ Izq. Actual (cm):", min_value=0.0, step=0.5)
                        
                        if cmj_d_act > 0 and cmj_i_act > 0:
                            lsi_act = (min(cmj_d_act, cmj_i_act) / max(cmj_d_act, cmj_i_act)) * 100
                            pct_base_d = (cmj_d_act / cmj_base_d * 100) if cmj_base_d > 0 else 100
                            pct_base_i = (cmj_i_act / cmj_base_i * 100) if cmj_base_i > 0 else 100
                            
                            crit_lsi = lsi_act >= 90
                            crit_recup = pct_base_d >= 90 and pct_base_i >= 90
                            
                            if crit_lsi and crit_recup:
                                st.success(f":material/check_circle: Apto. LSI: {lsi_act:.1f}% | Recup. Fuerza: {min(pct_base_d, pct_base_i):.1f}%")
                            else:
                                st.error(f":material/cancel: Falla criterio. LSI: {lsi_act:.1f}% | Recup. Fuerza: {min(pct_base_d, pct_base_i):.1f}%")
