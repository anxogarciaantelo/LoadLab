import html
import re
import streamlit as st


def esc_html(val):
    """Escapa texto dinámico para inyección segura en HTML (prevención XSS)."""
    if val is None:
        return ""
    return html.escape(str(val), quote=True)


def _clean_icon_name(name):
    """Normaliza el formato ':material/<icono>:' o '<icono>' a un identificador seguro de Material Symbols."""
    if not name:
        return ""
    txt = str(name).strip()
    if txt.startswith(":material/") and txt.endswith(":"):
        txt = txt[len(":material/"):-1]
    elif txt.startswith(":material/"):
        txt = txt[len(":material/"):]
    txt = txt.strip()
    if re.fullmatch(r"[a-z0-9_]+", txt):
        return txt
    return ""


def material_icon(name, size="1.15rem", color=None, extra_style="", css_class=""):
    """Devuelve un span seguro de Google Material Symbols Outlined."""
    safe_name = _clean_icon_name(name)
    if not safe_name:
        return ""
    styles = [f"font-size: {size}"]
    if color:
        styles.append(f"color: {color}")
    if extra_style:
        styles.append(extra_style.rstrip(";"))
    style_attr = "; ".join(styles)
    cls = f"material-symbols-outlined {css_class}".strip()
    return f'<span class="{cls}" style="{style_attr};">{safe_name}</span>'


def render_section_header(titulo, icono="", subtitulo="", compact=False):
    """Renderiza un encabezado de sección unificado con icono Material y subtítulo opcional."""
    ico_html = material_icon(icono, size="1.25rem", color="#C5A059") if icono else ""
    sub_html = f'<span class="ll-section-sub">{esc_html(subtitulo)}</span>' if subtitulo else ""
    cls = "ll-section-header ll-section-header--compact" if compact else "ll-section-header"
    html_out = (
        f'<div class="{cls}">'
        f'<h3 class="ll-section-title">{ico_html}{esc_html(titulo)}</h3>'
        f'{sub_html}'
        f'</div>'
    )
    st.markdown(html_out, unsafe_allow_html=True)


def render_kpi_card(titulo, valor, subtitulo="", icono="", color_borde="#C5A059", tendencia=None, tooltip=""):
    """Tarjeta KPI unificada con iluminación cenital, tipografía tabular y soporte seguro de icono/tooltip."""
    tendencia_html = ""
    if tendencia is not None:
        val_t = tendencia.get("valor", 0)
        inverso = tendencia.get("inverso", False)
        texto_personalizado = tendencia.get("texto", "vs Sem. Ant.")

        if val_t > 0.5:
            color = "#ef4444" if inverso else "#10b981"
            flecha = "▲"
        elif val_t < -0.5:
            color = "#10b981" if inverso else "#ef4444"
            flecha = "▼"
        else:
            color = "#94a3b8"
            flecha = "▬"

        if "semana" in str(texto_personalizado):
            texto_personalizado = "igual esta semana"

        tendencia_html = (
            f'<div class="font-mono-hud ll-kpi-trend" style="color: {color};">'
            f'{flecha} {abs(val_t):.1f}% '
            f'<span style="font-family: Plus Jakarta Sans, sans-serif;">{esc_html(texto_personalizado)}</span>'
            f'</div>'
        )

    ico_html = material_icon(icono, size="1rem", color=color_borde) if icono else ""
    tt_attr = f' title="{esc_html(tooltip)}"' if tooltip else ""
    tt_icon = material_icon("info", size="0.95rem", color="#94a3b8") if tooltip else ""
    cursor_style = "cursor: help;" if tooltip else ""
    sub_html = (
        f'<p class="ll-kpi-sub" style="color: {color_borde};">{esc_html(subtitulo)}</p>'
        if subtitulo
        else ""
    )

    html_card = (
        f'<div class="ll-kpi-card"{tt_attr} '
        f'style="background: radial-gradient(120% 100% at 50% 0%, {color_borde}18 0%, #111318 70%); '
        f'border-top: 2px solid {color_borde}; {cursor_style}">'
        f'<div class="ll-kpi-head">'
        f'<p class="ll-kpi-title">{ico_html}{esc_html(titulo)}</p>'
        f'{tt_icon}'
        f'</div>'
        f'<h2 class="font-mono-hud ll-kpi-value">{esc_html(valor)}</h2>'
        f'{tendencia_html}'
        f'{sub_html}'
        f'</div>'
    )
    st.markdown(html_card, unsafe_allow_html=True)


