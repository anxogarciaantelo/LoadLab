import streamlit as st
import pandas as pd
import numpy as np
from datetime import date, datetime, timedelta
import plotly.express as px
import plotly.graph_objects as go
from collections import Counter

# Importar nuestras herramientas y base de datos compartida
from utils.math_helpers import *
from utils.pdf_generator import *
from database.db_manager import *

# --- COMPROBACIÓN DE SEGURIDAD Y SESIÓN ---
if not st.session_state.get("autenticado", False) or not st.session_state.get("equipo_seleccionado", False):
    st.warning(":material/warning: La sesión ha expirado o no se ha seleccionado un equipo. Por favor, vuelve a iniciar sesión.")
    if st.button("Ir al Login principal"):
        st.session_state.clear()
        st.rerun()
    st.stop()

aplicar_color_sidebar()

st.subheader(":material/scale: Antropometría y Composición Corporal")

tab_antro_res, tab_antro_jug, tab_antro_up, tab_antro_edit = st.tabs([
    ":material/analytics: Resumen Analítico", 
    ":material/accessibility_new: Jugadores", 
    ":material/upload_file: Cargar Datos", 
    ":material/edit_document: Editar Registros"
])

antro_data = st.session_state.get("antropometria", [])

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
        <p style="color: #f8fafc; font-size: 0.75rem; font-weight: 800; margin: 0 0 8px 0; text-transform: uppercase; letter-spacing: 0.5px; line-height: 1.1; text-align: left;">{titulo}</p>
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
        
        df_antro['fecha_dt'] = pd.to_datetime(df_antro['fecha'])
        df_antro['Mes_Num'] = df_antro['fecha_dt'].dt.month
        df_antro['Mes'] = df_antro['Mes_Num'].map(meses_esp)
        
        df_antro['Suma_Pliegues'] = df_antro['P_Tricipital'] + df_antro['P_Subescapular'] + df_antro['P_Suprailiaco'] + df_antro['P_Abdominal']
        df_antro['% Graso'] = (df_antro['Suma_Pliegues'] * 0.1537) + 5.783
        df_antro['Kg Magros'] = df_antro['Peso'] - (df_antro['Peso'] * (df_antro['% Graso'] / 100))
        
        dict_pos = {limpiar_nombre(j['JUGADOR']): j['POS'] for j in st.session_state.plantilla}
        df_antro['POS'] = df_antro['jugador'].map(lambda x: dict_pos.get(limpiar_nombre(x), "N/A"))

        with st.expander(":material/filter_alt: Filtros Antropométricos", expanded=False):
            ca1, ca2, ca3, ca4 = st.columns(4)
            
            jugs_unicos = ["TODOS"] + sorted(df_antro['jugador'].unique())
            filtro_jug = ca1.selectbox("Jugador:", jugs_unicos, key="ant_jug")
            
            filtro_pos = ca2.selectbox("Posición:", ["TODOS", "POR", "DEF", "MED", "ATA"], key="ant_pos")
            
            orden_temp = ["Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio"]
            meses_presentes = df_antro['Mes'].dropna().unique()
            meses_unicos = ["TODOS Anual"] + [m for m in orden_temp if m in meses_presentes]
            filtro_mes = ca3.selectbox("Mes:", meses_unicos, key="ant_mes")
            
            df_filt = df_antro.copy()
            if filtro_jug != "TODOS": df_filt = df_filt[df_filt['jugador'] == filtro_jug]
            if filtro_pos != "TODOS": df_filt = df_filt[df_filt['POS'] == filtro_pos]
            
            if filtro_mes != "TODOS Anual": 
                df_filt = df_filt[df_filt['Mes'] == filtro_mes]
                fechas_mes = sorted(df_filt['fecha'].dropna().unique())
                if fechas_mes:
                    opciones_fecha = ["Promedio"]
                    for i, f in enumerate(fechas_mes):
                        opciones_fecha.append(f"Medición {i+1} ({f})")
                    
                    filtro_fecha = ca4.selectbox("Medición exacta:", opciones_fecha, key="ant_fecha")
                    
                    if filtro_fecha != "Promedio":
                        fecha_seleccionada = filtro_fecha.split("(")[1].replace(")", "")
                        df_filt = df_filt[df_filt['fecha'] == fecha_seleccionada]
            else:
                ca4.selectbox("Medición exacta:", ["-"], disabled=True)
        
        if df_filt.empty:
            st.warning("No hay datos para esta combinación.")
        else:
            df_filt_clean = df_filt.replace({'Suma_Pliegues': 0, 'Per_Pecho': 0, 'Per_Cintura': 0, 'Per_Cadera': 0, 'Per_Muslo_D': 0, 'Per_Muslo_I': 0, 'Per_Pierna_D': 0, 'Per_Pierna_I': 0, 'Per_Biceps_D': 0, 'Per_Biceps_I': 0}, np.nan)

            kpi_peso = df_filt_clean['Peso'].mean()
            kpi_grasa = df_filt_clean['% Graso'].mean()
            kpi_magro = df_filt_clean['Kg Magros'].mean()
            kpi_pliegues = df_filt_clean['Suma_Pliegues'].mean()
            
            prom_pecho = df_filt_clean['Per_Pecho'].mean()
            prom_cintura = df_filt_clean['Per_Cintura'].mean()
            prom_cadera = df_filt_clean['Per_Cadera'].mean()
            prom_muslo_d = df_filt_clean['Per_Muslo_D'].mean()
            prom_muslo_i = df_filt_clean['Per_Muslo_I'].mean()
            prom_pierna_d = df_filt_clean['Per_Pierna_D'].mean()
            prom_pierna_i = df_filt_clean['Per_Pierna_I'].mean()
            prom_biceps_d = df_filt_clean['Per_Biceps_D'].mean()
            prom_biceps_i = df_filt_clean['Per_Biceps_I'].mean()
            
            st.markdown("#### :material/track_changes: Promedios del Filtro")
            from utils.math_helpers import render_kpi_elite
            k1, k2, k3, k4 = st.columns(4)
            with k1: render_kpi_elite("Peso Medio", f"{kpi_peso:.1f} kg" if pd.notna(kpi_peso) else "-", color_borde="#00b4d8")
            with k2: render_kpi_elite("% Graso (Faulkner)", f"{kpi_grasa:.2f} %" if pd.notna(kpi_grasa) else "-", color_borde="#ff4b4b")
            with k3: render_kpi_elite("Masa Magra", f"{kpi_magro:.1f} kg" if pd.notna(kpi_magro) else "-", color_borde="#10b981")
            with k4: render_kpi_elite("∑ Pliegues", f"{kpi_pliegues:.1f} mm" if pd.notna(kpi_pliegues) else "-", color_borde="#f59e0b")
            
            st.markdown("<br>", unsafe_allow_html=True)
            p1, p2, p3, p4, p5, p6 = st.columns(6)
            with p1: render_kpi_elite("Pecho", f"{prom_pecho:.1f} cm" if pd.notna(prom_pecho) else "-", color_borde="#C5A059")
            with p2: render_kpi_elite("Cintura", f"{prom_cintura:.1f} cm" if pd.notna(prom_cintura) else "-", color_borde="#C5A059")
            with p3: render_kpi_elite("Cadera", f"{prom_cadera:.1f} cm" if pd.notna(prom_cadera) else "-", color_borde="#C5A059")
            with p4: render_kpi_perimetro_doble("Muslo", prom_muslo_d, prom_muslo_i)
            with p5: render_kpi_perimetro_doble("Pierna", prom_pierna_d, prom_pierna_i)
            with p6: render_kpi_perimetro_doble("Bíceps", prom_biceps_d, prom_biceps_i)
            
            # ==========================================
            # NUEVO: CUADRANTE DE COMPOSICIÓN CORPORAL (FFMI)
            # ==========================================
            st.markdown("---")
            st.markdown("#### :material/track_changes: Cuadrante de Composición Corporal (Último Pesaje)")
            st.caption("Relación entre % Graso y el Índice de Masa Libre de Grasa (FFMI). Aísla la masa muscular real anulando el sesgo de la estatura del jugador.")

            # 1. Obtener la altura de los jugadores desde la plantilla
            dict_altura = {limpiar_nombre(p['JUGADOR']): safe_float(p.get('altura', 175)) for p in st.session_state.plantilla}

            # 2. Calcular los datos matemáticos del jugador (Respeta la Medición exacta si se seleccionó, o hace la media matemática si es Promedio)
            df_latest = df_filt_clean.groupby(['jugador', 'POS'])[['Peso', '% Graso', 'Kg Magros']].mean().reset_index()

            # 3. Calcular FFMI (Kg Magros / (Altura en metros)^2)
            def calcular_ffmi(row):
                altura_cm = dict_altura.get(limpiar_nombre(row['jugador']), 175)
                altura_m = altura_cm / 100.0
                if altura_m > 0 and row['Kg Magros'] > 0:
                    return row['Kg Magros'] / (altura_m ** 2)
                return 0.0

            df_latest['FFMI'] = df_latest.apply(calcular_ffmi, axis=1)
            df_latest_valid = df_latest[df_latest['FFMI'] > 0].copy()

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

                # --- NUEVO: ZONA OBJETIVO ÉLITE ---
                fig_quad.add_shape(
                    type="rect",
                    x0=7.5, x1=10.0,
                    y0=20.0, y1=23.0,
                    fillcolor="green",
                    opacity=0.15,
                    line_width=2,
                    line_color="green",
                    layer="below"
                )
                fig_quad.add_annotation(
                    x=8.75, y=23.3, 
                    text="ZONA ÉLITE", 
                    showarrow=False, 
                    font=dict(color="green", size=12, weight="bold")
                )

                # Líneas divisorias (Cuadrantes) usando la media del grupo filtrado
                fig_quad.add_vline(x=media_grasa, line_dash="dot", line_color="gray", opacity=0.7)
                fig_quad.add_hline(y=media_ffmi, line_dash="dot", line_color="gray", opacity=0.7)

                fig_quad.update_layout(
                    xaxis_title="% Grasa (Faulkner)",
                    yaxis_title="FFMI (Índice de Masa Magra)",
                    height=550,
                    margin=dict(l=20, r=20, t=40, b=20),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)"
                )

                # Anotaciones descriptivas sutiles en las esquinas
                fig_quad.add_annotation(x=0.02, y=0.98, xref="paper", yref="paper", text="↑ Musculados / Finos ↓", showarrow=False, font=dict(color="gray", size=10), opacity=0.6)
                fig_quad.add_annotation(x=0.98, y=0.98, xref="paper", yref="paper", text="↑ Musculados / Pesados ↑", showarrow=False, font=dict(color="gray", size=10), opacity=0.6)
                fig_quad.add_annotation(x=0.02, y=0.02, xref="paper", yref="paper", text="↓ Ligeros / Finos ↓", showarrow=False, font=dict(color="gray", size=10), opacity=0.6)
                fig_quad.add_annotation(x=0.98, y=0.02, xref="paper", yref="paper", text="↓ Ligeros / Pesados ↑", showarrow=False, font=dict(color="gray", size=10), opacity=0.6)

                st.plotly_chart(fig_quad, use_container_width=True, key="antro_quadrant")
            else:
                st.info("No hay suficientes datos válidos (peso y altura en la plantilla) para generar el cuadrante.")

            st.markdown("---")
            st.markdown("#### :material/insights: Evolución Mensual: Peso y % Graso")
            
            meses_temporada = ["Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio"]
            df_evo = df_filt_clean.groupby('Mes')[['Peso', '% Graso', 'Kg Magros']].mean().reindex(meses_temporada).reset_index()
            
            cg_peso, cg_grasa = st.columns(2)
            with cg_peso:
                fig_peso = px.bar(df_evo, x='Mes', y='Peso', title="Evolución Peso (kg)", color_discrete_sequence=['#00b4d8'])
                fig_peso.update_yaxes(range=[60, 100])
                fig_peso.update_xaxes(categoryorder='array', categoryarray=meses_temporada)
                fig_peso.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_peso, use_container_width=True, key="res_peso")
            
            with cg_grasa:
                fig_grasa = px.bar(df_evo, x='Mes', y='% Graso', title="Evolución % Graso", color_discrete_sequence=['#ff4b4b'])
                fig_grasa.update_yaxes(range=[8, 13])
                fig_grasa.update_xaxes(categoryorder='array', categoryarray=meses_temporada)
                fig_grasa.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_grasa, use_container_width=True, key="res_grasa")

            st.markdown("---")
            st.markdown("#### :material/straighten: Evolución de Perímetros")
            df_evo_per = df_filt_clean.groupby('Mes')[['Per_Pecho', 'Per_Cintura', 'Per_Cadera', 'Per_Muslo_D', 'Per_Muslo_I', 'Per_Pierna_D', 'Per_Pierna_I', 'Per_Biceps_D', 'Per_Biceps_I']].mean().reindex(meses_temporada).reset_index()

            cp1, cp2 = st.columns(2)
            with cp1:
                fig_p1 = go.Figure()
                fig_p1.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Pecho'], name='Pecho', mode='lines+markers', connectgaps=True))
                fig_p1.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Biceps_D'], name='Bíceps D', mode='lines+markers', connectgaps=True))
                fig_p1.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Biceps_I'], name='Bíceps I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                fig_p1.update_layout(title="Pecho y Bíceps", xaxis=dict(categoryorder='array', categoryarray=meses_temporada), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_p1, use_container_width=True, key="res_per_1")
                
            with cp2:
                fig_p2 = go.Figure()
                fig_p2.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Cintura'], name='Cintura', mode='lines+markers', connectgaps=True))
                fig_p2.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Cadera'], name='Cadera', mode='lines+markers', connectgaps=True))
                fig_p2.update_layout(title="Cintura y Cadera", xaxis=dict(categoryorder='array', categoryarray=meses_temporada), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_p2, use_container_width=True, key="res_per_2")

            cp3, cp4 = st.columns(2)
            with cp3:
                fig_p3 = go.Figure()
                fig_p3.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Muslo_D'], name='Muslo D', mode='lines+markers', connectgaps=True))
                fig_p3.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Muslo_I'], name='Muslo I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                fig_p3.update_layout(title="Muslo (D/I)", xaxis=dict(categoryorder='array', categoryarray=meses_temporada), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_p3, use_container_width=True, key="res_per_3")
                
            with cp4:
                fig_p4 = go.Figure()
                fig_p4.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Pierna_D'], name='Pierna D', mode='lines+markers', connectgaps=True))
                fig_p4.add_trace(go.Scatter(x=df_evo_per['Mes'], y=df_evo_per['Per_Pierna_I'], name='Pierna I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                fig_p4.update_layout(title="Pierna (D/I)", xaxis=dict(categoryorder='array', categoryarray=meses_temporada), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_p4, use_container_width=True, key="res_per_4")

with tab_antro_jug:
    if not st.session_state.plantilla:
        st.info("Primero debes añadir jugadores en la sección 'Plantilla'.")
    elif not antro_data:
        st.info("Sube primero un archivo Excel con pesajes en la pestaña 'Cargar Datos'.")
    else:
        nombres_plantilla = sorted([j["JUGADOR"] for j in st.session_state.plantilla])
        jugador_seleccionado = st.selectbox("Selecciona un jugador para ver su perfil antropométrico:", nombres_plantilla)
        
        # --- NUEVO: FOTO Y ENCABEZADO DEL JUGADOR ---
        jugador_datos = next((j for j in st.session_state.plantilla if j["JUGADOR"] == jugador_seleccionado), None)
        
        st.markdown("<br>", unsafe_allow_html=True)
        col_img, col_info = st.columns([1, 4])
        with col_img:
            if jugador_datos and jugador_datos.get("foto"):
                try:
                    img_src = jugador_datos["foto"] if str(jugador_datos["foto"]).startswith("http") else f"data:image/jpeg;base64,{jugador_datos['foto']}"
                    st.markdown(f'<img src="{img_src}" style="width:100%; max-width:130px; border-radius:12px; box-shadow: 0 4px 10px rgba(0,0,0,0.1);">', unsafe_allow_html=True)
                except:
                    st.markdown('<div style="margin-bottom: 5px; line-height: 1; display: flex; justify-content: center;"><span class="material-symbols-rounded" style="font-size: 70px; color: #64748b;">person</span></div>', unsafe_allow_html=True)
            else:
                st.markdown('<div style="margin-bottom: 5px; line-height: 1; display: flex; justify-content: center;"><span class="material-symbols-rounded" style="font-size: 70px; color: #64748b;">person</span></div>', unsafe_allow_html=True)
        with col_info:
            st.markdown(f"<h2 style='margin-bottom: 0px;'>{jugador_seleccionado}</h2>", unsafe_allow_html=True)
            if jugador_datos:
                st.caption(f"**{jugador_datos.get('pos_1', jugador_datos.get('POS', ''))}** | Edad: {jugador_datos.get('edad', '-')} | Altura: {jugador_datos.get('altura', '-')} cm")
        
        st.markdown("---")
        
        df_antro = st.session_state.df_antropometria.copy()
        df_antro['fecha_dt'] = pd.to_datetime(df_antro['fecha'])
        df_jug_antro = df_antro[df_antro['jugador'] == jugador_seleccionado].sort_values('fecha_dt', ascending=False)
        
        if df_jug_antro.empty:
            st.warning(f"No hay registros antropométricos para {jugador_seleccionado}.")
        else:
            df_jug_antro['Suma_Pliegues'] = df_jug_antro['P_Tricipital'] + df_jug_antro['P_Subescapular'] + df_jug_antro['P_Suprailiaco'] + df_jug_antro['P_Abdominal']
            df_jug_antro['% Graso'] = (df_jug_antro['Suma_Pliegues'] * 0.1537) + 5.783
            df_jug_antro['Kg Magros'] = df_jug_antro['Peso'] - (df_jug_antro['Peso'] * (df_jug_antro['% Graso'] / 100))
            
            ultimo_pesaje = df_jug_antro.iloc[0]
            
            # --- NUEVO: KPIs EN TARJETAS Y TÍTULOS MODIFICADOS ---
            with st.container(border=True):
                st.markdown(f"#### :material/scale: Análisis Estructural y Objetivos ({ultimo_pesaje['fecha']})")
                
                peso_actual = safe_float(ultimo_pesaje['Peso'])
                grasa_actual = safe_float(ultimo_pesaje['% Graso'])
                masa_magra_actual = safe_float(ultimo_pesaje['Kg Magros'])
                altura_cm = safe_float(jugador_datos.get('altura', 175)) if jugador_datos else 175
                altura_m = altura_cm / 100.0
                
                ffmi_actual = masa_magra_actual / (altura_m ** 2) if altura_m > 0 else 21.0
                ffmi_base = min(max(ffmi_actual, 20.0), 23.0)
                ffmi_min = max(20.0, ffmi_base - 0.3)
                ffmi_max = min(23.0, ffmi_base + 0.3)
                grasa_min, grasa_max = 8.0, 9.5
                
                peso_min = (ffmi_min * (altura_m ** 2)) / (1 - (grasa_min / 100))
                peso_max = (ffmi_max * (altura_m ** 2)) / (1 - (grasa_max / 100))
                
                def evaluar_objetivo(actual, v_min, v_max, unidad):
                    if actual < v_min:
                        return f"<span style='color:#f59e0b;'><span class='material-symbols-rounded' style='vertical-align: text-bottom; font-size: 1rem;'>warning</span> Faltan {v_min - actual:.1f} {unidad}</span>"
                    elif actual > v_max:
                        return f"<span style='color:#ef4444;'><span class='material-symbols-rounded' style='vertical-align: text-bottom; font-size: 1rem;'>error</span> Sobran {actual - v_max:.1f} {unidad}</span>"
                    return "<span style='color:#10b981;'><span class='material-symbols-rounded' style='vertical-align: text-bottom; font-size: 1rem;'>check_circle</span> En rango</span>"

                est_peso = evaluar_objetivo(peso_actual, peso_min, peso_max, "kg")
                est_grasa = evaluar_objetivo(grasa_actual, grasa_min, grasa_max, "%")
                
                def render_recomendacion(titulo, v_min, v_max, unidad, estado_html):
                    return f"""
                    <div style="background: #111318; border: 1px solid #1c1f26; border-left: 4px solid #C5A059; padding: 10px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.15); height: 100%; display: flex; flex-direction: column; justify-content: center;">
                        <span style="color: #94a3b8; font-size: 0.75rem; font-weight: 800; text-transform: uppercase; margin-bottom: 4px;">{titulo}</span>
                        <span style="color: #f8fafc; font-size: 1.1rem; font-weight: 800;">{v_min:.1f} - {v_max:.1f} {unidad}</span>
                        <div style="margin-top: 4px; font-size: 0.8rem; font-weight: 800;">{estado_html}</div>
                    </div>
                    """
                
                k1, k2, k3, k4, r1, r2 = st.columns([1, 1, 1, 1, 1.5, 1.5])
                with k1: render_kpi_elite("Peso", f"{ultimo_pesaje['Peso']:.1f} kg", color_borde="#00b4d8")
                with k2: render_kpi_elite("% Graso", f"{ultimo_pesaje['% Graso']:.2f} %", color_borde="#ff4b4b")
                with k3: render_kpi_elite("Magra", f"{ultimo_pesaje['Kg Magros']:.1f} kg", color_borde="#10b981")
                with k4: render_kpi_elite("Pliegues", f"{ultimo_pesaje['Suma_Pliegues']:.1f} mm", color_borde="#f59e0b")
                
                with r1: st.markdown(render_recomendacion("Ideal Peso", peso_min, peso_max, "kg", est_peso), unsafe_allow_html=True)
                with r2: st.markdown(render_recomendacion("Ideal Grasa", grasa_min, grasa_max, "%", est_grasa), unsafe_allow_html=True)

            with st.container(border=True):
                st.markdown("#### :material/straighten: Perímetros y Asimetrías")
                ultimo_valido = {}
                para_buscar = ['Per_Pecho', 'Per_Cintura', 'Per_Cadera', 'Per_Muslo_D', 'Per_Muslo_I', 'Per_Pierna_D', 'Per_Pierna_I', 'Per_Biceps_D', 'Per_Biceps_I']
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
            
            st.markdown("---")
            st.markdown("#### :material/insights: Evolución Histórica: Peso y % Graso")
            
            df_jug_antro_clean = df_jug_antro.replace({'Suma_Pliegues': 0, 'Per_Pecho': 0, 'Per_Cintura': 0, 'Per_Cadera': 0, 'Per_Muslo_D': 0, 'Per_Muslo_I': 0, 'Per_Pierna_D': 0, 'Per_Pierna_I': 0, 'Per_Biceps_D': 0, 'Per_Biceps_I': 0}, np.nan)
            df_jug_antro_clean['Mes_Num'] = df_jug_antro_clean['fecha_dt'].dt.month
            df_jug_antro_clean['Mes'] = df_jug_antro_clean['Mes_Num'].map(meses_esp)
            
            meses_temporada = ["Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio"]
            df_evo_jug = df_jug_antro_clean.groupby('Mes')[['Peso', '% Graso']].mean().reindex(meses_temporada).reset_index()
            
            cg_peso_j, cg_grasa_j = st.columns(2)
            with cg_peso_j:
                fig_peso_j = px.bar(df_evo_jug, x='Mes', y='Peso', title="Evolución Peso (kg)", color_discrete_sequence=['#00b4d8'])
                fig_peso_j.update_yaxes(range=[60, 100])
                fig_peso_j.update_xaxes(categoryorder='array', categoryarray=meses_temporada)
                fig_peso_j.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_peso_j, use_container_width=True, key=f"jug_peso_{jugador_seleccionado}")
                
            with cg_grasa_j:
                fig_grasa_j = px.bar(df_evo_jug, x='Mes', y='% Graso', title="Evolución % Graso", color_discrete_sequence=['#ff4b4b'])
                fig_grasa_j.update_yaxes(range=[7, 15])
                fig_grasa_j.update_xaxes(categoryorder='array', categoryarray=meses_temporada)
                fig_grasa_j.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_grasa_j, use_container_width=True, key=f"jug_grasa_{jugador_seleccionado}")

            st.markdown("---")
            st.markdown("#### :material/straighten: Evolución Histórica de Perímetros")
            df_evo_per_j = df_jug_antro_clean.groupby('Mes')[['Per_Pecho', 'Per_Cintura', 'Per_Cadera', 'Per_Muslo_D', 'Per_Muslo_I', 'Per_Pierna_D', 'Per_Pierna_I', 'Per_Biceps_D', 'Per_Biceps_I']].mean().reindex(meses_temporada).reset_index()

            cp1_j, cp2_j = st.columns(2)
            with cp1_j:
                fig_p1_j = go.Figure()
                fig_p1_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Pecho'], name='Pecho', mode='lines+markers', connectgaps=True))
                fig_p1_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Biceps_D'], name='Bíceps D', mode='lines+markers', connectgaps=True))
                fig_p1_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Biceps_I'], name='Bíceps I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                fig_p1_j.update_layout(title="Pecho y Bíceps", xaxis=dict(categoryorder='array', categoryarray=meses_temporada), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_p1_j, use_container_width=True, key=f"jug_per1_{jugador_seleccionado}")
                
            with cp2_j:
                fig_p2_j = go.Figure()
                fig_p2_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Cintura'], name='Cintura', mode='lines+markers', connectgaps=True))
                fig_p2_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Cadera'], name='Cadera', mode='lines+markers', connectgaps=True))
                fig_p2_j.update_layout(title="Cintura y Cadera", xaxis=dict(categoryorder='array', categoryarray=meses_temporada), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_p2_j, use_container_width=True, key=f"jug_per2_{jugador_seleccionado}")

            cp3_j, cp4_j = st.columns(2)
            with cp3_j:
                fig_p3_j = go.Figure()
                fig_p3_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Muslo_D'], name='Muslo D', mode='lines+markers', connectgaps=True))
                fig_p3_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Muslo_I'], name='Muslo I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                fig_p3_j.update_layout(title="Muslo (D/I)", xaxis=dict(categoryorder='array', categoryarray=meses_temporada), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_p3_j, use_container_width=True, key=f"jug_per3_{jugador_seleccionado}")
                
            with cp4_j:
                fig_p4_j = go.Figure()
                fig_p4_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Pierna_D'], name='Pierna D', mode='lines+markers', connectgaps=True))
                fig_p4_j.add_trace(go.Scatter(x=df_evo_per_j['Mes'], y=df_evo_per_j['Per_Pierna_I'], name='Pierna I', mode='lines+markers', line=dict(dash='dash'), connectgaps=True))
                fig_p4_j.update_layout(title="Pierna (D/I)", xaxis=dict(categoryorder='array', categoryarray=meses_temporada), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fig_p4_j, use_container_width=True, key=f"jug_per4_{jugador_seleccionado}")

            st.markdown("#### :material/list_alt: Historial Completo")
            
            # Calcular asimetrías porcentuales para la tabla
            for part, col_d, col_i in [('Bíceps', 'Per_Biceps_D', 'Per_Biceps_I'), 
                                       ('Muslo', 'Per_Muslo_D', 'Per_Muslo_I'), 
                                       ('Pierna', 'Per_Pierna_D', 'Per_Pierna_I')]:
                val_d = pd.to_numeric(df_jug_antro[col_d], errors='coerce')
                val_i = pd.to_numeric(df_jug_antro[col_i], errors='coerce')
                ambos_validos = val_d.notna() & val_i.notna() & (val_d > 0) & (val_i > 0)
                df_jug_antro[f'Asimetría {part}'] = np.where(
                    ambos_validos,
                    (np.abs(val_d - val_i) / np.maximum(val_d, val_i)) * 100,
                    np.nan
                )
            
            columnas_mostrar = [
                'fecha', 'Peso', '% Graso', 'Kg Magros', 'Suma_Pliegues', 
                'Per_Pecho', 'Per_Cintura', 'Per_Cadera', 
                'Per_Biceps_D', 'Per_Biceps_I', 'Asimetría Bíceps', 
                'Per_Muslo_D', 'Per_Muslo_I', 'Asimetría Muslo', 
                'Per_Pierna_D', 'Per_Pierna_I', 'Asimetría Pierna'
            ]
            
            nombres_columnas = {
                'fecha': 'Fecha',
                'Kg Magros': 'Peso magro',
                'Suma_Pliegues': 'Σ pliegues',
                'Per_Pecho': 'P. Pecho',
                'Per_Cintura': 'P. Cintura',
                'Per_Cadera': 'P. Cadera',
                'Per_Biceps_D': 'P. Bíceps D',
                'Per_Biceps_I': 'P. Bíceps I',
                'Per_Muslo_D': 'P. Muslo D',
                'Per_Muslo_I': 'P. Muslo I',
                'Per_Pierna_D': 'P. Pierna D',
                'Per_Pierna_I': 'P. Pierna I'
            }
            
            # Renombramos las columnas y preparamos el DataFrame final
            df_historial = df_jug_antro[columnas_mostrar].rename(columns=nombres_columnas)
            
            # --- NUEVO: Formateo condicional para ausencias de datos ("-") ---
            cols_perimetros = ['P. Pecho', 'P. Cintura', 'P. Cadera', 'P. Bíceps D', 'P. Bíceps I', 'P. Muslo D', 'P. Muslo I', 'P. Pierna D', 'P. Pierna I']
            cols_asimetrias = ['Asimetría Bíceps', 'Asimetría Muslo', 'Asimetría Pierna']
            
           # 1. Los 0.0 en perímetros significan que no se midió, los pasamos a NaN
            df_historial[cols_perimetros] = df_historial[cols_perimetros].replace(0.0, np.nan)
            
            # Formateos condicionales y aplicación del estilo de Élite
            format_dict = {}
            def formater_0_dec(val):
                if pd.isna(val) or val == "" or val == "-": return "-"
                try: return f"{float(val):.0f}"
                except: return str(val)

            def formater_1_dec(val):
                if pd.isna(val) or val == "" or val == "-": return "-"
                try: return f"{float(val):.1f}"
                except: return str(val)
                
            for c in ['Peso', '% Graso'] + cols_asimetrias:
                format_dict[c] = formater_1_dec
            for c in ['Peso magro', 'Σ pliegues'] + cols_perimetros:
                format_dict[c] = formater_0_dec
                
            css_dark_table = "<style>.modern-dark-table { width: 100%; border-collapse: collapse; font-family: sans-serif; border-radius: 10px; overflow: hidden; box-shadow: 0 4px 15px rgba(0, 0, 0, 0.4); background-color: #111318; color: #f8fafc; margin-bottom: 20px; } .modern-dark-table thead tr { background-color: #0b0e14; color: #C5A059; } .modern-dark-table th { padding: 12px 15px; font-weight: 800; text-transform: uppercase; font-size: 0.8rem; text-align: center !important; border-bottom: 2px solid #1c1f26; } .modern-dark-table td { padding: 10px 15px; text-align: center !important; border-bottom: 1px solid #1c1f26; font-weight: 700; font-size: 0.95rem; } .modern-dark-table tbody tr:hover td { filter: brightness(1.2); }</style>"
            
            estilo_historial = (df_historial.style.hide(axis="index")
                                .format(format_dict)
                                .set_table_attributes('class="modern-dark-table"'))
            st.markdown(css_dark_table + estilo_historial.to_html(), unsafe_allow_html=True)

            # --- PREPARACIÓN DE DICCIONARIOS PARA EL PDF ---
            prom_muslo_jug = (ultimo_valido['Per_Muslo_D'] + ultimo_valido['Per_Muslo_I']) / 2 if (ultimo_valido['Per_Muslo_D']>0 and ultimo_valido['Per_Muslo_I']>0) else ultimo_valido['Per_Muslo_D'] or ultimo_valido['Per_Muslo_I']
            prom_pierna_jug = (ultimo_valido['Per_Pierna_D'] + ultimo_valido['Per_Pierna_I']) / 2 if (ultimo_valido['Per_Pierna_D']>0 and ultimo_valido['Per_Pierna_I']>0) else ultimo_valido['Per_Pierna_D'] or ultimo_valido['Per_Pierna_I']
            prom_biceps_jug = (ultimo_valido['Per_Biceps_D'] + ultimo_valido['Per_Biceps_I']) / 2 if (ultimo_valido['Per_Biceps_D']>0 and ultimo_valido['Per_Biceps_I']>0) else ultimo_valido['Per_Biceps_D'] or ultimo_valido['Per_Biceps_I']
            
            def calc_asim_str_jug(d, i):
                if d is None or i is None or pd.isna(d) or pd.isna(i) or d <= 0 or i <= 0:
                    return "-"
                dif = d - i
                pct = (abs(dif) / max(d, i)) * 100
                return f"{dif:+.1f} cm ({pct:.1f}%)"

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
            
            # --- NUEVO: CREACIÓN DEL CUADRANTE INDIVIDUAL PARA EL PDF ---
            df_quad_indiv = pd.DataFrame({
                'jugador': [jugador_seleccionado],
                '% Graso': [grasa_actual],
                'FFMI': [ffmi_actual],
                'POS': [jugador_datos.get('pos_1', jugador_datos.get('POS', '')) if jugador_datos else 'Desconocida']
            })

            fig_quad_j = px.scatter(
                df_quad_indiv, x='% Graso', y='FFMI', color='POS', text='jugador',
                color_discrete_map={"POR": "gray", "DEF": "#00b4d8", "MED": "#28a745", "ATA": "#ff4b4b"}
            )
            fig_quad_j.update_traces(textposition='top center', marker=dict(size=16, opacity=0.9, line=dict(width=2, color='DarkSlateGrey')))
            
            # Zona Élite y Cuadrantes
            fig_quad_j.add_shape(type="rect", x0=7.5, x1=10.0, y0=20.0, y1=23.0, fillcolor="green", opacity=0.15, line_width=2, line_color="green", layer="below")
            fig_quad_j.add_annotation(x=8.75, y=23.3, text="ZONA ÉLITE", showarrow=False, font=dict(color="green", size=12, weight="bold"))
            fig_quad_j.add_vline(x=10.0, line_dash="dot", line_color="gray", opacity=0.7)
            fig_quad_j.add_hline(y=20.0, line_dash="dot", line_color="gray", opacity=0.7)
            
            fig_quad_j.update_layout(
                title="Posición en el Cuadrante Élite Corporal",
                xaxis_title="% Grasa (Faulkner)", yaxis_title="FFMI (Índice de Masa Magra)",
                xaxis=dict(range=[min(5.0, grasa_actual-2), max(15.0, grasa_actual+2)]),
                yaxis=dict(range=[min(17.0, ffmi_actual-1), max(24.0, ffmi_actual+1)]),
                margin=dict(l=20, r=20, t=40, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)"
            )

            # --- DICCIONARIO DE GRÁFICOS ACTUALIZADO ---
            dict_figs_jug = {
                'peso': fig_peso_j, 'grasa': fig_grasa_j,
                'per1': fig_p1_j, 'per2': fig_p2_j,
                'per3': fig_p3_j, 'per4': fig_p4_j,
                'quadrante': fig_quad_j  # Añadimos el nuevo gráfico
            }
            # ==========================================
            # 1. DESCARGA INDIVIDUAL
            # ==========================================
            st.markdown("---")
            pdf_key = f"pdf_antro_{jugador_seleccionado}"
            
            if pdf_key not in st.session_state:
                if st.button(":material/picture_as_pdf: Generar PDF Antropométrico", use_container_width=True):
                    with st.spinner("Procesando gráficos y compilando PDF..."):
                        jugador_info = f"{jugador_datos.get('pos_1', jugador_datos.get('POS', ''))} | Edad: {jugador_datos.get('edad', '-')} | Altura: {jugador_datos.get('altura', '-')} cm" if jugador_datos else ""
                        kpis_pes = {'Peso': f"{ultimo_pesaje['Peso']:.1f} kg", 'Grasa': f"{ultimo_pesaje['% Graso']:.2f} %", 'Magra': f"{ultimo_pesaje['Kg Magros']:.1f} kg", 'Pliegues': f"{ultimo_pesaje['Suma_Pliegues']:.1f} mm"}
                        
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
                    if st.button(":material/delete: Descartar PDF", use_container_width=True):
                        del st.session_state[pdf_key]
                        st.rerun()

            # ==========================================
            # 2. DESCARGA MASIVA (TODA LA PLANTILLA EN ZIP)
            # ==========================================
            st.markdown("---")
            st.markdown("#### :material/folder_zip: Descarga Masiva (Toda la Plantilla)")
            st.caption("Genera un archivo ZIP que contendrá los informes individuales en PDF de todos los jugadores.")
            
            if st.button(":material/folder_zip: Generar ZIP con todos los informes", use_container_width=True):
                import zipfile
                import io
                
                with st.status("Generando informes para toda la plantilla...", expanded=True) as status:
                    zip_buffer = io.BytesIO()
                    
                    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                        for p in st.session_state.plantilla:
                            jug_masivo = p["JUGADOR"]
                            st.write(f"Procesando datos de {jug_masivo}...")
                            
                            df_jug_masivo = df_antro[df_antro['jugador'] == jug_masivo].sort_values('fecha_dt', ascending=False)
                            
                            if not df_jug_masivo.empty:
                                df_jug_masivo['Suma_Pliegues'] = df_jug_masivo['P_Tricipital'] + df_jug_masivo['P_Subescapular'] + df_jug_masivo['P_Suprailiaco'] + df_jug_masivo['P_Abdominal']
                                df_jug_masivo['% Graso'] = (df_jug_masivo['Suma_Pliegues'] * 0.1537) + 5.783
                                df_jug_masivo['Kg Magros'] = df_jug_masivo['Peso'] - (df_jug_masivo['Peso'] * (df_jug_masivo['% Graso'] / 100))
                                
                                ult_pesaje = df_jug_masivo.iloc[0]
                                
                                ult_valido = {}
                                for col in para_buscar:
                                    serie_val = df_jug_masivo[df_jug_masivo[col] > 0]
                                    ult_valido[col] = serie_val.iloc[0][col] if not serie_val.empty else 0.0
                                
                                p_muslo = (ult_valido['Per_Muslo_D'] + ult_valido['Per_Muslo_I']) / 2 if (ult_valido['Per_Muslo_D']>0 and ult_valido['Per_Muslo_I']>0) else ult_valido['Per_Muslo_D'] or ult_valido['Per_Muslo_I']
                                p_pierna = (ult_valido['Per_Pierna_D'] + ult_valido['Per_Pierna_I']) / 2 if (ult_valido['Per_Pierna_D']>0 and ult_valido['Per_Pierna_I']>0) else ult_valido['Per_Pierna_D'] or ult_valido['Per_Pierna_I']
                                p_biceps = (ult_valido['Per_Biceps_D'] + ult_valido['Per_Biceps_I']) / 2 if (ult_valido['Per_Biceps_D']>0 and ult_valido['Per_Biceps_I']>0) else ult_valido['Per_Biceps_D'] or ult_valido['Per_Biceps_I']

                                kpis_pes_m = {'Peso': f"{ult_pesaje['Peso']:.1f} kg", 'Grasa': f"{ult_pesaje['% Graso']:.2f} %", 'Magra': f"{ult_pesaje['Kg Magros']:.1f} kg", 'Pliegues': f"{ult_pesaje['Suma_Pliegues']:.1f} mm"}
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
                                
                                df_cl = df_jug_masivo.replace({'Suma_Pliegues': 0, 'Per_Pecho': 0, 'Per_Cintura': 0, 'Per_Cadera': 0, 'Per_Muslo_D': 0, 'Per_Muslo_I': 0, 'Per_Pierna_D': 0, 'Per_Pierna_I': 0, 'Per_Biceps_D': 0, 'Per_Biceps_I': 0}, np.nan)
                                df_cl['Mes_Num'] = df_cl['fecha_dt'].dt.month
                                df_cl['Mes'] = df_cl['Mes_Num'].map(meses_esp)
                                df_evo_m = df_cl.groupby('Mes')[['Peso', '% Graso']].mean().reindex(meses_temporada).reset_index()
                                df_per_m = df_cl.groupby('Mes')[['Per_Pecho', 'Per_Cintura', 'Per_Cadera', 'Per_Muslo_D', 'Per_Muslo_I', 'Per_Pierna_D', 'Per_Pierna_I', 'Per_Biceps_D', 'Per_Biceps_I']].mean().reindex(meses_temporada).reset_index()
                                
                                fig_pm = px.bar(df_evo_m, x='Mes', y='Peso', title="Evolución Peso (kg)", color_discrete_sequence=['#00b4d8']).update_yaxes(range=[60, 100])
                                fig_gm = px.bar(df_evo_m, x='Mes', y='% Graso', title="Evolución % Graso", color_discrete_sequence=['#ff4b4b']).update_yaxes(range=[7, 15])
                                
                                fig_per1_m = go.Figure().add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Pecho'], name='Pecho')).add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Biceps_D'], name='Bíceps D')).add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Biceps_I'], name='Bíceps I', line=dict(dash='dash'))).update_layout(title="Pecho y Bíceps")
                                fig_per2_m = go.Figure().add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Cintura'], name='Cintura')).add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Cadera'], name='Cadera')).update_layout(title="Cintura y Cadera")
                                fig_per3_m = go.Figure().add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Muslo_D'], name='Muslo D')).add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Muslo_I'], name='Muslo I', line=dict(dash='dash'))).update_layout(title="Muslo (D/I)")
                                fig_per4_m = go.Figure().add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Pierna_D'], name='Pierna D')).add_trace(go.Scatter(x=df_per_m['Mes'], y=df_per_m['Per_Pierna_I'], name='Pierna I', line=dict(dash='dash'))).update_layout(title="Pierna (D/I)")

                                # --- NUEVO: CUADRANTE INDIVIDUAL PARA EL ZIP MASIVO ---
                                altura_cm_m = safe_float(p.get('altura', 175))
                                altura_m_m = altura_cm_m / 100.0
                                grasa_actual_m = safe_float(ult_pesaje['% Graso'])
                                masa_magra_actual_m = safe_float(ult_pesaje['Kg Magros'])
                                ffmi_actual_m = masa_magra_actual_m / (altura_m_m ** 2) if altura_m_m > 0 else 21.0

                                df_quad_m = pd.DataFrame({
                                    'jugador': [jug_masivo], '% Graso': [grasa_actual_m], 'FFMI': [ffmi_actual_m], 
                                    'POS': [p.get('pos_1', p.get('POS', ''))]
                                })

                                fig_quad_m = px.scatter(
                                    df_quad_m, x='% Graso', y='FFMI', color='POS', text='jugador',
                                    color_discrete_map={"POR": "gray", "DEF": "#00b4d8", "MED": "#28a745", "ATA": "#ff4b4b"}
                                )
                                fig_quad_m.update_traces(textposition='top center', marker=dict(size=16, opacity=0.9, line=dict(width=2, color='DarkSlateGrey')))
                                fig_quad_m.add_shape(type="rect", x0=7.5, x1=10.0, y0=20.0, y1=23.0, fillcolor="green", opacity=0.15, line_width=2, line_color="green", layer="below")
                                fig_quad_m.add_annotation(x=8.75, y=23.3, text="ZONA ÉLITE", showarrow=False, font=dict(color="green", size=12, weight="bold"))
                                fig_quad_m.add_vline(x=10.0, line_dash="dot", line_color="gray", opacity=0.7)
                                fig_quad_m.add_hline(y=20.0, line_dash="dot", line_color="gray", opacity=0.7)
                                fig_quad_m.update_layout(
                                    title="Posición en el Cuadrante Élite Corporal", xaxis_title="% Grasa (Faulkner)", yaxis_title="FFMI (Índice de Masa Magra)",
                                    xaxis=dict(range=[min(5.0, grasa_actual_m-2), max(15.0, grasa_actual_m+2)]),
                                    yaxis=dict(range=[min(17.0, ffmi_actual_m-1), max(24.0, ffmi_actual_m+1)]),
                                    margin=dict(l=20, r=20, t=40, b=20)
                                )

                                # --- DICCIONARIO ACTUALIZADO ZIP ---
                                dict_figs_m = {
                                    'peso': fig_pm, 'grasa': fig_gm, 'per1': fig_per1_m, 
                                    'per2': fig_per2_m, 'per3': fig_per3_m, 'per4': fig_per4_m,
                                    'quadrante': fig_quad_m
                                }
                                
                                for part, col_d, col_i in [('Bíceps', 'Per_Biceps_D', 'Per_Biceps_I'), ('Muslo', 'Per_Muslo_D', 'Per_Muslo_I'), ('Pierna', 'Per_Pierna_D', 'Per_Pierna_I')]:
                                    val_d = pd.to_numeric(df_jug_masivo[col_d], errors='coerce')
                                    val_i = pd.to_numeric(df_jug_masivo[col_i], errors='coerce')
                                    ambos_validos = val_d.notna() & val_i.notna() & (val_d > 0) & (val_i > 0)
                                    df_jug_masivo[f'Asimetría {part}'] = np.where(
                                        ambos_validos,
                                        (np.abs(val_d - val_i) / np.maximum(val_d, val_i)) * 100,
                                        np.nan
                                    )
                                
                                df_hist_m = df_jug_masivo[columnas_mostrar].rename(columns=nombres_columnas)
                                
                                cols_numericas_m = ['Peso', '% Graso', 'Peso magro', 'Σ pliegues'] + cols_perimetros + cols_asimetrias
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
                    if st.button("🗑️ Descartar ZIP", use_container_width=True):
                        del st.session_state["zip_antro_all"]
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
    
    if st.button(":material/upload: Procesar Archivo Antropométrico") and archivo_antro is not None:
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
        if st.button(":material/save: Guardar Cambios de la Tabla"):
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
