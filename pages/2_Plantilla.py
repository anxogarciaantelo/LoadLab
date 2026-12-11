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
    calcular_dias_baja_lesion,
    calcular_monotonia_7d,
    calcular_readiness,
    calcular_zscore_wellness,
    clasificar_disponibilidad_actual,
    color_readiness,
    evaluar_alertas_carga,
    evaluar_alertas_readiness,
    limpiar_nombre,
    obtener_ewma_fecha,
    safe_float,
)
from utils.math_helpers import esc_html, get_base64_of_bin_file, mostrar_tabla_moderna, render_estado_vacio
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
                        
                        if jug.get("foto"):
                            try:
                                img_src = resolver_url_media(jug["foto"])
                                if img_src:
                                    img_html = f'<img src="{esc_html(img_src)}" style="border-color: {est_col};">'
                                else:
                                    img_html = f'<div style="height: 58px; width: 58px; margin: 4px auto 6px auto; border-radius: 50%; border: 2px solid {est_col}; display: flex; align-items: center; justify-content: center; background: #0b0e14;"><span class="material-symbols-outlined" style="font-size: 34px; color: #64748b;">person</span></div>'
                            except Exception:
                                img_html = f'<div style="height: 58px; width: 58px; margin: 4px auto 6px auto; border-radius: 50%; border: 2px solid {est_col}; display: flex; align-items: center; justify-content: center; background: #0b0e14;"><span class="material-symbols-outlined" style="font-size: 34px; color: #64748b;">person</span></div>'
                        else:
                            img_html = f'<div style="height: 58px; width: 58px; margin: 4px auto 6px auto; border-radius: 50%; border: 2px solid {est_col}; display: flex; align-items: center; justify-content: center; background: #0b0e14;"><span class="material-symbols-outlined" style="font-size: 34px; color: #64748b;">person</span></div>'
                        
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
                        
                        if st.button(":material/search: Perfil", key=f"btn_ver_perfil_{idx_global}", use_container_width=True):
                            st.session_state.vista_plantilla = f":material/person: {nombre}"
                            st.rerun()

        # --- BOTÓN INFERIOR DERECHO PARA MODIFICAR PLANTILLA ---
        st.markdown("---")
        c_vacio, c_btn_mod = st.columns([6, 1])
        with c_btn_mod:
            if st.button(":material/settings: Modificar", use_container_width=True):
                st.session_state.vista_plantilla = ":material/settings: Modificar Plantilla"
                st.rerun()
        
