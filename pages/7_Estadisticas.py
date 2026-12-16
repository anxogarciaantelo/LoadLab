from datetime import date, datetime, timedelta
from itertools import combinations
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

# Importar las herramientas visuales
from utils.auth_guard import verificar_acceso_pagina
from utils.load_engine import (
    ACWR_DANGER,
    ACWR_LOW,
    EWMA_METRICAS,
    VENTANA_EXPIRACION_WELLNESS_DIAS,
    calcular_readiness,
    clasificar_disponibilidad_actual,
    evaluar_alertas_carga,
    limpiar_nombre,
    obtener_ewma_fecha,
    safe_float,
)
from utils.math_helpers import esc_html, mostrar_tabla_moderna, obtener_firma_datos_sesion, render_kpi_elite
from utils.ui_components import material_icon
from database.db_manager import guardar_datos, resolver_url_media

# --- COMPROBACIÓN DE SEGURIDAD ---
verificar_acceso_pagina()

st.title(":material/query_stats: Estadísticas de Rendimiento")

hoy_stats_str = str(date.today())
partidos_totales = [
    s for s in st.session_state.sesiones 
    if "Partido" in s.get("tipo", "") and (
        bool(s.get("estadisticas_partido")) or 
        s.get("informe_generado", False) or 
        (s.get("fecha", "9999-12-31") < hoy_stats_str and (s.get("goles_favor") is not None or s.get("goles_contra") is not None))
    )
]

# ==========================================
# 1. FUNCIONES AUXILIARES
# ==========================================
def filtrar_partidos(competicion):
    if competicion == "Global":
        return partidos_totales
    elif competicion == "Amistosos":
        return [p for p in partidos_totales if p.get("tipo") == "Partido Amistoso"]
    else:
        return [p for p in partidos_totales if p.get("tipo") == "Partido Oficial" and p.get("competicion") == competicion]

