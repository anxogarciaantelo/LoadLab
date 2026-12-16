import streamlit as st
from utils.math_helpers import aplicar_color_sidebar


def verificar_acceso_pagina(aplicar_sidebar=True):
    """Verifica autenticación y equipo seleccionado; detiene la página si falta acceso."""
    if not st.session_state.get("autenticado", False) or not st.session_state.get("equipo_seleccionado", False):
        st.warning(":material/warning: La sesión ha expirado o no se ha seleccionado un equipo. Por favor, vuelve a iniciar sesión.")
        if st.button("Ir al Login principal", type="primary", key="btn_guard_ir_login"):
            st.session_state.clear()
            try:
                st.switch_page("Inicio.py")
            except Exception:
                st.rerun()
        st.stop()

    if aplicar_sidebar:
        aplicar_color_sidebar()
