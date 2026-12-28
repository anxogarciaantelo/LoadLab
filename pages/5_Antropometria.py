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
    calcular_composicion_antropometria_df,
    calcular_cruce_antropometria_vmax,
    construir_resumen_valoraciones_antro,
    construir_tarjetas_jugador_antro,
    limpiar_nombre,
    safe_float,
)
from utils.math_helpers import emparejar_nombre, esc_html, leer_archivo_tabular, render_kpi_elite
from utils.pdf_generator import generar_pdf_antropometria_jugador
from utils.ui_components import material_icon, render_antro_card, render_empty_state, render_section_header
from database.db_manager import guardar_datos, resolver_url_media

# --- COMPROBACIÓN DE SEGURIDAD Y SESIÓN ---
verificar_acceso_pagina()

st.subheader(":material/scale: Antropometría y Composición Corporal")

tab_antro_res, tab_antro_jug, tab_antro_up, tab_antro_edit = st.tabs([
    ":material/analytics: Resumen Analítico", 
    ":material/accessibility_new: Jugadores", 
    ":material/upload_file: Cargar Datos", 
    ":material/edit_document: Editar Registros"
])

antro_data = st.session_state.get("antropometria", [])

def _calcular_composicion_faulkner(df):
    """Calcula sumatorio de 4 pliegues, % graso Faulkner (1968: 0.153) y masa magra dejando NaN si no hay pliegues."""
    return calcular_composicion_antropometria_df(df)

def _fmt_val(val, suf="", dec=1):
    """Formatea un valor numérico opcional evitando mostrar 'nan' o valores ficticios."""
    if val is None or pd.isna(val):
        return "-"
    return f"{float(val):.{dec}f}{suf}"

def _fmt_delta(val, suf="", dec=1, invertir_color=False):
    """Devuelve (texto_delta, color_hex) para tarjetas de Antropometría."""
    if val is None or pd.isna(val):
        return "", "#94a3b8"
    v = float(val)
    if abs(v) < 0.05:
        return f"={0.0:.{dec}f}{suf}", "#94a3b8"
    if v < 0:
        col = "#10b981" if invertir_color else "#38bdf8"
    else:
        col = "#f59e0b" if invertir_color else "#38bdf8"
    return f"{v:+.{dec}f}{suf} vs ant.", col

def _avatar_html_jugador(jug_dict, size_px=38, border_col="#C5A059"):
    """Resuelve URL firmada de foto de jugador con fallback SVG seguro (sin emojis)."""
    ico_person = material_icon("person", size=f"{int(size_px * 0.58)}px", color="#94a3b8")
    fallback = (
        f'<div style="width:{size_px}px; height:{size_px}px; border-radius:50%; '
        f'border:2px solid {border_col}; background:#0b0e14; flex-shrink:0; '
        f'display:flex; align-items:center; justify-content:center;">{ico_person}</div>'
    )
    if jug_dict and jug_dict.get("foto"):
        try:
            img_src = resolver_url_media(jug_dict["foto"])
            if img_src:
                return (
                    f'<img src="{esc_html(img_src)}" style="width:{size_px}px; height:{size_px}px; '
                    f'border-radius:50%; object-fit:cover; border:2px solid {border_col}; flex-shrink:0;">'
                )
        except Exception:
            return fallback
    return fallback

def _rango_y_dinamico(serie, margen_min=2.0, margen_pct=0.20, piso=0.0):
    """Calcula un rango de eje Y dinamico con margen de respiro sin recortar valores."""
    vals = pd.to_numeric(serie, errors='coerce').dropna()
    if vals.empty:
        return None
    vmin, vmax = float(vals.min()), float(vals.max())
    pad = max((vmax - vmin) * margen_pct, margen_min)
    return [round(max(piso, vmin - pad), 2), round(vmax + pad, 2)]

def _agregar_anio_mes(df):
    """Anade fecha_dt y columna cronologica YYYY-MM (Anio_Mes) sin mezclar temporadas."""
    df_out = df.copy()
    df_out['fecha_dt'] = pd.to_datetime(df_out['fecha'], errors='coerce')
    df_out['Anio_Mes'] = df_out['fecha_dt'].dt.strftime('%Y-%m')
    orden_am = sorted(df_out['Anio_Mes'].dropna().unique().tolist())
    return df_out, orden_am

