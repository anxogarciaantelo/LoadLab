import streamlit as st
import pandas as pd
import numpy as np
from datetime import date, datetime
import uuid
import plotly.express as px
import plotly.graph_objects as go
import io
import os
import base64
import tempfile
import zipfile
from fpdf import FPDF

# Importaciones del ecosistema LoadLab
from utils.math_helpers import safe_float, limpiar_nombre, emparejar_nombre, leer_archivo_tabular, aplicar_color_sidebar, mostrar_tabla_moderna
from database.db_manager import guardar_datos

# --- COMPROBACIÓN DE SEGURIDAD Y SESIÓN ---
if not st.session_state.get("autenticado", False) or not st.session_state.get("equipo_seleccionado", False):
    st.warning(":material/warning: La sesión ha expirado o no se ha seleccionado un equipo.")
    if st.button("Ir al Login principal"):
        st.session_state.clear()
        st.rerun()
    st.stop()

aplicar_color_sidebar()

st.title(":material/fitness_center: Valoraciones Condicionales")

tab_informes, tab_nuevo, tab_reg = st.tabs([
    ":material/query_stats: Informes de valoraciones", 
    ":material/add_chart: Añadir Nueva Valoración", 
    ":material/table_view: Tabla de registros"
])
if "val_rom" not in st.session_state:
    st.session_state.val_rom = []

valoraciones = st.session_state.val_rom
jugadores = sorted([j["JUGADOR"] for j in st.session_state.get("plantilla", [])])

# --- FUNCIONES MATEMÁTICAS CIENTÍFICAS ---
def calc_asimetria(der, izq):
    if der is None or izq is None or pd.isna(der) or pd.isna(izq):
        return None
    d, i = safe_float(der), safe_float(izq)
    if d <= 0 or i <= 0:
        return None
    return (abs(d - i) / max(d, i)) * 100

def obtener_ultimo_peso_antropometria(nombre_jug, fecha_limite=None):
    antros = st.session_state.get("antropometria", [])
    if not antros or not nombre_jug:
        return 70.0
    j_clean = limpiar_nombre(nombre_jug)
    reg_jug = [a for a in antros if limpiar_nombre(a.get("jugador", "")) == j_clean and safe_float(a.get("Peso", 0)) > 0]
    if not reg_jug:
        return 70.0
    reg_jug_ord = sorted(reg_jug, key=lambda x: str(x.get("fecha", "")))
    if fecha_limite:
        reg_prev = [a for a in reg_jug_ord if str(a.get("fecha", "")) <= str(fecha_limite)]
        if reg_prev:
            return round(safe_float(reg_prev[-1]["Peso"]), 1)
    return round(safe_float(reg_jug_ord[-1]["Peso"]), 1)

def calcular_rm_cientifico(pesos, vels, peso_corp):
    validas = [(pesos[i], vels[i]) for i in range(len(pesos)) if vels[i] > 0 and pesos[i] > 0]
    
    if len(validas) > 1:
        v_array = np.array([x[1] for x in validas])
        kgs_barra = np.array([x[0] for x in validas])
        
        # Condición para saltar al método normativo: Vel mínima muy alta o puntos muy juntos
        rango_v = max(v_array) - min(v_array)
        if min(v_array) > 0.85 or rango_v < 0.15:
            # Método 2: Fórmula genérica VBT sobre la carga más pesada
            idx_max_kg = np.argmax(kgs_barra)
            kg_max = kgs_barra[idx_max_kg]
            v_max_kg = v_array[idx_max_kg]
            
            # Ecuación normativa estándar para sentadilla (100% a ~0.30 m/s | 60% a ~0.85 m/s)
            porcentaje_rm = 122.1 - (71.2 * v_max_kg)
            porcentaje_rm = max(porcentaje_rm, 10.0) # Límite de seguridad
            
            rm_estimado = kg_max / (porcentaje_rm / 100.0)
            return round(rm_estimado, 1)

        # Método 1 (Original): Regresión lineal individual con masa del sistema
        kgs_sistema = np.array([x[0] + (peso_corp * 0.89) for x in validas])
        z = np.polyfit(kgs_sistema, v_array, 1)
        slope, intercept = z[0], z[1]
        
        rm_sq_sistema = (0.30 - intercept) / slope if slope < 0 else 0
        rm_sq_barra = round(rm_sq_sistema - (peso_corp * 0.89), 1) if rm_sq_sistema > 0 else 0.0
        return max(rm_sq_barra, 0.0)
        
    # Por:
    elif len(validas) == 1:
        # Si solo hay un levantamiento, aplicamos directamente la normativa de Sentadilla
        kg_unico = validas[0][0]
        v_unica = validas[0][1]
        porcentaje_rm = 122.1 - (71.2 * v_unica)
        return round(kg_unico / (max(porcentaje_rm, 10.0) / 100.0), 1)
        
    return 0.0

def tarjeta_kpi(titulo, valor, subtitulo="", tooltip=""):
    tt_html = f" title='{tooltip}'" if tooltip else ""
    icon = " <span class='material-symbols-rounded' style='vertical-align: middle; font-size: 1.2rem; color: #C5A059;'>info</span>" if tooltip else ""
    cursor = "help" if tooltip else "default"
    st.markdown(f"""
    <div{tt_html} style="background: #111318; border: 1px solid #1c1f26; border-top: 3px solid #C5A059; border-radius: 10px; padding: 15px 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.15); height: 100%; display: flex; flex-direction: column; justify-content: center; cursor: {cursor}; margin-bottom: 15px;">
        <p style="color: #f8fafc; font-size: 1.05rem; font-weight: 800; margin: 0 0 10px 0; text-transform: uppercase; letter-spacing: 0.5px; line-height: 1.2; text-align: left;">{titulo}{icon}</p>
        <h2 style="color: #f8fafc; font-size: 1.8rem; font-weight: 800; margin: 0; line-height: 1; text-align: center;">{valor}</h2>
        {f"<p style='color: #C5A059; font-size: 0.7rem; font-weight: 600; margin: 8px 0 0 0; text-align: center;'>{subtitulo}</p>" if subtitulo else ""}
    </div>
    """, unsafe_allow_html=True)

def tarjeta_kpi_doble(titulo, val_d, val_i, lbl_d="Der", lbl_i="Izq", tooltip=""):
    tt_html = f" title='{tooltip}'" if tooltip else ""
    icon = " <span class='material-symbols-rounded' style='vertical-align: middle; font-size: 1.2rem; color: #C5A059;'>info</span>" if tooltip else ""
    cursor = "help" if tooltip else "default"
    st.markdown(f"""
    <div{tt_html} style="background: #111318; border: 1px solid #1c1f26; border-top: 3px solid #C5A059; border-radius: 10px; padding: 15px 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.15); height: 100%; display: flex; flex-direction: column; justify-content: center; cursor: {cursor}; margin-bottom: 15px;">
        <p style="color: #f8fafc; font-size: 1.05rem; font-weight: 800; margin: 0 0 10px 0; text-transform: uppercase; letter-spacing: 0.5px; line-height: 1.2; text-align: left;">{titulo}{icon}</p>
        <div style='display: flex; justify-content: space-evenly; align-items: center;'>
            <div style='text-align: center;'><span style='font-size: 0.75rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;'>{lbl_d}</span><br><span style='font-size: 1.6rem; font-weight: 800; color: #f8fafc;'>{val_d}</span></div>
            <div style='width: 1px; height: 30px; background-color: #1c1f26;'></div>
            <div style='text-align: center;'><span style='font-size: 0.75rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;'>{lbl_i}</span><br><span style='font-size: 1.6rem; font-weight: 800; color: #f8fafc;'>{val_i}</span></div>
        </div>
    </div>
    """, unsafe_allow_html=True)

def badge_asi_detallado(val, der, izq):
    if val is None or pd.isna(val):
        return "-"
    if val < 10: 
        return f"🟢 {val:.1f}% (Óptimo)"
    else:
        pierna_debil = "Derecha" if safe_float(der) < safe_float(izq) else ("Izquierda" if safe_float(izq) < safe_float(der) else "Ninguna")
        if val <= 15: 
            return f"🟡 {val:.1f}% (Precaución | Débil: {pierna_debil})"
        else: 
            return f"🔴 {val:.1f}% (Riesgo | Débil: {pierna_debil})"

def badge_hq(val): return f"🟢 {val:.2f}" if val >= 0.6 else f"🔴 {val:.2f} (Déficit)"
def badge_nkg_ext(val): return f"🟢 {val:.1f} N/kg" if val >= 4.5 else f"🔴 {val:.1f} N/kg (Débil)"
def badge_nkg_flx(val): return f"🟢 {val:.1f} N/kg" if val >= 3.5 else f"🔴 {val:.1f} N/kg (Débil)"