elif st.session_state.vista_plantilla == ":material/settings: Modificar Plantilla":
    if st.button(":material/arrow_back: Volver a la Plantilla", key="btn_volver_mod"):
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
                
            if st.form_submit_button(":material/save: Guardar Jugador") and nombre_j:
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
                
                if st.form_submit_button(":material/delete_forever: Confirmar Eliminación Global"):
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
    
    if st.button(":material/arrow_back: Volver a la Plantilla", key="btn_volver_plantilla"):
        st.session_state.vista_plantilla = ":material/groups: Plantilla"
        st.rerun()
        
    col_i1, col_i2 = st.columns([1, 4])
    with col_i1:
            if jugador.get("foto"):
                try:
                    img_src = resolver_url_media(jugador["foto"])
                    if img_src:
                        st.markdown(f'<img src="{esc_html(img_src)}" style="width:100%; max-width:200px; border-radius:10px;">', unsafe_allow_html=True)
                    else:
                        st.markdown(":material/person: (Sin foto)")
                except Exception:
                    st.markdown(":material/person:")
            else:
                st.markdown(":material/person: (Sin foto)")
            
            st.markdown(f"## {jugador['dorsal']} | **{jugador['JUGADOR']}**")
            st.caption(f"{jugador['pos_1']} | {jugador['lateralidad']}")
            st.caption(f"{jugador['edad']} años | {jugador['altura']} cm")
            
            with st.expander(":material/edit: Editar Perfil"):
                with st.form(f"edit_jug_{i}"):
                    new_pos1 = st.selectbox("Posición 1:", ["Portero", "Central", "Lateral", "Mediocentro", "Mediapunta", "Extremo", "Delantero"], index=["Portero", "Central", "Lateral", "Mediocentro", "Mediapunta", "Extremo", "Delantero"].index(jugador['pos_1']))
                    
                    opciones_pos2 = ["Ninguna", "Portero", "Central", "Lateral", "Mediocentro", "Mediapunta", "Extremo", "Delantero"]
                    idx_pos2 = opciones_pos2.index(jugador.get('pos_2', 'Ninguna')) if jugador.get('pos_2', 'Ninguna') in opciones_pos2 else 0
                    new_pos2 = st.selectbox("Posición 2:", opciones_pos2, index=idx_pos2)
                    
                    new_lat = st.selectbox("Lateralidad:", ["Diestro", "Zurdo", "Ambidiestro"], index=["Diestro", "Zurdo", "Ambidiestro"].index(jugador.get('lateralidad', 'Diestro')))
                    new_edad = st.number_input("Edad:", value=jugador['edad'])
                    new_alt = st.number_input("Altura:", value=jugador['altura'])
                    new_dorsal = st.number_input("Dorsal:", value=jugador['dorsal'])
                    new_foto = st.file_uploader("Actualizar foto (Dejar vacío para mantener):", type=["jpg", "png", "jpeg"])
                    
                    if st.form_submit_button(":material/save: Guardar Cambios"):
                        st.session_state.plantilla[i]['pos_1'] = new_pos1
                        st.session_state.plantilla[i]['pos_2'] = new_pos2
                        st.session_state.plantilla[i]['POS'] = "POR" if new_pos1=="Portero" else ("DEF" if new_pos1 in ["Central", "Lateral"] else ("MED" if new_pos1 in ["Mediocentro", "Mediapunta"] else "ATA"))
                        st.session_state.plantilla[i]['lateralidad'] = new_lat
                        st.session_state.plantilla[i]['edad'] = new_edad
                        st.session_state.plantilla[i]['altura'] = new_alt
                        st.session_state.plantilla[i]['dorsal'] = new_dorsal
                        if new_foto: st.session_state.plantilla[i]['foto'] = get_base64_of_bin_file(new_foto)
                        guardar_datos(modulo="plantilla")
                        st.rerun()

    with col_i2:
            vistas_perfil_jug = [
                ":material/psychology: Bienestar",
                ":material/local_fire_department: Carga Interna",
                ":material/satellite_alt: Perfil GPS",
                ":material/healing: Historial Médico",
                ":material/scale: Composición Corporal",
                ":material/fitness_center: Valoraciones",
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

            df_j = pd.DataFrame()
            if vista_perfil_sel in vistas_perfil_jug[:4]:
                if "df_master_informes" in st.session_state and not st.session_state.df_master_informes.empty:
                    df_j = st.session_state.df_master_informes[st.session_state.df_master_informes['JUGADOR'] == jugador["JUGADOR"]].copy()
                    df_j = df_j.rename(columns={"TIPO_SESION": "TIPO"})

            if vista_perfil_sel == vistas_perfil_jug[0]:
                    if df_j.empty or 'TQR' not in df_j.columns:
                        st.info("No hay datos de bienestar registrados para este jugador.")
                    else:
                        df_w = df_j[df_j['TQR'] > 0].copy()
                        if df_w.empty:
                            st.info("No hay encuestas de bienestar para este jugador.")
                        else:
                            # --- NUEVO: KPIs del Último Registro (Estado Actual) ---
                            df_w_sorted = df_w.sort_values("FECHA", ascending=True)
                            ultimo_w = df_w_sorted.iloc[-1]
                            
                            st.markdown("#### :material/bolt: Estado Actual (Último Registro)")
                            cu1, cu2, cu3, cu4, cu5, cu6, cu7 = st.columns(7)
                            cu1.metric("TQR", f"{safe_float(ultimo_w['TQR']):.1f}")
                            cu2.metric("Wellness", f"{safe_float(ultimo_w['WELLNESS']):.1f}")
                            cu3.metric("Fatiga", f"{safe_float(ultimo_w.get('W_Fatiga', 0)):.1f}")
                            cu4.metric("Sueño", f"{safe_float(ultimo_w.get('W_Sueño', 0)):.1f}")
                            cu5.metric("Dolor", f"{safe_float(ultimo_w.get('W_Dolor', 0)):.1f}")
                            cu6.metric("Estrés", f"{safe_float(ultimo_w.get('W_Estres', 0)):.1f}")
                            cu7.metric("Humor", f"{safe_float(ultimo_w.get('W_Humor', 0)):.1f}")
                            
                            # --- KPIs Promedio Originales ---
                            st.markdown("#### :material/psychology: Promedios de Bienestar")
                            cw1, cw2, cw3, cw4, cw5, cw6, cw7 = st.columns(7)
                            cw1.metric("TQR Medio", f"{df_w['TQR'].mean():.1f}")
                            cw2.metric("Wellness (Tot)", f"{df_w['WELLNESS'].mean():.1f}")
                            cw3.metric("Fatiga", f"{df_w.get('W_Fatiga', pd.Series([0])).mean():.1f}")
                            cw4.metric("Sueño", f"{df_w.get('W_Sueño', pd.Series([0])).mean():.1f}")
                            cw5.metric("Dolor", f"{df_w.get('W_Dolor', pd.Series([0])).mean():.1f}")
                            cw6.metric("Estrés", f"{df_w.get('W_Estres', pd.Series([0])).mean():.1f}")
                            cw7.metric("Humor", f"{df_w.get('W_Humor', pd.Series([0])).mean():.1f}")
                            
                            u_tqr = safe_float(ultimo_w['TQR'])
                            u_well = safe_float(ultimo_w['WELLNESS'])
                            fecha_ult_w = str(ultimo_w['FECHA'])[:10]
                            z_well_map = calcular_zscore_wellness(st.session_state.get("df_master_informes", pd.DataFrame()), fecha_ult_w)
                            st_j_w = z_well_map.get(jugador["JUGADOR"])
                            
                            alertas_w = []
                            if u_tqr > 0:
                                if u_tqr <= 3:
                                    alertas_w.append(f":material/error: Recuperación Crítica ({u_tqr:.1f})")
                                elif u_tqr == 4:
                                    alertas_w.append(f":material/warning: Recuperación Moderada ({u_tqr:.1f})")
                                    
                            if u_well > 0:
                                if u_well >= 24:
                                    alertas_w.append(f":material/error: Wellness Crítico ({u_well:.1f})")
                                elif 18 <= u_well <= 23:
                                    alertas_w.append(f":material/warning: Wellness Moderado ({u_well:.1f})")

                            if st_j_w and st_j_w.get("baseline_ok"):
                                for al_z in evaluar_alertas_readiness(ultimo_w, st_j_w):
                                    ico_z = ":material/error:" if al_z["lvl"] == "rojo" else ":material/warning:"
                                    alertas_w.append(f"{ico_z} {al_z['txt']}")
                            
                            if alertas_w:
                                for al in alertas_w: st.warning(al)
                            else:
                                st.success(":material/check_circle: Valores de bienestar en rangos óptimos.")
                            if not st_j_w or not st_j_w.get("baseline_ok"):
                                st.caption(":material/info: Sin baseline Z-Score individual suficiente (< 6 registros previos en 28 días).")
                                
                            st.markdown("#### Últimos Registros")
                            # --- NUEVO: Renombrar columnas de la tabla ---
                            df_w_show = df_w[['FECHA', 'TIPO', 'TQR', 'WELLNESS', 'W_Fatiga', 'W_Sueño', 'W_Dolor', 'W_Estres', 'W_Humor']].tail(5).sort_values("FECHA", ascending=False)
                            df_w_show = df_w_show.rename(columns={
                                'W_Fatiga': 'FATIGA',
                                'W_Sueño': 'SUEÑO',
                                'W_Dolor': 'DOLOR',
                                'W_Estres': 'ESTRÉS',
                                'W_Humor': 'HUMOR'
                            })
                            mostrar_tabla_moderna(df_w_show.style.hide(axis="index").format(precision=0))

            elif vista_perfil_sel == vistas_perfil_jug[1]:
                    if df_j.empty or 'CARGA' not in df_j.columns:
                        st.info("No hay datos de carga para este jugador.")
                    else:
                        hoy_ci_str = str(date.today())
                        df_master_ci = st.session_state.get("df_master_informes", pd.DataFrame())
                        ewma_dict = obtener_ewma_fecha(hoy_ci_str, df_master=df_master_ci, sesiones=st.session_state.sesiones)
                        j_ewma = ewma_dict.get(jugador["JUGADOR"], {"EWMA AGUDA": 0, "EWMA CRÓNICA": 0, "RATIO A/C": 1.0})
                        
                        # --- NUEVO: KPIs del Último Registro de Carga ---
                        # --- CÓDIGO OPTIMIZADO: Lectura directa en milisegundos ---
                        df_ci_sorted = df_j[df_j['MIN'] > 0].sort_values("FECHA", ascending=True)
                        if not df_ci_sorted.empty:
                            ultimo_ci = df_ci_sorted.iloc[-1]
                            carga_aguda_ultima = ultimo_ci.get('EWMA AGUDA', 0.0)
                            
                            st.markdown("#### :material/bolt: Estado Actual (Última Sesión)")
                            cu_ci1, cu_ci2, cu_ci3, cu_ci4 = st.columns(4)
                            cu_ci1.metric("Tipo de Sesión", ultimo_ci['TIPO'])
                            cu_ci2.metric("Minutos", f"{ultimo_ci['MIN']:.0f}'")
                            cu_ci3.metric("RPE", f"{ultimo_ci['RPE']:.1f}")
                            cu_ci4.metric("Carga Aguda", f"{carga_aguda_ultima:.0f} UA")
                        
                        st.markdown("#### :material/local_fire_department: Carga Interna (Acumulados y Promedios)")
                        cc1, cc2, cc3, cc4, cc5 = st.columns(5)
                        cc1.metric("Total Minutos", f"{df_j['MIN'].sum():.0f}'")
                        cc2.metric("RPE Promedio", f"{df_j[df_j['RPE']>0]['RPE'].mean():.1f}")
                        cc3.metric("Carga Aguda Actual", f"{j_ewma['EWMA AGUDA']:.0f}")
                        cc4.metric("Carga Crónica Actual", f"{j_ewma['EWMA CRÓNICA']:.0f}")
                        cc5.metric("EWMA Actual", f"{j_ewma['RATIO A/C']:.2f}")
                        
                        disp_actual_pl = clasificar_disponibilidad_actual(
                            st.session_state.plantilla,
                            st.session_state.sesiones,
                            st.session_state.lesiones,
                        )
                        cat_jug_ci = disp_actual_pl.get(limpiar_nombre(jugador["JUGADOR"]), {}).get("categoria", "Disponible")
                        monot_ind, strain_ind = calcular_monotonia_7d(
                            st.session_state.sesiones, jugador["JUGADOR"], hoy_ci_str, devolver_strain=True, df_master=df_master_ci
                        )
                        alertas_carga_ind = [
                            f"{':material/error:' if a['lvl'] == 'rojo' else ':material/warning:'} {a['txt']}"
                            for a in evaluar_alertas_carga(
                                j_ewma,
                                monot=monot_ind,
                                strain=strain_ind,
                                incluir_moderado=True,
                                estado_jugador=cat_jug_ci,
                            )
                        ]

                        if cat_jug_ci in ("Lesionado", "Readaptación"):
                            st.info(f":material/healing: Jugador actualmente en estado **{cat_jug_ci}**. Se omiten las alertas estándar de carga de grupo.")
                        elif alertas_carga_ind:
                            for al in alertas_carga_ind: st.warning(al)
                        else:
                            st.success(":material/check_circle: Parámetros de carga y ratio A/C en zona segura.")

                        st.markdown("#### :material/list_alt: Últimos Registros de Carga Interna")
                        
                        # Ya no hay cálculos forzados, la tabla hereda los datos calculados de forma segura
                        df_tabla_ci = df_j.copy()
                        df_tabla_ci['AGUDA'] = df_tabla_ci.get('EWMA AGUDA', 0.0)
                        df_tabla_ci['CRONICA'] = df_tabla_ci.get('EWMA CRÓNICA', 0.0)
                        df_tabla_ci['EWMA'] = df_tabla_ci.get('RATIO A/C', 0.0)

                        cols_ver_ci_indiv = ['FECHA', 'TIPO', 'RPE', 'MIN', 'CARGA', 'AGUDA', 'CRONICA', 'EWMA']
                        df_ultimos_ci_indiv = df_tabla_ci[cols_ver_ci_indiv].sort_values("FECHA", ascending=False).head(5)
                        mostrar_tabla_moderna(df_ultimos_ci_indiv.style.hide(axis="index").format(precision=2))
                
            elif vista_perfil_sel == vistas_perfil_jug[2]:
                if df_j.empty or df_j['DIS'].sum() == 0:
                    st.info("No hay datos de GPS validados para este jugador.")
                else:
                    # MAPEO INDIVIDUAL EXTENDIDO
                    if 'HID >21' in df_j.columns: df_j['DIS AI'] = df_j['HID >21']
                    if 'SPR >24' in df_j.columns: df_j['Nº SPR'] = df_j['SPR >24']
                    if 'ACC >3' in df_j.columns: df_j['ACC'] = df_j['ACC >3']
                    if 'DCC >3' in df_j.columns: df_j['DCC'] = df_j['DCC >3']
                    if 'V_Max' in df_j.columns: df_j['VMAX'] = df_j['V_Max']
                
                    st.markdown("#### :material/directions_run: Perfil de GPS Individual")
                    f_tipo_g = st.selectbox("Filtrar por:", ["TODOS", "Partido", "Entrenamiento"], key=f"g_t_{i}")
                    f_md_g = "TODOS"
                    if f_tipo_g == "Entrenamiento": f_md_g = st.selectbox("Match Day:", ["TODOS", "MD-6", "MD-5", "MD-4", "MD-3", "MD-2", "MD-1", "MD+1", "MD+2", "TD"], key=f"g_m_{i}")
                    
                    # Filtro estricto: Solo registros donde la distancia sea > 0 y NO virtuales (protege VMAX y perfiles)
                    if 'GPS_VIRTUAL' not in df_j.columns:
                        df_j['GPS_VIRTUAL'] = False
                    df_jg = df_j[(df_j['DIS'] > 0) & (df_j['GPS_VIRTUAL'] != True)].copy()
                    
                    if f_tipo_g == "Partido":
                        df_jg = df_jg[df_jg['TIPO'].isin(["Partido", "Partido Oficial", "Partido Amistoso"])]
                    elif f_tipo_g != "TODOS":
                        df_jg = df_jg[df_jg['TIPO'] == f_tipo_g]
                    if f_tipo_g == "Entrenamiento" and f_md_g != "TODOS": df_jg = df_jg[df_jg['MD'] == f_md_g]
                    
                    if df_jg.empty:
                        st.warning("No hay registros GPS para este filtro.")
                    else:
                        if 'MIN_GPS' in df_jg.columns:
                            min_gps_num = pd.to_numeric(df_jg['MIN_GPS'], errors='coerce').fillna(0.0)
                            min_base = pd.to_numeric(df_jg['MIN'], errors='coerce').fillna(0.0)
                            min_gps_col = pd.Series(np.where(min_gps_num > 0, min_gps_num, min_base), index=df_jg.index, dtype=float)
                        else:
                            min_gps_col = pd.to_numeric(df_jg['MIN'], errors='coerce').fillna(0.0).astype(float)
                        m_gps = df_jg[['DIS', 'DIS AI', 'Nº SPR', 'ACC', 'DCC', 'VMAX', 'Z1', 'Z2', 'Z3', 'Z4', 'Z5', 'Z6']].mean()
                        prom_min = float(min_gps_col.mean()) if not min_gps_col.empty else 0.0
                        
                        cg1, cg2, cg3, cg4 = st.columns(4)
                        cg1.metric("DIS Total (km)", f"{m_gps['DIS']:.2f}")
                        cg2.metric("HSR (>21 km/h)", f"{m_gps['DIS AI']:.2f}")
                        cg3.metric("ACC / DCC (>3 m/s²)", f"{m_gps['ACC']:.1f} / {m_gps['DCC']:.1f}")
                        cg4.metric("V. Máxima Histórica", f"{df_jg['VMAX'].max():.1f} km/h")
                        
                        st.markdown("##### Promedios por Minuto (GPS)")
                        cg5, cg6, cg7 = st.columns(3)
                        cg5.metric("m / min", f"{(m_gps['DIS'] / prom_min * 1000):.1f}" if prom_min > 0 else "0.0")
                        cg6.metric("HSR m / min", f"{(m_gps['DIS AI'] / prom_min):.2f}" if prom_min > 0 else "0.0")
                        cg7.metric("ACC / min", f"{(m_gps['ACC'] / prom_min):.2f}" if prom_min > 0 else "0.0")

                        st.markdown("---")
                        st.markdown("##### :material/speed: Espectro Metabólico de Zonas de Velocidad (Z1 - Z6)")
                        zonas_vals = [safe_float(m_gps.get(f'Z{z}', 0)) for z in range(1, 7)]
                        if sum(zonas_vals) > 0:
                            etiquetas_z = ["Z1 (0-14 km/h)", "Z2 (14-21 km/h)", "Z3 (21-24 km/h)", "Z4 (24-27 km/h)", "Z5 (27-30 km/h)", "Z6 (>30 km/h)"]
                            colores_z = ["#475569", "#0ea5e9", "#10b981", "#C5A059", "#f59e0b", "#ef4444"]
                            df_z_ind = pd.DataFrame({"Zona": etiquetas_z, "Metros": zonas_vals})
                            fig_z_ind = px.bar(
                                df_z_ind, x="Metros", y="Zona", orientation="h", color="Zona",
                                color_discrete_sequence=colores_z, text="Metros",
                                title="Promedio de Metros por Zona Locomotora"
                            )
                            fig_z_ind.update_traces(texttemplate="%{text:.0f} m", textposition="outside")
                            fig_z_ind.update_layout(showlegend=False, height=290, xaxis_title="Metros (m)", yaxis_title="", plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
                            st.plotly_chart(fig_z_ind, use_container_width=True, key=f"jug_zonas_{i}")
                        
            elif vista_perfil_sel == vistas_perfil_jug[3]:
                    jug_clean_med = limpiar_nombre(jugador['JUGADOR'])
                    les_jug = [l for l in st.session_state.lesiones if limpiar_nombre(l.get('jugador')) == jug_clean_med]
                    if not les_jug:
                        st.success(":material/check_circle: El jugador está limpio. No ha sufrido lesiones esta temporada.")
                    else:
                        df_l = pd.DataFrame(les_jug)
                        df_l['dias_baja_real'] = df_l.apply(calcular_dias_baja_lesion, axis=1)
                        conteo_zonas = Counter([l['zona'] for l in les_jug])
                        
                        # --- Cálculos para los KPIs extendidos (incluye activas hasta hoy, respetando alta en Readaptación) ---
                        total_lesiones = len(les_jug)
                        dias_totales = int(df_l['dias_baja_real'].sum())
                        promedio_dias = dias_totales / total_lesiones if total_lesiones > 0 else 0.0
                        
                        zona_mas_frec = conteo_zonas.most_common(1)[0] if conteo_zonas else ("N/A", 0)
                        zona_str = f"{zona_mas_frec[0]} ({zona_mas_frec[1]})" if zona_mas_frec[0] != "N/A" else "N/A"
                        
                        # Cálculo de incidencia lesional (/1000h)
                        minutos_totales = df_j['MIN'].sum() if not df_j.empty else 0
                        horas_exposicion = minutos_totales / 60.0
                        incidencia = (total_lesiones / horas_exposicion * 1000) if horas_exposicion > 0 else 0
                        
                        st.markdown("#### :material/healing: Historial Médico")
                        cm1, cm2, cm3, cm4, cm5 = st.columns(5)
                        cm1.metric("Total Lesiones", total_lesiones)
                        cm2.metric("Días Baja (Tot.)", f"{dias_totales}")
                        cm3.metric("Días Baja (Prom.)", f"{promedio_dias:.1f}")
                        cm4.metric("Incidencia (/1000h)", f"{incidencia:.1f}")
                        cm5.metric("Zona +Frecuente", zona_str)
                        
                        alertas_med = [zona for zona, count in conteo_zonas.items() if count >= 2]
                        if alertas_med:
                            st.error(f":material/error: **Riesgo Crónico:** El jugador ha sufrido múltiples lesiones en: {', '.join(alertas_med)}. Considerar protocolo preventivo específico.")
                        
                        # --- Renombrar columnas para la tabla visual ---
                        df_l['dias_baja_display'] = df_l.apply(
                            lambda r: f"{int(r['dias_baja_real'])} (Activa)" if r.get('estado') == 'Activa' else str(int(r['dias_baja_real'])),
                            axis=1,
                        )
                        df_mostrar_med = df_l[['id_sesion', 'tipo', 'zona', 'lado', 'estado', 'dias_baja_display']].sort_values('id_sesion', ascending=False)
                        df_mostrar_med = df_mostrar_med.rename(columns={
                            'id_sesion': 'FECHA',
                            'tipo': 'TIPO DE LESIÓN',
                            'zona': 'ZONA',
                            'lado': 'LADO',
                            'estado': 'ESTADO',
                            'dias_baja_display': 'DÍAS DE BAJA'
                        })
                        mostrar_tabla_moderna(df_mostrar_med.style.hide(axis="index"))

            elif vista_perfil_sel == vistas_perfil_jug[4]:
                ant_jug = [a for a in st.session_state.antropometria if a['jugador'] == jugador['JUGADOR']]
                if not ant_jug:
                    st.info("No hay datos antropométricos registrados.")
                else:
                    df_aj = pd.DataFrame(ant_jug)
                    df_aj['fecha_dt'] = pd.to_datetime(df_aj['fecha'], errors='coerce')
                    df_aj = df_aj.sort_values('fecha_dt', ascending=False).copy()
                    for col_a in ['Peso', 'P_Tricipital', 'P_Subescapular', 'P_Suprailiaco', 'P_Abdominal']:
                        if col_a in df_aj.columns:
                            df_aj[col_a] = pd.to_numeric(df_aj[col_a], errors='coerce').fillna(0.0)
                        else:
                            df_aj[col_a] = 0.0

                    suma_raw = df_aj['P_Tricipital'] + df_aj['P_Subescapular'] + df_aj['P_Suprailiaco'] + df_aj['P_Abdominal']
                    df_aj['Suma_Pliegues'] = np.where(suma_raw > 0, suma_raw, np.nan)
                    df_aj['% Graso'] = np.where(suma_raw > 0, (suma_raw * 0.153) + 5.783, np.nan)
                    df_aj['Peso'] = np.where(df_aj['Peso'] > 0, df_aj['Peso'], np.nan)
                    df_aj['Kg Magros'] = np.where((suma_raw > 0) & pd.notna(df_aj['Peso']), df_aj['Peso'] * (1.0 - (df_aj['% Graso'] / 100.0)), np.nan)
                    
                    ultimo = df_aj.iloc[0]
                    st.markdown(f"#### :material/scale: Último Pesaje ({ultimo['fecha']})")
                    ca1, ca2, ca3, ca4 = st.columns(4)
                    ca1.metric("Peso", f"{ultimo['Peso']:.1f} kg" if pd.notna(ultimo['Peso']) else "-")
                    ca2.metric("∑ 4 Pliegues (Principal)", f"{ultimo['Suma_Pliegues']:.1f} mm" if pd.notna(ultimo['Suma_Pliegues']) else "-")
                    ca3.metric("Masa Magra", f"{ultimo['Kg Magros']:.1f} kg" if pd.notna(ultimo['Kg Magros']) else "-")
                    ca4.metric("% Graso (Ref. Faulkner)", f"{ultimo['% Graso']:.2f} %" if pd.notna(ultimo['% Graso']) else "-")
                    
                    df_aj['Anio_Mes'] = df_aj['fecha_dt'].dt.strftime('%Y-%m')
                    orden_am_pl = sorted(df_aj['Anio_Mes'].dropna().unique().tolist())
                    df_evo_jug = df_aj.groupby('Anio_Mes')[['Peso', 'Suma_Pliegues', '% Graso']].mean().reindex(orden_am_pl).reset_index()
                    
                    fig_evo_jug = go.Figure()
                    fig_evo_jug.add_trace(go.Bar(x=df_evo_jug['Anio_Mes'], y=df_evo_jug['Peso'], name="Peso (kg)", marker_color='#00b4d8'))
                    fig_evo_jug.add_trace(go.Scatter(x=df_evo_jug['Anio_Mes'], y=df_evo_jug['Suma_Pliegues'], name="∑ 4 Pliegues (mm)", yaxis="y2", mode="lines+markers", line=dict(color="#f59e0b", width=3), connectgaps=True))
                    fig_evo_jug.update_layout(
                        title="Evolución Corporal (Año-Mes)", 
                        yaxis_title="Peso (kg)", 
                        yaxis2=dict(title="∑ 4 Pliegues (mm)", overlaying="y", side="right"),
                        xaxis=dict(type='category', categoryorder='array', categoryarray=orden_am_pl, title="Año-Mes")
                    )
                    st.plotly_chart(fig_evo_jug, use_container_width=True, key=f"jug_antro_{i}")

            elif vista_perfil_sel == vistas_perfil_jug[5]:
                vals_jug = [v for v in st.session_state.get('val_rom', []) if v.get('jugador') == jugador['JUGADOR']]
                if not vals_jug:
                    st.info("No hay valoraciones físicas registradas para este jugador.")
                else:
                    v_latest = sorted(vals_jug, key=lambda x: x.get('fecha', ''))[-1]
                    st.markdown(f"#### :material/analytics: Última Valoración ({v_latest['fecha']})")
                    c1, c2, c3 = st.columns(3)
                    c1.metric("1RM Sentadilla", f"{safe_float(v_latest.get('rm_sq', v_latest.get('rm_sentadilla', 0)))} kg")
                    c2.metric("CMJ Bilateral", f"{safe_float(v_latest.get('cmj_bi', 0))} cm")
                    c3.metric("F. Iso Cuádriceps (D / I)", f"{safe_float(v_latest.get('iso_ext_d', 0))} / {safe_float(v_latest.get('iso_ext_i', 0))} N")
                    
                    st.markdown("##### :material/manage_search: Asimetrías Destacadas")
                    def get_asi_str(d, i):
                        d_v, i_v = safe_float(d), safe_float(i)
                        if d_v <= 0 or i_v <= 0: return "-"
                        return f"{abs(d_v - i_v) / max(d_v, i_v) * 100:.1f}%"
                    
                    ca1, ca2, ca3 = st.columns(3)
                    ca1.metric("CMJ Unilateral", get_asi_str(v_latest.get('cmj_uni_d', 0), v_latest.get('cmj_uni_i', 0)))
                    ca2.metric("Iso Isquiosurales", get_asi_str(v_latest.get('iso_flx_d', 0), v_latest.get('iso_flx_i', 0)))
                    ca3.metric("Dorsiflexión Tobillo", get_asi_str(v_latest.get('mov_dorsi_d', 0), v_latest.get('mov_dorsi_i', 0)))
                    st.caption("Visita el módulo de 'Valoraciones' en el menú lateral para ver su Perfil Carga-Velocidad (VBT) en Sentadilla, criterios de ROM con mínimos absolutos y gráficas evolutivas completas.")