tab_equipo, tab_pizarra, tab_jugadores, tab_rivales = st.tabs([
    ":material/shield: Estadísticas de Equipo", 
    ":material/traffic: Semáforo MD-1 & Sinergias",
    ":material/groups: Estadísticas de Jugadores", 
    ":material/sports_martial_arts: Estadísticas de Rival"
])
# ==========================================
# 🛡️ PESTAÑA 1: ESTADÍSTICAS DE EQUIPO
# ==========================================
with tab_equipo:
    col_comp1_eq, col_comp2_eq = st.columns([1, 3])
    filtro_competicion_eq = col_comp1_eq.selectbox(
        ":material/filter_list: Filtro de Competición:", 
        ["Liga", "Copa", "Amistosos", "Global"],
        key="filtro_comp_eq"
    )
    partidos_eq = filtrar_partidos(filtro_competicion_eq)
    
    st.markdown(f"### :material/emoji_events: Balance de Resultados | {filtro_competicion_eq}")
    
    totales = {
        "Casa": {"P": 0, "V": 0, "E": 0, "D": 0, "GF": 0, "GC": 0}, 
        "Fuera": {"P": 0, "V": 0, "E": 0, "D": 0, "GF": 0, "GC": 0}
    }
    
    for p in partidos_eq:
        cond = p.get("condicion", "Casa")
        if cond not in totales: cond = "Casa"
        
        gf = int(safe_float(p.get("goles_favor", 0)))
        gc = int(safe_float(p.get("goles_contra", 0)))
        
        totales[cond]["P"] += 1
        totales[cond]["GF"] += gf
        totales[cond]["GC"] += gc
        
        if gf > gc: totales[cond]["V"] += 1
        elif gf == gc: totales[cond]["E"] += 1
        else: totales[cond]["D"] += 1
        
    pj = totales["Casa"]["P"] + totales["Fuera"]["P"]
    v = totales["Casa"]["V"] + totales["Fuera"]["V"]
    e = totales["Casa"]["E"] + totales["Fuera"]["E"]
    d = totales["Casa"]["D"] + totales["Fuera"]["D"]
    gf = totales["Casa"]["GF"] + totales["Fuera"]["GF"]
    gc = totales["Casa"]["GC"] + totales["Fuera"]["GC"]
    dif = gf - gc
    
    c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
    c1.metric("Jugados", pj)
    c2.metric("Victorias", v)
    c3.metric("Empates", e)
    c4.metric("Derrotas", d)
    c5.metric("G. Favor", gf)
    c6.metric("G. Contra", gc)
    c7.metric("Dif. Goles", f"+{dif}" if dif > 0 else str(dif))
    
    st.markdown("---")
    
    col_t1, col_t2 = st.columns(2)
    with col_t1:
        st.markdown("#### :material/home: Rendimiento como Local")
        pj_casa = totales["Casa"]["P"]
        pts_casa = (totales["Casa"]["V"] * 3) + (totales["Casa"]["E"] * 1)
        pts_pp_casa = (pts_casa / pj_casa) if pj_casa > 0 else 0
        gf_pp_casa = (totales["Casa"]["GF"] / pj_casa) if pj_casa > 0 else 0
        gc_pp_casa = (totales["Casa"]["GC"] / pj_casa) if pj_casa > 0 else 0
        
        df_casa = pd.DataFrame([{
            "PJ": pj_casa, "V": totales["Casa"]["V"], "E": totales["Casa"]["E"], "D": totales["Casa"]["D"], 
            "GF": totales["Casa"]["GF"], "GC": totales["Casa"]["GC"], 
            "Pts": pts_casa, "Pts/P": pts_pp_casa,
            "GF/P": gf_pp_casa, "GC/P": gc_pp_casa
        }])
        mostrar_tabla_moderna(df_casa.style.hide(axis="index").format({"Pts/P": "{:.2f}", "GF/P": "{:.2f}", "GC/P": "{:.2f}"}))
        
    with col_t2:
        st.markdown("#### :material/flight_takeoff: Rendimiento como Visitante")
        pj_fuera = totales["Fuera"]["P"]
        pts_fuera = (totales["Fuera"]["V"] * 3) + (totales["Fuera"]["E"] * 1)
        pts_pp_fuera = (pts_fuera / pj_fuera) if pj_fuera > 0 else 0
        gf_pp_fuera = (totales["Fuera"]["GF"] / pj_fuera) if pj_fuera > 0 else 0
        gc_pp_fuera = (totales["Fuera"]["GC"] / pj_fuera) if pj_fuera > 0 else 0
        
        df_fuera = pd.DataFrame([{
            "PJ": pj_fuera, "V": totales["Fuera"]["V"], "E": totales["Fuera"]["E"], "D": totales["Fuera"]["D"], 
            "GF": totales["Fuera"]["GF"], "GC": totales["Fuera"]["GC"],
            "Pts": pts_fuera, "Pts/P": pts_pp_fuera,
            "GF/P": gf_pp_fuera, "GC/P": gc_pp_fuera
        }])
        mostrar_tabla_moderna(df_fuera.style.hide(axis="index").format({"Pts/P": "{:.2f}", "GF/P": "{:.2f}", "GC/P": "{:.2f}"}))
    st.markdown("---")
    # =========================================================================
    # ⏱️ A2. DINÁMICA TEMPORAL DE GOLES (TRAMOS DE 15') Y SOSTENIBILIDAD FINAL
    # =========================================================================
    st.markdown("#### :material/timer: Dinámica Temporal de Goles (Tramos de 15') e Índice de Sostenibilidad")
    st.caption("Analiza en qué tramos del partido el equipo es más letal o vulnerable a partir de los minutos de gol registrados.")

    tramos_labels = ["1-15'", "16-30'", "31-45'+", "46-60'", "61-75'", "76-90'+"]
    gf_tramos = {t: 0 for t in tramos_labels}
    gc_tramos = {t: 0 for t in tramos_labels}

    def asignar_tramo_15(minuto):
        m = int(safe_float(minuto))
        if m <= 15: return "1-15'"
        elif m <= 30: return "16-30'"
        elif m <= 45: return "31-45'+"
        elif m <= 60: return "46-60'"
        elif m <= 75: return "61-75'"
        else: return "76-90'+"

    for p in partidos_eq:
        ev = p.get("estadisticas_partido", {}).get("_eventos_goles", {})
        for mgf in ev.get("gf", []):
            if safe_float(mgf) > 0: gf_tramos[asignar_tramo_15(mgf)] += 1
        for mgc in ev.get("gc", []):
            if safe_float(mgc) > 0: gc_tramos[asignar_tramo_15(mgc)] += 1

    total_gf_ev = sum(gf_tramos.values())
    total_gc_ev = sum(gc_tramos.values())

    if total_gf_ev == 0 and total_gc_ev == 0:
        st.info(":material/info: Registra los minutos exactos de los goles en 'Entrenamiento -> Sesiones -> Stats Partido' para desbloquear la distribución por tramos de 15 minutos.")
    else:
        df_tramos = pd.DataFrame({
            "Tramo": tramos_labels,
            "Goles a Favor": [gf_tramos[t] for t in tramos_labels],
            "Goles en Contra": [gc_tramos[t] for t in tramos_labels]
        })
        df_tramos["Balance"] = df_tramos["Goles a Favor"] - df_tramos["Goles en Contra"]

        tramo_letal = max(gf_tramos, key=gf_tramos.get) if total_gf_ev > 0 else "-"
        tramo_vulnerable = max(gc_tramos, key=gc_tramos.get) if total_gc_ev > 0 else "-"
        gf_ult30 = gf_tramos["61-75'"] + gf_tramos["76-90'+"]
        gc_ult30 = gc_tramos["61-75'"] + gc_tramos["76-90'+"]
        bal_ult30 = gf_ult30 - gc_ult30

        ck_t1, ck_t2, ck_t3, ck_t4 = st.columns(4)
        with ck_t1: render_kpi_elite("Tramo Más Letal", f"{tramo_letal}", subtitulo=f"{gf_tramos.get(tramo_letal, 0)} goles anotados", color_borde="#10b981")
        with ck_t2: render_kpi_elite("Tramo Más Vulnerable", f"{tramo_vulnerable}", subtitulo=f"{gc_tramos.get(tramo_vulnerable, 0)} goles encajados", color_borde="#ef4444")
        with ck_t3: render_kpi_elite("Balance Últimos 30' (61-90')", f"{bal_ult30:+d}", subtitulo=f"{gf_ult30} GF vs {gc_ult30} GC", color_borde="#10b981" if bal_ult30 >= 0 else "#ef4444")
        with ck_t4:
            pct_gc_final = (gc_ult30 / total_gc_ev * 100) if total_gc_ev > 0 else 0.0
            est_sost = "Sólido al final" if pct_gc_final <= 35 else ("Alerta fatiga final" if pct_gc_final > 45 else "Estándar")
            render_kpi_elite("% GC en Últimos 30'", f"{pct_gc_final:.0f}%", subtitulo=est_sost, color_borde="#10b981" if pct_gc_final <= 35 else "#f59e0b")

        fig_tramos = go.Figure()
        fig_tramos.add_trace(go.Bar(x=df_tramos["Tramo"], y=df_tramos["Goles a Favor"], name="Goles a Favor", marker_color="#10b981", text=df_tramos["Goles a Favor"], textposition="outside"))
        fig_tramos.add_trace(go.Bar(x=df_tramos["Tramo"], y=df_tramos["Goles en Contra"], name="Goles en Contra", marker_color="#ef4444", text=df_tramos["Goles en Contra"], textposition="outside"))
        fig_tramos.update_layout(barmode="group", height=320, title="Distribución de Goles por Tramos de 15 Minutos", yaxis_title="Nº de Goles", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig_tramos, use_container_width=True)

    st.markdown("---")
    # =========================================================================
    # 🧬 B3 & B7. ADN FÍSICO DE LA VICTORIA Y RENDIMIENTO CLIMATOLÓGICO
    # =========================================================================
    col_adn, col_clima_st = st.columns(2)

    with col_adn:
        st.markdown("#### :material/biotech: ADN Físico del Resultado (GPS vs. Marcador)")
        st.caption("Exigencia física media del equipo (normalizada a 90') según el resultado obtenido.")
        registros_adn = []
        for p in partidos_eq:
            gf_p = int(safe_float(p.get("goles_favor", 0)))
            gc_p = int(safe_float(p.get("goles_contra", 0)))
            res_p = "Victoria" if gf_p > gc_p else ("Empate" if gf_p == gc_p else "Derrota")
            
            datos_inf = [d for d in p.get("datos_informe", []) if d.get("POS") != "POR" and safe_float(d.get("DIS", 0)) > 0]
            if datos_inf:
                min_sum = sum(safe_float(d.get("MIN_GPS", d.get("MIN", 0))) for d in datos_inf)
                if min_sum > 0:
                    registros_adn.append({
                        "Resultado": res_p,
                        "DIS (km/90')": (sum(safe_float(d.get("DIS", 0)) for d in datos_inf) / min_sum) * 90.0,
                        "HSR (m/90')": (sum(safe_float(d.get("DIS AI", d.get("HID >21", 0))) for d in datos_inf) / min_sum) * 90.0,
                        "Sprints (/90')": (sum(safe_float(d.get("Nº SPR", d.get("SPR >24", 0))) for d in datos_inf) / min_sum) * 90.0,
                        "ACC+DCC (/90')": (sum(safe_float(d.get("ACC", 0)) + safe_float(d.get("DCC", 0)) for d in datos_inf) / min_sum) * 90.0
                    })
        if registros_adn:
            df_adn = pd.DataFrame(registros_adn).groupby("Resultado").agg(
                Partidos=("DIS (km/90')", "count"),
                DIS_km=("DIS (km/90')", "mean"),
                HSR_m=("HSR (m/90')", "mean"),
                Sprints=("Sprints (/90')", "mean"),
                ACC_DCC=("ACC+DCC (/90')", "mean")
            ).reindex(["Victoria", "Empate", "Derrota"]).dropna(how="all").reset_index()
            df_adn = df_adn.rename(columns={"DIS_km": "DIS (km)", "HSR_m": "HSR (m)", "ACC_DCC": "ACC+DCC"})
            mostrar_tabla_moderna(df_adn.style.hide(axis="index").format({"Partidos": "{:.0f}", "DIS (km)": "{:.2f}", "HSR (m)": "{:.0f}", "Sprints": "{:.1f}", "ACC+DCC": "{:.0f}"}).background_gradient(subset=["HSR (m)", "DIS (km)"], cmap="Blues"))
        else:
            st.info("Procesa datos GPS en los partidos para correlacionar el despliegue físico con las victorias.")

    with col_clima_st:
        st.markdown("#### :material/partly_cloudy_day: Rendimiento Contextual y Climatológico")
        st.caption("Balance competitivo y puntos por partido (Pts/P) según la meteorología registrada.")
        reg_clima = []
        for p in partidos_eq:
            gf_p = int(safe_float(p.get("goles_favor", 0)))
            gc_p = int(safe_float(p.get("goles_contra", 0)))
            pts_p = 3 if gf_p > gc_p else (1 if gf_p == gc_p else 0)
            cl = p.get("clima") or {}
            estado_cl = cl.get("estado", "Sin datos") if isinstance(cl, dict) else "Sin datos"
            temp_cl = safe_float(cl.get("temp", 0)) if isinstance(cl, dict) else 0
            reg_clima.append({"Clima": estado_cl, "PJ": 1, "V": 1 if pts_p==3 else 0, "E": 1 if pts_p==1 else 0, "D": 1 if pts_p==0 else 0, "GF": gf_p, "GC": gc_p, "Pts": pts_p, "Temp": temp_cl})
        if reg_clima:
            df_cl = pd.DataFrame(reg_clima).groupby("Clima").agg(
                PJ=("PJ", "sum"), V=("V", "sum"), E=("E", "sum"), D=("D", "sum"),
                GF=("GF", "sum"), GC=("GC", "sum"), Pts=("Pts", "sum"), Temp_Media=("Temp", "mean")
            ).reset_index()
            df_cl["Pts/P"] = df_cl["Pts"] / df_cl["PJ"]
            df_cl = df_cl.rename(columns={"Temp_Media": "Temp. Media (°C)"})
            mostrar_tabla_moderna(df_cl[["Clima", "PJ", "V", "E", "D", "GF", "GC", "Pts/P", "Temp. Media (°C)"]].style.hide(axis="index").format({"Pts/P": "{:.2f}", "Temp. Media (°C)": "{:.1f}°C"}))
        else:
            st.info("No hay partidos suficientes para evaluar el impacto climatológico.")
            
    # WIDGETS DE LIGA
    if filtro_competicion_eq == "Liga":
        comp_id = str(st.session_state.get("lapreferente_comp_id") or "").strip()
        st.markdown("---")
        st.markdown("### :material/analytics: Jornada y Clasificación en Vivo (Liga)")

        if not comp_id:
            st.info(":material/lightbulb: No hay configurado ningún ID de competición para la Liga. Añádelo abajo en la sección de configuración.")
        else:
            col_widget1, col_widget2 = st.columns(2)
            with col_widget1:
                st.markdown("#### :material/list_alt: Clasificación")
                url_clasif = f"https://www.lapreferente.com/widgetClasificacion.php?comp={comp_id}&colorFondo=FFFFFF&colorFondoCabecera=&colorTextoCabecera=FFFFFF&anchoEscudos=25&fontSize=12&favorito=&ocultaEvolucion=1&ocultaPosicionAnterior=0"
                st.components.v1.html(
                    f'<iframe style="border:0px; width:100%;" height="570" src="{url_clasif}"></iframe>', 
                    height=590, scrolling=True
                )
            with col_widget2:
                st.markdown("#### :material/sports_soccer: Resultados y Próxima Jornada")
                url_res_actual = f"https://www.lapreferente.com/widgetResultados.php?comp={comp_id}&colorFondo=FFFFFF&colorFondoCabecera=FFFFFF&colorTextoCabecera=000000&anchoEscudos=25&fontSize=12&favorito="
                url_res_prox = f"https://www.lapreferente.com/widgetResultados.php?comp={comp_id}&proximaJornada=1&colorFondo=FFFFFF&colorFondoCabecera=FFFFFF&colorTextoCabecera=000000&anchoEscudos=25&fontSize=12&favorito="
                
                st.components.v1.html(f'<iframe style="border:0px; width:100%; margin-bottom: -15px;" height="340" src="{url_res_actual}" scrolling="no"></iframe>', height=345, scrolling=False)
                st.components.v1.html(f'<iframe style="border:0px; width:100%;" height="340" src="{url_res_prox}" scrolling="no"></iframe>', height=345, scrolling=False)

    # WIDGETS DE COPA
    if filtro_competicion_eq == "Copa":
        copa_comp_id = str(st.session_state.get("lapreferente_copa_id") or "").strip()
        st.markdown("---")
        st.markdown("### :material/emoji_events: Información de Copa en Vivo")
        
        if not copa_comp_id:
            st.info(":material/lightbulb: No hay configurado ningún ID de competición para la Copa. Añádelo abajo en la sección de configuración.")
        else:
            col_copa1, col_copa2 = st.columns(2)
            with col_copa1:
                st.markdown("#### :material/list_alt: Cuadro / Clasificación de Copa")
                url_copa_clasif = f"https://www.lapreferente.com/widgetClasificacion.php?comp={copa_comp_id}&colorFondo=FFFFFF&colorFondoCabecera=&colorTextoCabecera=FFFFFF&anchoEscudos=25&fontSize=12&favorito=&ocultaEvolucion=1&ocultaPosicionAnterior=0"
                st.components.v1.html(f'<iframe style="border:0px; width:100%;" height="570" src="{url_copa_clasif}"></iframe>', height=590, scrolling=True)
            with col_copa2:
                st.markdown("#### :material/sports_soccer: Resultados de Copa")
                url_copa_res = f"https://www.lapreferente.com/widgetResultados.php?comp={copa_comp_id}&colorFondo=FFFFFF&colorFondoCabecera=FFFFFF&colorTextoCabecera=000000&anchoEscudos=25&fontSize=12&favorito="
                st.components.v1.html(f'<iframe style="border:0px; width:100%;" height="570" src="{url_copa_res}"></iframe>', height=590, scrolling=True)

    # CONFIGURACIONES DE LIGA/COPA
    if filtro_competicion_eq in ["Liga", "Copa"]:
        st.markdown("---")
        with st.expander(f":material/settings: Configurar ID de Competición para: {filtro_competicion_eq}"):
            if filtro_competicion_eq == "Liga":
                comp_id_default = str(st.session_state.get("lapreferente_comp_id") or "").strip()
                nuevo_comp_id = st.text_input(
                    "ID de Competición de Liga (LaPreferente):",
                    value=comp_id_default,
                    placeholder="Ej. ID numérico de tu grupo en LaPreferente (opcional)",
                ).strip()
                if nuevo_comp_id != comp_id_default:
                    st.session_state["lapreferente_comp_id"] = nuevo_comp_id
                    guardar_datos(modulo="configuracion")
                    st.success(":material/check_circle: ID de Liga actualizado correctamente.")
            elif filtro_competicion_eq == "Copa":
                copa_id_default = str(st.session_state.get("lapreferente_copa_id") or "").strip()
                nuevo_copa_id = st.text_input(
                    "ID de Competición de Copa (LaPreferente):",
                    value=copa_id_default,
                    placeholder="Ej. ID numérico del torneo de Copa en LaPreferente (opcional)",
                ).strip()
                if nuevo_copa_id != copa_id_default:
                    st.session_state["lapreferente_copa_id"] = nuevo_copa_id
                    guardar_datos(modulo="configuracion")
                    st.success(":material/check_circle: ID de Copa actualizado correctamente.")