# ==========================================
# PESTAÑA 1: INFORMES DE VALORACIONES
# ==========================================
with tab_informes:
    st.markdown("### 📈 Informes de Valoraciones y Perfil Individual")
    
    if not jugadores or not valoraciones:
        st.info(":material/info: No hay datos suficientes para mostrar informes.")
    else:
        cf1, cf2 = st.columns(2)
        
        with cf1:
            jugadores_con_val = sorted(list(set([v.get('jugador') for v in valoraciones])))
            jug_sel = st.selectbox("1. Deportista:", options=jugadores_con_val if jugadores_con_val else ["Sin datos"])
        
        with cf2:
            val_sel_id = None
            if jug_sel and jug_sel != "Sin datos":
                vals_jugador = [v for v in valoraciones if v.get('jugador') == jug_sel]
                vals_jugador = sorted(vals_jugador, key=lambda x: x.get('fecha', ''))
                
                for i, v in enumerate(vals_jugador):
                    v['num_cronologico'] = i + 1
                
                dicc_vals = {row['id']: f"Val. {row['num_cronologico']} ({row['fecha']})" for row in vals_jugador}
                val_sel_id = st.selectbox("2. Nº Valoración:", options=[None] + list(dicc_vals.keys()), format_func=lambda x: dicc_vals[x] if x else "Seleccione informe...")
            else:
                st.selectbox("2. Nº Valoración:", options=["-"])
        
        if val_sel_id is None:
            st.info(":material/touch_app: Selecciona un deportista y su valoración para desplegar el informe exhaustivo.")
        else:
            v_data = next((v for v in vals_jugador if v['id'] == val_sel_id), None)
            peso_actual = safe_float(v_data.get('peso_corporal', 0.0))
            if peso_actual <= 0:
                peso_actual = obtener_ultimo_peso_antropometria(jug_sel, v_data.get('fecha'))

            st.markdown("---")
            st.markdown("#### :material/accessibility_new: Movilidad (Grados)")
            cm1, cm2, cm3 = st.columns(3)
            with cm1: tarjeta_kpi_doble("Rot. Ext. Cadera", v_data.get('mov_rot_ext_d', 0), v_data.get('mov_rot_ext_i', 0))
            with cm2: tarjeta_kpi_doble("Rot. Int. Cadera", v_data.get('mov_rot_int_d', 0), v_data.get('mov_rot_int_i', 0))
            with cm3: tarjeta_kpi_doble("Dorsiflexión Tobillo", v_data.get('mov_dorsi_d', 0), v_data.get('mov_dorsi_i', 0))

            asi_re = calc_asimetria(v_data.get('mov_rot_ext_d', 0), v_data.get('mov_rot_ext_i', 0))
            asi_ri = calc_asimetria(v_data.get('mov_rot_int_d', 0), v_data.get('mov_rot_int_i', 0))
            asi_dor = calc_asimetria(v_data.get('mov_dorsi_d', 0), v_data.get('mov_dorsi_i', 0))

            c_mov1, c_mov2, c_mov3 = st.columns(3)
            c_mov1.info(f"**Asimetría Rot. Ext:** {badge_asi_detallado(asi_re, v_data.get('mov_rot_ext_d', 0), v_data.get('mov_rot_ext_i', 0))}")
            c_mov2.info(f"**Asimetría Rot. Int:** {badge_asi_detallado(asi_ri, v_data.get('mov_rot_int_d', 0), v_data.get('mov_rot_int_i', 0))}")
            c_mov3.info(f"**Asimetría Dorsiflexión:** {badge_asi_detallado(asi_dor, v_data.get('mov_dorsi_d', 0), v_data.get('mov_dorsi_i', 0))}")

            st.markdown("---")
            st.markdown("#### :material/sports_gymnastics: Salto y Perfil Vectorial")
            cs1, cs2, cs3, cs4 = st.columns(4)
            
            sh_bi = safe_float(v_data.get('sh_bi', v_data.get('sj_bi', 0))) # Fallback para registros antiguos
            cmj_bi = safe_float(v_data.get('cmj_bi', 0))
            cmj_d, cmj_i = v_data.get('cmj_uni_d', 0), v_data.get('cmj_uni_i', 0)
            sh_d, sh_i = v_data.get('sh_d', 0), v_data.get('sh_i', 0)
            
            with cs1: tarjeta_kpi("Salto Horiz. Bilateral", f"{sh_bi} cm")
            with cs2: tarjeta_kpi("CMJ Bilateral", f"{cmj_bi} cm")
            with cs3: tarjeta_kpi_doble("CMJ Unilateral", f"{cmj_d} cm", f"{cmj_i} cm")
            with cs4: tarjeta_kpi_doble("Salto Horiz. Unilateral", f"{sh_d} cm", f"{sh_i} cm")
            
            asi_cmj = calc_asimetria(cmj_d, cmj_i)
            asi_sh = calc_asimetria(sh_d, sh_i)
            
            cmj_uni_sum = safe_float(cmj_d) + safe_float(cmj_i)
            dbl = round(100 * (cmj_bi / cmj_uni_sum) - 100, 1) if cmj_uni_sum > 0 else 0
            
            if dbl < -15: dbl_txt = "🔴 Déficit Bilateral Alto (Priorizar fuerza Bi)"
            elif -15 <= dbl < 0: dbl_txt = "🟢 Índice Bilateral Óptimo"
            else: dbl_txt = "🟡 Facilitación Bilateral"
            
            ratio_vectores = round(sh_bi / cmj_bi, 2) if cmj_bi > 0 else 0
            if ratio_vectores > 4.5: perfil_vector = "🏃 Dominancia Horizontal (Acelerador)"
            elif ratio_vectores >= 3.5 and ratio_vectores <= 4.5: perfil_vector = "⚖️ Perfil Equilibrado"
            elif ratio_vectores > 0 and ratio_vectores < 3.5: perfil_vector = "🚀 Dominancia Vertical (Velocidad Punta)"
            else: perfil_vector = "Datos insuficientes"

            ca1, ca2, ca3, ca4 = st.columns(4)
            asi_cmj_val = f"{asi_cmj:.1f}%" if asi_cmj is not None and not pd.isna(asi_cmj) else "-"
            asi_cmj_sub = badge_asi_detallado(asi_cmj, cmj_d, cmj_i).split(' ', 1)[1] if asi_cmj is not None and not pd.isna(asi_cmj) else ""
            asi_sh_val = f"{asi_sh:.1f}%" if asi_sh is not None and not pd.isna(asi_sh) else "-"
            asi_sh_sub = badge_asi_detallado(asi_sh, sh_d, sh_i).split(' ', 1)[1] if asi_sh is not None and not pd.isna(asi_sh) else ""
            with ca1: tarjeta_kpi("Asimetría Vertical", asi_cmj_val, asi_cmj_sub)
            with ca2: tarjeta_kpi("Asimetría Horizontal", asi_sh_val, asi_sh_sub)
            with ca3: tarjeta_kpi("Déficit Bilateral (BLD)", f"{dbl}%", dbl_txt, tooltip="Óptimo: -15% a 0% | Déficit Alto: < -15% | Facilitación (Falta fuerza Uni): > 0%")
            with ca4: tarjeta_kpi("Ratio Vectores (H/V)", str(ratio_vectores), perfil_vector, tooltip="Dom. Vertical: < 3.5 | Equilibrado: 3.5 - 4.5 | Dom. Horizontal: > 4.5")

            st.markdown("---")
            st.markdown("#### :material/bolt: Fuerza Máxima Isométrica y Fuerza Relativa")
            ci1, ci2, ci3 = st.columns(3)
            with ci1: tarjeta_kpi_doble("Extensión (Cuád)", f"{v_data.get('iso_ext_d', 0)} N", f"{v_data.get('iso_ext_i', 0)} N")
            with ci2: tarjeta_kpi_doble("Flexión (Isq)", f"{v_data.get('iso_flx_d', 0)} N", f"{v_data.get('iso_flx_i', 0)} N")
            with ci3: tarjeta_kpi_doble("Aducción", f"{v_data.get('iso_add_d', 0)} N", f"{v_data.get('iso_add_i', 0)} N")
            
            ext_d, ext_i = v_data.get('iso_ext_d', 0), v_data.get('iso_ext_i', 0)
            flx_d, flx_i = v_data.get('iso_flx_d', 0), v_data.get('iso_flx_i', 0)
            add_d, add_i = v_data.get('iso_add_d', 0), v_data.get('iso_add_i', 0)
            
            asi_ext = calc_asimetria(ext_d, ext_i)
            asi_flx = calc_asimetria(flx_d, flx_i)
            asi_add = calc_asimetria(add_d, add_i)
            
            cai1, cai2, cai3 = st.columns(3)
            cai1.info(f"**Asim. Cuádriceps:** {badge_asi_detallado(asi_ext, ext_d, ext_i)}")
            cai2.info(f"**Asim. Isquiosurales:** {badge_asi_detallado(asi_flx, flx_d, flx_i)}")
            cai3.info(f"**Asim. Aducción:** {badge_asi_detallado(asi_add, add_d, add_i)}")
            
            ratio_hq_d = round(safe_float(flx_d) / safe_float(ext_d), 2) if safe_float(ext_d) > 0 else 0
            ratio_hq_i = round(safe_float(flx_i) / safe_float(ext_i), 2) if safe_float(ext_i) > 0 else 0
            f_rel_ext_d = round(safe_float(ext_d) / peso_actual, 2) if peso_actual > 0 else 0
            f_rel_ext_i = round(safe_float(ext_i) / peso_actual, 2) if peso_actual > 0 else 0
            f_rel_flx_d = round(safe_float(flx_d) / peso_actual, 2) if peso_actual > 0 else 0
            f_rel_flx_i = round(safe_float(flx_i) / peso_actual, 2) if peso_actual > 0 else 0
            
            st.markdown("**Ratios Clínicos de Equilibrio y Fuerza Relativa (N/kg)**")
            cr1, cr2, cf_rel1, cf_rel2 = st.columns(4)
            with cr1: tarjeta_kpi("Isq/Cuád (D)", badge_hq(ratio_hq_d).split(' ', 1)[0], badge_hq(ratio_hq_d).split(' ', 1)[1], tooltip="Óptimo: > 0.60 (Previene lesiones de isquiosurales)")
            with cr2: tarjeta_kpi("Isq/Cuád (I)", badge_hq(ratio_hq_i).split(' ', 1)[0], badge_hq(ratio_hq_i).split(' ', 1)[1], tooltip="Óptimo: > 0.60 (Previene lesiones de isquiosurales)")
            with cf_rel1: tarjeta_kpi("Cuádriceps (D/I)", f"{f_rel_ext_d:.1f} | {f_rel_ext_i:.1f} N/kg", tooltip="Óptimo: > 4.5 N/kg (Previene patología rotuliana y LCA)")
            with cf_rel2: tarjeta_kpi("Isquiosural (D/I)", f"{f_rel_flx_d:.1f} | {f_rel_flx_i:.1f} N/kg", tooltip="Óptimo: > 3.5 N/kg")

            st.markdown("---")
            st.markdown("#### :material/fitness_center: Fuerza Máxima (Sentadilla)")
            sq_rm = safe_float(v_data.get('rm_sq', v_data.get('rm_sentadilla', 0)))
            f_rel_sq = round(sq_rm / peso_actual, 2) if peso_actual > 0 else 0
            
            crm1, crm2, crm3 = st.columns(3)
            with crm1: tarjeta_kpi("1RM Sentadilla (VMP 0.3 m/s)", f"{sq_rm} kg")
            with crm2: tarjeta_kpi("Fuerza Relativa Sentadilla", f"{f_rel_sq}x Peso", tooltip="Élite: > 2.0x | Óptimo: > 1.8x | Bueno: > 1.5x")
            with crm3:
                ratio_fuerza_salto = round(cmj_bi / f_rel_sq, 1) if f_rel_sq > 0 else 0
                if ratio_fuerza_salto > 25: diag_ratio = "🔴 Déficit de Fuerza"
                elif ratio_fuerza_salto > 0 and ratio_fuerza_salto < 18: diag_ratio = "🟡 Déficit de Potencia"
                elif ratio_fuerza_salto >= 18 and ratio_fuerza_salto <= 25: diag_ratio = "🟢 Transferencia Óptima"
                else: diag_ratio = "Sin datos"
                tarjeta_kpi("Ratio Fuerza-Salto", str(ratio_fuerza_salto), diag_ratio, tooltip="Déficit de Potencia: < 18 | Óptimo: 18 - 25 | Déficit de Fuerza: > 25")

            p_sq_data = v_data.get('perfil_sq', {})
            kgs_barra = np.array([k for k, v in zip(p_sq_data.get('kg', []), p_sq_data.get('vel', [])) if k > 0 and v > 0])
            vels = np.array([v for k, v in zip(p_sq_data.get('kg', []), p_sq_data.get('vel', [])) if k > 0 and v > 0])
            
            fig_sq = None
            v0, f0_kg_sistema, f0_kg_barra, f0_rel_N, r2 = 0.0, 0.0, 0.0, 0.0, 0.0
            cuadrante, pauta_fv = "Sin datos", "Sin series suficientes para trazar el perfil F-V."
            
            if len(kgs_barra) > 1:
                # 1. Fuerza real del sistema (Barra + Peso corporal parcial)
                kgs_sistema = kgs_barra + (peso_actual * 0.89)
                z = np.polyfit(kgs_sistema, vels, 1)
                p = np.poly1d(z)
                slope, intercept = z[0], z[1]
                
                # Fiabilidad del test (R^2)
                ss_res = np.sum((vels - p(kgs_sistema))**2)
                ss_tot = np.sum((vels - np.mean(vels))**2)
                r2 = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0
                
                # 2. Variables teóricas del deportista (V0 evaluada a 0 kg de carga externa en barra)
                v0 = max(float(p(peso_actual * 0.89)), 0.0) if slope < 0 else 0.0
                f0_kg_sistema = -intercept / slope if slope < 0 else 0.0
                f0_kg_barra = max(f0_kg_sistema - (peso_actual * 0.89), 0.0)
                
                # Fuerza Relativa en Newtons (N/kg) para diagnóstico
                f0_rel_N = (f0_kg_sistema * 9.81) / peso_actual if peso_actual > 0 else 0.0
                
                # 3. DIAGNÓSTICO DE FUERZA (Umbrales en sentadilla: F0 Sistema >= 25 N/kg | V0 Barra >= 1.5 m/s)
                if f0_rel_N >= 25.0 and v0 >= 1.5:
                    cuadrante = "🟢 Perfil F-V Equilibrado"
                    pauta_fv = "Mantenimiento general."
                elif f0_rel_N < 25.0 and v0 >= 1.5:
                    cuadrante = "🔴 Déficit de Fuerza"
                    pauta_fv = "Priorizar cargas pesadas (>80% 1RM) y fuerza máxima."
                elif f0_rel_N >= 25.0 and v0 < 1.5:
                    cuadrante = "🟡 Déficit de Velocidad"
                    pauta_fv = "Priorizar trabajo de potencia, balísticos y pliometría."
                else:
                    cuadrante = "🔴 Déficit Global"
                    pauta_fv = "Requiere mejora integral de fuerza y velocidad."

                # 4. GRÁFICO CON BANDAS DE ENTRENAMIENTO VBT Y MARCADOR 1RM
                p_barra = np.poly1d(np.polyfit(kgs_barra, vels, 1))
                max_x_fv = max(f0_kg_barra, kgs_barra.max(), sq_rm) * 1.08
                max_y_fv = max(v0, vels.max(), 1.35) * 1.08

                fig_sq = px.scatter(x=kgs_barra, y=vels, labels={'x': 'Carga en Barra (kg)', 'y': 'Velocidad Media Propulsiva (m/s)'}, title="Perfil Carga-Velocidad (Zonas VBT)")
                fig_sq.update_traces(marker=dict(size=11, color='#C5A059', line=dict(width=1.5, color='#0b0e14')), name='Series Test')

                # Bandas horizontales de zonas VBT
                fig_sq.add_hrect(y0=0.00, y1=0.50, fillcolor="rgba(239, 68, 68, 0.08)", line_width=0, annotation_text="Fuerza Máxima (<0.50 m/s)", annotation_position="bottom right", annotation_font=dict(size=9, color="#ef4444"))
                fig_sq.add_hrect(y0=0.50, y1=0.75, fillcolor="rgba(245, 158, 11, 0.08)", line_width=0, annotation_text="Fuerza-Velocidad (0.50-0.75)", annotation_position="top right", annotation_font=dict(size=9, color="#f59e0b"))
                fig_sq.add_hrect(y0=0.75, y1=1.00, fillcolor="rgba(16, 185, 129, 0.08)", line_width=0, annotation_text="Velocidad-Fuerza (0.75-1.00)", annotation_position="top right", annotation_font=dict(size=9, color="#10b981"))
                fig_sq.add_hrect(y0=1.00, y1=max_y_fv, fillcolor="rgba(14, 165, 233, 0.08)", line_width=0, annotation_text="Potencia / Balístico (>1.00)", annotation_position="top right", annotation_font=dict(size=9, color="#0ea5e9"))

                x_trend_real = np.linspace(0, max(f0_kg_barra, kgs_barra.max()), 50)
                fig_sq.add_scatter(x=x_trend_real, y=p_barra(x_trend_real), mode='lines', name='Recta F-V', line=dict(color='#e2e8f0', width=2, dash='dash'))

                if sq_rm > 0:
                    fig_sq.add_scatter(
                        x=[sq_rm], y=[0.30], mode='markers+text', name='1RM Estimado',
                        marker=dict(symbol='diamond', size=14, color='#ef4444', line=dict(width=2, color='#ffffff')),
                        text=[f"1RM: {sq_rm}kg"], textposition="top center", textfont=dict(color="#ef4444", size=10, weight="bold")
                    )

                fig_sq.update_xaxes(range=[0, max_x_fv], zeroline=True, zerolinewidth=1, zerolinecolor='#1c1f26')
                fig_sq.update_yaxes(range=[0, max_y_fv], zeroline=True, zerolinewidth=1, zerolinecolor='#1c1f26')
                
                fig_sq.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20), legend=dict(yanchor="top", y=0.99, xanchor="right", x=0.99))
                
                c_fig1, c_fig2 = st.columns([1.2, 1])
                with c_fig1:
                    st.plotly_chart(fig_sq, use_container_width=True)
                with c_fig2:
                    fiabilidad_sq = "🟢 Excelente" if r2 >= 0.95 else ("🟡 Aceptable" if r2 >= 0.90 else "🔴 Pobre (Falta intención)")
                    st.info(f"**Diagnóstico:** {cuadrante}\n\n**V0:** {round(v0, 2)} m/s | **F0 (Barra):** {round(f0_kg_barra, 1)} kg\n\n**F0 Relativa:** {round(f0_rel_N, 1)} N/kg\n\n**Fiabilidad del test ($R^2$):** {round(r2, 3)} ({fiabilidad_sq})\n\n*{pauta_fv}*")
            st.markdown("#### :material/calculate: Estimaciones de Cargas y Ejercicios Complementarios")
            if sq_rm > 0:
                pm_rm = round(sq_rm * 1.15, 1)
                ht_rm = round(sq_rm * 1.25, 1)
                
                # Tabla Markdown para los ejercicios principales
                st.markdown(f"""
                | Ejercicio Principal | 1RM (100%) | 80% | 60% | 40% |
                | :--- | :---: | :---: | :---: | :---: |
                | **Sentadilla** | **{sq_rm} kg** | {round(sq_rm*0.8, 1)} kg | {round(sq_rm*0.6, 1)} kg | {round(sq_rm*0.4, 1)} kg |
                | **Peso Muerto** *(115% SQ)* | **{pm_rm} kg** | {round(pm_rm*0.8, 1)} kg | {round(pm_rm*0.6, 1)} kg | {round(pm_rm*0.4, 1)} kg |
                | **Empuje de Cadera** *(125% SQ)* | **{ht_rm} kg** | {round(ht_rm*0.8, 1)} kg | {round(ht_rm*0.6, 1)} kg | {round(ht_rm*0.4, 1)} kg |
                """)
                
                # Lista de ejercicios accesorios
                st.markdown("**Estimación 1RM en Ejercicios Complementarios:**")
                
                kettlebell_recomendada = "32-40 kg" if sq_rm >= 130 else ("24-32 kg" if sq_rm >= 90 else "16-24 kg")
                
                st.markdown(f"""
                * **Peso Muerto Rumano (RDL):** {round(sq_rm * 0.90, 1)} kg *(90% SQ)*
                * **Sentadilla Búlgara:** {round(sq_rm * 0.50, 1)} kg *(50% SQ - Por pierna)*
                * **Zancada / Lunge:** {round(sq_rm * 0.45, 1)} kg *(45% SQ - Por pierna)*
                * **Kettlebell Swing (Pesado):** No aplica 1RM. Carga sugerida por nivel de fuerza: **{kettlebell_recomendada}**
                """)
            else:
                st.info(":material/info: Registra un 1RM en Sentadilla para calcular las estimaciones de cargas.")
                
            st.markdown("---")
            st.markdown("#### :material/explore: Perfil Evolutivo y Asimetrías")
            
            col_rad, col_tor = st.columns(2)
            with col_rad:
                opciones_baseline = ["Media del Equipo"]
                if len(vals_jugador) > 1:
                    opciones_baseline.extend([f"Val. {v['num_cronologico']} ({v['fecha']})" for v in vals_jugador if v['id'] != val_sel_id])
                
                baseline_sel = st.selectbox("Comparar evolución actual contra:", opciones_baseline)
                
                # Función auxiliar para unificar la extracción de KPIs para el radar
                def extraer_kpis_radar(v_obj, peso_ref):
                    c = safe_float(v_obj.get('cmj_bi', 0))
                    sh = safe_float(v_obj.get('sh_bi', v_obj.get('sj_bi', 0)))
                    sq = safe_float(v_obj.get('rm_sq', v_obj.get('rm_sentadilla', 0))) / peso_ref if peso_ref > 0 else 0
                    isq = ((safe_float(v_obj.get('iso_flx_d', 0)) + safe_float(v_obj.get('iso_flx_i', 0))) / 2) / peso_ref if peso_ref > 0 else 0
                    add = ((safe_float(v_obj.get('iso_add_d', 0)) + safe_float(v_obj.get('iso_add_i', 0))) / 2) / peso_ref if peso_ref > 0 else 0
                    ext = ((safe_float(v_obj.get('iso_ext_d', 0)) + safe_float(v_obj.get('iso_ext_i', 0))) / 2) / peso_ref if peso_ref > 0 else 0
                    return c, sh, sq, ext, isq, add

                if baseline_sel == "Media del Equipo":
                    df_eq = pd.DataFrame(valoraciones)
                    val_ref = {}
                    for col in ['peso_corporal', 'cmj_bi', 'sh_bi', 'sj_bi', 'rm_sq', 'rm_sentadilla', 'iso_ext_d', 'iso_ext_i', 'iso_flx_d', 'iso_flx_i', 'iso_add_d', 'iso_add_i']:
                        if col in df_eq.columns:
                            # Filtra para hacer la media solo con valores mayores a 0
                            valores_validos = df_eq[col].apply(safe_float)
                            val_ref[col] = valores_validos[valores_validos > 0].mean() if not valores_validos[valores_validos > 0].empty else 0.0
                        else:
                            val_ref[col] = 0.0
                    peso_ini = val_ref['peso_corporal'] if val_ref['peso_corporal'] > 0 else 70.0
                    label_ref = "Media del Equipo"
                else:
                    val_ref = next(v for v in vals_jugador if f"Val. {v['num_cronologico']} ({v['fecha']})" == baseline_sel)
                    peso_ini = safe_float(val_ref.get('peso_corporal', 70))
                    if peso_ini == 0: peso_ini = 70.0
                    label_ref = baseline_sel

                cmj_ref, sh_ref, sq_ref, ext_ref, isq_ref, add_ref = extraer_kpis_radar(val_ref, peso_ini)
                cmj_act, sh_act, sq_act, ext_act, isq_act, add_act = extraer_kpis_radar(v_data, peso_actual)

                max_cmj, max_sh = max(cmj_ref, cmj_act, 1), max(sh_ref, sh_act, 1)
                max_sq, max_ext = max(sq_ref, sq_act, 0.1), max(ext_ref, ext_act, 0.1)
                max_isq, max_add = max(isq_ref, isq_act, 0.1), max(add_ref, add_act, 0.1)

                p_ref = [(cmj_ref/max_cmj)*100, (sh_ref/max_sh)*100, (sq_ref/max_sq)*100, (ext_ref/max_ext)*100, (isq_ref/max_isq)*100, (add_ref/max_add)*100]
                p_act = [(cmj_act/max_cmj)*100, (sh_act/max_sh)*100, (sq_act/max_sq)*100, (ext_act/max_ext)*100, (isq_act/max_isq)*100, (add_act/max_add)*100]
                
                df_radar = pd.DataFrame({
                    'Métrica': ['CMJ', 'Salto Horiz.', '1RM SQ', 'F. Cuádriceps', 'F. Isquios', 'F. Aductores'] * 2,
                    'Valor': p_ref + p_act,
                    'Test': [label_ref] * 6 + ['Actual'] * 6
                })
                
                fig_rad = px.line_polar(df_radar, r='Valor', theta='Métrica', color='Test', line_close=True, color_discrete_map={label_ref: '#94a3b8', 'Actual': '#C5A059'})
                fig_rad.update_traces(fill='toself', opacity=0.4)
                fig_rad.update_layout(polar=dict(radialaxis=dict(visible=False, range=[0, 100])), height=350, margin=dict(l=20, r=20, t=30, b=20), legend=dict(yanchor="top", y=-0.1, xanchor="center", x=0.5, orientation="h"))
                st.plotly_chart(fig_rad, use_container_width=True)
                
            with col_tor:
                pruebas_uni = [
                    ("Mov: Rot. Ext Cadera", v_data.get('mov_rot_ext_d',0), v_data.get('mov_rot_ext_i',0)),
                    ("Mov: Rot. Int Cadera", v_data.get('mov_rot_int_d',0), v_data.get('mov_rot_int_i',0)),
                    ("Mov: Dorsiflexión", v_data.get('mov_dorsi_d',0), v_data.get('mov_dorsi_i',0)),
                    ("CMJ Unilateral", v_data.get('cmj_uni_d',0), v_data.get('cmj_uni_i',0)),
                    ("Salto Horizontal", v_data.get('sh_d',0), v_data.get('sh_i',0)),
                    ("Fuerza ISO Cuádriceps", v_data.get('iso_ext_d',0), v_data.get('iso_ext_i',0)),
                    ("Fuerza ISO Isquiosurales", v_data.get('iso_flx_d',0), v_data.get('iso_flx_i',0)),
                    ("Fuerza ISO Aductores", v_data.get('iso_add_d',0), v_data.get('iso_add_i',0))
                ]
                
                val_t, txt_t, col_t, pr_t = [], [], [], []
                for n, der, izq in pruebas_uni:
                    diff = calc_asimetria(der, izq)
                    if diff is None or pd.isna(diff):
                        val_t.append(0); txt_t.append("-"); col_t.append('#64748b'); pr_t.append(n)
                    else:
                        d, i_val = safe_float(der), safe_float(izq)
                        if d > i_val:
                            val_t.append(diff); txt_t.append(f"{diff:.1f}%"); col_t.append('#10b981'); pr_t.append(n)
                        elif i_val > d:
                            val_t.append(-diff); txt_t.append(f"{diff:.1f}%"); col_t.append('#C5A059'); pr_t.append(n)
                        else:
                            val_t.append(0); txt_t.append("0%"); col_t.append('#64748b'); pr_t.append(n)
                            
                df_tor = pd.DataFrame({'Prueba': pr_t, 'Asimetria': val_t, 'Texto': txt_t, 'Color': col_t}).iloc[::-1]
                fig_tor = go.Figure()
                fig_tor.add_trace(go.Bar(y=df_tor['Prueba'], x=df_tor['Asimetria'], orientation='h', marker_color=df_tor['Color'], text=df_tor['Texto'], textposition='outside'))
                max_x = max(abs(df_tor['Asimetria']).max() + 8, 20)
                fig_tor.update_layout(title="Asimetrías Clínicas", xaxis=dict(title="<-- Dom IZQ (Azul)  |  Dom DER (Verde) -->", range=[-max_x, max_x]), height=350, margin=dict(l=10, r=10, t=40, b=10), showlegend=False)
                fig_tor.add_vline(x=10, line_width=1.5, line_dash="dash", line_color="#dc2626")
                fig_tor.add_vline(x=-10, line_width=1.5, line_dash="dash", line_color="#dc2626")
                st.plotly_chart(fig_tor, use_container_width=True)
            # (El código anterior termina donde se dibuja el gráfico fig_tor)
            
            # --- NUEVO: BOTÓN DESCARGA INDIVIDUAL ---
            st.markdown("---")
            pdf_key = f"pdf_val_{val_sel_id}"
            
            if pdf_key not in st.session_state:
                if st.button(":material/picture_as_pdf: Generar PDF de esta Valoración", use_container_width=True):
                    with st.spinner("Procesando gráficos y compilando PDF..."):
                        img_paths_ind = {}
                        for name, f_obj in [('fv', fig_sq), ('rad', fig_rad), ('tor', fig_tor)]:
                            if f_obj:
                                f_obj.update_layout(paper_bgcolor="white", plot_bgcolor="white", font=dict(color="black"))
                                tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
                                tmp.close()
                                f_obj.write_image(tmp.name, engine="kaleido", width=700, height=350, format="jpg")
                                img_paths_ind[name] = tmp.name
                                
                        from utils.pdf_generator import generar_pdf_valoracion_jugador
                        jug_datos_ind = next((j for j in st.session_state.plantilla if j["JUGADOR"] == jug_sel), None)
                        
                        pdf_bytes = generar_pdf_valoracion_jugador(
                            jug_masivo=jug_sel, 
                            jug_datos=jug_datos_ind, 
                            v_latest=v_data, 
                            v_ref=val_ref, 
                            peso_act=peso_actual, 
                            img_paths=img_paths_ind,
                            escudo_b64=st.session_state.get("escudo_equipo"),
                            cuadrante=cuadrante, 
                            v0=v0, 
                            f0_kg_barra=f0_kg_barra, 
                            f0_rel_N=f0_rel_N, 
                            r2=r2, 
                            pauta_fv=pauta_fv
                        )
                        st.session_state[pdf_key] = pdf_bytes
                        st.rerun()
            else:
                c_down1, c_down2 = st.columns(2)
                with c_down1:
                    st.download_button(":material/download: Descargar PDF Individual", data=st.session_state[pdf_key], file_name=f"Valoracion_{jug_sel}_{v_data['fecha']}.pdf", mime="application/pdf", use_container_width=True)
                with c_down2:
                    if st.button(":material/delete: Descartar PDF", use_container_width=True):
                        del st.session_state[pdf_key]
                        st.rerun()

            # --- BOTÓN DESCARGA MASIVA (ZIP REFACTORIZADO) ---
            st.markdown("---")
            st.markdown("#### 🗂️ Descarga Masiva (Toda la Plantilla)")
            
            if st.button(":material/folder_zip: Generar ZIP con valoraciones de todo el equipo", use_container_width=True):
                with st.status("Generando informes PDF maquetados...", expanded=True) as status:
                    zip_buffer = io.BytesIO()
                    
                    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                        jugadores_unicos = list(set([v['jugador'] for v in valoraciones]))
                        df_eq = pd.DataFrame(valoraciones)
                        from utils.pdf_generator import generar_pdf_valoracion_jugador
                        
                        for jug_masivo in jugadores_unicos:
                            st.write(f"Procesando informe de {jug_masivo}...")
                            vals_j = sorted([v for v in valoraciones if v['jugador'] == jug_masivo], key=lambda x: x.get('fecha', ''))
                            v_latest = vals_j[-1]
                            peso_act = safe_float(v_latest.get('peso_corporal', 0.0))
                            if peso_act <= 0:
                                peso_act = obtener_ultimo_peso_antropometria(jug_masivo, v_latest.get('fecha'))
                            jug_datos = next((j for j in st.session_state.plantilla if j["JUGADOR"] == jug_masivo), None)
                            
                            # (Aquí regeneras los 3 gráficos en silencio para el jugador del loop, extraes el img_paths y llamas a generar_pdf_valoracion_jugador, al igual que arriba, pero dentro del bucle ZIP)
                            # Nota: El código interno de la IA original de las líneas 490 a 523 con la generación de las variables cuadrante, v0, etc, debe mantenerse para procesar cada jugador del loop antes de llamar al PDF.
                            
                            # --- 1. RECALCULAR GRÁFICOS (F-V, Radar, Tornado) ---
                            fig_sq_m = None
                            p_sq = v_latest.get('perfil_sq', {}).get('kg', [])
                            v_sq = v_latest.get('perfil_sq', {}).get('vel', [])
                            kgs_barra = np.array([k for k, v in zip(p_sq, v_sq) if k > 0 and v > 0])
                            vels = np.array([v for k, v in zip(p_sq, v_sq) if k > 0 and v > 0])
                            
                            v0, f0_kg_sistema, f0_kg_barra, f0_rel_N, r2 = 0, 0, 0, 0, 0
                            cuadrante, pauta_fv = "Sin datos", ""
                            
                            if len(kgs_barra) > 1:
                                kgs_sistema = kgs_barra + (peso_act * 0.89)
                                z = np.polyfit(kgs_sistema, vels, 1)
                                p = np.poly1d(z)
                                f0_kg_sistema = -z[1] / z[0] if z[0] < 0 else 0.0
                                v0 = max(float(p(peso_act * 0.89)), 0.0) if z[0] < 0 else 0.0
                                f0_kg_barra = max(f0_kg_sistema - (peso_act * 0.89), 0.0)
                                f0_rel_N = (f0_kg_sistema * 9.81) / peso_act if peso_act > 0 else 0.0
                                
                                ss_res = np.sum((vels - p(kgs_sistema))**2)
                                ss_tot = np.sum((vels - np.mean(vels))**2)
                                r2 = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
                                
                                if f0_rel_N >= 25.0 and v0 >= 1.5: cuadrante, pauta_fv = "🟢 Perfil F-V Equilibrado", "Mantenimiento general."
                                elif f0_rel_N < 25.0 and v0 >= 1.5: cuadrante, pauta_fv = "🔴 Déficit de Fuerza", "Priorizar cargas pesadas (>80% 1RM) y fuerza máxima."
                                elif f0_rel_N >= 25.0 and v0 < 1.5: cuadrante, pauta_fv = "🟡 Déficit de Velocidad", "Priorizar trabajo de potencia, balísticos y pliometría."
                                else: cuadrante, pauta_fv = "🔴 Déficit Global", "Requiere mejora integral de fuerza y velocidad."
                                
                                p_barra_m = np.poly1d(np.polyfit(kgs_barra, vels, 1))
                                fig_sq_m = px.scatter(x=kgs_barra, y=vels, title="Perfil Carga-Velocidad (Sentadilla)", labels={'x': 'Carga en Barra (kg)', 'y': 'Velocidad (m/s)'})
                                fig_sq_m.update_traces(marker=dict(size=10, color='#dc2626'))
                                x_tr = np.linspace(0, max(f0_kg_barra, kgs_barra.max()), 50)
                                fig_sq_m.add_scatter(x=x_tr, y=p_barra_m(x_tr), mode='lines', name='Tendencia Real', line=dict(color='#1c1c1e', width=2))
                                fig_sq_m.update_xaxes(range=[0, max(f0_kg_barra, kgs_barra.max()) * 1.05], zeroline=True, zerolinewidth=1, zerolinecolor='#e4e4e7')
                                fig_sq_m.update_yaxes(range=[0, max(v0, vels.max()) * 1.05], zeroline=True, zerolinewidth=1, zerolinecolor='#e4e4e7')
                                fig_sq_m.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20), showlegend=False)

                            def ext_kpis(v_obj, p_ref):
                                return (safe_float(v_obj.get('cmj_bi', 0)), 
                                        safe_float(v_obj.get('sh_bi', v_obj.get('sj_bi', 0))), 
                                        safe_float(v_obj.get('rm_sq', v_obj.get('rm_sentadilla', 0))) / p_ref if p_ref > 0 else 0, 
                                        ((safe_float(v_obj.get('iso_ext_d', 0)) + safe_float(v_obj.get('iso_ext_i', 0))) / 2) / p_ref if p_ref > 0 else 0, 
                                        ((safe_float(v_obj.get('iso_flx_d', 0)) + safe_float(v_obj.get('iso_flx_i', 0))) / 2) / p_ref if p_ref > 0 else 0, 
                                        ((safe_float(v_obj.get('iso_add_d', 0)) + safe_float(v_obj.get('iso_add_i', 0))) / 2) / p_ref if p_ref > 0 else 0)

                            v_ref = {}
                            for col in ['peso_corporal', 'cmj_bi', 'sh_bi', 'sj_bi', 'rm_sq', 'rm_sentadilla', 'iso_ext_d', 'iso_ext_i', 'iso_flx_d', 'iso_flx_i', 'iso_add_d', 'iso_add_i']:
                                if col in df_eq.columns:
                                    val_v = df_eq[col].apply(safe_float)
                                    v_ref[col] = val_v[val_v > 0].mean() if not val_v[val_v > 0].empty else 0.0
                                else: v_ref[col] = 0.0
                            p_ini = v_ref['peso_corporal'] if v_ref['peso_corporal'] > 0 else 70.0
                            
                            c_r, sh_r, sq_r, e_r, i_r, a_r = ext_kpis(v_ref, p_ini)
                            c_a, sh_a, sq_a, e_a, i_a, a_a = ext_kpis(v_latest, peso_act)
                            mc, ms, mq, me, mi, ma = max(c_r, c_a, 1), max(sh_r, sh_a, 1), max(sq_r, sq_a, 0.1), max(e_r, e_a, 0.1), max(i_r, i_a, 0.1), max(a_r, a_a, 0.1)
                            
                            df_rad_m = pd.DataFrame({
                                'Métrica': ['CMJ', 'Salto Horiz.', '1RM SQ', 'F. Cuádriceps', 'F. Isquios', 'F. Aductores'] * 2,
                                'Valor': [(c_r/mc)*100, (sh_r/ms)*100, (sq_r/mq)*100, (e_r/me)*100, (i_r/mi)*100, (a_r/ma)*100] + [(c_a/mc)*100, (sh_a/ms)*100, (sq_a/mq)*100, (e_a/me)*100, (i_a/mi)*100, (a_a/ma)*100],
                                'Test': ['Media del Equipo'] * 6 + ['Actual'] * 6
                            })
                            fig_rad_m = px.line_polar(df_rad_m, r='Valor', theta='Métrica', color='Test', line_close=True, color_discrete_map={'Media del Equipo': '#1c1c1e', 'Actual': '#dc2626'})
                            fig_rad_m.update_traces(fill='toself', opacity=0.4)
                            fig_rad_m.update_layout(polar=dict(radialaxis=dict(visible=False, range=[0, 100])), height=350, margin=dict(l=20, r=20, t=30, b=20), showlegend=False)

                            pr_uni = [
                                ("Mov: Rot. Ext Cadera", v_latest.get('mov_rot_ext_d',0), v_latest.get('mov_rot_ext_i',0)),
                                ("Mov: Rot. Int Cadera", v_latest.get('mov_rot_int_d',0), v_latest.get('mov_rot_int_i',0)),
                                ("Mov: Dorsiflexión", v_latest.get('mov_dorsi_d',0), v_latest.get('mov_dorsi_i',0)),
                                ("CMJ Unilateral", v_latest.get('cmj_uni_d',0), v_latest.get('cmj_uni_i',0)),
                                ("Salto Horizontal", v_latest.get('sh_d',0), v_latest.get('sh_i',0)),
                                ("Fuerza ISO Cuádriceps", v_latest.get('iso_ext_d',0), v_latest.get('iso_ext_i',0)),
                                ("Fuerza ISO Isquiosurales", v_latest.get('iso_flx_d',0), v_latest.get('iso_flx_i',0)),
                                ("Fuerza ISO Aductores", v_latest.get('iso_add_d',0), v_latest.get('iso_add_i',0))
                            ]
                            vt, tt, ct, pt = [], [], [], []
                            for n, d_val, i_val in pr_uni:
                                df_asim = calc_asimetria(d_val, i_val)
                                if df_asim is None or pd.isna(df_asim):
                                    vt.append(0); tt.append("-"); ct.append('#64748b'); pt.append(n)
                                else:
                                    d, i_v = safe_float(d_val), safe_float(i_val)
                                    if d > i_v: vt.append(df_asim); tt.append(f"{df_asim:.1f}%"); ct.append('#10833d'); pt.append(n)
                                    elif i_v > d: vt.append(-df_asim); tt.append(f"{df_asim:.1f}%"); ct.append('#09274e'); pt.append(n)
                                    else: vt.append(0); tt.append("0%"); ct.append('#64748b'); pt.append(n)
                            df_tor_m = pd.DataFrame({'Prueba': pt, 'Asimetria': vt, 'Texto': tt, 'Color': ct}).iloc[::-1]
                            fig_tor_m = go.Figure(go.Bar(y=df_tor_m['Prueba'], x=df_tor_m['Asimetria'], orientation='h', marker_color=df_tor_m['Color'], text=df_tor_m['Texto'], textposition='outside'))
                            max_x = max(abs(df_tor_m['Asimetria']).max() + 8, 20)
                            fig_tor_m.update_layout(title="Asimetrías Clínicas", xaxis=dict(range=[-max_x, max_x]), height=350, margin=dict(l=10, r=10, t=40, b=10))
                            
                            img_paths = {}
                            for name, f_obj in [('fv', fig_sq_m), ('rad', fig_rad_m), ('tor', fig_tor_m)]:
                                if f_obj:
                                    f_obj.update_layout(paper_bgcolor="white", plot_bgcolor="white", font=dict(color="black"))
                                    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jpg")
                                    tmp.close()
                                    f_obj.write_image(tmp.name, engine="kaleido", width=700, height=350, format="jpg")
                                    img_paths[name] = tmp.name

                            pdf_bytes_final = generar_pdf_valoracion_jugador(
                                jug_masivo=jug_masivo,
                                jug_datos=jug_datos,
                                v_latest=v_latest,
                                v_ref=v_ref,
                                peso_act=peso_act,
                                img_paths=img_paths,
                                escudo_b64=st.session_state.get("escudo_equipo"),
                                cuadrante=cuadrante,
                                v0=v0,
                                f0_kg_barra=f0_kg_barra,
                                f0_rel_N=f0_rel_N,
                                r2=r2,
                                pauta_fv=pauta_fv
                            )
                            zip_file.writestr(f"Valoracion_{jug_masivo}.pdf", pdf_bytes_final)

                    st.session_state["zip_val_all"] = zip_buffer.getvalue()
                    status.update(label="¡ZIP generado con éxito!", state="complete", expanded=False)
                st.rerun()

            if "zip_val_all" in st.session_state:
                c_z1, c_z2 = st.columns(2)
                with c_z1:
                    st.download_button(
                        label=":material/download: Descargar archivo ZIP",
                        data=st.session_state["zip_val_all"],
                        file_name="Informes_Valoraciones_Equipo.zip",
                        mime="application/zip",
                        use_container_width=True
                    )
                with c_z2:
                    if st.button("🗑️ Descartar ZIP", use_container_width=True):
                        del st.session_state["zip_val_all"]
                        st.rerun()