def render_kpi_dual_card(titulo, val_d, val_i, lbl_d="Der", lbl_i="Izq", tooltip="", color_borde="#C5A059"):
    """Tarjeta KPI bilateral unificada (Derecha / Izquierda) con estilo Spotlight."""
    tt_attr = f' title="{esc_html(tooltip)}"' if tooltip else ""
    tt_icon = material_icon("info", size="0.95rem", color="#94a3b8") if tooltip else ""
    cursor_style = "cursor: help;" if tooltip else ""

    html_card = (
        f'<div class="ll-kpi-card"{tt_attr} '
        f'style="background: radial-gradient(120% 100% at 50% 0%, {color_borde}18 0%, #111318 70%); '
        f'border-top: 2px solid {color_borde}; {cursor_style}">'
        f'<div class="ll-kpi-head">'
        f'<p class="ll-kpi-title">{esc_html(titulo)}</p>'
        f'{tt_icon}'
        f'</div>'
        f'<div style="display: flex; justify-content: space-evenly; align-items: center;">'
        f'<div style="text-align: center;">'
        f'<span style="font-size: 0.72rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;">{esc_html(lbl_d)}</span><br>'
        f'<span class="font-mono-hud" style="font-size: 1.4rem; font-weight: 800; color: #f8fafc;">{esc_html(val_d)}</span>'
        f'</div>'
        f'<div style="width: 1px; height: 28px; background-color: rgba(255,255,255,0.08);"></div>'
        f'<div style="text-align: center;">'
        f'<span style="font-size: 0.72rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;">{esc_html(lbl_i)}</span><br>'
        f'<span class="font-mono-hud" style="font-size: 1.4rem; font-weight: 800; color: #f8fafc;">{esc_html(val_i)}</span>'
        f'</div>'
        f'</div>'
        f'</div>'
    )
    st.markdown(html_card, unsafe_allow_html=True)


def render_empty_state(icono, titulo, descripcion, accion_sugerida=None):
    """Renderiza una tarjeta moderna Dark Mode para pantallas sin datos con icono Material real."""
    ico_html = material_icon(icono, size="3rem", color="#C5A059")
    if not ico_html:
        ico_html = material_icon("info", size="3rem", color="#C5A059")
    html_accion = (
        f'<p class="ll-empty-action">{esc_html(accion_sugerida)}</p>'
        if accion_sugerida
        else ""
    )
    html_box = (
        f'<div class="ll-empty-state">'
        f'<div class="ll-empty-icon">{ico_html}</div>'
        f'<h3 class="ll-empty-title">{esc_html(titulo)}</h3>'
        f'<p class="ll-empty-desc">{esc_html(descripcion)}</p>'
        f'{html_accion}'
        f'</div>'
    )
    st.markdown(html_box, unsafe_allow_html=True)