# ==========================================
# 🚦 PESTAÑA 2: SEMÁFORO MD-1 POR POSICIÓN & SINERGIAS
# ==========================================
@st.fragment
def _render_semaforo_y_sinergias_fragment():
    st.markdown("### :material/traffic: Semáforo de Disponibilidad y Readiness por Posición (Decisión MD-1)")
    st.caption(
        "Panel táctico-médico para la convocatoria: cruza estado médico, sanciones, Readiness (con veto por dolor ≥5/7), "
        "carga aguda/crónica (EWMA) y minutos recientes (14 días) sin promedios ponderados artificiales."
    )

    hoy_dt = date.today()
    fecha_14d_str = (hoy_dt - timedelta(days=13)).strftime("%Y-%m-%d")

    c_sem1, c_sem2, c_sem3 = st.columns([1.2, 1.3, 1.5])
    comp_pizarra = c_sem1.selectbox("1. Contexto Competitivo:", ["Liga", "Global", "Copa"], key="sel_comp_pizarra")
    pos_disponibles_f = ["Todas", "Portero", "Central", "Lateral", "Mediocentro", "Mediapunta", "Extremo", "Delantero"]
    pos_filtro_md1 = c_sem2.selectbox("2. Demarcación:", pos_disponibles_f, key="sel_pos_md1")
    filtro_semaforo = c_sem3.radio(
        "3. Filtro Semáforo:",
        ["Todos", "Solo Aptos", "Solo Precaución y Bajas"],
        horizontal=True,
        key="rad_filtro_md1",
    )

    partidos_piz = filtrar_partidos(comp_pizarra)

    # 1. Estado médico unificado (respeta regla de alta médica de Readaptación)
    estado_actual_map = clasificar_disponibilidad_actual(
        st.session_state.plantilla,
        st.session_state.sesiones,
        st.session_state.lesiones,
        fecha_ref=hoy_dt,
    )

    # 2. Sancionados y apercibidos en Liga
    partidos_liga_ord = sorted(filtrar_partidos("Liga"), key=lambda x: x.get("fecha", ""))
    stats_ult_liga = partidos_liga_ord[-1].get("estadisticas_partido", {}) if partidos_liga_ord else {}
    acum_ta = {}
    for p_l in partidos_liga_ord:
        for j_k, v_k in p_l.get("estadisticas_partido", {}).items():
            if j_k != "_eventos_goles" and isinstance(v_k, dict):
                acum_ta[limpiar_nombre(j_k)] = acum_ta.get(limpiar_nombre(j_k), 0) + int(safe_float(v_k.get("Amarillas", 0)))

    sancionados_map = {}
    apercibidos_set = set()
    for j_k, v_k in stats_ult_liga.items():
        if j_k == "_eventos_goles" or not isinstance(v_k, dict):
            continue
        jc = limpiar_nombre(j_k)
        if int(safe_float(v_k.get("Rojas", 0))) > 0:
            sancionados_map[jc] = "Sancionado (Roja)"
        elif int(safe_float(v_k.get("Amarillas", 0))) > 0 and acum_ta.get(jc, 0) > 0 and acum_ta.get(jc, 0) % 5 == 0:
            sancionados_map[jc] = f"Sancionado ({acum_ta[jc]} TA)"
    for jc, n_ta in acum_ta.items():
        if jc not in sancionados_map and n_ta > 0 and n_ta % 5 == 4:
            apercibidos_set.add(jc)

    # 3. Último Readiness <= hoy con detalle de veto de dolor y antigüedad
    ses_pasadas_piz = sorted(
        [s for s in st.session_state.sesiones if s.get("informe_generado") and s.get("fecha", "") <= hoy_stats_str],
        key=lambda x: x.get("fecha", ""),
    )
    ult_rd_map = {}
    min_14d_map = {}
    for s_p in ses_pasadas_piz:
        f_s = str(s_p.get("fecha", ""))[:10]
        for d_p in s_p.get("datos_informe", []):
            jc = limpiar_nombre(d_p.get("JUGADOR", ""))
            if not jc:
                continue
            if f_s >= fecha_14d_str:
                min_ef_s = safe_float(d_p.get("MIN_GPS", 0)) or safe_float(d_p.get("MIN", 0))
                min_14d_map[jc] = min_14d_map.get(jc, 0.0) + min_ef_s
            rd_det = calcular_readiness(d_p, devolver_detalle=True)
            if rd_det["readiness"] is not None:
                ult_rd_map[jc] = {**rd_det, "fecha": f_s}

    df_master_md1 = st.session_state.get("df_master_informes", pd.DataFrame())
    ewma_piz_dict = obtener_ewma_fecha(hoy_stats_str, df_master=df_master_md1, sesiones=st.session_state.sesiones)
    ewma_clean_map = {limpiar_nombre(k): v for k, v in ewma_piz_dict.items()}

    # Minutos en contexto competitivo seleccionado
    min_comp_map = {}
    for p_m in partidos_piz:
        for j_m, v_m in p_m.get("estadisticas_partido", {}).items():
            if j_m != "_eventos_goles" and isinstance(v_m, dict):
                jc = limpiar_nombre(j_m)
                min_comp_map[jc] = min_comp_map.get(jc, 0.0) + safe_float(v_m.get("Minutos", 0))

    filas_md1 = []
    for p in st.session_state.plantilla:
        j_nom = p["JUGADOR"]
        jc = limpiar_nombre(j_nom)
        pos_esp = p.get("pos_1", p.get("POS", "Central"))
        info_est = estado_actual_map.get(jc, {"categoria": "Disponible"})
        cat_med = info_est["categoria"]
        motivo_sancion = sancionados_map.get(jc)

        rd_info = ult_rd_map.get(jc)
        rd_reciente = False
        rd_val = None
        w_dolor = 0.0
        veto_dolor = False
        if rd_info:
            dias_rd = (hoy_dt - datetime.strptime(rd_info["fecha"], "%Y-%m-%d").date()).days
            rd_reciente = dias_rd <= VENTANA_EXPIRACION_WELLNESS_DIAS
            rd_val = rd_info["readiness"]
            w_dolor = rd_info["w_dolor"]
            veto_dolor = rd_info["veto_dolor"]

        ew_j = ewma_clean_map.get(jc, {})
        ac_ratio = safe_float(ew_j.get("RATIO A/C", 1.0)) if ew_j else None
        ew_ready = bool(ew_j.get("EWMA_READY", False)) if ew_j else False
        alertas_c = evaluar_alertas_carga(ew_j, incluir_moderado=True, estado_jugador=cat_med) if ew_j else []
        alertas_rojas = [a["txt"] for a in alertas_c if a["lvl"] == "rojo"]
        alertas_amb = [a["txt"] for a in alertas_c if a["lvl"] == "amarillo"]

        # Clasificación transparente de Semáforo MD-1
        motivos = []
        if cat_med != "Disponible":
            semaforo = "NO DISPONIBLE"
            estado_badge = cat_med
            motivos.append(cat_med)
            prio_orden = 3
        elif motivo_sancion:
            semaforo = "NO DISPONIBLE"
            estado_badge = motivo_sancion
            motivos.append(motivo_sancion)
            prio_orden = 3
        else:
            estado_badge = "Apercibido (4 TA)" if jc in apercibidos_set else "Disponible"
            if veto_dolor:
                motivos.append(f"Veto Dolor {w_dolor:.0f}/7")
            if rd_reciente and rd_val is not None and rd_val < 75.0:
                motivos.append(f"Readiness {rd_val:.0f}%")
            if alertas_rojas:
                motivos.extend(alertas_rojas)
            elif alertas_amb:
                motivos.extend(alertas_amb)

            if veto_dolor or (rd_reciente and rd_val is not None and rd_val < 75.0) or alertas_rojas or alertas_amb:
                semaforo = "PRECAUCIÓN"
                prio_orden = 1
            elif rd_reciente and rd_val is not None:
                semaforo = "APTO ÓPTIMO"
                motivos.append("Carga y Readiness óptimos")
                prio_orden = 0
            else:
                semaforo = "APTO (SIN WELLNESS)"
                motivos.append(f"Sin encuesta ≤{VENTANA_EXPIRACION_WELLNESS_DIAS}d")
                prio_orden = 2

        if rd_reciente and rd_val is not None:
            rd_str = f"{rd_val:.0f}% (Dolor {w_dolor:.0f}/7)" if veto_dolor else f"{rd_val:.0f}%"
        elif rd_info:
            rd_str = f"S/D (últ. {rd_info['fecha'][5:]})"
        else:
            rd_str = "S/D"

        ac_str = f"{ac_ratio:.2f}" if (ac_ratio is not None and ew_ready) else ("Base <14d" if ew_j else "S/D")

        filas_md1.append({
            "Dorsal": p.get("dorsal", 99),
            "Jugador": j_nom,
            "Demarcación": pos_esp,
            "Lat.": p.get("lateralidad", "Diestro")[:3],
            "Estado": estado_badge,
            "Semáforo MD-1": semaforo,
            "Readiness": rd_str,
            "A/C Carga": ac_str,
            "Min 14d": int(round(min_14d_map.get(jc, 0.0))),
            f"Min {comp_pizarra}": int(round(min_comp_map.get(jc, 0.0))),
            "Contexto MD-1": " | ".join(motivos),
            "_rd_num": rd_val if rd_reciente else None,
            "_prio": prio_orden,
        })

    if not filas_md1:
        st.info("Añade jugadores en la sección Plantilla para visualizar el Semáforo MD-1.")
    else:
        df_md1 = pd.DataFrame(filas_md1)
        n_opt = int((df_md1["Semáforo MD-1"] == "APTO ÓPTIMO").sum())
        n_prec = int((df_md1["Semáforo MD-1"] == "PRECAUCIÓN").sum())
        n_baja = int((df_md1["Semáforo MD-1"] == "NO DISPONIBLE").sum())
        rds_aptos = df_md1[df_md1["Semáforo MD-1"] != "NO DISPONIBLE"]["_rd_num"].dropna()
        rd_med_txt = f"{rds_aptos.mean():.0f}%" if not rds_aptos.empty else "S/D"

        km1, km2, km3, km4 = st.columns(4)
        with km1:
            render_kpi_elite("Aptos Óptimos", f"{n_opt}", subtitulo="Disponibles + Readiness ≥75%", color_borde="#10b981")
        with km2:
            render_kpi_elite("Precaución / Veto", f"{n_prec}", subtitulo="Veto dolor, fatiga o carga", color_borde="#f59e0b")
        with km3:
            render_kpi_elite("No Disponibles", f"{n_baja}", subtitulo="Baja médica, RTP o sanción", color_borde="#ef4444")
        with km4:
            render_kpi_elite("Readiness Medio Aptos", rd_med_txt, subtitulo=f"Encuestas ≤{VENTANA_EXPIRACION_WELLNESS_DIAS}d", color_borde="#C5A059")

        df_md1_view = df_md1.copy()
        if pos_filtro_md1 != "Todas":
            df_md1_view = df_md1_view[df_md1_view["Demarcación"] == pos_filtro_md1]
        if filtro_semaforo == "Solo Aptos":
            df_md1_view = df_md1_view[df_md1_view["Semáforo MD-1"] != "NO DISPONIBLE"]
        elif filtro_semaforo == "Solo Precaución y Bajas":
            df_md1_view = df_md1_view[df_md1_view["Semáforo MD-1"].isin(["PRECAUCIÓN", "NO DISPONIBLE"])]

        orden_demarc = ["Portero", "Central", "Lateral", "Mediocentro", "Mediapunta", "Extremo", "Delantero"]
        demarc_presentes = [d for d in orden_demarc if d in df_md1_view["Demarcación"].values]
        otras_demarc = sorted([d for d in df_md1_view["Demarcación"].unique() if d not in orden_demarc])

        if df_md1_view.empty:
            st.info("No hay jugadores que coincidan con el filtro seleccionado.")
        else:
            cols_show_md1 = ["Dorsal", "Jugador", "Lat.", "Semáforo MD-1", "Estado", "Readiness", "A/C Carga", "Min 14d", f"Min {comp_pizarra}", "Contexto MD-1"]
            for dem in demarc_presentes + otras_demarc:
                df_dem = df_md1_view[df_md1_view["Demarcación"] == dem].sort_values(by=["_prio", "Dorsal"])
                aptos_dem = int((df_dem["Semáforo MD-1"] != "NO DISPONIBLE").sum())
                st.markdown(f"##### {esc_html(dem)} ({aptos_dem}/{len(df_dem)} disponibles)")
                mostrar_tabla_moderna(df_dem[cols_show_md1].style.hide(axis="index"))

    st.markdown("---")
    # =========================================================================
    # 🤝 B5. SINERGIAS Y "SOCIEDADES DE ORO" (PAREJAS EN EL CÉSPED)
    # =========================================================================
    st.markdown("#### :material/handshake: Sinergias y 'Sociedades de Oro' (Parejas Titulares)")
    st.caption("Identifica qué parejas logran mayor promedio de puntos (Pts/P) y menor tasa de goles encajados (GC/P) saliendo juntos de inicio, exigiendo una muestra mínima realista.")

    c_sin1, c_sin2 = st.columns([2, 1])
    linea_sin = c_sin1.radio(
        "Filtrar sinergia por línea:",
        ["Parejas Defensivas (DEF)", "Sociedades en Mediocampo (MED)", "Sociedades Ofensivas (ATA/MED)", "Cualquier Pareja de Campo"],
        horizontal=True,
        key="rad_sinergia",
    )
    min_pj_sin = c_sin2.slider(
        "Mínimo de partidos juntos (muestra mínima):",
        min_value=3,
        max_value=15,
        value=5,
        step=1,
        key="sl_min_pj_sin",
    )
    if min_pj_sin < 5:
        st.warning(f":material/warning: Umbral reducido a {min_pj_sin} partidos; muestras inferiores a 5 partidos pueden reflejar varianza casual del calendario.")

    parejas_stats = {}
    for p_s in partidos_piz:
        disp_p = {limpiar_nombre(k): v for k, v in p_s.get("disponibilidad", {}).items()}
        gf_s = int(safe_float(p_s.get("goles_favor", 0)))
        gc_s = int(safe_float(p_s.get("goles_contra", 0)))
        pts_s = 3 if gf_s > gc_s else (1 if gf_s == gc_s else 0)

        titulares_p = []
        for pl in st.session_state.plantilla:
            jn = pl["JUGADOR"]
            pos_j = pl.get("POS", "DEF")
            if pos_j == "POR":
                continue
            if disp_p.get(limpiar_nombre(jn)) == "Titular":
                if linea_sin == "Parejas Defensivas (DEF)" and pos_j != "DEF":
                    continue
                if linea_sin == "Sociedades en Mediocampo (MED)" and pos_j != "MED":
                    continue
                if linea_sin == "Sociedades Ofensivas (ATA/MED)" and pos_j not in ["ATA", "MED"]:
                    continue
                titulares_p.append(jn)

        for j1, j2 in combinations(sorted(titulares_p), 2):
            par_key = f"{j1} + {j2}"
            if par_key not in parejas_stats:
                parejas_stats[par_key] = {"Pareja": par_key, "PJ Juntos": 0, "V": 0, "GF": 0, "GC": 0, "Pts": 0}
            parejas_stats[par_key]["PJ Juntos"] += 1
            parejas_stats[par_key]["GF"] += gf_s
            parejas_stats[par_key]["GC"] += gc_s
            parejas_stats[par_key]["Pts"] += pts_s
            if pts_s == 3:
                parejas_stats[par_key]["V"] += 1

    if parejas_stats:
        df_par_all = pd.DataFrame(list(parejas_stats.values()))
        max_pj_disp = int(df_par_all["PJ Juntos"].max())
        df_par = df_par_all[df_par_all["PJ Juntos"] >= min_pj_sin].copy()
        if df_par.empty:
            st.info(
                f"Muestra insuficiente para emitir rankings de sinergias: ninguna pareja de esta línea alcanza el mínimo de "
                f"{min_pj_sin} partidos juntos (máximo actual: {max_pj_disp} partidos en {len(partidos_piz)} disputados)."
            )
        else:
            st.caption(f"Mostrando {len(df_par)} pareja(s) con ≥{min_pj_sin} partidos juntos como titulares (sobre {len(partidos_piz)} partidos en {comp_pizarra}).")
            df_par["Pts/P"] = df_par["Pts"] / df_par["PJ Juntos"]
            df_par["GF/P"] = df_par["GF"] / df_par["PJ Juntos"]
            df_par["GC/P"] = df_par["GC"] / df_par["PJ Juntos"]
            df_par["% Vict."] = (df_par["V"] / df_par["PJ Juntos"]) * 100.0
            df_par = df_par.sort_values(by=["Pts/P", "PJ Juntos", "GC/P"], ascending=[False, False, True]).head(10)
            mostrar_tabla_moderna(
                df_par[["Pareja", "PJ Juntos", "% Vict.", "Pts/P", "GF/P", "GC/P"]]
                .style.hide(axis="index")
                .format({"% Vict.": "{:.0f}%", "Pts/P": "{:.2f}", "GF/P": "{:.2f}", "GC/P": "{:.2f}"})
                .background_gradient(subset=["Pts/P"], cmap="Greens")
                .background_gradient(subset=["GC/P"], cmap="Reds")
            )
    else:
        st.info("No hay suficientes partidos con titulares registrados para calcular sinergias.")