# ==========================================
# PESTAÑA 2: AÑADIR NUEVA VALORACIÓN
# ==========================================
with tab_nuevo:
    if not jugadores:
        st.warning(":material/warning: Primero debes registrar deportistas en la sección de Jugadores.")
    else:
        modo_ingreso = st.radio("Método de registro:", [":material/edit_document: Formulario Manual", ":material/upload_file: Importar desde Excel / CSV"], horizontal=True)
        
        if modo_ingreso == ":material/edit_document: Formulario Manual":
            st.markdown("#### :material/settings: Datos Generales")
            cg1, cg2, cg3, cg4 = st.columns(4)
            with cg1: jugador_sel = st.selectbox("Deportista:", options=jugadores, key="val_man_jug")
            with cg2: fecha_test = st.date_input("Fecha:", value=date.today(), key="val_man_fec")
            peso_auto = obtener_ultimo_peso_antropometria(jugador_sel, fecha_test)
            with cg3: lesion = st.radio("¿Lesión activa?", options=["No", "Sí"], horizontal=True, index=0, key="val_man_les")
            with cg4: peso = st.number_input("Peso (kg) [Auto desde Antropometría]:", min_value=30.0, value=float(peso_auto), step=0.5, key=f"val_man_peso_{jugador_sel}")
            
            with st.form("form_nueva_val_detallada"):
                
                st.markdown("---")
                st.markdown("#### :material/accessibility_new: 1. Movilidad (Grados)")
                cf1, cf2, cf3, cf4, cf5, cf6 = st.columns(6)
                with cf1: mov_re_d = st.number_input("Rot. Ext. Cadera D", 0.0, 150.0, 0.0)
                with cf2: mov_re_i = st.number_input("Rot. Ext. Cadera I", 0.0, 150.0, 0.0)
                with cf3: mov_ri_d = st.number_input("Rot. Int. Cadera D", 0.0, 150.0, 0.0)
                with cf4: mov_ri_i = st.number_input("Rot. Int. Cadera I", 0.0, 150.0, 0.0)
                with cf5: mov_dor_d = st.number_input("Dorsiflexión D", 0.0, 100.0, 0.0)
                with cf6: mov_dor_i = st.number_input("Dorsiflexión I", 0.0, 100.0, 0.0)

                st.markdown("---")
                st.markdown("#### :material/sports_gymnastics: 2. Test de Salto (cm)")
                cs1, cs2, cs3, cs4, cs5, cs6 = st.columns(6)
                with cs1: sh_bi = st.number_input("Salto Horiz. Bi", min_value=0.0, value=0.0, step=1.0)
                with cs2: cmj_bi = st.number_input("CMJ Bilateral", min_value=0.0, value=0.0, step=0.5)
                with cs3: cmj_ud = st.number_input("CMJ Uni D.", min_value=0.0, value=0.0, step=0.5)
                with cs4: cmj_ui = st.number_input("CMJ Uni I.", min_value=0.0, value=0.0, step=0.5)
                with cs5: sh_d = st.number_input("Horiz. D", min_value=0.0, value=0.0, step=1.0)
                with cs6: sh_i = st.number_input("Horiz. I", min_value=0.0, value=0.0, step=1.0)

                st.markdown("---")
                st.markdown("#### :material/bolt: 3. Fuerza Máxima Isométrica (N)")
                ci1, ci2, ci3 = st.columns(3)
                with ci1:
                    st.markdown("**Extensión (Cuád)**")
                    c_ed, c_ei = st.columns(2)
                    with c_ed: iso_ext_d = st.number_input("Der (Ext)", min_value=0.0, value=0.0, step=1.0)
                    with c_ei: iso_ext_i = st.number_input("Izq (Ext)", min_value=0.0, value=0.0, step=1.0)
                with ci2:
                    st.markdown("**Flexión (Isq)**")
                    c_fd, c_fi = st.columns(2)
                    with c_fd: iso_flx_d = st.number_input("Der (Flx)", min_value=0.0, value=0.0, step=1.0)
                    with c_fi: iso_flx_i = st.number_input("Izq (Flx)", min_value=0.0, value=0.0, step=1.0)
                with ci3:
                    st.markdown("**Aducción**")
                    c_ad, c_ai = st.columns(2)
                    with c_ad: iso_add_d = st.number_input("Der (Add)", min_value=0.0, value=0.0, step=1.0)
                    with c_ai: iso_add_i = st.number_input("Izq (Add)", min_value=0.0, value=0.0, step=1.0)

                st.markdown("---")
                st.markdown("#### :material/fitness_center: 4. Perfil Carga-Velocidad y 1RM (Sentadilla)")
                c_sq = st.columns(10)
                p_sq, v_sq = [], []
                for s in range(5):
                    with c_sq[s*2]: p_sq.append(st.number_input(f"S{s+1}(kg)", min_value=0.0, step=2.5, key=f"sq_p_{s}"))
                    with c_sq[s*2+1]: v_sq.append(st.number_input(f"S{s+1}(m/s)", min_value=0.0, step=0.01, key=f"sq_v_{s}"))

                rm_sq = calcular_rm_cientifico(p_sq, v_sq, peso)

                st.markdown("---")
                comentarios = st.text_input("Observaciones Generales:")
                
                if st.form_submit_button(":material/save: Guardar Valoración Completa", use_container_width=True):
                    nuevo_test = {
                        "id": str(uuid.uuid4()), "jugador": jugador_sel, "fecha": str(fecha_test), 
                        "lesion": lesion, "peso_corporal": float(peso),
                        "mov_rot_ext_d": mov_re_d, "mov_rot_ext_i": mov_re_i, "mov_rot_int_d": mov_ri_d, "mov_rot_int_i": mov_ri_i,
                                                "mov_dorsi_d": mov_dor_d, "mov_dorsi_i": mov_dor_i,
                        "sh_bi": sh_bi, "cmj_bi": cmj_bi, "cmj_uni_d": cmj_ud, "cmj_uni_i": cmj_ui, "sh_d": sh_d, "sh_i": sh_i,
                        "iso_ext_d": iso_ext_d, "iso_ext_i": iso_ext_i, "iso_flx_d": iso_flx_d, "iso_flx_i": iso_flx_i, "iso_add_d": iso_add_d, "iso_add_i": iso_add_i,
                        "rm_sq": float(rm_sq), "perfil_sq": {"kg": p_sq, "vel": v_sq}, "comentarios": comentarios
                    }
                    st.session_state.val_rom.append(nuevo_test)
                    guardar_datos(modulo="configuracion")
                    st.success(":material/check_circle: ¡Valoración guardada correctamente!")
                    st.rerun()

        else:
            st.markdown("#### :material/folder_zip: Importación Masiva (Excel / CSV)")
            st.info("⚠️ El archivo (.xlsx o .csv) debe tener la Fila 1 de encabezados. El sistema lee por encabezado o, como respaldo, en **este orden clásico** (33 columnas):\n\nJugador | Fecha | Lesión (Sí/No) | Peso | Rot. Ext D | Rot. Ext I | Rot. Int D | Rot. Int I | Dorsiflexión D | Dorsiflexión I | Salto Horiz. Bi | CMJ Bi | CMJ Uni D | CMJ Uni I | Salto Horiz. D | Salto Horiz. I | Iso Ext D | Iso Ext I | Iso Flx D | Iso Flx I | Iso Add D | Iso Add I | S1(kg) | S1(m/s) | S2(kg) | S2(m/s) | S3(kg) | S3(m/s) | S4(kg) | S4(m/s) | S5(kg) | S5(m/s) | Comentarios")

            archivo = st.file_uploader("Sube tu plantilla Excel o CSV (.xlsx / .csv)", type=["xlsx", "csv"])
            
            if archivo and st.button(":material/upload: Procesar e Importar", type="primary"):
                try:
                    df_import = leer_archivo_tabular(archivo)
                    if df_import.empty:
                        st.error(":material/cancel: El archivo está vacío o no contiene filas.")
                    else:
                        cols_norm_val = {limpiar_nombre(c): c for c in df_import.columns}
                        alias_val = [
                            ("jugador", ["jugador", "deportista", "nombre", "player name"]),
                            ("fecha", ["fecha", "date"]),
                            ("lesion", ["lesion (si/no)", "lesion", "lesion activa"]),
                            ("peso_corporal", ["peso", "peso (kg)", "peso corporal", "peso_corporal"]),
                            ("mov_rot_ext_d", ["rot. ext d", "rot ext d", "mov_rot_ext_d"]),
                            ("mov_rot_ext_i", ["rot. ext i", "rot ext i", "mov_rot_ext_i"]),
                            ("mov_rot_int_d", ["rot. int d", "rot int d", "mov_rot_int_d"]),
                            ("mov_rot_int_i", ["rot. int i", "rot int i", "mov_rot_int_i"]),
                            ("mov_dorsi_d", ["dorsiflexion d", "dorsi. d", "dorsi d", "mov_dorsi_d"]),
                            ("mov_dorsi_i", ["dorsiflexion i", "dorsi. i", "dorsi i", "mov_dorsi_i"]),
                            ("sh_bi", ["salto horiz. bi", "salto horiz bi", "sh_bi"]),
                            ("cmj_bi", ["cmj bi", "cmj bilateral", "cmj_bi"]),
                            ("cmj_uni_d", ["cmj uni d", "cmj_uni_d"]),
                            ("cmj_uni_i", ["cmj uni i", "cmj_uni_i"]),
                            ("sh_d", ["salto horiz. d", "salto horiz d", "horiz. d", "sh_d"]),
                            ("sh_i", ["salto horiz. i", "salto horiz i", "horiz. i", "sh_i"]),
                            ("iso_ext_d", ["iso ext d", "iso ext d (n)", "iso_ext_d"]),
                            ("iso_ext_i", ["iso ext i", "iso ext i (n)", "iso_ext_i"]),
                            ("iso_flx_d", ["iso flx d", "iso flex d (n)", "iso flex d", "iso_flx_d"]),
                            ("iso_flx_i", ["iso flx i", "iso flex i (n)", "iso flex i", "iso_flx_i"]),
                            ("iso_add_d", ["iso add d", "iso add d (n)", "iso_add_d"]),
                            ("iso_add_i", ["iso add i", "iso add i (n)", "iso_add_i"]),
                            ("s1_kg", ["s1(kg)", "s1 kg", "s1 (kg)"]),
                            ("s1_vel", ["s1(m/s)", "s1 m/s", "s1 (m/s)"]),
                            ("s2_kg", ["s2(kg)", "s2 kg", "s2 (kg)"]),
                            ("s2_vel", ["s2(m/s)", "s2 m/s", "s2 (m/s)"]),
                            ("s3_kg", ["s3(kg)", "s3 kg", "s3 (kg)"]),
                            ("s3_vel", ["s3(m/s)", "s3 m/s", "s3 (m/s)"]),
                            ("s4_kg", ["s4(kg)", "s4 kg", "s4 (kg)"]),
                            ("s4_vel", ["s4(m/s)", "s4 m/s", "s4 (m/s)"]),
                            ("s5_kg", ["s5(kg)", "s5 kg", "s5 (kg)"]),
                            ("s5_vel", ["s5(m/s)", "s5 m/s", "s5 (m/s)"]),
                            ("comentarios", ["comentarios", "observaciones"]),
                        ]

                        col_res_val = {}
                        for idx_col, (campo, aliases) in enumerate(alias_val):
                            encontrada = next((cols_norm_val[limpiar_nombre(al)] for al in aliases if limpiar_nombre(al) in cols_norm_val), None)
                            if encontrada is not None:
                                col_res_val[campo] = encontrada
                            elif len(df_import.columns) >= 32 and idx_col < len(df_import.columns):
                                col_res_val[campo] = df_import.columns[idx_col]
                            else:
                                col_res_val[campo] = None

                        if not col_res_val["jugador"] or (len(df_import.columns) < 32 and not col_res_val["fecha"]):
                            st.error(":material/cancel: El archivo no contiene los encabezados mínimos (Jugador y Fecha) ni las 32-33 columnas clásicas. No se guardaron datos.")
                        else:
                            def _parse_fecha_val(v):
                                if pd.isna(v):
                                    return str(date.today())
                                if isinstance(v, (pd.Timestamp, datetime, date)):
                                    return pd.to_datetime(v).strftime("%Y-%m-%d")
                                txt = str(v).strip()
                                if not txt or txt.lower() in {"nan", "none", "null", "-"}:
                                    return str(date.today())
                                es_iso = len(txt) >= 10 and txt[:4].isdigit() and txt[4] in ("-", "/")
                                dt = pd.to_datetime(txt, dayfirst=not es_iso, errors="coerce")
                                return dt.strftime("%Y-%m-%d") if not pd.isna(dt) else txt[:10]

                            def _val_num(row_obj, campo):
                                c_real = col_res_val.get(campo)
                                return safe_float(row_obj.get(c_real)) if c_real is not None else 0.0

                            registros_validados = []
                            for _, row in df_import.iterrows():
                                c_jug = col_res_val["jugador"]
                                raw_jug = row.get(c_jug)
                                if pd.isna(raw_jug):
                                    continue
                                nombre_crudo = str(raw_jug).strip()
                                if not nombre_crudo or nombre_crudo.lower() in {"nan", "none", "null", "-", "--"}:
                                    continue

                                jug_bd = emparejar_nombre(nombre_crudo, jugadores) or nombre_crudo
                                raw_fecha = row.get(col_res_val["fecha"]) if col_res_val.get("fecha") else None
                                fecha_val = _parse_fecha_val(raw_fecha)

                                raw_les = row.get(col_res_val["lesion"]) if col_res_val.get("lesion") else ""
                                lesion_val = "Sí" if limpiar_nombre(raw_les) in {"si", "s", "1", "yes", "y", "true"} else "No"

                                peso_val = _val_num(row, "peso_corporal")
                                if peso_val <= 0:
                                    peso_val = obtener_ultimo_peso_antropometria(jug_bd, fecha_val)

                                p_sq = [_val_num(row, f"s{i}_kg") for i in range(1, 6)]
                                v_sq = [_val_num(row, f"s{i}_vel") for i in range(1, 6)]
                                rm_sq = calcular_rm_cientifico(p_sq, v_sq, peso_val)

                                c_com = col_res_val.get("comentarios")
                                raw_com = row.get(c_com) if c_com is not None else None
                                com_val = str(raw_com).strip() if (raw_com is not None and not pd.isna(raw_com) and str(raw_com).strip()) else "Importado desde archivo."

                                registros_validados.append({
                                    "id": str(uuid.uuid4()),
                                    "jugador": jug_bd,
                                    "fecha": fecha_val,
                                    "lesion": lesion_val,
                                    "peso_corporal": peso_val,
                                    "mov_rot_ext_d": _val_num(row, "mov_rot_ext_d"), "mov_rot_ext_i": _val_num(row, "mov_rot_ext_i"),
                                    "mov_rot_int_d": _val_num(row, "mov_rot_int_d"), "mov_rot_int_i": _val_num(row, "mov_rot_int_i"),
                                    "mov_dorsi_d": _val_num(row, "mov_dorsi_d"), "mov_dorsi_i": _val_num(row, "mov_dorsi_i"),
                                    "sh_bi": _val_num(row, "sh_bi"), "cmj_bi": _val_num(row, "cmj_bi"),
                                    "cmj_uni_d": _val_num(row, "cmj_uni_d"), "cmj_uni_i": _val_num(row, "cmj_uni_i"),
                                    "sh_d": _val_num(row, "sh_d"), "sh_i": _val_num(row, "sh_i"),
                                    "iso_ext_d": _val_num(row, "iso_ext_d"), "iso_ext_i": _val_num(row, "iso_ext_i"),
                                    "iso_flx_d": _val_num(row, "iso_flx_d"), "iso_flx_i": _val_num(row, "iso_flx_i"),
                                    "iso_add_d": _val_num(row, "iso_add_d"), "iso_add_i": _val_num(row, "iso_add_i"),
                                    "rm_sq": float(rm_sq),
                                    "perfil_sq": {"kg": p_sq, "vel": v_sq},
                                    "comentarios": com_val,
                                })

                            if not registros_validados:
                                st.warning(":material/warning: No se encontraron filas válidas para importar.")
                            else:
                                lista_actual = list(st.session_state.val_rom)
                                idx_val_exist = {
                                    (limpiar_nombre(v.get("jugador", "")), str(v.get("fecha", ""))[:10]): i
                                    for i, v in enumerate(lista_actual)
                                }
                                anadidos = 0
                                actualizados = 0
                                for nuevo_test in registros_validados:
                                    clave_v = (limpiar_nombre(nuevo_test["jugador"]), nuevo_test["fecha"])
                                    if clave_v in idx_val_exist:
                                        pos_ex = idx_val_exist[clave_v]
                                        nuevo_test["id"] = lista_actual[pos_ex].get("id", nuevo_test["id"])
                                        lista_actual[pos_ex] = nuevo_test
                                        actualizados += 1
                                    else:
                                        idx_val_exist[clave_v] = len(lista_actual)
                                        lista_actual.append(nuevo_test)
                                        anadidos += 1

                                st.session_state.val_rom = lista_actual
                                guardar_datos(modulo="configuracion")
                                st.success(f":material/check_circle: ¡Se han procesado {len(registros_validados)} valoraciones ({anadidos} nuevas, {actualizados} actualizadas sin duplicados)!")
                                st.rerun()
                except Exception as e:
                    st.error(f":material/cancel: Error al procesar el archivo. No se guardaron cambios parciales. Detalle técnico: {e}")