# --- HELPER VISUAL: TARJETA DOBLE DE PERÍMETROS CON ASIMETRÍA ---
def render_kpi_perimetro_doble(titulo, val_d, val_i):
    if val_d is None or val_i is None or pd.isna(val_d) or pd.isna(val_i) or val_d <= 0 or val_i <= 0:
        d_str, i_str, asi_str = "-", "-", "-"
        color_asi = "#64748b"
    else:
        d_str, i_str = f"{val_d:.1f}", f"{val_i:.1f}"
        dif = val_d - val_i
        pct = (abs(dif) / max(val_d, val_i)) * 100
        asi_str = f"{dif:+.1f} cm ({pct:.1f}%)"
        color_asi = "#ef4444" if pct > 5 else ("#f59e0b" if pct > 2 else "#10b981")
    
    html = f"""
    <div style="background: #111318; border: 1px solid #1c1f26; border-top: 3px solid #8b5cf6; padding: 10px 6px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.15); display: flex; flex-direction: column; justify-content: space-between; height: 100%;">
        <p style="color: #f8fafc; font-size: 0.75rem; font-weight: 800; margin: 0 0 8px 0; text-transform: uppercase; letter-spacing: 0.5px; line-height: 1.1; text-align: left;">{esc_html(titulo)}</p>
        <div style='display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; padding: 0 5px;'>
            <div style='text-align: center;'><span style='font-size: 0.65rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;'>Der</span><br><span style='font-size: 1.15rem; font-weight: 800; color: #f8fafc;'>{d_str}</span></div>
            <div style='width: 1px; height: 20px; background-color: #1c1f26;'></div>
            <div style='text-align: center;'><span style='font-size: 0.65rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;'>Izq</span><br><span style='font-size: 1.15rem; font-weight: 800; color: #f8fafc;'>{i_str}</span></div>
        </div>
        <div style='border-top: 1px solid #1c1f26; padding-top: 4px; text-align: center;'>
            <span style='font-size: 0.6rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;'>Asimetría: </span>
            <span style='font-size: 0.7rem; color: {color_asi}; font-weight: 800;'>{asi_str}</span>
        </div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)
with tab_antro_res:
    if not antro_data:
        st.info("Aún no hay datos antropométricos registrados. Sube tu Excel en la pestaña 'Cargar Datos'.")
    else:
        df_antro = st.session_state.df_antropometria.copy()
        df_antro, orden_am = _agregar_anio_mes(df_antro)
        df_antro = _calcular_composicion_faulkner(df_antro)

        dict_pos = {limpiar_nombre(j['JUGADOR']): j['POS'] for j in st.session_state.plantilla}
        df_antro['POS'] = df_antro['jugador'].map(lambda x: dict_pos.get(limpiar_nombre(x), "N/A"))
        dict_altura = {limpiar_nombre(p['JUGADOR']): safe_float(p.get('altura', 175)) for p in st.session_state.plantilla}

        if "antro_val_detalle_fecha" not in st.session_state:
            st.session_state["antro_val_detalle_fecha"] = None

        fechas_disponibles = set(df_antro['fecha'].astype(str).str.slice(0, 10).dropna().tolist())
        if st.session_state["antro_val_detalle_fecha"] not in fechas_disponibles:
            st.session_state["antro_val_detalle_fecha"] = None

        def _render_detalle_valoracion(df_in, titulo_bloque, key_prefix="det"):
            df_clean = df_in.replace({'Per_Pecho': 0, 'Per_Cintura': 0, 'Per_Cadera': 0, 'Per_Muslo_D': 0, 'Per_Muslo_I': 0, 'Per_Pierna_D': 0, 'Per_Pierna_I': 0, 'Per_Biceps_D': 0, 'Per_Biceps_I': 0}, np.nan)
            kpi_peso = df_clean['Peso'].mean()
            kpi_grasa = df_clean['% Graso'].mean()
            kpi_magro = df_clean['Kg Magros'].mean()
            kpi_pliegues = df_clean['Suma_Pliegues'].mean()

            prom_pecho = df_clean['Per_Pecho'].mean()
            prom_cintura = df_clean['Per_Cintura'].mean()
            prom_cadera = df_clean['Per_Cadera'].mean()
            prom_muslo_d = df_clean['Per_Muslo_D'].mean()
            prom_muslo_i = df_clean['Per_Muslo_I'].mean()
            prom_pierna_d = df_clean['Per_Pierna_D'].mean()
            prom_pierna_i = df_clean['Per_Pierna_I'].mean()
            prom_biceps_d = df_clean['Per_Biceps_D'].mean()
            prom_biceps_i = df_clean['Per_Biceps_I'].mean()

            st.markdown(f"#### :material/track_changes: {titulo_bloque}")
            k1, k2, k3, k4 = st.columns(4)
            with k1: render_kpi_elite("Peso Medio", f"{kpi_peso:.1f} kg" if pd.notna(kpi_peso) else "-", color_borde="#00b4d8")
            with k2: render_kpi_elite("∑ 4 Pliegues (Principal)", f"{kpi_pliegues:.1f} mm" if pd.notna(kpi_pliegues) else "-", color_borde="#f59e0b")
            with k3: render_kpi_elite("Masa Magra", f"{kpi_magro:.1f} kg" if pd.notna(kpi_magro) else "-", color_borde="#10b981")
            with k4: render_kpi_elite("% Graso (Ref. Faulkner)", f"{kpi_grasa:.2f} %" if pd.notna(kpi_grasa) else "-", color_borde="#ff4b4b")
            st.caption("Indicador directo principal: Sumatorio de 4 pliegues (mm). El % Graso (Faulkner 1968: 0.153 × Σ4 + 5.783) se muestra como referencia secundaria. Los pesajes sin pliegues (Σ = 0) no imputan grasa ni masa magra.")

            st.markdown("<br>", unsafe_allow_html=True)
            p1, p2, p3, p4, p5, p6 = st.columns(6)
            with p1: render_kpi_elite("Pecho", f"{prom_pecho:.1f} cm" if pd.notna(prom_pecho) else "-", color_borde="#C5A059")
            with p2: render_kpi_elite("Cintura", f"{prom_cintura:.1f} cm" if pd.notna(prom_cintura) else "-", color_borde="#C5A059")
            with p3: render_kpi_elite("Cadera", f"{prom_cadera:.1f} cm" if pd.notna(prom_cadera) else "-", color_borde="#C5A059")
            with p4: render_kpi_perimetro_doble("Muslo", prom_muslo_d, prom_muslo_i)
            with p5: render_kpi_perimetro_doble("Pierna", prom_pierna_d, prom_pierna_i)
            with p6: render_kpi_perimetro_doble("Bíceps", prom_biceps_d, prom_biceps_i)

            st.markdown("---")
            st.markdown("#### :material/track_changes: Cuadrante de Composición Corporal (FFMI vs % Graso)")
            st.caption("Relación entre % Graso (ref. Faulkner) y el Índice de Masa Libre de Grasa (FFMI). La banda verde (7.5–10.0% grasa | 20.0–23.0 FFMI) es una referencia orientativa para jugadores de campo senior; varía en porteros y categorías formativas.")

            df_latest = df_clean.groupby(['jugador', 'POS'])[['Peso', '% Graso', 'Kg Magros']].mean().reset_index()

            def _calc_ffmi_row(row):
                altura_cm = dict_altura.get(limpiar_nombre(row['jugador']), 175)
                altura_m = altura_cm / 100.0
                if altura_m > 0 and pd.notna(row['Kg Magros']) and row['Kg Magros'] > 0:
                    return row['Kg Magros'] / (altura_m ** 2)
                return np.nan

            df_latest['FFMI'] = df_latest.apply(_calc_ffmi_row, axis=1)
            df_latest_valid = df_latest[df_latest['FFMI'].notna() & df_latest['% Graso'].notna() & (df_latest['FFMI'] > 0)].copy()

            if not df_latest_valid.empty:
                media_grasa = df_latest_valid['% Graso'].mean()
                media_ffmi = df_latest_valid['FFMI'].mean()

                fig_quad = px.scatter(
                    df_latest_valid,
                    x='% Graso',
                    y='FFMI',
                    color='POS',
                    hover_name='jugador',
                    text='jugador',
                    color_discrete_map={"POR": "gray", "DEF": "#00b4d8", "MED": "#28a745", "ATA": "#ff4b4b"}
                )
                fig_quad.update_traces(
                    textposition='top center',
                    marker=dict(size=12, opacity=0.8, line=dict(width=1, color='DarkSlateGrey'))
                )
                fig_quad.add_shape(
                    type="rect", x0=7.5, x1=10.0, y0=20.0, y1=23.0,
                    fillcolor="green", opacity=0.15, line_width=2, line_color="green", layer="below"
                )
                fig_quad.add_annotation(
                    x=8.75, y=23.3, text="BANDA ORIENTATIVA", showarrow=False,
                    font=dict(color="green", size=11, weight="bold")
                )
                fig_quad.add_vline(x=media_grasa, line_dash="dot", line_color="gray", opacity=0.7)
                fig_quad.add_hline(y=media_ffmi, line_dash="dot", line_color="gray", opacity=0.7)
                fig_quad.update_layout(
                    xaxis_title="% Grasa (Ref. Faulkner)",
                    yaxis_title="FFMI (Índice de Masa Magra)",
                    height=500,
                    margin=dict(l=20, r=20, t=40, b=20),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)"
                )
                fig_quad.add_annotation(x=0.02, y=0.98, xref="paper", yref="paper", text="↑ Musculados / Finos ↓", showarrow=False, font=dict(color="gray", size=10), opacity=0.6)
                fig_quad.add_annotation(x=0.98, y=0.98, xref="paper", yref="paper", text="↑ Musculados / Pesados ↑", showarrow=False, font=dict(color="gray", size=10), opacity=0.6)
                fig_quad.add_annotation(x=0.02, y=0.02, xref="paper", yref="paper", text="↓ Ligeros / Finos ↓", showarrow=False, font=dict(color="gray", size=10), opacity=0.6)
                fig_quad.add_annotation(x=0.98, y=0.02, xref="paper", yref="paper", text="↓ Ligeros / Pesados ↑", showarrow=False, font=dict(color="gray", size=10), opacity=0.6)
                st.plotly_chart(fig_quad, use_container_width=True, key=f"antro_quadrant_{key_prefix}")
            else:
                st.info("No hay suficientes datos válidos con pliegues y altura en la plantilla para generar el cuadrante.")

        fecha_detalle_sel = st.session_state["antro_val_detalle_fecha"]

        if fecha_detalle_sel is not None:
            c_back_v, c_tit_v = st.columns([1.3, 4.7])
            with c_back_v:
                if st.button(":material/arrow_back: Volver a valoraciones", type="secondary", use_container_width=True, key="btn_back_antro_vals"):
                    st.session_state["antro_val_detalle_fecha"] = None
                    st.rerun()
            with c_tit_v:
                render_section_header(
                    f"Valoración del {fecha_detalle_sel}",
                    icono="analytics",
                    subtitulo="Vista analítica completa de la jornada",
                    compact=True,
                )

            df_det = df_antro[df_antro['fecha'].astype(str).str.slice(0, 10) == fecha_detalle_sel].copy()
            pos_opts_det = ["TODOS", "POR", "DEF", "MED", "ATA"]
            pos_det = st.selectbox("Filtrar por demarcación:", pos_opts_det, key=f"ant_det_pos_{fecha_detalle_sel}")
            if pos_det != "TODOS":
                df_det = df_det[df_det['POS'] == pos_det]

            if df_det.empty:
                st.warning("No hay jugadores evaluados para esa demarcación en esta fecha.")
            else:
                _render_detalle_valoracion(df_det, f"Promedios de la Jornada ({fecha_detalle_sel})", key_prefix=fecha_detalle_sel)
                st.markdown("---")
                st.markdown("#### :material/list_alt: Jugadores Evaluados en esta Jornada")
                cols_j_det = [
                    'jugador', 'POS', 'Peso', 'Suma_Pliegues', '% Graso', 'Kg Magros',
                    'Asimetría Muslo', 'Asimetría Pierna', 'Asimetría Bíceps'
                ]
                df_j_det_show = df_det[[c for c in cols_j_det if c in df_det.columns]].sort_values('jugador').rename(columns={
                    'jugador': 'Jugador',
                    'POS': 'POS',
                    'Suma_Pliegues': '∑ 4 Pliegues (mm)',
                    '% Graso': '% Graso (Faulk.)',
                    'Kg Magros': 'Masa Magra (kg)',
                })
                fmt_det = {
                    'Peso': lambda v: _fmt_val(v, " kg", 1),
                    '∑ 4 Pliegues (mm)': lambda v: _fmt_val(v, " mm", 1),
                    '% Graso (Faulk.)': lambda v: _fmt_val(v, "%", 2),
                    'Masa Magra (kg)': lambda v: _fmt_val(v, " kg", 1),
                    'Asimetría Muslo': lambda v: _fmt_val(v, "%", 1),
                    'Asimetría Pierna': lambda v: _fmt_val(v, "%", 1),
                    'Asimetría Bíceps': lambda v: _fmt_val(v, "%", 1),
                }
                estilo_det = (
                    df_j_det_show.style.hide(axis="index")
                    .format(escape="html")
                    .format({k: f for k, f in fmt_det.items() if k in df_j_det_show.columns})
                    .format_index(escape="html", axis=1)
                    .set_table_attributes('class="modern-dark-table"')
                )
                st.markdown(estilo_det.to_html(), unsafe_allow_html=True)
        else:
            with st.expander(":material/filter_alt: Filtros de valoraciones y evolución", expanded=False):
                ca1, ca2 = st.columns(2)
                filtro_pos = ca1.selectbox("Posición:", ["TODOS", "POR", "DEF", "MED", "ATA"], key="ant_pos")
                meses_unicos = ["TODOS"] + orden_am
                filtro_mes = ca2.selectbox("Año-Mes:", meses_unicos, key="ant_mes")

            df_filt = df_antro.copy()
            if filtro_pos != "TODOS":
                df_filt = df_filt[df_filt['POS'] == filtro_pos]
            if filtro_mes != "TODOS":
                df_filt = df_filt[df_filt['Anio_Mes'] == filtro_mes]

            if df_filt.empty:
                render_empty_state(
                    icono="scale",
                    titulo="Sin valoraciones para este filtro",
                    descripcion="No hay controles antropométricos registrados que coincidan con la selección actual.",
                )
            else:
                resumen_vals = construir_resumen_valoraciones_antro(df_filt)
                render_section_header(
                    "Valoraciones Registradas",
                    icono="calendar_month",
                    subtitulo=f"{len(resumen_vals)} jornada(s) · ordenadas de más reciente a más antigua",
                    compact=True,
                )

                for i_v in range(0, len(resumen_vals), 3):
                    chunk_v = resumen_vals[i_v:i_v + 3]
                    cols_v = st.columns(3)
                    for j_v, val_info in enumerate(chunk_v):
                        with cols_v[j_v]:
                            f_val = val_info["fecha"]
                            solo_p = val_info["solo_pesaje"]
                            badge_v = f"{val_info['n_jugadores']} jug."
                            sub_v = "Solo pesaje (sin pliegues)" if solo_p else f"{val_info['n_con_pliegues']} con pliegues"
                            color_v = "#0ea5e9" if solo_p else "#C5A059"
                            metricas_v = [
                                {"label": "Peso medio", "value": _fmt_val(val_info["peso_medio"], " kg", 1), "color": "#00b4d8"},
                                {"label": "∑ 4 Pliegues", "value": _fmt_val(val_info["pliegues_medio"], " mm", 1), "color": "#f59e0b"},
                                {"label": "% Graso (ref.)", "value": _fmt_val(val_info["grasa_media"], "%", 2), "color": "#e2e8f0" if not solo_p else "#64748b"},
                            ]
                            render_antro_card(
                                titulo=f_val,
                                badge_txt=badge_v,
                                metricas=metricas_v,
                                subtitulo=sub_v,
                                color_borde=color_v,
                                icono="calendar_month",
                            )
                            if st.button(":material/visibility: Ver detalle", key=f"btn_ver_val_{f_val}", type="secondary", use_container_width=True):
                                st.session_state["antro_val_detalle_fecha"] = f_val
                                st.rerun()

                st.markdown("---")
                df_filt_clean = df_filt.replace({'Per_Pecho': 0, 'Per_Cintura': 0, 'Per_Cadera': 0, 'Per_Muslo_D': 0, 'Per_Muslo_I': 0, 'Per_Pierna_D': 0, 'Per_Pierna_I': 0, 'Per_Biceps_D': 0, 'Per_Biceps_I': 0}, np.nan)
                orden_am_filt = sorted(df_filt_clean['Anio_Mes'].dropna().unique().tolist())

                with st.expander(":material/insights: Evolución Mensual (YYYY-MM): Composición Corporal y Perímetros", expanded=False):
                    df_evo = df_filt_clean.groupby('Anio_Mes')[['Peso', 'Suma_Pliegues', '% Graso', 'Kg Magros']].mean().reindex(orden_am_filt).reset_index()

                    cg_peso, cg_plieg, cg_grasa = st.columns(3)
                    with cg_peso:
                        fig_peso = px.bar(df_evo, x='Anio_Mes', y='Peso', title="Evolución Peso (kg)", color_discrete_sequence=['#00b4d8'])
                        r_peso = _rango_y_dinamico(df_evo['Peso'], margen_min=3.0, margen_pct=0.25, piso=30.0)
                        if r_peso: fig_peso.update_yaxes(range=r_peso)
                        fig_peso.update_xaxes(type='category', categoryorder='array', categoryarray=orden_am_filt, title="Año-Mes")
                        fig_peso.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig_peso, use_container_width=True, key="res_peso")

                    with cg_plieg:
                        fig_plieg = px.bar(df_evo, x='Anio_Mes', y='Suma_Pliegues', title="Evolución ∑ 4 Pliegues (mm)", color_discrete_sequence=['#f59e0b'])
                        r_plieg = _rango_y_dinamico(df_evo['Suma_Pliegues'], margen_min=4.0, margen_pct=0.20, piso=0.0)
                        if r_plieg: fig_plieg.update_yaxes(range=r_plieg)
                        fig_plieg.update_xaxes(type='category', categoryorder='array', categoryarray=orden_am_filt, title="Año-Mes")
                        fig_plieg.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig_plieg, use_container_width=True, key="res_pliegues")

                    with cg_grasa:
                        fig_grasa = px.bar(df_evo, x='Anio_Mes', y='% Graso', title="Evolución % Graso (Ref. Faulkner)", color_discrete_sequence=['#ff4b4b'])
                        r_grasa = _rango_y_dinamico(df_evo['% Graso'], margen_min=1.0, margen_pct=0.20, piso=0.0)
                        if r_grasa: fig_grasa.update_yaxes(range=r_grasa)
                        fig_grasa.update_xaxes(type='category', categoryorder='array', categoryarray=orden_am_filt, title="Año-Mes")
                        fig_grasa.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig_grasa, use_container_width=True, key="res_grasa")

                    st.markdown("##### :material/straighten: Evolución de Perímetros")
                    df_evo_per = df_filt_clean.groupby('Anio_Mes')[['Per_Pecho', 'Per_Cintura', 'Per_Cadera', 'Per_Muslo_D', 'Per_Muslo_I', 'Per_Pierna_D', 'Per_Pierna_I', 'Per_Biceps_D', 'Per_Biceps_I']].mean().reindex(orden_am_filt).reset_index()

                    cp1, cp2 = st.columns(2)
                    with cp1:
                        fig_p1 = go.Figure()
                        fig_p1.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Pecho'], name='Pecho', mode='lines+markers', connectgaps=True))
                        fig_p1.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Biceps_D'], name='Bíceps D', mode='lines+markers', connectgaps=True))
                        fig_p1.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Biceps_I'], name='Bíceps I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                        fig_p1.update_layout(title="Pecho y Bíceps", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_filt, title="Año-Mes"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig_p1, use_container_width=True, key="res_per_1")

                    with cp2:
                        fig_p2 = go.Figure()
                        fig_p2.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Cintura'], name='Cintura', mode='lines+markers', connectgaps=True))
                        fig_p2.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Cadera'], name='Cadera', mode='lines+markers', connectgaps=True))
                        fig_p2.update_layout(title="Cintura y Cadera", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_filt, title="Año-Mes"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig_p2, use_container_width=True, key="res_per_2")

                    cp3, cp4 = st.columns(2)
                    with cp3:
                        fig_p3 = go.Figure()
                        fig_p3.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Muslo_D'], name='Muslo D', mode='lines+markers', connectgaps=True))
                        fig_p3.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Muslo_I'], name='Muslo I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                        fig_p3.update_layout(title="Muslo (D/I)", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_filt, title="Año-Mes"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig_p3, use_container_width=True, key="res_per_3")

                    with cp4:
                        fig_p4 = go.Figure()
                        fig_p4.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Pierna_D'], name='Pierna D', mode='lines+markers', connectgaps=True))
                        fig_p4.add_trace(go.Scatter(x=df_evo_per['Anio_Mes'], y=df_evo_per['Per_Pierna_I'], name='Pierna I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                        fig_p4.update_layout(title="Pierna (D/I)", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_filt, title="Año-Mes"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                        st.plotly_chart(fig_p4, use_container_width=True, key="res_per_4")

                with st.expander(":material/speed: Antropometría × Velocidad Máxima (GPS)", expanded=False):
                    render_section_header(
                        "Relación Composición Corporal × Velocidad Máxima (GPS)",
                        icono="speed",
                        subtitulo="Comparativa entre control inicial y más reciente con pico real de VMax (excluye GPS virtual)",
                        compact=True,
                    )
                    res_cruce = calcular_cruce_antropometria_vmax(
                        antro_data,
                        st.session_state.get("df_master_informes", pd.DataFrame()),
                        st.session_state.get("plantilla", []),
                    )
                    if not res_cruce.get("tiene_datos"):
                        render_empty_state(
                            "speed",
                            "Sin cruce Antropometría × VMax disponible",
                            "Se necesitan al menos 2 controles antropométricos por futbolista con sesiones GPS reales cercanas en ambos periodos (excluyendo GPS virtual).",
                        )
                    else:
                        eje_x_sel = st.radio(
                            "Variable de cambio en Eje X:",
                            ["Δ Peso (kg)", "Δ Sumatorio 4 pliegues (mm)"],
                            horizontal=True,
                            key="antro_vmax_eje_x",
                        )
                        es_pliegues = eje_x_sel == "Δ Sumatorio 4 pliegues (mm)"
                        df_plot_av = res_cruce["df_pliegues"] if es_pliegues else res_cruce["df_peso"]
                        col_x_av = "Δ 4 Pliegues (mm)" if es_pliegues else "Δ Peso (kg)"

                        if df_plot_av.empty:
                            st.info("No hay jugadores con al menos dos controles con pliegues válidos y GPS real cercano (los pesajes sin pliegues se omiten en esta vista).")
                        else:
                            if es_pliegues:
                                hover_cols = ["POS", "Fecha Ini", "Fecha Fin", "Pliegues Ini", "Pliegues Fin", "Δ % Graso", "Δ Kg Magros", "VMax Ini", "VMax Fin", "Diagnóstico"]
                            else:
                                hover_cols = ["POS", "Fecha Ini", "Fecha Fin", "Peso Ini", "Peso Fin", "VMax Ini", "VMax Fin", "Diagnóstico"]

                            fig_av = px.scatter(
                                df_plot_av,
                                x=col_x_av,
                                y="Δ VMax (km/h)",
                                color="Estado",
                                hover_name="JUGADOR",
                                hover_data=hover_cols,
                                text="JUGADOR",
                                title=f"Cuadrantes de Cambio: {eje_x_sel} vs. Δ VMax (km/h)",
                                color_discrete_map={
                                    "Riesgo": "#ef4444",
                                    "Atención": "#f59e0b",
                                    "Óptimo": "#10b981",
                                    "Estable": "#94a3b8",
                                },
                            )
                            fig_av.update_traces(
                                textposition="top center",
                                marker=dict(size=13, opacity=0.92, line=dict(width=1.5, color="#0b0e14")),
                            )
                            fig_av.add_vline(x=0.0, line_dash="dot", line_color="rgba(148, 163, 184, 0.65)", line_width=1.5)
                            fig_av.add_hline(y=0.0, line_dash="dot", line_color="rgba(148, 163, 184, 0.65)", line_width=1.5)

                            x_vals = pd.to_numeric(df_plot_av[col_x_av], errors="coerce").dropna()
                            y_vals = pd.to_numeric(df_plot_av["Δ VMax (km/h)"], errors="coerce").dropna()
                            if not x_vals.empty:
                                x_abs = max(float(x_vals.abs().max()) * 1.25, 4.0 if es_pliegues else 1.5)
                                fig_av.update_xaxes(range=[-x_abs, x_abs], zeroline=False)
                            if not y_vals.empty:
                                y_abs = max(float(y_vals.abs().max()) * 1.25, 1.8)
                                fig_av.update_yaxes(range=[-y_abs, y_abs], zeroline=False)

                            fig_av.add_annotation(
                                x=0.02, y=0.98, xref="paper", yref="paper", xanchor="left", yanchor="top",
                                text="Mejora funcional (-corporal / +VMax)", showarrow=False,
                                font=dict(color="#10b981", size=11), opacity=0.72,
                            )
                            fig_av.add_annotation(
                                x=0.98, y=0.98, xref="paper", yref="paper", xanchor="right", yanchor="top",
                                text="Potenciación (+corporal / +VMax)", showarrow=False,
                                font=dict(color="#38bdf8", size=11), opacity=0.72,
                            )
                            fig_av.add_annotation(
                                x=0.02, y=0.02, xref="paper", yref="paper", xanchor="left", yanchor="bottom",
                                text="Zona de fatiga / descarga (-corporal / -VMax)", showarrow=False,
                                font=dict(color="#f59e0b", size=11), opacity=0.72,
                            )
                            fig_av.add_annotation(
                                x=0.98, y=0.02, xref="paper", yref="paper", xanchor="right", yanchor="bottom",
                                text="Posible pérdida de velocidad al ganar peso/pliegues", showarrow=False,
                                font=dict(color="#ef4444", size=11), opacity=0.72,
                            )
                            fig_av.update_layout(
                                height=440,
                                plot_bgcolor="rgba(0,0,0,0)",
                                paper_bgcolor="rgba(0,0,0,0)",
                                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                                margin=dict(l=20, r=20, t=60, b=30),
                            )
                            st.plotly_chart(fig_av, use_container_width=True, key="antro_vmax_quadrant")

                        st.markdown("##### Cambios relevantes (Composición Corporal vs. VMax)")
                        mostrar_todos_vmax = st.checkbox(
                            "Mostrar toda la plantilla",
                            value=False,
                            key="antro_vmax_mostrar_todos",
                        )
                        df_tab_av = res_cruce["df_tabla"].copy()
                        df_tab_show = df_tab_av if mostrar_todos_vmax else df_tab_av[df_tab_av["Relevante"] == True].copy()

                        if df_tab_show.empty:
                            st.success("Sin cambios adversos ni desviaciones relevantes en VMax respecto a composición corporal. Marca 'Mostrar toda la plantilla' para revisar todos los jugadores.")
                        else:
                            cols_tab_av = [
                                "JUGADOR", "POS", "Controles", "Periodo", "Δ Peso (kg)",
                                "Δ 4 Pliegues (mm)", "Δ % Graso", "Δ Kg Magros", "VMax Actual",
                                "Δ VMax (km/h)", "Estado", "Diagnóstico",
                            ]
                            df_tab_show = df_tab_show[cols_tab_av].reset_index(drop=True)

                            def _color_est_av(val):
                                if val == "Riesgo":
                                    return "color: #ef4444; font-weight: 800;"
                                if val == "Atención":
                                    return "color: #f59e0b; font-weight: 800;"
                                if val == "Óptimo":
                                    return "color: #10b981; font-weight: 800;"
                                return "color: #94a3b8; font-weight: 700;"

                            estilo_av = (
                                df_tab_show.style.hide(axis="index")
                                .format(escape="html")
                                .format({
                                    "Δ Peso (kg)": lambda x: f"{x:+.1f} kg" if pd.notna(x) else "—",
                                    "Δ 4 Pliegues (mm)": lambda x: f"{x:+.1f} mm" if pd.notna(x) else "—",
                                    "Δ % Graso": lambda x: f"{x:+.2f}%" if pd.notna(x) else "—",
                                    "Δ Kg Magros": lambda x: f"{x:+.2f} kg" if pd.notna(x) else "—",
                                    "VMax Actual": "{:.1f} km/h",
                                    "Δ VMax (km/h)": "{:+.2f} km/h",
                                })
                                .format_index(escape="html", axis=1)
                                .map(
                                    lambda x: "color: #ef4444; font-weight: 800;"
                                    if isinstance(x, (int, float)) and pd.notna(x) and x <= -1.2
                                    else ("color: #10b981; font-weight: 800;" if isinstance(x, (int, float)) and pd.notna(x) and x >= 0.5 else ""),
                                    subset=["Δ VMax (km/h)"],
                                )
                                .map(_color_est_av, subset=["Estado"])
                                .set_table_attributes('class="modern-dark-table"')
                            )
                            st.markdown(estilo_av.to_html(), unsafe_allow_html=True)

with tab_antro_jug:
    if not st.session_state.plantilla:
        st.info("Primero debes añadir jugadores en la sección 'Plantilla'.")
    elif not antro_data:
        st.info("Sube primero un archivo Excel con pesajes en la pestaña 'Cargar Datos'.")
    else:
        df_antro = st.session_state.df_antropometria.copy()
        df_antro, _ = _agregar_anio_mes(df_antro)
        df_antro = _calcular_composicion_faulkner(df_antro)

        nombres_plantilla = sorted([j["JUGADOR"] for j in st.session_state.plantilla])
        if "antro_jug_activo" not in st.session_state:
            st.session_state["antro_jug_activo"] = None
        if st.session_state["antro_jug_activo"] not in nombres_plantilla:
            st.session_state["antro_jug_activo"] = None

        para_buscar = ['Per_Pecho', 'Per_Cintura', 'Per_Cadera', 'Per_Muslo_D', 'Per_Muslo_I', 'Per_Pierna_D', 'Per_Pierna_I', 'Per_Biceps_D', 'Per_Biceps_I']
        columnas_mostrar = [
            'fecha', 'Peso', 'Suma_Pliegues', '% Graso', 'Kg Magros',
            'Per_Pecho', 'Per_Cintura', 'Per_Cadera',
            'Per_Biceps_D', 'Per_Biceps_I', 'Asimetría Bíceps',
            'Per_Muslo_D', 'Per_Muslo_I', 'Asimetría Muslo',
            'Per_Pierna_D', 'Per_Pierna_I', 'Asimetría Pierna'
        ]
        nombres_columnas = {
            'fecha': 'Fecha', 'Kg Magros': 'Peso magro', 'Suma_Pliegues': 'Σ pliegues',
            'Per_Pecho': 'P. Pecho', 'Per_Cintura': 'P. Cintura', 'Per_Cadera': 'P. Cadera',
            'Per_Biceps_D': 'P. Bíceps D', 'Per_Biceps_I': 'P. Bíceps I',
            'Per_Muslo_D': 'P. Muslo D', 'Per_Muslo_I': 'P. Muslo I',
            'Per_Pierna_D': 'P. Pierna D', 'Per_Pierna_I': 'P. Pierna I'
        }
        cols_perimetros = ['P. Pecho', 'P. Cintura', 'P. Cadera', 'P. Bíceps D', 'P. Bíceps I', 'P. Muslo D', 'P. Muslo I', 'P. Pierna D', 'P. Pierna I']
        cols_asimetrias = ['Asimetría Bíceps', 'Asimetría Muslo', 'Asimetría Pierna']

        def _num_o_nan(val):
            if val is None or pd.isna(val):
                return np.nan
            num = safe_float(val)
            return num if num > 0 else np.nan

        def _construir_fig_cuadrante_indiv(j_nom, pos_nom, grasa_v, ffmi_v):
            if pd.isna(grasa_v) or pd.isna(ffmi_v) or ffmi_v <= 0:
                return None
            df_q = pd.DataFrame({
                'jugador': [j_nom], '% Graso': [grasa_v], 'FFMI': [ffmi_v], 'POS': [pos_nom or 'Desconocida']
            })
            fig_q = px.scatter(
                df_q, x='% Graso', y='FFMI', color='POS', text='jugador',
                color_discrete_map={"POR": "gray", "DEF": "#00b4d8", "MED": "#28a745", "ATA": "#ff4b4b"}
            )
            fig_q.update_traces(textposition='top center', marker=dict(size=16, opacity=0.9, line=dict(width=2, color='DarkSlateGrey')))
            fig_q.add_shape(type="rect", x0=7.5, x1=10.0, y0=20.0, y1=23.0, fillcolor="green", opacity=0.15, line_width=2, line_color="green", layer="below")
            fig_q.add_annotation(x=8.75, y=23.3, text="BANDA ORIENTATIVA", showarrow=False, font=dict(color="green", size=11, weight="bold"))
            fig_q.add_vline(x=10.0, line_dash="dot", line_color="gray", opacity=0.7)
            fig_q.add_hline(y=20.0, line_dash="dot", line_color="gray", opacity=0.7)
            fig_q.update_layout(
                title="Posición en el Cuadrante Corporal (Ref. Orientativa)",
                xaxis_title="% Grasa (Ref. Faulkner)", yaxis_title="FFMI (Índice de Masa Magra)",
                xaxis=dict(range=[min(5.0, grasa_v - 2), max(15.0, grasa_v + 2)]),
                yaxis=dict(range=[min(17.0, ffmi_v - 1), max(24.0, ffmi_v + 1)]),
                margin=dict(l=20, r=20, t=40, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)"
            )
            return fig_q

        def _anadir_asimetrias_df(df_in):
            return _calcular_composicion_faulkner(df_in)

        def calc_asim_str_jug(d, i):
            if d is None or i is None or pd.isna(d) or pd.isna(i) or d <= 0 or i <= 0:
                return "-"
            dif = d - i
            pct = (abs(dif) / max(d, i)) * 100
            return f"{dif:+.1f} cm ({pct:.1f}%)"

        jugador_seleccionado = st.session_state["antro_jug_activo"]

        if jugador_seleccionado is None:
            cf_j1, cf_j2 = st.columns([2, 1])
            with cf_j1:
                busq_jug = st.text_input("Buscar jugador:", placeholder="Escribe un nombre...", key="antro_jug_busqueda")
            with cf_j2:
                pos_jug_filtro = st.selectbox("Demarcación:", ["TODAS", "POR", "DEF", "MED", "ATA"], key="antro_jug_pos_filtro")

            jugs_filtrados = []
            busq_clean = limpiar_nombre(busq_jug)
            for j_item in sorted(st.session_state.plantilla, key=lambda x: x["JUGADOR"]):
                pos_j = str(j_item.get("POS", "N/A"))
                if pos_jug_filtro != "TODAS" and pos_j != pos_jug_filtro:
                    continue
                if busq_clean and busq_clean not in limpiar_nombre(j_item["JUGADOR"]):
                    continue
                jugs_filtrados.append(j_item)

            if not jugs_filtrados:
                render_empty_state(
                    icono="search",
                    titulo="Sin jugadores para este filtro",
                    descripcion="Ajusta la búsqueda o el selector de demarcación para mostrar deportistas.",
                )
            else:
                render_section_header(
                    "Plantilla — Control Antropométrico Individual",
                    icono="accessibility_new",
                    subtitulo=f"{len(jugs_filtrados)} jugador(es) · última valoración registrada y delta vs control anterior",
                    compact=True,
                )
                for i_j in range(0, len(jugs_filtrados), 3):
                    chunk_j = jugs_filtrados[i_j:i_j + 3]
                    cols_j = st.columns(3)
                    for k_j, j_item in enumerate(chunk_j):
                        nom_j = j_item["JUGADOR"]
                        pos_lbl = j_item.get("pos_1") or j_item.get("POS") or "N/A"
                        df_j_sub = df_antro[df_antro['jugador'] == nom_j].copy()
                        tarjetas_j = construir_tarjetas_jugador_antro(df_j_sub) if not df_j_sub.empty else []

                        with cols_j[k_j]:
                            avatar_h = _avatar_html_jugador(j_item, size_px=38, border_col="#C5A059" if tarjetas_j else "#475569")
                            if tarjetas_j:
                                ult = tarjetas_j[0]
                                d_peso_txt, d_peso_col = _fmt_delta(ult["delta_peso"], " kg", 1, invertir_color=False)
                                d_plieg_txt, d_plieg_col = _fmt_delta(ult["delta_pliegues"], " mm", 1, invertir_color=True)
                                d_grasa_txt, d_grasa_col = _fmt_delta(ult["delta_grasa"], "%", 2, invertir_color=True)
                                metricas_j = [
                                    {"label": "Peso", "value": _fmt_val(ult["peso"], " kg", 1), "color": "#00b4d8", "delta": d_peso_txt, "delta_color": d_peso_col},
                                    {"label": "∑ 4 Pliegues", "value": _fmt_val(ult["suma_pliegues"], " mm", 1), "color": "#f59e0b", "delta": d_plieg_txt, "delta_color": d_plieg_col},
                                    {"label": "% Graso", "value": _fmt_val(ult["pct_graso"], "%", 2), "color": "#e2e8f0" if not ult["solo_pesaje"] else "#64748b", "delta": d_grasa_txt, "delta_color": d_grasa_col},
                                ]
                                sub_j = f"{pos_lbl} · Últ.: {ult['fecha']} ({len(tarjetas_j)} ctrl.)"
                                badge_j = "Solo pesaje" if ult["solo_pesaje"] else str(j_item.get("POS", "N/A"))
                                badge_col_j = "#0ea5e9" if ult["solo_pesaje"] else "#C5A059"
                            else:
                                metricas_j = [
                                    {"label": "Peso", "value": "-", "color": "#64748b"},
                                    {"label": "∑ 4 Pliegues", "value": "-", "color": "#64748b"},
                                    {"label": "% Graso", "value": "-", "color": "#64748b"},
                                ]
                                sub_j = f"{pos_lbl} · Sin controles"
                                badge_j = str(j_item.get("POS", "N/A"))
                                badge_col_j = "#64748b"

                            render_antro_card(
                                titulo=nom_j,
                                badge_txt=badge_j,
                                metricas=metricas_j,
                                subtitulo=sub_j,
                                color_borde="#C5A059" if tarjetas_j else "#475569",
                                avatar_html=avatar_h,
                                badge_color=badge_col_j,
                            )
                            if st.button(
                                ":material/history: Ver historial",
                                key=f"btn_ver_hist_jug_{limpiar_nombre(nom_j)}_{i_j}_{k_j}",
                                type="secondary",
                                disabled=(not tarjetas_j),
                                use_container_width=True,
                            ):
                                st.session_state["antro_jug_activo"] = nom_j
                                st.rerun()

            # ==========================================
            # DESCARGA MASIVA (TODA LA PLANTILLA EN ZIP)
            # ==========================================
            st.markdown("---")
            with st.expander(":material/folder_zip: Descarga Masiva (Toda la Plantilla en ZIP)", expanded=False):
                st.caption("Genera un archivo ZIP que contendrá los informes individuales en PDF de todos los jugadores.")
                if st.button(":material/folder_zip: Generar ZIP con todos los informes", type="secondary", use_container_width=True, key="btn_gen_zip_antro_grid"):
                    import zipfile
                    import io

                    with st.status("Generando informes para toda la plantilla...", expanded=True) as status:
                        zip_buffer = io.BytesIO()
                        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                            for p in st.session_state.plantilla:
                                jug_masivo = p["JUGADOR"]
                                st.write(f"Procesando datos de {jug_masivo}...")
                                df_jug_masivo = df_antro[df_antro['jugador'] == jug_masivo].sort_values('fecha_dt', ascending=False).copy()
                                if not df_jug_masivo.empty:
                                    df_jug_masivo = _calcular_composicion_faulkner(df_jug_masivo)
                                    ult_pesaje = df_jug_masivo.iloc[0]

                                    p_act_m = _num_o_nan(ult_pesaje['Peso'])
                                    pl_act_m = _num_o_nan(ult_pesaje['Suma_Pliegues'])
                                    gr_act_m = _num_o_nan(ult_pesaje['% Graso'])
                                    mg_act_m = _num_o_nan(ult_pesaje['Kg Magros'])

                                    ult_valido = {}
                                    for col in para_buscar:
                                        serie_val = df_jug_masivo[df_jug_masivo[col] > 0]
                                        ult_valido[col] = serie_val.iloc[0][col] if not serie_val.empty else 0.0

                                    p_muslo = (ult_valido['Per_Muslo_D'] + ult_valido['Per_Muslo_I']) / 2 if (ult_valido['Per_Muslo_D'] > 0 and ult_valido['Per_Muslo_I'] > 0) else ult_valido['Per_Muslo_D'] or ult_valido['Per_Muslo_I']
                                    p_pierna = (ult_valido['Per_Pierna_D'] + ult_valido['Per_Pierna_I']) / 2 if (ult_valido['Per_Pierna_D'] > 0 and ult_valido['Per_Pierna_I'] > 0) else ult_valido['Per_Pierna_D'] or ult_valido['Per_Pierna_I']
                                    p_biceps = (ult_valido['Per_Biceps_D'] + ult_valido['Per_Biceps_I']) / 2 if (ult_valido['Per_Biceps_D'] > 0 and ult_valido['Per_Biceps_I'] > 0) else ult_valido['Per_Biceps_D'] or ult_valido['Per_Biceps_I']

                                    kpis_pes_m = {
                                        'Peso': f"{p_act_m:.1f} kg" if pd.notna(p_act_m) else "-",
                                        'Grasa': f"{gr_act_m:.2f} %" if pd.notna(gr_act_m) else "-",
                                        'Magra': f"{mg_act_m:.1f} kg" if pd.notna(mg_act_m) else "-",
                                        'Pliegues': f"{pl_act_m:.1f} mm" if pd.notna(pl_act_m) else "-"
                                    }
                                    kpis_per_m = {
                                        'Pecho': f"{ult_valido['Per_Pecho']:.1f} cm" if ult_valido['Per_Pecho'] > 0 else "-",
                                        'Cintura': f"{ult_valido['Per_Cintura']:.1f} cm" if ult_valido['Per_Cintura'] > 0 else "-",
                                        'Cadera': f"{ult_valido['Per_Cadera']:.1f} cm" if ult_valido['Per_Cadera'] > 0 else "-",
                                        'Muslo': f"{p_muslo:.1f} cm" if p_muslo > 0 else "-",
                                        'Pierna': f"{p_pierna:.1f} cm" if p_pierna > 0 else "-",
                                        'Biceps': f"{p_biceps:.1f} cm" if p_biceps > 0 else "-"
                                    }
                                    kpis_asim_m = {
                                        'Muslo': calc_asim_str_jug(ult_valido['Per_Muslo_D'], ult_valido['Per_Muslo_I']),
                                        'Pierna': calc_asim_str_jug(ult_valido['Per_Pierna_D'], ult_valido['Per_Pierna_I']),
                                        'Biceps': calc_asim_str_jug(ult_valido['Per_Biceps_D'], ult_valido['Per_Biceps_I'])
                                    }

                                    df_cl = df_jug_masivo.replace({'Per_Pecho': 0, 'Per_Cintura': 0, 'Per_Cadera': 0, 'Per_Muslo_D': 0, 'Per_Muslo_I': 0, 'Per_Pierna_D': 0, 'Per_Pierna_I': 0, 'Per_Biceps_D': 0, 'Per_Biceps_I': 0}, np.nan)
                                    orden_am_m = sorted(df_cl['Anio_Mes'].dropna().unique().tolist())
                                    df_evo_m = df_cl.groupby('Anio_Mes')[['Peso', '% Graso']].mean().reindex(orden_am_m).reset_index()
                                    df_per_m = df_cl.groupby('Anio_Mes')[['Per_Pecho', 'Per_Cintura', 'Per_Cadera', 'Per_Muslo_D', 'Per_Muslo_I', 'Per_Pierna_D', 'Per_Pierna_I', 'Per_Biceps_D', 'Per_Biceps_I']].mean().reindex(orden_am_m).reset_index()

                                    fig_pm = px.bar(df_evo_m, x='Anio_Mes', y='Peso', title="Evolución Peso (kg)", color_discrete_sequence=['#00b4d8'])
                                    r_pm = _rango_y_dinamico(df_evo_m['Peso'], margen_min=3.0, margen_pct=0.25, piso=30.0)
                                    if r_pm: fig_pm.update_yaxes(range=r_pm)
                                    fig_pm.update_xaxes(type='category', categoryorder='array', categoryarray=orden_am_m, title="Año-Mes")

                                    fig_gm = px.bar(df_evo_m, x='Anio_Mes', y='% Graso', title="Evolución % Graso (Ref. Faulkner)", color_discrete_sequence=['#ff4b4b'])
                                    r_gm = _rango_y_dinamico(df_evo_m['% Graso'], margen_min=1.0, margen_pct=0.20, piso=0.0)
                                    if r_gm: fig_gm.update_yaxes(range=r_gm)
                                    fig_gm.update_xaxes(type='category', categoryorder='array', categoryarray=orden_am_m, title="Año-Mes")

                                    fig_per1_m = go.Figure().add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Pecho'], name='Pecho', connectgaps=True)).add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Biceps_D'], name='Bíceps D', connectgaps=True)).add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Biceps_I'], name='Bíceps I', line=dict(dash='dash'), connectgaps=True)).update_layout(title="Pecho y Bíceps", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_m, title="Año-Mes"))
                                    fig_per2_m = go.Figure().add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Cintura'], name='Cintura', connectgaps=True)).add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Cadera'], name='Cadera', connectgaps=True)).update_layout(title="Cintura y Cadera", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_m, title="Año-Mes"))
                                    fig_per3_m = go.Figure().add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Muslo_D'], name='Muslo D', connectgaps=True)).add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Muslo_I'], name='Muslo I', line=dict(dash='dash'), connectgaps=True)).update_layout(title="Muslo (D/I)", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_m, title="Año-Mes"))
                                    fig_per4_m = go.Figure().add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Pierna_D'], name='Pierna D', connectgaps=True)).add_trace(go.Scatter(x=df_per_m['Anio_Mes'], y=df_per_m['Per_Pierna_I'], name='Pierna I', line=dict(dash='dash'), connectgaps=True)).update_layout(title="Pierna (D/I)", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_m, title="Año-Mes"))

                                    altura_cm_m = safe_float(p.get('altura', 175))
                                    altura_m_m = altura_cm_m / 100.0
                                    ffmi_actual_m = (mg_act_m / (altura_m_m ** 2)) if (altura_m_m > 0 and pd.notna(mg_act_m)) else np.nan
                                    fig_quad_m = _construir_fig_cuadrante_indiv(jug_masivo, p.get('pos_1', p.get('POS', '')), gr_act_m, ffmi_actual_m)

                                    dict_figs_m = {
                                        'peso': fig_pm, 'grasa': fig_gm, 'per1': fig_per1_m,
                                        'per2': fig_per2_m, 'per3': fig_per3_m, 'per4': fig_per4_m,
                                        'quadrante': fig_quad_m
                                    }

                                    df_jug_masivo = _anadir_asimetrias_df(df_jug_masivo)
                                    df_hist_m = df_jug_masivo[columnas_mostrar].rename(columns=nombres_columnas)
                                    df_hist_m[cols_perimetros] = df_hist_m[cols_perimetros].replace(0.0, np.nan)
                                    cols_numericas_m = ['Peso', 'Σ pliegues', '% Graso', 'Peso magro'] + cols_perimetros + cols_asimetrias
                                    for col in cols_numericas_m:
                                        df_hist_m[col] = pd.to_numeric(df_hist_m[col], errors='coerce')
                                        df_hist_m[col] = df_hist_m[col].apply(lambda x: f"{float(x):.1f}" if pd.notna(x) else "-")

                                    j_info_m = f"{p.get('pos_1', p.get('POS', ''))} | Edad: {p.get('edad', '-')} | Altura: {p.get('altura', '-')} cm"
                                    pdf_bytes_m = generar_pdf_antropometria_jugador(
                                        jug_masivo, j_info_m, ult_pesaje['fecha'],
                                        kpis_pes_m, kpis_per_m, kpis_asim_m, dict_figs_m,
                                        df_hist_m, st.session_state.get("escudo_equipo"), p.get("foto")
                                    )
                                    zip_file.writestr(f"Antropometría {jug_masivo}.pdf", pdf_bytes_m)

                        st.session_state["zip_antro_all"] = zip_buffer.getvalue()
                        status.update(label="¡ZIP generado con éxito!", state="complete", expanded=False)
                        st.rerun()

                if "zip_antro_all" in st.session_state:
                    c_z1, c_z2 = st.columns(2)
                    with c_z1:
                        st.download_button(
                            label=":material/download: Descargar archivo ZIP",
                            data=st.session_state["zip_antro_all"],
                            file_name="Informes_Antropometria_Equipo.zip",
                            mime="application/zip",
                            use_container_width=True
                        )
                    with c_z2:
                        if st.button(":material/delete: Descartar ZIP", type="secondary", use_container_width=True):
                            del st.session_state["zip_antro_all"]
                            st.rerun()
        else:
            c_back_j, _ = st.columns([1.2, 4.8])
            with c_back_j:
                if st.button(":material/arrow_back: Volver a jugadores", type="secondary", use_container_width=True, key="btn_back_antro_jugs"):
                    st.session_state["antro_jug_activo"] = None
                    st.rerun()

            jugador_datos = next((j for j in st.session_state.plantilla if j["JUGADOR"] == jugador_seleccionado), None)

            col_img, col_info = st.columns([1, 4])
            with col_img:
                ico_person_antro = material_icon("person", size="70px", color="#64748b")
                avatar_antro_fallback = f'<div style="margin-bottom: 5px; line-height: 1; display: flex; justify-content: center;">{ico_person_antro}</div>'
                if jugador_datos and jugador_datos.get("foto"):
                    try:
                        img_src = resolver_url_media(jugador_datos["foto"])
                        if img_src:
                            st.markdown(f'<img src="{esc_html(img_src)}" style="width:100%; max-width:130px; border-radius:12px; box-shadow: 0 4px 10px rgba(0,0,0,0.1);">', unsafe_allow_html=True)
                        else:
                            st.markdown(avatar_antro_fallback, unsafe_allow_html=True)
                    except Exception:
                        st.markdown(avatar_antro_fallback, unsafe_allow_html=True)
                else:
                    st.markdown(avatar_antro_fallback, unsafe_allow_html=True)
            with col_info:
                st.markdown(f"<h2 style='margin-bottom: 0px;'>{esc_html(jugador_seleccionado)}</h2>", unsafe_allow_html=True)
                if jugador_datos:
                    st.caption(f"**{jugador_datos.get('pos_1', jugador_datos.get('POS', ''))}** | Edad: {jugador_datos.get('edad', '-')} | Altura: {jugador_datos.get('altura', '-')} cm")

            st.markdown("---")

            df_jug_antro = df_antro[df_antro['jugador'] == jugador_seleccionado].sort_values('fecha_dt', ascending=False).copy()

            if df_jug_antro.empty:
                st.warning(f"No hay registros antropométricos para {jugador_seleccionado}.")
            else:
                df_jug_antro = _calcular_composicion_faulkner(df_jug_antro)
                ultimo_pesaje = df_jug_antro.iloc[0]

                # --- KPIs EN TARJETAS ---
                with st.container(border=True):
                    st.markdown(f"#### :material/scale: Análisis Estructural y Referencias ({ultimo_pesaje['fecha']})")

                    peso_actual = _num_o_nan(ultimo_pesaje['Peso'])
                    pliegues_actual = _num_o_nan(ultimo_pesaje['Suma_Pliegues'])
                    grasa_actual = _num_o_nan(ultimo_pesaje['% Graso'])
                    masa_magra_actual = _num_o_nan(ultimo_pesaje['Kg Magros'])
                    altura_cm = safe_float(jugador_datos.get('altura', 175)) if jugador_datos else 175
                    altura_m = altura_cm / 100.0

                    ffmi_actual = (masa_magra_actual / (altura_m ** 2)) if (altura_m > 0 and pd.notna(masa_magra_actual)) else np.nan
                    ffmi_base = min(max(ffmi_actual, 20.0), 23.0) if pd.notna(ffmi_actual) else 21.5
                    ffmi_min = max(20.0, ffmi_base - 0.3)
                    ffmi_max = min(23.0, ffmi_base + 0.3)
                    grasa_min, grasa_max = 8.0, 9.5

                    peso_min = (ffmi_min * (altura_m ** 2)) / (1 - (grasa_min / 100))
                    peso_max = (ffmi_max * (altura_m ** 2)) / (1 - (grasa_max / 100))

                    def evaluar_objetivo(actual, v_min, v_max, unidad, msg_na="Sin pliegues"):
                        if pd.isna(actual):
                            return f"<span style='color:#94a3b8;'>{msg_na}</span>"
                        if actual < v_min:
                            ico_w = material_icon("warning", size="1rem", color="#f59e0b", extra_style="margin-right: 4px;")
                            return f"<span style='color:#f59e0b; display:inline-flex; align-items:center;'>{ico_w} Faltan {v_min - actual:.1f} {unidad}</span>"
                        elif actual > v_max:
                            ico_e = material_icon("error", size="1rem", color="#ef4444", extra_style="margin-right: 4px;")
                            return f"<span style='color:#ef4444; display:inline-flex; align-items:center;'>{ico_e} Sobran {actual - v_max:.1f} {unidad}</span>"
                        ico_ok = material_icon("check_circle", size="1rem", color="#10b981", extra_style="margin-right: 4px;")
                        return f"<span style='color:#10b981; display:inline-flex; align-items:center;'>{ico_ok} En rango</span>"

                    est_peso = evaluar_objetivo(peso_actual, peso_min, peso_max, "kg", msg_na="Sin datos")
                    est_grasa = evaluar_objetivo(grasa_actual, grasa_min, grasa_max, "%", msg_na="Sin pliegues")

                    def render_recomendacion(titulo, v_min, v_max, unidad, estado_html):
                        return f"""
                        <div style="background: #111318; border: 1px solid #1c1f26; border-left: 4px solid #C5A059; padding: 10px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.15); height: 100%; display: flex; flex-direction: column; justify-content: center;">
                            <span style="color: #94a3b8; font-size: 0.75rem; font-weight: 800; text-transform: uppercase; margin-bottom: 4px;">{esc_html(titulo)}</span>
                            <span style="color: #f8fafc; font-size: 1.1rem; font-weight: 800;">{v_min:.1f} - {v_max:.1f} {esc_html(unidad)}</span>
                            <div style="margin-top: 4px; font-size: 0.8rem; font-weight: 800;">{estado_html}</div>
                        </div>
                        """

                    k1, k2, k3, k4, r1, r2 = st.columns([1, 1, 1, 1, 1.5, 1.5])
                    with k1: render_kpi_elite("Peso", f"{peso_actual:.1f} kg" if pd.notna(peso_actual) else "-", color_borde="#00b4d8")
                    with k2: render_kpi_elite("∑ 4 Pliegues", f"{pliegues_actual:.1f} mm" if pd.notna(pliegues_actual) else "-", color_borde="#f59e0b")
                    with k3: render_kpi_elite("Magra", f"{masa_magra_actual:.1f} kg" if pd.notna(masa_magra_actual) else "-", color_borde="#10b981")
                    with k4: render_kpi_elite("% Graso (Faulk.)", f"{grasa_actual:.2f} %" if pd.notna(grasa_actual) else "-", color_borde="#ff4b4b")
                    with r1: st.markdown(render_recomendacion("Ref. Peso (Campo Senior)", peso_min, peso_max, "kg", est_peso), unsafe_allow_html=True)
                    with r2: st.markdown(render_recomendacion("Ref. Grasa (Campo Senior)", grasa_min, grasa_max, "%", est_grasa), unsafe_allow_html=True)
                    st.caption("Indicador directo principal: Sumatorio de 4 pliegues (mm). Banda orientativa de % Graso / FFMI pensada para jugadores de campo senior; varía en porteros y categorías formativas.")

                with st.container(border=True):
                    st.markdown("#### :material/straighten: Perímetros y Asimetrías")
                    ultimo_valido = {}
                    for col in para_buscar:
                        serie_valida = df_jug_antro[df_jug_antro[col] > 0]
                        ultimo_valido[col] = serie_valida.iloc[0][col] if not serie_valida.empty else 0.0

                    p1, p2, p3, p4, p5, p6 = st.columns(6)
                    with p1: render_kpi_elite("Pecho", f"{ultimo_valido['Per_Pecho']:.1f} cm" if ultimo_valido['Per_Pecho'] > 0 else "-", color_borde="#C5A059")
                    with p2: render_kpi_elite("Cintura", f"{ultimo_valido['Per_Cintura']:.1f} cm" if ultimo_valido['Per_Cintura'] > 0 else "-", color_borde="#C5A059")
                    with p3: render_kpi_elite("Cadera", f"{ultimo_valido['Per_Cadera']:.1f} cm" if ultimo_valido['Per_Cadera'] > 0 else "-", color_borde="#C5A059")
                    with p4: render_kpi_perimetro_doble("Muslo", ultimo_valido['Per_Muslo_D'], ultimo_valido['Per_Muslo_I'])
                    with p5: render_kpi_perimetro_doble("Pierna", ultimo_valido['Per_Pierna_D'], ultimo_valido['Per_Pierna_I'])
                    with p6: render_kpi_perimetro_doble("Bíceps", ultimo_valido['Per_Biceps_D'], ultimo_valido['Per_Biceps_I'])

                # --- TARJETAS INDIVIDUALES POR VALORACIÓN ---
                st.markdown("---")
                tarjetas_indiv = construir_tarjetas_jugador_antro(df_jug_antro)
                render_section_header(
                    "Historial en Tarjetas por Valoración",
                    icono="history",
                    subtitulo=f"{len(tarjetas_indiv)} medición(es) · deltas respecto a la valoración anterior",
                    compact=True,
                )
                for i_t in range(0, len(tarjetas_indiv), 3):
                    chunk_t = tarjetas_indiv[i_t:i_t + 3]
                    cols_t = st.columns(3)
                    for k_t, t_info in enumerate(chunk_t):
                        with cols_t[k_t]:
                            es_ult = (i_t == 0 and k_t == 0)
                            solo_p_t = t_info["solo_pesaje"]
                            badge_t = "Última" if es_ult else ("Solo pesaje" if solo_p_t else "Control")
                            col_b_t = "#10b981" if es_ult else ("#0ea5e9" if solo_p_t else "#C5A059")
                            dp_txt, dp_col = _fmt_delta(t_info["delta_peso"], " kg", 1, invertir_color=False)
                            dpl_txt, dpl_col = _fmt_delta(t_info["delta_pliegues"], " mm", 1, invertir_color=True)
                            dg_txt, dg_col = _fmt_delta(t_info["delta_grasa"], "%", 2, invertir_color=True)

                            metricas_t = [
                                {"label": "Peso", "value": _fmt_val(t_info["peso"], " kg", 1), "color": "#00b4d8", "delta": dp_txt, "delta_color": dp_col},
                                {"label": "∑ 4 Pliegues", "value": _fmt_val(t_info["suma_pliegues"], " mm", 1), "color": "#f59e0b", "delta": dpl_txt, "delta_color": dpl_col},
                                {"label": "% Graso", "value": _fmt_val(t_info["pct_graso"], "%", 2), "color": "#e2e8f0" if not solo_p_t else "#64748b", "delta": dg_txt, "delta_color": dg_col},
                            ]

                            def _asim_pill(lbl_a, val_a):
                                if pd.isna(val_a):
                                    return f'<span style="color:#64748b;">{lbl_a}: <strong>-</strong></span>'
                                c_a = "#ef4444" if val_a > 5 else ("#f59e0b" if val_a > 2 else "#10b981")
                                return f'<span style="color:#94a3b8;">{lbl_a}: <strong class="font-mono-hud" style="color:{c_a};">{val_a:.1f}%</strong></span>'

                            pie_asim = (
                                '<div style="display:flex; justify-content:space-between; font-size:0.66rem; font-weight:700; gap:4px; flex-wrap:wrap;">'
                                + _asim_pill("Muslo", t_info["asim_muslo"])
                                + _asim_pill("Pierna", t_info["asim_pierna"])
                                + _asim_pill("Bíceps", t_info["asim_biceps"])
                                + '</div>'
                            )
                            render_antro_card(
                                titulo=t_info["fecha"],
                                badge_txt=badge_t,
                                metricas=metricas_t,
                                subtitulo="Solo pesaje" if solo_p_t else f"Masa magra: {_fmt_val(t_info['kg_magros'], ' kg', 1)}",
                                pie_html=pie_asim,
                                color_borde=col_b_t,
                                icono="calendar_month",
                            )

                st.markdown("---")
                st.markdown("#### :material/insights: Evolución Histórica (Año-Mes): Peso, Pliegues y % Graso")

                df_jug_antro_clean = df_jug_antro.replace({'Per_Pecho': 0, 'Per_Cintura': 0, 'Per_Cadera': 0, 'Per_Muslo_D': 0, 'Per_Muslo_I': 0, 'Per_Pierna_D': 0, 'Per_Pierna_I': 0, 'Per_Biceps_D': 0, 'Per_Biceps_I': 0}, np.nan)
                orden_am_j = sorted(df_jug_antro_clean['Anio_Mes'].dropna().unique().tolist())
                df_evo_jug = df_jug_antro_clean.groupby('Anio_Mes')[['Peso', 'Suma_Pliegues', '% Graso']].mean().reindex(orden_am_j).reset_index()

                cg_peso_j, cg_plieg_j, cg_grasa_j = st.columns(3)
                with cg_peso_j:
                    fig_peso_j = px.bar(df_evo_jug, x='Anio_Mes', y='Peso', title="Evolución Peso (kg)", color_discrete_sequence=['#00b4d8'])
                    r_peso_j = _rango_y_dinamico(df_evo_jug['Peso'], margen_min=3.0, margen_pct=0.25, piso=30.0)
                    if r_peso_j: fig_peso_j.update_yaxes(range=r_peso_j)
                    fig_peso_j.update_xaxes(type='category', categoryorder='array', categoryarray=orden_am_j, title="Año-Mes")
                    fig_peso_j.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_peso_j, use_container_width=True, key=f"jug_peso_{jugador_seleccionado}")

                with cg_plieg_j:
                    fig_plieg_j = px.bar(df_evo_jug, x='Anio_Mes', y='Suma_Pliegues', title="Evolución ∑ 4 Pliegues (mm)", color_discrete_sequence=['#f59e0b'])
                    r_plieg_j = _rango_y_dinamico(df_evo_jug['Suma_Pliegues'], margen_min=4.0, margen_pct=0.20, piso=0.0)
                    if r_plieg_j: fig_plieg_j.update_yaxes(range=r_plieg_j)
                    fig_plieg_j.update_xaxes(type='category', categoryorder='array', categoryarray=orden_am_j, title="Año-Mes")
                    fig_plieg_j.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_plieg_j, use_container_width=True, key=f"jug_plieg_{jugador_seleccionado}")

                with cg_grasa_j:
                    fig_grasa_j = px.bar(df_evo_jug, x='Anio_Mes', y='% Graso', title="Evolución % Graso (Ref. Faulkner)", color_discrete_sequence=['#ff4b4b'])
                    r_grasa_j = _rango_y_dinamico(df_evo_jug['% Graso'], margen_min=1.0, margen_pct=0.20, piso=0.0)
                    if r_grasa_j: fig_grasa_j.update_yaxes(range=r_grasa_j)
                    fig_grasa_j.update_xaxes(type='category', categoryorder='array', categoryarray=orden_am_j, title="Año-Mes")
                    fig_grasa_j.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_grasa_j, use_container_width=True, key=f"jug_grasa_{jugador_seleccionado}")

                st.markdown("---")
                st.markdown("#### :material/straighten: Evolución Histórica de Perímetros")
                df_evo_per_j = df_jug_antro_clean.groupby('Anio_Mes')[['Per_Pecho', 'Per_Cintura', 'Per_Cadera', 'Per_Muslo_D', 'Per_Muslo_I', 'Per_Pierna_D', 'Per_Pierna_I', 'Per_Biceps_D', 'Per_Biceps_I']].mean().reindex(orden_am_j).reset_index()

                cp1_j, cp2_j = st.columns(2)
                with cp1_j:
                    fig_p1_j = go.Figure()
                    fig_p1_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Pecho'], name='Pecho', mode='lines+markers', connectgaps=True))
                    fig_p1_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Biceps_D'], name='Bíceps D', mode='lines+markers', connectgaps=True))
                    fig_p1_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Biceps_I'], name='Bíceps I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                    fig_p1_j.update_layout(title="Pecho y Bíceps", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_j, title="Año-Mes"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_p1_j, use_container_width=True, key=f"jug_per1_{jugador_seleccionado}")

                with cp2_j:
                    fig_p2_j = go.Figure()
                    fig_p2_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Cintura'], name='Cintura', mode='lines+markers', connectgaps=True))
                    fig_p2_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Cadera'], name='Cadera', mode='lines+markers', connectgaps=True))
                    fig_p2_j.update_layout(title="Cintura y Cadera", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_j, title="Año-Mes"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_p2_j, use_container_width=True, key=f"jug_per2_{jugador_seleccionado}")

                cp3_j, cp4_j = st.columns(2)
                with cp3_j:
                    fig_p3_j = go.Figure()
                    fig_p3_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Muslo_D'], name='Muslo D', mode='lines+markers', connectgaps=True))
                    fig_p3_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Muslo_I'], name='Muslo I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                    fig_p3_j.update_layout(title="Muslo (D/I)", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_j, title="Año-Mes"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_p3_j, use_container_width=True, key=f"jug_per3_{jugador_seleccionado}")

                with cp4_j:
                    fig_p4_j = go.Figure()
                    fig_p4_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Pierna_D'], name='Pierna D', mode='lines+markers', connectgaps=True))
                    fig_p4_j.add_trace(go.Scatter(x=df_evo_per_j['Anio_Mes'], y=df_evo_per_j['Per_Pierna_I'], name='Pierna I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                    fig_p4_j.update_layout(title="Pierna (D/I)", xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_j, title="Año-Mes"), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_p4_j, use_container_width=True, key=f"jug_per4_{jugador_seleccionado}")

                df_jug_antro = _anadir_asimetrias_df(df_jug_antro)
                df_historial = df_jug_antro[columnas_mostrar].rename(columns=nombres_columnas)
                df_historial[cols_perimetros] = df_historial[cols_perimetros].replace(0.0, np.nan)

                format_dict = {}
                def formater_0_dec(val):
                    if pd.isna(val) or val == "" or val == "-": return "-"
                    try: return f"{float(val):.0f}"
                    except Exception: return str(val)

                def formater_1_dec(val):
                    if pd.isna(val) or val == "" or val == "-": return "-"
                    try: return f"{float(val):.1f}"
                    except Exception: return str(val)

                for c in ['Peso', '% Graso'] + cols_asimetrias:
                    format_dict[c] = formater_1_dec
                for c in ['Peso magro', 'Σ pliegues'] + cols_perimetros:
                    format_dict[c] = formater_0_dec

                with st.expander(":material/list_alt: Ver tabla completa de historial", expanded=False):
                    estilo_historial = (
                        df_historial.style.hide(axis="index")
                        .format(escape="html")
                        .format(format_dict)
                        .format_index(escape="html", axis=1)
                        .set_table_attributes('class="modern-dark-table"')
                    )
                    st.markdown(estilo_historial.to_html(), unsafe_allow_html=True)

                # --- PREPARACIÓN DE DICCIONARIOS PARA EL PDF ---
                prom_muslo_jug = (ultimo_valido['Per_Muslo_D'] + ultimo_valido['Per_Muslo_I']) / 2 if (ultimo_valido['Per_Muslo_D'] > 0 and ultimo_valido['Per_Muslo_I'] > 0) else ultimo_valido['Per_Muslo_D'] or ultimo_valido['Per_Muslo_I']
                prom_pierna_jug = (ultimo_valido['Per_Pierna_D'] + ultimo_valido['Per_Pierna_I']) / 2 if (ultimo_valido['Per_Pierna_D'] > 0 and ultimo_valido['Per_Pierna_I'] > 0) else ultimo_valido['Per_Pierna_D'] or ultimo_valido['Per_Pierna_I']
                prom_biceps_jug = (ultimo_valido['Per_Biceps_D'] + ultimo_valido['Per_Biceps_I']) / 2 if (ultimo_valido['Per_Biceps_D'] > 0 and ultimo_valido['Per_Biceps_I'] > 0) else ultimo_valido['Per_Biceps_D'] or ultimo_valido['Per_Biceps_I']

                kpis_perimetros = {
                    'Pecho': f"{ultimo_valido['Per_Pecho']:.1f} cm" if ultimo_valido['Per_Pecho'] > 0 else "-",
                    'Cintura': f"{ultimo_valido['Per_Cintura']:.1f} cm" if ultimo_valido['Per_Cintura'] > 0 else "-",
                    'Cadera': f"{ultimo_valido['Per_Cadera']:.1f} cm" if ultimo_valido['Per_Cadera'] > 0 else "-",
                    'Muslo': f"{prom_muslo_jug:.1f} cm" if prom_muslo_jug > 0 else "-",
                    'Pierna': f"{prom_pierna_jug:.1f} cm" if prom_pierna_jug > 0 else "-",
                    'Biceps': f"{prom_biceps_jug:.1f} cm" if prom_biceps_jug > 0 else "-"
                }
                kpis_asimetrias = {
                    'Muslo': calc_asim_str_jug(ultimo_valido['Per_Muslo_D'], ultimo_valido['Per_Muslo_I']),
                    'Pierna': calc_asim_str_jug(ultimo_valido['Per_Pierna_D'], ultimo_valido['Per_Pierna_I']),
                    'Biceps': calc_asim_str_jug(ultimo_valido['Per_Biceps_D'], ultimo_valido['Per_Biceps_I'])
                }

                pos_indiv_j = jugador_datos.get('pos_1', jugador_datos.get('POS', '')) if jugador_datos else 'Desconocida'
                fig_quad_j = _construir_fig_cuadrante_indiv(jugador_seleccionado, pos_indiv_j, grasa_actual, ffmi_actual)
                dict_figs_jug = {
                    'peso': fig_peso_j, 'grasa': fig_grasa_j,
                    'per1': fig_p1_j, 'per2': fig_p2_j,
                    'per3': fig_p3_j, 'per4': fig_p4_j,
                    'quadrante': fig_quad_j
                }

                st.markdown("---")
                pdf_key = f"pdf_antro_{jugador_seleccionado}"
                if pdf_key not in st.session_state:
                    if st.button(":material/picture_as_pdf: Generar PDF Antropométrico", type="secondary", use_container_width=True):
                        with st.spinner("Procesando gráficos y compilando PDF..."):
                            jugador_info = f"{jugador_datos.get('pos_1', jugador_datos.get('POS', ''))} | Edad: {jugador_datos.get('edad', '-')} | Altura: {jugador_datos.get('altura', '-')} cm" if jugador_datos else ""
                            kpis_pes = {
                                'Peso': f"{peso_actual:.1f} kg" if pd.notna(peso_actual) else "-",
                                'Grasa': f"{grasa_actual:.2f} %" if pd.notna(grasa_actual) else "-",
                                'Magra': f"{masa_magra_actual:.1f} kg" if pd.notna(masa_magra_actual) else "-",
                                'Pliegues': f"{pliegues_actual:.1f} mm" if pd.notna(pliegues_actual) else "-"
                            }
                            escudo_b64 = st.session_state.get("escudo_equipo")
                            foto_b64 = jugador_datos.get("foto") if jugador_datos else None
                            pdf_bytes = generar_pdf_antropometria_jugador(
                                jugador_seleccionado, jugador_info, ultimo_pesaje['fecha'],
                                kpis_pes, kpis_perimetros, kpis_asimetrias, dict_figs_jug,
                                df_historial, escudo_b64, foto_b64
                            )
                            st.session_state[pdf_key] = pdf_bytes
                        st.rerun()
                else:
                    c_down1, c_down2 = st.columns(2)
                    with c_down1:
                        st.download_button(
                            label=":material/download: Descargar PDF",
                            data=st.session_state[pdf_key],
                            file_name=f"Antropometría {jugador_seleccionado}.pdf",
                            mime="application/pdf",
                            use_container_width=True
                        )
                    with c_down2:
                        if st.button(":material/delete: Descartar PDF", type="secondary", use_container_width=True):
                            del st.session_state[pdf_key]
                            st.rerun()

with tab_antro_up:
    st.info("Prepara un archivo Excel (.xlsx) o CSV (.csv) con los pesajes. El sistema reconoce los encabezados o, si no coinciden, usa el orden clásico de las 15 columnas.")
    st.markdown("""
    **Orden clásico de columnas (La fila 1 debe ser para los títulos):**
    1. Nombre del jugador
    2. Peso
    3. Pliegue tricipital
    4. Pliegue subescapular
    5. Pliegue suprailíaco
    6. Pliegue abdominal
    7. Perímetro pecho
    8. Perímetro cintura
    9. Perímetro cadera
    10. Perímetro muslo derecho
    11. Perímetro muslo izquierdo
    12. Perímetro pierna derecha
    13. Perímetro pierna izquierda
    14. Perímetro bíceps derecho
    15. Perímetro bíceps izquierdo
    """)
    
    c_up1, c_up2 = st.columns([1, 2])
    with c_up1:
        fecha_pesaje = st.date_input("Fecha del pesaje:", date.today())
    with c_up2:
        archivo_antro = st.file_uploader("Sube el Excel o CSV mensual de antropometría:", type=["xlsx", "csv"])
    
    if st.button(":material/upload: Procesar Archivo Antropométrico", type="primary", use_container_width=True) and archivo_antro is not None:
        try:
            df_up = leer_archivo_tabular(archivo_antro)
            if df_up.empty:
                st.error(":material/cancel: El archivo está vacío o no contiene filas válidas.")
            else:
                cols_norm_ant = {limpiar_nombre(c): c for c in df_up.columns}
                alias_antro = [
                    ("jugador", ["nombre del jugador", "jugador", "nombre", "player name", "deportista"]),
                    ("Peso", ["peso", "peso (kg)", "weight"]),
                    ("P_Tricipital", ["pliegue tricipital", "p_tricipital", "tricipital", "p. tricipital"]),
                    ("P_Subescapular", ["pliegue subescapular", "p_subescapular", "subescapular", "p. subescapular"]),
                    ("P_Suprailiaco", ["pliegue suprailiaco", "p_suprailiaco", "suprailiaco", "p. suprailiaco"]),
                    ("P_Abdominal", ["pliegue abdominal", "p_abdominal", "abdominal", "p. abdominal"]),
                    ("Per_Pecho", ["perimetro pecho", "per_pecho", "pecho", "p. pecho"]),
                    ("Per_Cintura", ["perimetro cintura", "per_cintura", "cintura", "p. cintura"]),
                    ("Per_Cadera", ["perimetro cadera", "per_cadera", "cadera", "p. cadera"]),
                    ("Per_Muslo_D", ["perimetro muslo derecho", "per_muslo_d", "muslo derecho", "muslo d", "p. muslo d"]),
                    ("Per_Muslo_I", ["perimetro muslo izquierdo", "per_muslo_i", "muslo izquierdo", "muslo i", "p. muslo i"]),
                    ("Per_Pierna_D", ["perimetro pierna derecha", "per_pierna_d", "pierna derecha", "pierna d", "p. pierna d"]),
                    ("Per_Pierna_I", ["perimetro pierna izquierda", "per_pierna_i", "pierna izquierda", "pierna i", "p. pierna i"]),
                    ("Per_Biceps_D", ["perimetro biceps derecho", "per_biceps_d", "biceps derecho", "biceps d", "p. biceps d"]),
                    ("Per_Biceps_I", ["perimetro biceps izquierdo", "per_biceps_i", "biceps izquierdo", "biceps i", "p. biceps i"]),
                ]

                col_resuelta = {}
                for idx_col, (campo, aliases) in enumerate(alias_antro):
                    encontrada = next((cols_norm_ant[limpiar_nombre(al)] for al in aliases if limpiar_nombre(al) in cols_norm_ant), None)
                    if encontrada is not None:
                        col_resuelta[campo] = encontrada
                    elif len(df_up.columns) >= 15:
                        col_resuelta[campo] = df_up.columns[idx_col]
                    else:
                        col_resuelta[campo] = None

                if not col_resuelta["jugador"] or not col_resuelta["Peso"]:
                    st.error(":material/cancel: El archivo no contiene los encabezados necesarios (Jugador y Peso) ni las 15 columnas clásicas. Revisa la plantilla.")
                else:
                    nombres_plantilla = [p["JUGADOR"] for p in st.session_state.plantilla]
                    nuevos_registros = []
                    no_emparejados = []
                    fecha_str = str(fecha_pesaje)

                    for _, row in df_up.iterrows():
                        raw_nom = row.get(col_resuelta["jugador"])
                        if pd.isna(raw_nom):
                            continue
                        nombre_crudo = str(raw_nom).strip()
                        if not nombre_crudo or nombre_crudo.lower() in {"nan", "none", "null", "-", "--"}:
                            continue

                        match_jugador = emparejar_nombre(nombre_crudo, nombres_plantilla)
                        if not match_jugador:
                            no_emparejados.append(nombre_crudo)
                        nombre_final = match_jugador if match_jugador else nombre_crudo

                        nuevo_pesaje = {"fecha": fecha_str, "jugador": nombre_final}
                        for campo, _ in alias_antro[1:]:
                            c_real = col_resuelta.get(campo)
                            nuevo_pesaje[campo] = safe_float(row.get(c_real)) if c_real is not None else 0.0

                        nuevos_registros.append(nuevo_pesaje)

                    if not nuevos_registros:
                        st.warning(":material/warning: No se encontraron filas válidas con nombre de jugador para importar.")
                    else:
                        existentes = list(st.session_state.antropometria)
                        idx_existentes = {
                            (str(a.get("fecha", ""))[:10], limpiar_nombre(a.get("jugador", ""))): i
                            for i, a in enumerate(existentes)
                        }
                        actualizados = 0
                        anadidos = 0
                        for reg_ant in nuevos_registros:
                            clave_ant = (reg_ant["fecha"], limpiar_nombre(reg_ant["jugador"]))
                            if clave_ant in idx_existentes:
                                existentes[idx_existentes[clave_ant]] = reg_ant
                                actualizados += 1
                            else:
                                idx_existentes[clave_ant] = len(existentes)
                                existentes.append(reg_ant)
                                anadidos += 1

                        st.session_state.antropometria = existentes
                        guardar_datos(modulo="antropometria")
                        resumen_ant = f":material/check_circle: ¡{len(nuevos_registros)} pesajes procesados con éxito! ({anadidos} nuevos, {actualizados} actualizados)."
                        if no_emparejados:
                            resumen_ant += f" Sin coincidencia exacta en plantilla: {', '.join(sorted(set(no_emparejados)))}."
                        st.success(resumen_ant)
                        st.rerun()
        except Exception as e:
            st.error(f"Error al leer el archivo. No se guardaron cambios parciales. Detalle técnico: {e}")
# ==========================================
# PESTAÑA 4: EDICIÓN MANUAL DE REGISTROS
# ==========================================
with tab_antro_edit:
    st.markdown("#### :material/edit_document: Edición Manual de Registros")
    st.caption("Modifica cualquier valor haciendo doble clic en la celda (como en Excel). Puedes borrar una fila seleccionándola por la izquierda y pulsando la tecla 'Suprimir' o 'Retroceso'.")
    
    if not st.session_state.antropometria:
        st.info("No hay datos antropométricos registrados para editar.")
    else:
        # Cargar los datos actuales
        df_edit = pd.DataFrame(st.session_state.antropometria)
        
        # Ordenamos las columnas lógicamente para la edición
        cols_editar = [
            "fecha", "jugador", "Peso", "P_Tricipital", "P_Subescapular", "P_Suprailiaco", 
            "P_Abdominal", "Per_Pecho", "Per_Cintura", "Per_Cadera", "Per_Muslo_D", 
            "Per_Muslo_I", "Per_Pierna_D", "Per_Pierna_I", "Per_Biceps_D", "Per_Biceps_I"
        ]
        
        # Filtramos por si hay columnas extra ocultas
        df_edit = df_edit[[c for c in cols_editar if c in df_edit.columns]]
        
        # Mostramos la tabla editable interactiva
        edited_df = st.data_editor(
            df_edit,
            key="editor_antro_masivo",
            use_container_width=True,
            num_rows="dynamic", # ¡Esto activa el añadir/borrar filas!
            hide_index=True
        )
        
        # Botón para consolidar cambios
        if st.button(":material/save: Guardar Cambios de la Tabla", type="primary", use_container_width=True):
            nuevos_registros = []
            for _, row in edited_df.iterrows():
                # Validación de seguridad: no guardar filas vacías o sin jugador
                if not pd.isna(row.get("jugador")) and str(row.get("jugador")).strip() != "":
                    rec = {
                        "fecha": str(row.get("fecha")).strip(),
                        "jugador": str(row.get("jugador")).strip(),
                        "Peso": safe_float(row.get("Peso")),
                        "P_Tricipital": safe_float(row.get("P_Tricipital")),
                        "P_Subescapular": safe_float(row.get("P_Subescapular")),
                        "P_Suprailiaco": safe_float(row.get("P_Suprailiaco")),
                        "P_Abdominal": safe_float(row.get("P_Abdominal")),
                        "Per_Pecho": safe_float(row.get("Per_Pecho")),
                        "Per_Cintura": safe_float(row.get("Per_Cintura")),
                        "Per_Cadera": safe_float(row.get("Per_Cadera")),
                        "Per_Muslo_D": safe_float(row.get("Per_Muslo_D")),
                        "Per_Muslo_I": safe_float(row.get("Per_Muslo_I")),
                        "Per_Pierna_D": safe_float(row.get("Per_Pierna_D")),
                        "Per_Pierna_I": safe_float(row.get("Per_Pierna_I")),
                        "Per_Biceps_D": safe_float(row.get("Per_Biceps_D")),
                        "Per_Biceps_I": safe_float(row.get("Per_Biceps_I"))
                    }
                    nuevos_registros.append(rec)
            
            # Guardamos en la RAM y forzamos el volcado a Supabase
            st.session_state.antropometria = nuevos_registros
            guardar_datos(modulo="antropometria")
            st.success(":material/check_circle: ¡Registros antropométricos actualizados correctamente!")
            st.rerun()