with tab_pizarra:
    _render_semaforo_y_sinergias_fragment()


# ==========================================
# 👤 PESTAÑA 3: ESTADÍSTICAS DE JUGADORES
# ==========================================
def _obtener_df_stats_jugadores(filtro_competicion_jug, partidos_jug):
    """Construye y memoriza por sesión/competición el resumen de estadísticas de jugadores."""
    firma_stats = (obtener_firma_datos_sesion(), filtro_competicion_jug)
    cache_stats = st.session_state.get("_cache_stats_jugadores")
    if isinstance(cache_stats, dict) and cache_stats.get("firma") == firma_stats:
        return cache_stats["df"].copy(), cache_stats["fotos"], cache_stats["sancionados"], cache_stats["apercibidos"]

    fotos_plantilla = {}
    for p in st.session_state.plantilla:
        fotos_plantilla[p["JUGADOR"].strip().lower()] = p.get("FOTO", p.get("foto", ""))

    datos_jugadores = {}
    for p in st.session_state.plantilla:
        datos_jugadores[p["JUGADOR"]] = {
            "POS": p["POS"], "Convocatorias": 0, "Partidos Jugados": 0,
            "Minutos": 0.0, "Goles": 0, "Asistencias": 0,
            "Amarillas": 0, "Rojas": 0, "Goles Encajados": 0,
            "GF_Campo": 0, "GC_Campo": 0
        }

    for p in partidos_jug:
        stats = p.get("estadisticas_partido", {})
        disp = p.get("disponibilidad", {})
        invitados = p.get("estadisticas_invitados", [])
        eventos_g = stats.get("_eventos_goles", {})
        lista_gf_p = eventos_g.get("gf", [])
        lista_gc_p = eventos_g.get("gc", [])

        disp_clean = {k.strip().lower(): v for k, v in disp.items()}
        for jug in datos_jugadores.keys():
            jug_clean = jug.strip().lower()
            if disp_clean.get(jug_clean) in ["Titular", "Suplente"]:
                datos_jugadores[jug]["Convocatorias"] += 1

        for jug, vals in stats.items():
            if jug == "_eventos_goles" or not isinstance(vals, dict):
                continue
            if jug in datos_jugadores:
                mins = safe_float(vals.get("Minutos", 0))
                rol_j = disp_clean.get(jug.strip().lower(), "Titular" if mins >= 45 else "Suplente")
                datos_jugadores[jug]["Minutos"] += mins
                datos_jugadores[jug]["Goles"] += int(safe_float(vals.get("Goles", 0)))
                datos_jugadores[jug]["Goles Encajados"] += int(safe_float(vals.get("Goles Encajados", 0)))
                datos_jugadores[jug]["Asistencias"] += int(safe_float(vals.get("Asistencias", 0)))
                datos_jugadores[jug]["Amarillas"] += int(safe_float(vals.get("Amarillas", 0)))
                datos_jugadores[jug]["Rojas"] += int(safe_float(vals.get("Rojas", 0)))

                if "GF_Campo" in vals or "GC_Campo" in vals:
                    gf_c = int(safe_float(vals.get("GF_Campo", 0)))
                    gc_c = int(safe_float(vals.get("GC_Campo", 0)))
                elif lista_gf_p or lista_gc_p:
                    gf_c = sum(1 for mg in lista_gf_p if mins > 0 and (mg <= mins if rol_j == "Titular" else mg > (90 - mins)))
                    gc_c = sum(1 for mg in lista_gc_p if mins > 0 and (mg <= mins if rol_j == "Titular" else mg > (90 - mins)))
                else:
                    gf_c, gc_c = 0, 0

                datos_jugadores[jug]["GF_Campo"] += gf_c
                datos_jugadores[jug]["GC_Campo"] += gc_c
                if mins > 0:
                    datos_jugadores[jug]["Partidos Jugados"] += 1

        for inv in invitados:
            n_inv = inv["JUGADOR"]
            if n_inv not in datos_jugadores:
                datos_jugadores[n_inv] = {
                    "POS": inv.get("POS", "CANTERA"), "Convocatorias": 1, "Partidos Jugados": 0,
                    "Minutos": 0.0, "Goles": 0, "Asistencias": 0, "Amarillas": 0, "Rojas": 0, "Goles Encajados": 0,
                    "GF_Campo": 0, "GC_Campo": 0
                }
            else:
                datos_jugadores[n_inv]["Convocatorias"] += 1

            mins = safe_float(inv.get("Minutos", 0))
            datos_jugadores[n_inv]["Minutos"] += mins
            datos_jugadores[n_inv]["Goles"] += int(safe_float(inv.get("Goles", 0)))
            datos_jugadores[n_inv]["Goles Encajados"] += int(safe_float(inv.get("Goles Encajados", 0)))
            datos_jugadores[n_inv]["Asistencias"] += int(safe_float(inv.get("Asistencias", 0)))
            datos_jugadores[n_inv]["Amarillas"] += int(safe_float(inv.get("Amarillas", 0)))
            datos_jugadores[n_inv]["Rojas"] += int(safe_float(inv.get("Rojas", 0)))
            datos_jugadores[n_inv]["GF_Campo"] += int(safe_float(inv.get("GF_Campo", 0)))
            datos_jugadores[n_inv]["GC_Campo"] += int(safe_float(inv.get("GC_Campo", 0)))
            if mins > 0:
                datos_jugadores[n_inv]["Partidos Jugados"] += 1

    apercibidos = []
    sancionados = []
    if filtro_competicion_jug in ["Liga", "Global"]:
        partidos_jug_ord = sorted(partidos_jug, key=lambda x: x.get("fecha", ""))
        stats_ult_partido = partidos_jug_ord[-1].get("estadisticas_partido", {}) if partidos_jug_ord else {}
        for jug, d in datos_jugadores.items():
            tarjetas = d["Amarillas"]
            st_ult_j = stats_ult_partido.get(jug, {}) if isinstance(stats_ult_partido.get(jug), dict) else {}
            vio_amarilla_ult = int(safe_float(st_ult_j.get("Amarillas", 0))) > 0
            vio_roja_ult = int(safe_float(st_ult_j.get("Rojas", 0))) > 0
            if vio_roja_ult:
                sancionados.append(f"{jug} (Tarjeta Roja)")
            elif tarjetas > 0 and tarjetas % 5 == 0 and vio_amarilla_ult:
                sancionados.append(f"{jug} ({tarjetas} TA - Cumple ciclo)")
            elif tarjetas > 0 and tarjetas % 5 == 4:
                apercibidos.append(f"{jug} ({tarjetas} TA)")

    lista_stats = []
    pj_jug = len(partidos_jug)
    minutos_posibles = pj_jug * 90 if pj_jug > 0 else 0
    for jug, d in datos_jugadores.items():
        mins = d["Minutos"]
        goles = d["Goles"]
        asistencias = d["Asistencias"]
        gf_c = d["GF_Campo"]
        gc_c = d["GC_Campo"]
        bal_c = gf_c - gc_c
        lista_stats.append({
            "JUGADOR": jug, "POS": d["POS"], "Conv.": d["Convocatorias"], "PJ": d["Partidos Jugados"],
            "MIN": int(mins), "% MIN": (mins / minutos_posibles * 100) if minutos_posibles > 0 else 0,
            "G": goles, "A": asistencias,
            "Min/Gol": (mins / goles) if goles > 0 else 0,
            "Min/Asist": (mins / asistencias) if asistencias > 0 else 0,
            "GE": d["Goles Encajados"],
            "GF Campo": gf_c, "GC Campo": gc_c, "+/- Campo": bal_c,
            "GF/90'": (gf_c / mins * 90.0) if mins > 0 else 0.0,
            "GC/90'": (gc_c / mins * 90.0) if mins > 0 else 0.0,
            "+/- 90'": (bal_c / mins * 90.0) if mins > 0 else 0.0,
            "TA": d["Amarillas"], "TR": d["Rojas"]
        })

    df_res = pd.DataFrame(lista_stats)
    if not df_res.empty:
        df_res = df_res.sort_values(by="MIN", ascending=False)

    st.session_state["_cache_stats_jugadores"] = {
        "firma": firma_stats,
        "df": df_res,
        "fotos": fotos_plantilla,
        "sancionados": sancionados,
        "apercibidos": apercibidos,
    }
    return df_res.copy(), fotos_plantilla, sancionados, apercibidos