# ==========================================
# PESTAÑA 3: TABLA DE REGISTROS Y GESTIÓN
# ==========================================
with tab_reg:
    st.markdown("### :material/list_alt: Tabla de Registros y Gestión")
    
    if not valoraciones:
        st.info(":material/info: No hay valoraciones registradas todavía.")
    else:
        df_vals = pd.DataFrame(valoraciones)
        
        cf1, cf2 = st.columns(2)
        with cf1:
            lista_jug_unicos = sorted(df_vals['jugador'].dropna().unique())
            filtro_jug = st.selectbox("Filtrar por Deportista:", ["Todos"] + lista_jug_unicos)
            
        df_filtrado = df_vals.copy()
        if filtro_jug != "Todos": df_filtrado = df_filtrado[df_filtrado['jugador'] == filtro_jug]

        renombres = {
            'fecha': 'Fecha', 'jugador': 'Deportista', 'lesion': 'Lesión', 'peso_corporal': 'Peso (kg)',
            'mov_rot_ext_d': 'Rot. Ext D', 'mov_rot_ext_i': 'Rot. Ext I', 'mov_rot_int_d': 'Rot. Int D', 'mov_rot_int_i': 'Rot. Int I', 
            'mov_dorsi_d': 'Dorsi. D', 'mov_dorsi_i': 'Dorsi. I',
            'sh_bi': 'Salto Horiz Bi', 'cmj_bi': 'CMJ Bi', 'cmj_uni_d': 'CMJ Uni D', 'cmj_uni_i': 'CMJ Uni I', 'sh_d': 'Salto Horiz D', 'sh_i': 'Salto Horiz I',
            'iso_ext_d': 'Iso Ext D (N)', 'iso_ext_i': 'Iso Ext I (N)', 'iso_flx_d': 'Iso Flex D (N)', 'iso_flx_i': 'Iso Flex I (N)',
            'iso_add_d': 'Iso Add D (N)', 'iso_add_i': 'Iso Add I (N)', 'rm_sq': '1RM Sentadilla (kg)', 'comentarios': 'Comentarios'
        }
        
        cols_base = ['Deportista', 'Fecha', 'Lesión', 'Peso (kg)']
        df_mostrar = df_filtrado.rename(columns=renombres)
        cols_existentes = [c for c in df_mostrar.columns if c in renombres.values()]
        orden_final = cols_base + [c for c in cols_existentes if c not in cols_base]
        
        mostrar_tabla_moderna(df_mostrar[orden_final])

        st.markdown("---")
        st.markdown("#### :material/settings: Gestión: Modificar o Eliminar Registro")
        opciones_gestion = {row['id']: f"{row['jugador']} - {row['fecha']}" for idx, row in df_filtrado.iterrows()}
        val_seleccionada = st.selectbox("Selecciona una valoración para gestionarla:", [None] + list(opciones_gestion.keys()), format_func=lambda x: opciones_gestion[x] if x else "Seleccionar registro...")
        
        if val_seleccionada:
            if st.button(":material/delete_forever: Eliminar Registro Definitivamente", type="primary"):
                st.session_state.val_rom = [v for v in st.session_state.val_rom if v['id'] != val_seleccionada]
                guardar_datos(modulo="configuracion")
                st.success(":material/check_circle: ¡Registro eliminado correctamente!")
                st.rerun()
