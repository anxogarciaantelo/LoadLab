from datetime import date
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from utils.auth_guard import verificar_acceso_pagina
from utils.load_engine import evaluar_panel_banderas_riesgo
from utils.math_helpers import esc_html, render_estado_vacio, render_kpi_elite
from utils.ui_components import material_icon

verificar_acceso_pagina()

st.title(":material/flag: Panel de Banderas Explicables (Riesgo Relativo)")
st.caption(
    "Sistema transparente de banderas fisiológicas (Red/Amber Flags) sobre carga EWMA, mecánica externa, "
    "dolor/readiness, exposición >85% VMax, monotonía/strain e historial reciente. No calcula probabilidades clínicas."
)

df_master_raw = st.session_state.get("df_master_informes", pd.DataFrame())
plantilla_act = st.session_state.get("plantilla", [])
sesiones_act = st.session_state.get("sesiones", [])
lesiones_act = st.session_state.get("lesiones", [])
ewma_cache_act = st.session_state.get("ewma_diario_cache")

if df_master_raw is None or df_master_raw.empty:
    render_estado_vacio(
        icono=":material/flag:",
        titulo="El panel necesita datos de sesiones",
        descripcion="Para evaluar las 6 banderas fisiológicas se requieren sesiones procesadas con minutos, RPE, Wellness o GPS.",
        accion_sugerida="Vuelve a la pestaña 'Entrenamiento' y genera informes de tus sesiones.",
    )
    st.stop()

resultado_panel = evaluar_panel_banderas_riesgo(
    df_master=df_master_raw,
    plantilla=plantilla_act,
    sesiones=sesiones_act,
    lesiones=lesiones_act,
    fecha_ref=date.today(),
    ewma_cache=ewma_cache_act,
)

df_disp = resultado_panel.get("disponibles", pd.DataFrame())
excluidos_medicos = resultado_panel.get("excluidos", [])

if df_disp.empty and not excluidos_medicos:
    render_estado_vacio(
        icono=":material/flag:",
        titulo="Sin datos suficientes para evaluar",
        descripcion="No hay jugadores registrados con sesiones válidas hasta la fecha actual.",
        accion_sugerida="Revisa tu plantilla o carga datos recientes en 'Entrenamiento'.",
    )
    st.stop()

# ==========================================
# 1. CABECERA DE KPIs (SOLO DISPONIBLES)
# ==========================================
st.markdown("### :material/notifications_active: Monitor de Banderas de Carga y Readiness")
f_ref_lbl = resultado_panel.get("fecha_ref", str(date.today()))
f_ewma_lbl = resultado_panel.get("fecha_ewma", f_ref_lbl)
nota_ewma = f" · EWMA a última sesión con carga (**{f_ewma_lbl}**)" if f_ewma_lbl != f_ref_lbl else ""
st.caption(
    f"Fecha de evaluación: **{f_ref_lbl}**{nota_ewma} | "
    "Motor unificado EWMA + Z-Score + Vacuna VMax (sin reentrenamiento ni cajas negras)."
)

n_alto = int((df_disp["Semaforo"] == "Alto").sum()) if not df_disp.empty else 0
n_moderado = int((df_disp["Semaforo"] == "Moderado").sum()) if not df_disp.empty else 0
indice_medio = float(df_disp["Indice_Riesgo"].mean()) if not df_disp.empty else 0.0
n_disp = len(df_disp)
n_excl = len(excluidos_medicos)

c_kpi1, c_kpi2, c_kpi3, c_kpi4 = st.columns(4)
with c_kpi1:
    render_kpi_elite("Riesgo Alto", f"{n_alto}", icono="error", color_borde="#ef4444" if n_alto > 0 else "#10b981")
with c_kpi2:
    render_kpi_elite("Riesgo Moderado", f"{n_moderado}", icono="warning", color_borde="#f59e0b" if n_moderado > 0 else "#10b981")