@st.fragment
def _render_stats_jugadores_fragment():
    col_comp1_jug, _ = st.columns([1, 3])
    filtro_competicion_jug = col_comp1_jug.selectbox(
        ":material/filter_list: Filtro de Competición:", 
        ["Liga", "Copa", "Amistosos", "Global"],
        key="filtro_comp_jug"
    )
    partidos_jug = filtrar_partidos(filtro_competicion_jug)

    st.markdown(f"### :material/list_alt: Rendimiento Individual | {filtro_competicion_jug}")

    df_jugadores, fotos_plantilla, sancionados, apercibidos = _obtener_df_stats_jugadores(filtro_competicion_jug, partidos_jug)

    if filtro_competicion_jug in ["Liga", "Global"] and (apercibidos or sancionados):
        st.markdown("#### :material/balance: Alertas Disciplinarias (Ciclos de 5 Amarillas)")
        c_al1, c_al2 = st.columns(2)
        with c_al1:
            if sancionados:
                for s in sancionados:
                    st.error(f":material/block: **SANCIONADO:** {s}")
            else:
                st.success(":material/check_circle: Ningún jugador cumple ciclo.")
        with c_al2:
            if apercibidos:
                for a in apercibidos:
                    st.warning(f":material/warning: **APERCIBIDO:** {a}")
            else:
                st.info(":material/check_circle: Ningún jugador apercibido.")
        st.markdown("---")
        
        st.markdown("#### :material/workspace_premium: Destacados")
        
        def render_tarjeta_top3(titulo_categoria, df_sub, columna_valor, sufijo=""):
            st.markdown(f"<strong style='color:#f8fafc;'>{esc_html(titulo_categoria)}</strong>", unsafe_allow_html=True)
            if not df_sub.empty:
                for idx, row in df_sub.reset_index(drop=True).iterrows():
                    val = row[columna_valor]
                    val_str = f"{val:.1f}{sufijo}" if isinstance(val, float) else f"{val}{sufijo}"
                    nombre_jugador = row['JUGADOR']
                    
                    foto_b64 = fotos_plantilla.get(nombre_jugador.strip().lower(), "")
                    img_src = resolver_url_media(foto_b64) if foto_b64 else ""
                    if img_src:
                        avatar_html = f'<img src="{esc_html(img_src)}" style="width: 32px; height: 32px; border-radius: 50%; object-fit: cover; margin-right: 10px; border: 1px solid #1c1f26;">'
                    else:
                        avatar_html = material_icon("person", size="20px", color="#64748b", extra_style="margin-right: 10px;")

                    st.markdown(
                        f"""
                        <div style="background-color: #111318; padding: 8px 12px; border-radius: 6px; margin-bottom: 6px; border: 1px solid #1c1f26; border-left: 4px solid #C5A059; display: flex; align-items: center; box-shadow: 0 2px 4px rgba(0,0,0,0.15);">
                            {avatar_html}
                            <div style="overflow: hidden; width: 100%;">
                                <strong style="font-size: 0.85em; color: #94a3b8; display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-transform: uppercase;">{esc_html(nombre_jugador)}</strong>
                                <span style="color: #f8fafc; font-weight: 800; font-size: 1.1em;">{esc_html(val_str)}</span>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True
                    )
            else:
                st.caption("Sin datos.")

        col_d1, col_d2, col_d3, col_d4, col_d5 = st.columns(5)
        
        with col_d1:
            df_g = df_jugadores[df_jugadores["G"] > 0].sort_values(by="G", ascending=False).head(3)
            render_tarjeta_top3(":material/sports_soccer: Goles", df_g, "G")
    
        with col_d2:
            df_a = df_jugadores[df_jugadores["A"] > 0].sort_values(by="A", ascending=False).head(3)
            render_tarjeta_top3(":material/my_location: Asistencias", df_a, "A")
            
        with col_d3:
            df_m = df_jugadores.sort_values(by="MIN", ascending=False).head(3)
            render_tarjeta_top3(":material/timer: Minutos", df_m, "MIN", " min")
            
        with col_d4:
            df_mg = df_jugadores[df_jugadores["Min/Gol"] > 0].sort_values(by="Min/Gol", ascending=True).head(3)
            render_tarjeta_top3(":material/bolt: Min / Gol", df_mg, "Min/Gol", "'")
            
        with col_d5:
            df_ma = df_jugadores[df_jugadores["Min/Asist"] > 0].sort_values(by="Min/Asist", ascending=True).head(3)
            render_tarjeta_top3(":material/my_location: Min / Asist", df_ma, "Min/Asist", "'")

        st.markdown("---")

        # ==========================================
        # 📊 GRÁFICO: MINUTOS ACUMULADOS (Vertical ordenado por POR, DEF, MED, ATA)
        # ==========================================
        st.markdown("#### :material/bar_chart: Gráfico de Minutos Acumulados por Jugador")
        
        # Definir el orden jerárquico de las posiciones
        orden_posiciones = ["POR", "DEF", "MED", "ATA", "CANTERA"]
        df_jugadores["POS"] = pd.Categorical(df_jugadores["POS"], categories=orden_posiciones, ordered=True)
        
        # Ordenar primero por posición y luego por minutos de mayor a menor dentro de cada posición
        df_jugadores_sorted = df_jugadores.sort_values(by=["POS", "MIN"], ascending=[True, False])

        fig_mins = px.bar(
            df_jugadores_sorted,
            x="JUGADOR",
            y="MIN",
            color="POS",
            orientation="v",
            labels={"MIN": "Minutos Jugados", "JUGADOR": "Jugador", "POS": "Posición"},
            title="Participación de la Plantilla (Minutos totales)"
        )
        fig_mins.update_layout(
            height=450, 
            xaxis={'tickangle': -45, 'categoryorder': 'array', 'categoryarray': df_jugadores_sorted["JUGADOR"].tolist()}, 
            margin=dict(l=20, r=20, t=40, b=80)
        )
        st.plotly_chart(fig_mins, use_container_width=True)

        st.markdown("---")
        c_f1, c_f2 = st.columns(2)
        filtro_pos = c_f1.selectbox("Filtro Rápido (Posición):", ["TODOS", "POR", "DEF", "MED", "ATA", "CANTERA"])
        
        if filtro_pos != "TODOS":
            df_mostrar = df_jugadores[df_jugadores["POS"] == filtro_pos]
        else:
            df_mostrar = df_jugadores
            
        st.markdown("##### :material/shield_with_heart: Impacto Colectivo con el Jugador en el Campo (Goles Anotados vs Encajados)")
        st.caption("Analiza con qué futbolistas en el césped el equipo anota más y encaja menos, tanto en volumen total como ponderado por cada 90 minutos jugados.")
        
        c_imp_f1, c_imp_f2 = st.columns([1, 2])
        min_umbral_imp = c_imp_f1.slider("Mínimo de minutos jugados para el ranking /90':", min_value=0, max_value=max(int(df_jugadores["MIN"].max()), 90), value=min(90, int(df_jugadores["MIN"].max())), step=15, key="sl_min_imp")
        
        df_imp_valid = df_mostrar[df_mostrar["MIN"] >= max(min_umbral_imp, 1)].copy()
        if not df_imp_valid.empty:
            ci_1, ci_2, ci_3, ci_4 = st.columns(4)
            with ci_1:
                df_top_gf90 = df_imp_valid.sort_values(by=["GF/90'", "GF Campo"], ascending=[False, False]).head(3)
                render_tarjeta_top3(":material/trending_up: Más Anotan / 90'", df_top_gf90, "GF/90'", " GF/90'")
            with ci_2:
                df_top_gc90 = df_imp_valid.sort_values(by=["GC/90'", "MIN"], ascending=[True, False]).head(3)
                render_tarjeta_top3(":material/security: Menos Encajan / 90'", df_top_gc90, "GC/90'", " GC/90'")
            with ci_3:
                df_top_bal90 = df_imp_valid.sort_values(by=["+/- 90'", "+/- Campo"], ascending=[False, False]).head(3)
                render_tarjeta_top3(":material/balance: Mejor Balance / 90'", df_top_bal90, "+/- 90'", " /90'")
            with ci_4:
                df_top_bal_tot = df_imp_valid.sort_values(by=["+/- Campo", "GF Campo"], ascending=[False, False]).head(3)
                render_tarjeta_top3(":material/emoji_events: Mejor Balance Global", df_top_bal_tot, "+/- Campo", " goles")

        st.markdown("---")
        st.markdown("##### Tabla Detallada de Rendimiento e Impacto en Campo (+/-)")
        estilo_jugadores = (df_mostrar.style
                            .hide(axis="index")
                            .format({
                                "% MIN": "{:.1f}%", 
                                "Min/Gol": lambda x: f"{x:.1f}'" if x > 0 else "-", 
                                "Min/Asist": lambda x: f"{x:.1f}'" if x > 0 else "-",
                                "+/- Campo": lambda x: f"+{int(x)}" if x > 0 else str(int(x)),
                                "GF/90'": "{:.2f}",
                                "GC/90'": "{:.2f}",
                                "+/- 90'": lambda x: f"+{x:.2f}" if x > 0 else f"{x:.2f}"
                            })
                            .background_gradient(subset=["MIN"], cmap="Blues")
                            .background_gradient(subset=["G", "GF/90'"], cmap="Greens")
                            .background_gradient(subset=["GC/90'"], cmap="Reds")
                            .background_gradient(subset=["TA"], cmap="YlOrBr")
                           )
                           
        mostrar_tabla_moderna(estilo_jugadores)
        st.caption("Acrónimos: Conv. (Convocatorias) | PJ (Partidos Jugados) | MIN (Minutos) | G (Goles) | A (Asistencias) | GE (Goles Encajados POR) | GF/GC Campo (Goles del equipo con el jugador en el césped) | GF/90' y GC/90' (Goles a favor y en contra por cada 90 min en el campo).")

        st.markdown("---")
        # =========================================================================
        # ⚡ B4 & B6. FACTOR REVULSIVO Y RANKING JUGADOR TALISMÁN (Δ PUNTOS)
        # =========================================================================
        col_rev, col_tal = st.columns(2)

        with col_rev:
            st.markdown("#### :material/bolt: Impacto desde el Banquillo ('Factor Revulsivo')")
            st.caption("Rendimiento exclusivo actuando como Suplente (Goles, Asistencias y +/- saliendo desde el banquillo) con mínimo de minutos.")
            min_min_rev_stat = st.slider(
                "Mínimo de minutos acumulados como suplente:",
                min_value=30,
                max_value=180,
                value=45,
                step=15,
                key="sl_min_rev_stat",
            )
            datos_rev = []
            for p_j in st.session_state.plantilla:
                jn = p_j["JUGADOR"]
                jc = limpiar_nombre(jn)
                pj_sup, min_sup, g_sup, a_sup, gf_sup, gc_sup = 0, 0.0, 0, 0, 0, 0
                for part in partidos_jug:
                    disp_map = {limpiar_nombre(k): v for k, v in part.get("disponibilidad", {}).items()}
                    st_map = {limpiar_nombre(k): v for k, v in part.get("estadisticas_partido", {}).items() if isinstance(v, dict)}
                    if disp_map.get(jc) == "Suplente" and jc in st_map:
                        m_s = safe_float(st_map[jc].get("Minutos", 0))
                        if m_s > 0:
                            pj_sup += 1
                            min_sup += m_s
                            g_sup += int(safe_float(st_map[jc].get("Goles", 0)))
                            a_sup += int(safe_float(st_map[jc].get("Asistencias", 0)))
                            gf_sup += int(safe_float(st_map[jc].get("GF_Campo", 0)))
                            gc_sup += int(safe_float(st_map[jc].get("GC_Campo", 0)))
                if pj_sup > 0 and min_sup >= min_min_rev_stat:
                    ga_90_sup = ((g_sup + a_sup) / min_sup * 90.0) if min_sup > 0 else 0.0
                    datos_rev.append({
                        "JUGADOR": jn, "PJ Sup.": pj_sup, "MIN Sup.": int(min_sup),
                        "G+A Sup.": g_sup + a_sup, "G+A / 90'": ga_90_sup, "+/- Sup.": gf_sup - gc_sup
                    })
            if datos_rev:
                df_rev = pd.DataFrame(datos_rev).sort_values(by=["G+A / 90'", "G+A Sup.", "MIN Sup."], ascending=[False, False, False]).head(8)
                mostrar_tabla_moderna(df_rev.style.hide(axis="index").format({"G+A / 90'": "{:.2f}", "+/- Sup.": lambda x: f"+{int(x)}" if x > 0 else str(int(x))}).background_gradient(subset=["G+A Sup.", "+/- Sup."], cmap="Greens"))
            else:
                st.info(f"Muestra insuficiente: ningún jugador alcanza el mínimo de {min_min_rev_stat} minutos desde el banquillo.")

        with col_tal:
            st.markdown("#### :material/workspace_premium: Jugador Talismán (Diferencial de Puntos Con vs. Sin él)")
            st.caption("Compara los Puntos por Partido (Pts/P) cuando disputa ≥45' frente a cuando no juega, exigiendo muestra mínima en ambos escenarios.")
            min_pj_tal = st.slider(
                "Mínimo de partidos (≥45') CON y SIN el jugador:",
                min_value=3,
                max_value=10,
                value=5,
                step=1,
                key="sl_min_pj_tal",
            )
            if min_pj_tal < 5:
                st.warning(f":material/warning: Muestra pequeña (<5 partidos por grupo): interpretar el diferencial con cautela.")
            datos_tal = []
            for p_j in st.session_state.plantilla:
                jn = p_j["JUGADOR"]
                jc = limpiar_nombre(jn)
                pts_con, pj_con, pts_sin, pj_sin = 0, 0, 0, 0
                for part in partidos_jug:
                    gf_t = int(safe_float(part.get("goles_favor", 0)))
                    gc_t = int(safe_float(part.get("goles_contra", 0)))
                    pts_t = 3 if gf_t > gc_t else (1 if gf_t == gc_t else 0)
                    st_map = {limpiar_nombre(k): v for k, v in part.get("estadisticas_partido", {}).items() if isinstance(v, dict)}
                    m_jug = safe_float(st_map.get(jc, {}).get("Minutos", 0))
                    if m_jug >= 45.0:
                        pj_con += 1
                        pts_con += pts_t
                    else:
                        pj_sin += 1
                        pts_sin += pts_t
                if pj_con >= min_pj_tal and pj_sin >= min_pj_tal:
                    ppg_con = pts_con / pj_con
                    ppg_sin = pts_sin / pj_sin
                    datos_tal.append({
                        "JUGADOR": jn, "PJ CON (≥45')": pj_con, "PJ SIN": pj_sin,
                        "Pts/P CON él": ppg_con, "Pts/P SIN él": ppg_sin,
                        "Δ Impacto Pts": ppg_con - ppg_sin
                    })
            if datos_tal:
                df_tal = pd.DataFrame(datos_tal).sort_values(by=["Δ Impacto Pts", "Pts/P CON él"], ascending=[False, False]).head(8)
                mostrar_tabla_moderna(df_tal.style.hide(axis="index").format({"Pts/P CON él": "{:.2f}", "Pts/P SIN él": "{:.2f}", "Δ Impacto Pts": "{:+.2f}"}).background_gradient(subset=["Δ Impacto Pts"], cmap="RdYlGn"))
            else:
                st.info(f"Muestra insuficiente: ningún jugador alcanza ≥{min_pj_tal} partidos CON (≥45') y ≥{min_pj_tal} partidos SIN él.")


with tab_jugadores:
    _render_stats_jugadores_fragment()
                
# ==========================================
# 🆚 PESTAÑA 4: ESTADÍSTICAS DE RIVAL
# ==========================================
with tab_rivales:
    st.markdown("### :material/sports_score: Análisis de Equipos Rival (LaPreferente)")
    st.caption("Consulta la plantilla y las estadísticas de tus rivales en la liga. El sistema detectará automáticamente tu próximo enfrentamiento.")

    if "rivales_guardados" not in st.session_state:
        st.session_state["rivales_guardados"] = {}

    rivales_disponibles = list(st.session_state["rivales_guardados"].keys())

    # ==========================================
    # SECCIÓN 1: CONSULTA DEL RIVAL Y AUTO-SELECTOR
    # ==========================================
    hoy_str = hoy_stats_str
    rival_proximo = None
    
    # Buscar el próximo partido en el calendario
    sesiones_futuras = sorted([s for s in st.session_state.sesiones if s["fecha"] >= hoy_str and "Partido" in s["tipo"]], key=lambda x: x["fecha"])
    if sesiones_futuras:
        rival_proximo = sesiones_futuras[0].get("rival", "")

    # Determinar el índice por defecto para el selectbox
    idx_default = 0
    if rival_proximo and rival_proximo in rivales_disponibles:
        idx_default = rivales_disponibles.index(rival_proximo) + 1

    if not rivales_disponibles:
        st.info(":material/lightbulb: Aún no hay ningún equipo rival registrado. Despliega el menú inferior para añadir el primero.")
    else:
        col_sel1, col_sel2 = st.columns([2, 2])
        with col_sel1:
            rival_elegido = st.selectbox("Selecciona un rival guardado:", ["Selecciona un equipo..."] + rivales_disponibles, index=idx_default)
            
        if rival_elegido != "Selecciona un equipo...":
            datos_rival = st.session_state["rivales_guardados"][rival_elegido]
            
            if isinstance(datos_rival, dict):
                id_equipo_final = datos_rival.get("id", "")
            else:
                id_equipo_final = datos_rival
                
            comp_id_actual = str(st.session_state.get("lapreferente_comp_id") or "").strip()

            st.markdown(f"#### :material/list_alt: Plantilla y Estadísticas de: **{rival_elegido}**")

            if not comp_id_actual:
                st.info(":material/lightbulb: Configura primero el ID de Competición de Liga en la pestaña 'Estadísticas de Equipo' para cargar el widget del rival.")
            elif not str(id_equipo_final or "").strip():
                st.info(":material/lightbulb: Este rival no tiene configurado un ID numérico de LaPreferente.")
            else:
                url_widget_rival = f"https://www.lapreferente.com/widgetEquipo.php?tipo=plantilla&comp={comp_id_actual}&colorFondo=FFFFFF&colorFondoCabecera=&colorTextoCabecera=FFFFFF&anchoEscudos=25&fontSize=11&favorito=&IDequipo={id_equipo_final}"

                st.components.v1.html(
                    f'<iframe style="border:0px; width:100%;" height="850" src="{url_widget_rival}" scrolling="yes"></iframe>', 
                    height=870,
                    scrolling=True
                )
            
            if st.button(f":material/delete: Eliminar a {rival_elegido} de la lista", type="secondary"):
                del st.session_state["rivales_guardados"][rival_elegido]
                guardar_datos(modulo="configuracion")
                st.success(f"Equipo {rival_elegido} eliminado.")
                st.rerun()

    st.markdown("---")

    # ==========================================
    # SECCIÓN 2: AÑADIR NUEVO EQUIPO RIVAL (Movido abajo)
    # ==========================================
    with st.expander(":material/add_moderator: Añadir o Registrar un Nuevo Equipo Rival"):
        with st.form("form_nuevo_rival"):
            col_fn1, col_fn2, col_fn3, col_fn4 = st.columns([2, 1.5, 1.5, 1])
            with col_fn1:
                nombre_nuevo_rival = st.text_input("Nombre del Equipo Rival:")
            with col_fn2:
                id_nuevo_rival = st.text_input("ID LaPreferente:")
            with col_fn3:
                ciudad_rival = st.text_input("Ciudad (Para Clima):")
            with col_fn4:
                st.markdown("<br>", unsafe_allow_html=True)
                submit_rival = st.form_submit_button(":material/save: Guardar", type="primary", use_container_width=True)
            
            if submit_rival:
                if nombre_nuevo_rival:
                    st.session_state["rivales_guardados"][nombre_nuevo_rival.strip()] = {
                        "id": id_nuevo_rival.strip(),
                        "ciudad": ciudad_rival.strip()
                    }
                    guardar_datos(modulo="configuracion")
                    st.success(f":material/check_circle: ¡Rival '{nombre_nuevo_rival}' guardado correctamente!")
                    st.rerun()
                else:
                    st.warning(":material/warning: Debes rellenar tanto el nombre como el ID.")