def render_alert_card(jugador, nivel, alertas, avatar_html="", meta_txt=""):
    """Renderiza una tarjeta de alerta de vestuario (descripción directa + dato numérico, sin recomendaciones)."""
    color_map = {
        "rojo": ("#ef4444", "rgba(239, 68, 68, 0.12)", "Riesgo alto"),
        "amarillo": ("#f59e0b", "rgba(245, 158, 11, 0.12)", "Atención"),
        "verde": ("#10b981", "rgba(16, 185, 129, 0.12)", "Óptimo"),
    }
    col, bg_tint, lbl_default = color_map.get(nivel, color_map["amarillo"])
    badge_txt = meta_txt if meta_txt else lbl_default
    avatar = avatar_html if avatar_html else material_icon("person", size="1.25rem", color="#94a3b8")

    items_html = []
    for al in (alertas or []):
        desc = al.get("desc", "")
        metric = al.get("metric", "")
        al_lvl = al.get("lvl", nivel)
        dot_col = "#ef4444" if al_lvl == "rojo" else ("#f59e0b" if al_lvl == "amarillo" else "#10b981")
        ico_al = material_icon(
            "error" if al_lvl == "rojo" else ("warning" if al_lvl == "amarillo" else "check_circle"),
            size="0.95rem",
            color=dot_col,
        )
        metric_html = f'<span class="ll-alert-metric">({esc_html(metric)})</span>' if metric else ""
        items_html.append(
            f'<div class="ll-alert-item">'
            f'<span class="ll-alert-desc" style="display:inline-flex; align-items:center; gap:6px;">'
            f'{ico_al}<strong>{esc_html(desc)}</strong>'
            f'</span>'
            f'{metric_html}'
            f'</div>'
        )

    card_html = (
        f'<div class="ll-alert-card" '
        f'style="background: radial-gradient(120% 100% at 100% 0%, {bg_tint} 0%, #111318 72%); '
        f'border-color: {col}38; border-left: 4px solid {col};">'
        f'<div class="ll-alert-header">'
        f'<div class="ll-alert-player">{avatar}<span>{esc_html(jugador)}</span></div>'
        f'<span class="ll-alert-badge" style="color: {col}; background: {bg_tint}; border: 1px solid {col}45;">'
        f'{esc_html(badge_txt)}'
        f'</span>'
        f'</div>'
        f'<div class="ll-alert-list">{"".join(items_html)}</div>'
        f'</div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)


def render_microcycle_progress_bar(
    titulo,
    pct_partido,
    obj_min,
    obj_max,
    valor_actual_txt,
    ref_partido_txt,
    icono="directions_run",
):
    """Renderiza una barra de progreso de carga semanal (% de partido normalizado a 90') con banda objetivo."""
    pct_val = max(0.0, float(pct_partido or 0.0))
    escala_max = max(float(obj_max) * 1.25, pct_val * 1.05, 160.0)
    fill_w = min(100.0, (pct_val / escala_max) * 100.0)
    band_left = min(100.0, (float(obj_min) / escala_max) * 100.0)
    band_width = max(2.0, min(100.0 - band_left, ((float(obj_max) - float(obj_min)) / escala_max) * 100.0))

    if pct_val <= 0.0:
        col_estado = "#64748b"
    elif float(obj_min) <= pct_val <= float(obj_max):
        col_estado = "#10b981"
    elif pct_val > float(obj_max) * 1.15:
        col_estado = "#ef4444"
    else:
        col_estado = "#f59e0b"

    ico_html = material_icon(icono, size="1.05rem", color="#C5A059")
    html_bar = (
        f'<div class="ll-progress-card">'
        f'<div class="ll-progress-top">'
        f'<span class="ll-progress-label">{ico_html}{esc_html(titulo)}</span>'
        f'<span class="ll-progress-pct" style="color: {col_estado};">{pct_val:.0f}%</span>'
        f'</div>'
        f'<div class="ll-progress-track">'
        f'<div class="ll-progress-target-band" style="left: {band_left:.1f}%; width: {band_width:.1f}%;"></div>'
        f'<div class="ll-progress-fill" style="width: {fill_w:.1f}%; background: {col_estado};"></div>'
        f'</div>'
        f'<div class="ll-progress-meta">'
        f'<span>Sem. actual: <strong style="color:#e2e8f0;">{esc_html(valor_actual_txt)}</strong></span>'
        f'<span>Ref. 90\': <strong style="color:#e2e8f0;">{esc_html(ref_partido_txt)}</strong></span>'
        f'<span>Obj: <strong style="color:#10b981;">{int(obj_min)}–{int(obj_max)}%</strong></span>'
        f'</div>'
        f'</div>'
    )
    st.markdown(html_bar, unsafe_allow_html=True)