with c_kpi3:
    col_idx = "#ef4444" if indice_medio >= 50 else ("#f59e0b" if indice_medio >= 25 else "#C5A059")
    render_kpi_elite("Índice Medio Plantilla", f"{indice_medio:.0f} / 100", color_borde=col_idx)
with c_kpi4:
    sub_disp = f"{n_excl} en Enfermería / RTP" if n_excl > 0 else "Toda la plantilla apta"
    render_kpi_elite("Disponibles Evaluados", f"{n_disp}", subtitulo=sub_disp, color_borde="#0ea5e9")

st.markdown("---")

if not df_disp.empty:
    # ==========================================
    # 2. MATRIZ SWEET SPOT Y FOCOS PRIORITARIOS
    # ==========================================
    c_graf, c_focos = st.columns([1.75, 1.25], gap="large")

    with c_graf:
        st.markdown("#### :material/track_changes: Matriz de Carga (Sweet Spot) — Jugadores Disponibles")
        fig_matrix = px.scatter(
            df_disp,
            x="Ratio_AC",
            y="Carga_Aguda",
            color="Indice_Riesgo",
            hover_name="JUGADOR",
            text="JUGADOR",
            hover_data={
                "Semaforo": True,
                "Banderas_Txt": True,
                "Motivos": True,
                "Indice_Riesgo": True,
                "Ratio_AC": ":.2f",
                "Carga_Aguda": ":.0f",
            },
            color_continuous_scale=["#10b981", "#f59e0b", "#ef4444"],
            range_color=[0, 80],
            labels={
                "Ratio_AC": "Ratio Agudo/Crónico (A/C)",
                "Carga_Aguda": "Carga Aguda EWMA (UA)",
                "Indice_Riesgo": "Índice (0-100)",
            },
        )
        fig_matrix.update_traces(textposition="top center", marker=dict(size=12, line=dict(width=1, color="#0b0e14")))

        max_carga = float(df_disp["Carga_Aguda"].max()) * 1.2 if df_disp["Carga_Aguda"].max() > 0 else 3500.0
        max_x = max(float(df_disp["Ratio_AC"].max()) * 1.1, 1.9)
        fig_matrix.add_shape(type="rect", x0=0.8, x1=1.3, y0=0, y1=max_carga, fillcolor="#10b981", opacity=0.14, line_width=0, layer="below")
        fig_matrix.add_annotation(x=1.05, y=max_carga * 0.92, text="SWEET SPOT", showarrow=False, font=dict(color="#10b981", size=11, weight="bold"))
        fig_matrix.add_shape(type="rect", x0=1.5, x1=max_x, y0=0, y1=max_carga, fillcolor="#ef4444", opacity=0.10, line_width=0, layer="below")
        fig_matrix.add_annotation(x=min(1.70, max_x - 0.1), y=max_carga * 0.92, text="ZONA ALTA A/C", showarrow=False, font=dict(color="#ef4444", size=11, weight="bold"))

        fig_matrix.update_layout(height=410, margin=dict(l=10, r=10, t=25, b=10))
        st.plotly_chart(fig_matrix, use_container_width=True)

    with c_focos:
        st.markdown("#### :material/warning: Focos Prioritarios")
        df_focos = df_disp[df_disp["Semaforo"].isin(["Alto", "Moderado"])].head(4)
        if df_focos.empty:
            st.success(":material/check_circle: Ningún jugador disponible en Riesgo Alto ni Moderado.")
        else:
            for _, row in df_focos.iterrows():
                jug_al = row["JUGADOR"]
                sem = row["Semaforo"]
                idx_val = int(row["Indice_Riesgo"])
                col_al = "#ef4444" if sem == "Alto" else "#f59e0b"
                hist_7d = row["Hist_Carga_7d"] or [0.0, 0.0]
                max_h = max(max(hist_7d), 1.0)
                n_pts = max(len(hist_7d) - 1, 1)
                pts_spark = " ".join(
                    f"{idx_s * (110.0 / n_pts):.1f},{24.0 - (val_s / max_h * 20.0):.1f}"
                    for idx_s, val_s in enumerate(hist_7d)
                )

                badges_mot = "".join(
                    f'<span style="display:inline-block; background:{"rgba(239,68,68,0.16)" if b["lvl"]=="rojo" else "rgba(245,158,11,0.16)"}; '
                    f'color:{"#fca5a5" if b["lvl"]=="rojo" else "#fde68a"}; border:1px solid {"#ef444455" if b["lvl"]=="rojo" else "#f59e0b55"}; '
                    f'font-size:0.70rem; font-weight:700; padding:2px 7px; border-radius:999px; margin:2px 4px 2px 0;">{esc_html(b["motivo"])}</span>'
                    for b in row["Detalle_Banderas"]
                    if b["lvl"] in ("rojo", "amarillo")
                )

                card_html = (
                    f'<div style="background: radial-gradient(120% 100% at 100% 0%, {col_al}18 0%, #111318 70%); '
                    f'border: 1px solid rgba(255,255,255,0.08); border-left: 4px solid {col_al}; padding: 12px 14px; border-radius: 10px; margin-bottom: 10px;">'
                    f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">'
                    f'<div>'
                    f'<strong style="color:#f8fafc; font-size:0.98rem;">{esc_html(jug_al)}</strong>'
                    f'<div style="color:{col_al}; font-size:0.72rem; font-weight:800; text-transform:uppercase;">{esc_html(sem)} • {esc_html(row["Banderas_Txt"])}</div>'
                    f'</div>'
                    f'<div style="text-align:right;">'
                    f'<span class="font-mono-hud" style="color:{col_al}; font-size:1.15rem; font-weight:800;">{idx_val}/100</span>'
                    f'<svg width="110" height="26" style="display:block; margin-top:2px;"><polyline fill="none" stroke="#C5A059" stroke-width="2" points="{pts_spark}"/></svg>'
                    f'</div>'
                    f'</div>'
                    f'<div style="margin-top:4px;">{badges_mot}</div>'
                    f'</div>'
                )
                st.markdown(card_html, unsafe_allow_html=True)

    st.markdown("---")

    # ==========================================
    # 3. TABLA COMPLETA DE JUGADORES DISPONIBLES
    # ==========================================
    st.markdown("#### :material/list_alt: Evaluación Explicable de la Plantilla Disponible")
    st.caption("Ordenado por semáforo, índice relativo (0–100) y banderas activas.")

    def _fmt_semaforo(s):
        if s == "Alto":
            return "Alto"
        if s == "Moderado":
            return "Moderado"
        return "Bajo"

    def _fmt_zwell(z):
        if z is None or pd.isna(z):
            return "S/D"
        return f"{float(z):+.2f}" if abs(float(z)) > 0 else "0.00"

    def _fmt_vmax(d, tiene_gps):
        if not tiene_gps or d is None or pd.isna(d):
            return "Sin historial GPS"
        return f"{int(d)} d"

    df_tabla = pd.DataFrame({
        "Deportista": df_disp["JUGADOR"],
        "Semáforo": df_disp["Semaforo"].map(_fmt_semaforo),
        "Índice (0-100)": df_disp["Indice_Riesgo"].astype(int),
        "Banderas": df_disp["Banderas_Txt"],
        "Motivos Activados": df_disp["Motivos"],
        "A/C (Int)": df_disp["Ratio_AC"],
        "A/C (HSR)": df_disp["Ratio_AC_HSR"],
        "Strain (7d)": df_disp["Strain_7d"],
        "Z-Wellness": [ _fmt_zwell(z) for z in df_disp["Z_Wellness"] ],
        "Días sin >85% VMax": [ _fmt_vmax(d, g) for d, g in zip(df_disp["Dias_Sin_VMax"], df_disp["Tiene_Historial_GPS"]) ],
    })

    st.dataframe(
        df_tabla,
        column_config={
            "Deportista": st.column_config.TextColumn("Deportista", width="medium"),
            "Semáforo": st.column_config.TextColumn("Semáforo", width="small"),
            "Índice (0-100)": st.column_config.ProgressColumn(
                "Índice Relativo",
                help="Puntuación explicable (0-100) derivada de las 6 banderas activas.",
                format="%d / 100",
                min_value=0,
                max_value=100,
            ),
            "Banderas": st.column_config.TextColumn("Banderas", width="small"),
            "Motivos Activados": st.column_config.TextColumn("Motivos Activados", width="large"),
            "A/C (Int)": st.column_config.NumberColumn("A/C (Int)", format="%.2f"),
            "A/C (HSR)": st.column_config.NumberColumn("A/C (HSR)", format="%.2f"),
            "Strain (7d)": st.column_config.NumberColumn("Strain (7d)", format="%.0f UA"),
            "Z-Wellness": st.column_config.TextColumn("Z-Wellness"),
            "Días sin >85% VMax": st.column_config.TextColumn("Días sin >85% VMax"),
        },
        hide_index=True,
        use_container_width=True,
    )

    st.markdown("---")

    # ==========================================
    # 4. INSPECCIÓN POR JUGADOR (LAS 6 BANDERAS)
    # ==========================================
    st.markdown("#### :material/search: Desglose de las 6 Banderas por Jugador")
    sel_jug = st.selectbox("Selecciona un jugador disponible para ver sus 6 banderas:", df_disp["JUGADOR"].tolist())
    fila_sel = df_disp[df_disp["JUGADOR"] == sel_jug].iloc[0]

    b_list = fila_sel["Detalle_Banderas"]
    for fila_idx in (0, 3):
        cols_b = st.columns(3)
        for col_offset in range(3):
            b_item = b_list[fila_idx + col_offset]
            lvl = b_item["lvl"]
            b_col = "#ef4444" if lvl == "rojo" else ("#f59e0b" if lvl == "amarillo" else "#10b981")
            b_ico_name = "error" if lvl == "rojo" else ("warning" if lvl == "amarillo" else "check_circle")
            b_ico = material_icon(b_ico_name, size="1rem", color=b_col)
            cols_b[col_offset].markdown(
                f'<div style="background:#111318; border:1px solid #1c1f26; border-left:4px solid {b_col}; border-radius:8px; padding:12px; margin-bottom:10px; height:100%;">'
                f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">'
                f'<strong style="color:#f8fafc; font-size:0.85rem; display:inline-flex; align-items:center; gap:6px;">{b_ico} {esc_html(b_item["nombre"])}</strong>'
                f'<span class="font-mono-hud" style="color:{b_col}; font-size:0.78rem; font-weight:800;">+{b_item["pts"]} pts</span>'
                f'</div>'
                f'<p style="color:#94a3b8; font-size:0.8rem; margin:0; line-height:1.35;">{esc_html(b_item["motivo"])}</p>'
                f'</div>',
                unsafe_allow_html=True,
            )

# ==========================================
# 5. BLOQUE SEPARADO: ENFERMERÍA Y READAPTACIÓN (RTP)
# ==========================================
if excluidos_medicos:
    st.markdown("---")
    st.markdown("#### :material/healing: Enfermería y Readaptación (RTP) — Excluidos del Ranking Preventivo")
    st.caption(
        "Los jugadores lesionados o en proceso de readaptación se separan aquí para evitar falsas alertas de grupo "
        "y se monitorizan desde el módulo específico de Lesiones / Protocolo RTP."
    )
    df_excl = pd.DataFrame(excluidos_medicos).sort_values(by=["Estado", "JUGADOR"])
    st.dataframe(df_excl, hide_index=True, use_container_width=True)
