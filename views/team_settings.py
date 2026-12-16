import pandas as pd
import streamlit as st
from database.db_manager import guardar_datos
from utils.load_engine import (
    DEFAULT_MINUTOS_REF_PARTIDO,
    MAX_MINUTOS_REF_PARTIDO,
    MIN_MINUTOS_REF_PARTIDO,
    ORDEN_BAREMOS_XMD,
    get_default_baremos_xmd,
    guardar_baremos_en_config_mapeo,
    obtener_baremos_xmd,
    obtener_minutos_ref_partido,
)
from utils.math_helpers import get_base64_of_bin_file, get_default_config_mapeo

def render_panel_principal():
    # Envolver en 3 columnas principales
    col_gestion, col_mapeo, col_clima = st.columns(3)
    
    # --- COLUMNA 1: GESTIÓN DEL EQUIPO ---
    with col_gestion:
        st.markdown("#### :material/shield: Gestión del Equipo")
        with st.expander(":material/settings: Modificar Configuración y Datos", expanded=True):
            with st.form("form_modificar_cuenta"):
                nuevo_nombre = st.text_input("Nombre del Equipo", value=st.session_state.get("nombre_equipo", ""))
                nueva_categoria = st.text_input("Categoría", value=st.session_state.get("categoria_equipo", ""))
                nueva_division = st.text_input("División", value=st.session_state.get("division_equipo", ""))
                nueva_temporada = st.text_input("Temporada", value=st.session_state.get("temporada_equipo", ""))
                nueva_ubicacion = st.text_input("Ciudad del Equipo (Para clima):", value=st.session_state.get("ubicacion_local", ""))
                nuevo_escudo_up = st.file_uploader("Escudo del Equipo (Imagen):", type=["jpg", "png", "jpeg"])
                
                btn_guardar_cuenta = st.form_submit_button(":material/save: Guardar Cambios", type="primary", use_container_width=True)
                if btn_guardar_cuenta:
                    st.session_state.nombre_equipo = nuevo_nombre
                    st.session_state.categoria_equipo = nueva_categoria
                    st.session_state.division_equipo = nueva_division
                    st.session_state.temporada_equipo = nueva_temporada
                    st.session_state.ubicacion_local = nueva_ubicacion
                    if nuevo_escudo_up:
                        st.session_state.escudo_equipo = get_base64_of_bin_file(nuevo_escudo_up)
                    guardar_datos(modulo="configuracion")
                    st.session_state.pop("_cache_equipos_usuario", None)
                    st.success("¡Datos actualizados!")
                    st.rerun()
        with st.expander(":material/sync: Sincronización Retrospectiva de GPS"):
            st.caption("Recalcula y traslada los datos de GPS (incluidos los minutos) a jugadores sin dispositivo basándose en su estado, posición y minutos de partido, en todas las sesiones pasadas.")
            if st.button(":material/update: Ejecutar Sincronización Histórica", use_container_width=True, type="secondary"):
                from utils.math_helpers import aplicar_imputacion_gps_global
                sesiones_modificadas = 0
                for s in st.session_state.sesiones:
                    if s.get("informe_generado") and s.get("datos_informe"):
                        s["datos_informe"] = aplicar_imputacion_gps_global(s["datos_informe"], s, st.session_state.plantilla)
                        sesiones_modificadas += 1
                
                if sesiones_modificadas > 0:
                    guardar_datos(modulo="sesiones")
                    st.success(f":material/check_circle: ¡{sesiones_modificadas} sesiones recalculadas y protegidas con la etiqueta GPS_VIRTUAL!")
                    st.rerun()
                else:
                    st.info("No hay sesiones con datos para sincronizar.")
    # --- COLUMNA 2: MAPEADOR DE EXCEL ---
    with col_mapeo:
        st.markdown("#### :material/sync: Mapeador (Excel / CSV)")
        default_cfg = get_default_config_mapeo()
        if "config_mapeo" not in st.session_state or not st.session_state.config_mapeo:
            st.session_state.config_mapeo = default_cfg
        else:
            for sec, vals in default_cfg.items():
                if sec not in st.session_state.config_mapeo or not isinstance(st.session_state.config_mapeo[sec], dict):
                    st.session_state.config_mapeo[sec] = vals
                else:
                    for k_def, v_def in vals.items():
                        st.session_state.config_mapeo[sec].setdefault(k_def, v_def)

        with st.expander(":material/build: Configurar Nombres de Columnas", expanded=True):
            with st.form("form_mapeo_columnas"):
                t_well, t_rpe, t_gps1, t_gps2 = st.tabs([
                    ":material/psychology: Well", 
                    ":material/local_fire_department: RPE", 
                    ":material/satellite_alt: GPS 1", 
                    ":material/satellite_alt: GPS 2"
                ])
                    
                cfg_w = st.session_state.config_mapeo["wellness"]
                cfg_r = st.session_state.config_mapeo["rpe"]
                cfg_g = st.session_state.config_mapeo["gps"]
                
                with t_well:
                    n_w_nombre = st.text_input("Nombre (Well):", value=cfg_w.get("nombre", "Nombre"))
                    n_w_fecha = st.text_input("Fecha (Well):", value=cfg_w.get("fecha", "Marca temporal"))
                    n_tqr = st.text_input("TQR:", value=cfg_w.get("tqr", "TQR"))
                    n_fatiga = st.text_input("Fatiga:", value=cfg_w.get("fatiga", "W_Fatiga"))
                    n_sueno = st.text_input("Sueño:", value=cfg_w.get("sueno", "W_Sueño"))
                    n_dolor = st.text_input("Dolor:", value=cfg_w.get("dolor", "W_Dolor"))
                    n_estres = st.text_input("Estrés:", value=cfg_w.get("estres", "W_Estres"))
                    n_humor = st.text_input("Humor:", value=cfg_w.get("humor", "W_Humor"))

                with t_rpe:
                    n_r_nombre = st.text_input("Nombre (RPE):", value=cfg_r.get("nombre", "Nombre"))
                    n_r_fecha = st.text_input("Fecha (RPE):", value=cfg_r.get("fecha", "Marca temporal"))
                    n_min = st.text_input("Minutos:", value=cfg_r.get("minutos", "MIN"))
                    n_rpe = st.text_input("RPE:", value=cfg_r.get("rpe", "RPE"))

                with t_gps1:
                    n_g_nombre = st.text_input("Nombre (GPS):", value=cfg_g.get("nombre", "Player Name"))
                    n_g_fecha = st.text_input("Fecha (GPS):", value=cfg_g.get("fecha", "Activity Date"))
                    n_min_gps = st.text_input("Minutos GPS:", value=cfg_g.get("min_gps", "Time Played"))
                    n_dis = st.text_input("Distancia:", value=cfg_g.get("dis", "Distance (km)"))
                    n_vmed = st.text_input("V. Media:", value=cfg_g.get("v_med", "Avg Speed (km/h)"))
                    n_vmax = st.text_input("V. Máxima:", value=cfg_g.get("v_max", "Max Speed (km/h)"))
                    n_hid21 = st.text_input("HSR (>21):", value=cfg_g.get("hid_21", "HID distance (> 21.00 km/h)"))
                    n_hid24 = st.text_input("Sprint (>24):", value=cfg_g.get("hid_24", "HID distance (> 24.00 km/h)"))
                    n_spr24 = st.text_input("Nº SPR (>24):", value=cfg_g.get("spr_24", "# of Sprints (> 24.00 km/h)"))
                    n_spr27 = st.text_input("Nº SPR (>27):", value=cfg_g.get("spr_27", "# of Sprints (> 30.00 km/h)"))

                with t_gps2:
                    n_acc_max = st.text_input("ACC Máx:", value=cfg_g.get("acc_max", "ACC. MÁXIMA"))
                    n_acc2 = st.text_input("ACC (>2):", value=cfg_g.get("acc_2", "# of Accelerations (> 2.00 m/s²)"))
                    n_acc3 = st.text_input("ACC (>3):", value=cfg_g.get("acc_3", "# of Accelerations (> 3.00 m/s²)"))
                    n_acc4 = st.text_input("ACC (>4):", value=cfg_g.get("acc_4", "# of Accelerations (> 4.00 m/s²)"))
                    n_dcc2 = st.text_input("DCC (>2):", value=cfg_g.get("dcc_2", "# of Decelerations (> 2.00 m/s²)"))
                    n_dcc3 = st.text_input("DCC (>3):", value=cfg_g.get("dcc_3", "# of Decelerations (> 3.00 m/s²)"))
                    n_dcc4 = st.text_input("DCC (>4):", value=cfg_g.get("dcc_4", "# of Decelerations (> 4.00 m/s²)"))
                    n_r0_7 = st.text_input("0-7 km/h:", value=cfg_g.get("r_0_7", "Distance Speed Range (0 - 7 km)"))
                    n_r7_14 = st.text_input("7-14 km/h:", value=cfg_g.get("r_7_14", "Distance Speed Range (7 - 14 km)"))
                    n_r14_21 = st.text_input("14-21 km/h:", value=cfg_g.get("r_14_21", "Distance Speed Range (14 - 21 km)"))
                    n_r21_24 = st.text_input("21-24 km/h:", value=cfg_g.get("r_21_24", "Distance Speed Range (21 - 24 km)"))
                    n_r24_27 = st.text_input("24-27 km/h:", value=cfg_g.get("r_24_27", "Distance Speed Range (24 - 27 km)"))
                    n_r27_30 = st.text_input("27-30 km/h:", value=cfg_g.get("r_27_30", "Distance Speed Range (27 - 30 km)"))
                    n_r30_45 = st.text_input(">30 km/h:", value=cfg_g.get("r_30_45", "Distance Speed Range (30 - 45 km)"))

                btn_mapeo = st.form_submit_button(":material/save: Guardar Mapeo", type="primary", use_container_width=True)
                
                if btn_mapeo:
                    nuevo_mapeo = dict(st.session_state.get("config_mapeo") or {})
                    nuevo_mapeo.update({
                        "wellness": {
                            "nombre": n_w_nombre.strip(), "fecha": n_w_fecha.strip(),
                            "tqr": n_tqr.strip(), "fatiga": n_fatiga.strip(), "sueno": n_sueno.strip(),
                            "dolor": n_dolor.strip(), "estres": n_estres.strip(), "humor": n_humor.strip()
                        },
                        "rpe": {
                            "nombre": n_r_nombre.strip(), "fecha": n_r_fecha.strip(),
                            "minutos": n_min.strip(), "rpe": n_rpe.strip()
                        },
                        "gps": {
                            "nombre": n_g_nombre.strip(), "fecha": n_g_fecha.strip(),
                            "min_gps": n_min_gps.strip(), "dis": n_dis.strip(), "v_med": n_vmed.strip(), "v_max": n_vmax.strip(),
                            "hid_21": n_hid21.strip(), "hid_24": n_hid24.strip(), "spr_24": n_spr24.strip(), "spr_27": n_spr27.strip(),
                            "acc_max": n_acc_max.strip(), "acc_2": n_acc2.strip(), "acc_3": n_acc3.strip(), "acc_4": n_acc4.strip(),
                            "dcc_2": n_dcc2.strip(), "dcc_3": n_dcc3.strip(), "dcc_4": n_dcc4.strip(),
                            "r_0_7": n_r0_7.strip(), "r_7_14": n_r7_14.strip(), "r_14_21": n_r14_21.strip(),
                            "r_21_24": n_r21_24.strip(), "r_24_27": n_r24_27.strip(), "r_27_30": n_r27_30.strip(), "r_30_45": n_r30_45.strip()
                        }
                    })
                    st.session_state.config_mapeo = nuevo_mapeo
                    guardar_datos(modulo="configuracion")
                    st.success(":material/check_circle: Mapeo actualizado.")
                    st.rerun()

    # --- COLUMNA 3: MANTENIMIENTO DEL CLIMA ---
    with col_clima:
        st.markdown("#### :material/partly_cloudy_day: Sincronizar Clima")
        with st.expander(":material/cloud_download: Descargar Histórico (Meteo)", expanded=True):
            st.caption("Añade el clima a sesiones pasadas.")
            if st.button(":material/sync: Sincronizar Clima", type="secondary", use_container_width=True):
                from utils.math_helpers import obtener_clima 
                st.cache_data.clear()
                sesiones_actualizadas = 0
                errores = []
                
                with st.spinner("Conectando con Open-Meteo..."):
                    for s in st.session_state.sesiones:
                        ciudad = st.session_state.get("ubicacion_local", "")
                        if s.get("tipo") != "Entrenamiento" and s.get("condicion") == "Fuera":
                            rival = s.get("rival", "")
                            rival_info = st.session_state.get("rivales_guardados", {}).get(rival, {})
                            if isinstance(rival_info, dict) and rival_info.get("ciudad"): ciudad = rival_info.get("ciudad")
                            elif s.get("ciudad_manual"): ciudad = s.get("ciudad_manual")
                        
                        if not ciudad:
                            errores.append(f"Sesión {s['fecha']}: No hay ciudad definida.")
                            continue
                            
                        clima_data = obtener_clima(ciudad, s["fecha"])
                        if clima_data:
                            s["clima"] = clima_data
                            sesiones_actualizadas += 1
                        else:
                            errores.append(f"Sesión {s['fecha']}: Fallo API en '{ciudad}'.")
                                    
                    if sesiones_actualizadas > 0:
                        guardar_datos(modulo="sesiones")
                        st.success(f":material/check_circle: ¡{sesiones_actualizadas} sesiones actualizadas!")
                    else:
                        st.error("No se actualizaron sesiones.")
                        if errores:
                            for e in errores[:5]: st.write(e)

    # --- OBJETIVOS DE CARGA (% VS PARTIDO POR MD) ---
    st.markdown("---")
    st.markdown("#### :material/tune: Objetivos de Carga (% vs partido por MD)")
    with st.expander(":material/track_changes: Configurar horquillas mín-máx (% vs partido)", expanded=True):
        st.caption(
            "Define la duración de referencia de partido y los rangos objetivo de cada Match Day y del acumulado semanal "
            "frente a la referencia individual de partido. Se guardan en la configuración del equipo y actualizan "
            "automáticamente Informe de Sesión, Microciclo Vivo, Plantilla e Inicio."
        )
        min_ref_act = obtener_minutos_ref_partido(st.session_state.get("config_mapeo"))
        c_ref_1, c_ref_2 = st.columns([1.1, 2.2])
        with c_ref_1:
            min_ref_input = st.number_input(
                "Minutos de referencia de partido",
                min_value=MIN_MINUTOS_REF_PARTIDO,
                max_value=MAX_MINUTOS_REF_PARTIDO,
                value=int(min_ref_act),
                step=1,
                key="input_min_ref_partido",
            )
        with c_ref_2:
            st.markdown("<div style='height: 22px;'></div>", unsafe_allow_html=True)
            st.caption(
                f"Tiempo competitivo con descuentos (sin calentamiento). Valor por defecto: {DEFAULT_MINUTOS_REF_PARTIDO}'."
            )
        baremos_act = obtener_baremos_xmd(st.session_state.get("config_mapeo"))
        filas_bar = []
        claves_bar = []
        for md_key, md_lbl in ORDEN_BAREMOS_XMD:
            b_md = baremos_act.get(md_key, {})
            claves_bar.append(md_key)
            filas_bar.append({
                "Contexto / MD": md_lbl,
                "TD Mín (%)": int(b_md.get("TD", [0, 0])[0]),
                "TD Máx (%)": int(b_md.get("TD", [0, 0])[1]),
                "HSR Mín (%)": int(b_md.get("HSR", [0, 0])[0]),
                "HSR Máx (%)": int(b_md.get("HSR", [0, 0])[1]),
                "Sprint Mín (%)": int(b_md.get("SPRINT", [0, 0])[0]),
                "Sprint Máx (%)": int(b_md.get("SPRINT", [0, 0])[1]),
                "ACC+DCC Mín (%)": int(b_md.get("ACC_DCC", [0, 0])[0]),
                "ACC+DCC Máx (%)": int(b_md.get("ACC_DCC", [0, 0])[1]),
            })
        df_bar_edit = pd.DataFrame(filas_bar)
        col_cfg_num = st.column_config.NumberColumn(min_value=0, max_value=400, step=5, format="%d%%")
        df_bar_res = st.data_editor(
            df_bar_edit,
            hide_index=True,
            disabled=["Contexto / MD"],
            use_container_width=True,
            key="editor_baremos_xmd",
            column_config={
                "TD Mín (%)": col_cfg_num,
                "TD Máx (%)": col_cfg_num,
                "HSR Mín (%)": col_cfg_num,
                "HSR Máx (%)": col_cfg_num,
                "Sprint Mín (%)": col_cfg_num,
                "Sprint Máx (%)": col_cfg_num,
                "ACC+DCC Mín (%)": col_cfg_num,
                "ACC+DCC Máx (%)": col_cfg_num,
            },
        )

        cb1, cb2 = st.columns(2)
        if cb1.button(":material/save: Guardar baremos", type="primary", use_container_width=True, key="btn_save_baremos_xmd"):
            nuevos_baremos = {}
            errores_bar = []
            pares_cols = (
                ("TD", "TD Mín (%)", "TD Máx (%)"),
                ("HSR", "HSR Mín (%)", "HSR Máx (%)"),
                ("SPRINT", "Sprint Mín (%)", "Sprint Máx (%)"),
                ("ACC_DCC", "ACC+DCC Mín (%)", "ACC+DCC Máx (%)"),
            )
            for idx_r, md_key in enumerate(claves_bar):
                fila_ed = df_bar_res.iloc[idx_r]
                lbl_ctx = str(fila_ed["Contexto / MD"])
                nuevos_baremos[md_key] = {}
                for m_k, c_min, c_max in pares_cols:
                    v_min = int(round(float(fila_ed[c_min])))
                    v_max = int(round(float(fila_ed[c_max])))
                    if v_min > v_max:
                        errores_bar.append(f"{lbl_ctx} ({m_k}): el mínimo ({v_min}%) no puede superar al máximo ({v_max}%).")
                    nuevos_baremos[md_key][m_k] = [v_min, v_max]
            if errores_bar:
                st.warning("Revisa los rangos antes de guardar:\n- " + "\n- ".join(errores_bar))
            else:
                st.session_state.config_mapeo = guardar_baremos_en_config_mapeo(
                    st.session_state.get("config_mapeo"),
                    nuevos_baremos,
                    minutos_ref_partido=min_ref_input,
                )
                guardar_datos(modulo="configuracion")
                st.success(
                    f":material/check_circle: Baremos (% vs partido · Ref. {int(min_ref_input)}') guardados correctamente."
                )
                st.rerun()

        if cb2.button(":material/restart_alt: Restaurar baremos científicos", type="secondary", use_container_width=True, key="btn_reset_baremos_xmd"):
            st.session_state.config_mapeo = guardar_baremos_en_config_mapeo(
                st.session_state.get("config_mapeo"),
                get_default_baremos_xmd(),
                minutos_ref_partido=DEFAULT_MINUTOS_REF_PARTIDO,
            )
            guardar_datos(modulo="configuracion")
            st.success(
                f":material/check_circle: Baremos científicos y referencia ({DEFAULT_MINUTOS_REF_PARTIDO}') restaurados."
            )
            st.rerun()

    # --- ZONA DE PELIGRO (No abarca el ancho total) ---
    st.markdown("---")
    col_peligro, col_vacio = st.columns([1.5, 2])
    with col_peligro:
        with st.expander(":material/warning: Zona de Peligro: Borrado total"):
            st.error("¡CUIDADO! Se eliminará permanentemente la plantilla y el historial.")
            confirmacion_borrado = st.checkbox("Entiendo las consecuencias.")
            
            if st.button(":material/delete_forever: Sí, borrar todos los datos", type="secondary", use_container_width=True, disabled=not confirmacion_borrado):
                st.session_state.plantilla = []
                st.session_state.sesiones = []
                st.session_state.lesiones = []
                st.session_state.antropometria = []
                st.session_state.val_inicial = []
                st.session_state.val_rom = []
                st.session_state.val_1rm = []
                guardar_datos()
                st.success("Datos vaciados.")
                st.rerun()
