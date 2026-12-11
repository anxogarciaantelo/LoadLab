import streamlit as st
from supabase import create_client
import base64
import json
import re
import time
import unicodedata
from datetime import date
from urllib.parse import unquote
import numpy as np
import pandas as pd
from utils.load_engine import construir_motor_ewma, limpiar_nombre
from utils.math_helpers import get_default_config_mapeo

MEDIA_BUCKET = "loadlab_media"
MEDIA_PREFIX = "loadlab_media:"
_STORAGE_URL_RE = re.compile(
    r"/storage/v1/object/(?:public|sign|authenticated)/loadlab_media/([^?#]+)"
)


def get_supabase_client():
    """Devuelve un cliente Supabase independiente por sesión de usuario."""
    client = st.session_state.get("_supabase_client")
    if client is None:
        url = st.secrets["SUPABASE_URL"]
        key = st.secrets["SUPABASE_KEY"]
        client = create_client(url, key)
        st.session_state["_supabase_client"] = client
    return client


class _SupabaseSessionProxy:
    """Proxy compatible para archivos que importan `supabase` directamente."""
    def __getattr__(self, name):
        return getattr(get_supabase_client(), name)


supabase = _SupabaseSessionProxy()


def asegurar_sesion_supabase():
    client = get_supabase_client()
    if "access_token" in st.session_state and st.session_state.access_token:
        try:
            client.postgrest.auth(st.session_state.access_token)
        except Exception:
            pass
        if "refresh_token" in st.session_state and st.session_state.refresh_token:
            try:
                sesion_actual = client.auth.get_session()
                if not sesion_actual:
                    res = client.auth.set_session(st.session_state.access_token, st.session_state.refresh_token)
                    if res and res.session:
                        st.session_state.access_token = res.session.access_token
                        st.session_state.refresh_token = res.session.refresh_token
                        client.postgrest.auth(res.session.access_token)
            except Exception:
                pass
    return client

def sanitizar_para_supabase(obj):
    """Convierte tipos de NumPy/Pandas y limpia NaN/Inf para que PostgreSQL JSONB nunca rechace el guardado."""
    if isinstance(obj, dict):
        return {str(k): sanitizar_para_supabase(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [sanitizar_para_supabase(x) for x in obj]
    elif isinstance(obj, (np.integer,)):
        return int(obj)
    elif isinstance(obj, (np.floating, float)):
        if np.isnan(obj) or np.isinf(obj):
            return 0.0
        return float(obj)
    elif isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    elif obj is None:
        return None
    try:
        if pd.isna(obj):
            return None
    except Exception:
        pass
    return obj

def limpiar_nombre_archivo(texto):
    texto_limpio = ''.join(c for c in unicodedata.normalize('NFD', texto) if unicodedata.category(c) != 'Mn')
    return texto_limpio.replace(' ', '_').lower()


def extraer_ruta_loadlab_media(valor):
    """Extrae la ruta interna del bucket `loadlab_media` desde `loadlab_media:<ruta>` o una URL de Storage."""
    if not valor:
        return None
    s = str(valor).strip()
    if s.startswith(MEDIA_PREFIX):
        raw = s[len(MEDIA_PREFIX):].split("?", 1)[0].split("#", 1)[0].lstrip("/")
        return unquote(raw) or None
    m = _STORAGE_URL_RE.search(s)
    if m:
        raw = m.group(1).lstrip("/")
        return unquote(raw) or None
    return None


def invalidar_cache_media(ruta_interna=None):
    """Limpia URLs firmadas cacheadas en sesión (todas o las de una ruta concreta)."""
    cache = st.session_state.get("_media_signed_url_cache")
    if not isinstance(cache, dict):
        return
    if ruta_interna is None:
        cache.clear()
        return
    ruta_norm = str(ruta_interna).lstrip("/")
    for k in [k for k in cache.keys() if isinstance(k, tuple) and len(k) == 2 and k[1] == ruta_norm]:
        cache.pop(k, None)


def resolver_url_media(valor, expires_in=3600):
    """Resuelve rutas privadas de `loadlab_media` a URLs firmadas temporales con caché y fallback automático."""
    if not valor:
        return ""
    val_str = str(valor).strip()
    ruta_interna = extraer_ruta_loadlab_media(val_str)
    if ruta_interna:
        cache = st.session_state.setdefault("_media_signed_url_cache", {})
        uid_key = st.session_state.get("usuario_id") or "anon"
        cache_key = (uid_key, ruta_interna)
        cached = cache.get(cache_key)
        if isinstance(cached, dict) and cached.get("url") and time.time() < cached.get("exp", 0) - 120:
            return cached["url"]
        try:
            client = asegurar_sesion_supabase()
            res = client.storage.from_(MEDIA_BUCKET).create_signed_url(ruta_interna, int(expires_in))
            signed = (
                res.get("signedURL") or res.get("signedUrl")
                if isinstance(res, dict)
                else (getattr(res, "signedURL", None) or getattr(res, "signedUrl", None))
            )
            if signed:
                signed_str = str(signed)
                if signed_str.startswith("/"):
                    base_url = st.secrets["SUPABASE_URL"].rstrip("/")
                    if signed_str.startswith("/storage/v1/"):
                        signed_str = f"{base_url}{signed_str}"
                    else:
                        signed_str = f"{base_url}/storage/v1{signed_str}"
                cache[cache_key] = {"url": signed_str, "exp": time.time() + int(expires_in)}
                return signed_str
        except Exception:
            pass
        if val_str.startswith(("http://", "https://")):
            return val_str
        try:
            pub_url = asegurar_sesion_supabase().storage.from_(MEDIA_BUCKET).get_public_url(ruta_interna)
            return str(pub_url) if pub_url else ""
        except Exception:
            return ""
    if val_str.startswith(("http://", "https://", "data:image")):
        return val_str
    return f"data:image/jpeg;base64,{val_str}"

def _fetch_all_tabla(tabla, equipo_id):
    """Descarga todas las filas ordenadas cronológicamente por ID sin el límite de 1.000 filas de Supabase."""
    client = get_supabase_client()
    rows = []
    offset = 0
    step = 1000
    while True:
        try:
            res = client.table(tabla).select("*").eq("equipo_id", equipo_id).order("id", desc=False).range(offset, offset + step - 1).execute()
        except Exception:
            res = client.table(tabla).select("*").eq("equipo_id", equipo_id).range(offset, offset + step - 1).execute()
        batch = res.data if res and res.data else []
        rows.extend(batch)
        if len(batch) < step:
            break
        offset += step
    return rows

def fetch_datos_equipo_supabase(equipo_id):
    client = asegurar_sesion_supabase()
    res_eq = client.table("equipos").select("*").eq("id", equipo_id).execute()
    plan_data = _fetch_all_tabla("plantilla", equipo_id)
    ses_data = _fetch_all_tabla("sesiones", equipo_id)
    les_data = _fetch_all_tabla("lesiones_historial", equipo_id)
    ant_data = _fetch_all_tabla("antropometria_historial", equipo_id)
    res_cfg = client.table("configuracion_equipo").select("*").eq("equipo_id", equipo_id).execute()
    return res_eq.data, plan_data, ses_data, les_data, ant_data, res_cfg.data

def _uid_sesion(s):
    """Clave única compatible con sesiones históricas y dobles sesiones en un mismo día."""
    fecha = str(s.get("fecha") or "").strip()
    tipo = str(s.get("tipo") or "").strip()
    desc = str(s.get("descripcion") or "").strip()
    rival = str(s.get("rival") or "").strip()
    comp = str(s.get("competicion") or "").strip()
    return f"{fecha}_{tipo}_{desc}_{rival}_{comp}"


def _score_completitud_sesion(s):
    """Calcula la riqueza de datos de una sesión para no perder nunca informes, stats ni disponibilidad."""
    score = 0
    if s.get("informe_generado") and s.get("datos_informe"):
        score += 100 + len(s.get("datos_informe", []))
    if s.get("estadisticas_partido") and len(s.get("estadisticas_partido", {})) > 0:
        score += 50 + len(s.get("estadisticas_partido", {}))
    if s.get("disponibilidad") and len(s.get("disponibilidad", {})) > 0:
        score += 20
    if s.get("goles_favor") is not None or s.get("goles_contra") is not None:
        score += 10
    if s.get("clima"):
        score += 5
    return score

def _hash_payload(payload_clean):
    """Hash determinista de un payload sanitizado para detectar cambios reales antes de guardar."""
    return json.dumps(payload_clean, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def _payload_plantilla(eq_id, p):
    return sanitizar_para_supabase({
        "equipo_id": eq_id,
        "jugador": p.get("JUGADOR", p.get("jugador")),
        "pos": p.get("POS", p.get("pos")),
        "pos_1": p.get("pos_1"),
        "pos_2": p.get("pos_2"),
        "edad": p.get("edad"),
        "dorsal": p.get("dorsal"),
        "altura": p.get("altura"),
        "lateralidad": p.get("lateralidad"),
        "foto_url": p.get("foto", p.get("foto_url")),
    })


def _payload_sesion(eq_id, s):
    return sanitizar_para_supabase({
        "equipo_id": eq_id,
        "fecha": s.get("fecha"),
        "tipo": s.get("tipo"),
        "descripcion": s.get("descripcion"),
        "competicion": s.get("competicion"),
        "rival": s.get("rival"),
        "condicion": s.get("condicion"),
        "ciudad_manual": s.get("ciudad_manual"),
        "goles_favor": s.get("goles_favor"),
        "goles_contra": s.get("goles_contra"),
        "clima": s.get("clima") or {},
        "disponibilidad": s.get("disponibilidad") or {},
        "estadisticas_partido": s.get("estadisticas_partido") or {},
        "estadisticas_invitados": s.get("estadisticas_invitados") or [],
        "informe_generado": bool(s.get("informe_generado", False)),
        "datos_informe": s.get("datos_informe") or [],
    })


def _payload_lesion(eq_id, l):
    return sanitizar_para_supabase({
        "equipo_id": eq_id,
        "fecha_registro": l.get("fecha_registro"),
        "id_sesion": l.get("id_sesion"),
        "tipo_sesion": l.get("tipo_sesion"),
        "jugador": l.get("jugador"),
        "tipo": l.get("tipo"),
        "zona": l.get("zona"),
        "lado": l.get("lado"),
        "lateralidad": l.get("lateralidad"),
        "contacto": l.get("contacto"),
        "cesped": l.get("cesped"),
        "recidiva": l.get("recidiva"),
        "estado": l.get("estado"),
        "dias_baja": l.get("dias_baja"),
        "comentarios": l.get("comentarios"),
    })


def _payload_antropometria(eq_id, a):
    datos_limpios = {k: v for k, v in (a or {}).items() if k != "_db_id"}
    return sanitizar_para_supabase({
        "equipo_id": eq_id,
        "fecha": datos_limpios.get("fecha"),
        "jugador": datos_limpios.get("jugador"),
        "datos": datos_limpios,
    })


def _uid_registro(tabla, payload_clean):
    if tabla == "sesiones":
        return _uid_sesion(payload_clean)
    if tabla == "plantilla":
        return limpiar_nombre(payload_clean.get("jugador", ""))
    if tabla == "lesiones_historial":
        return (
            f"{payload_clean.get('id_sesion', '')}_"
            f"{limpiar_nombre(payload_clean.get('jugador', ''))}_"
            f"{str(payload_clean.get('tipo') or '').strip()}"
        )
    if tabla == "antropometria_historial":
        return f"{str(payload_clean.get('fecha') or '')[:10]}_{limpiar_nombre(payload_clean.get('jugador', ''))}"
    return _hash_payload(payload_clean)


def _construir_payload_cfg(eq_id, incluir_extras=True):
    payload_base = {
        "equipo_id": eq_id,
        "ubicacion_local": st.session_state.get("ubicacion_local", "Santiago de Compostela"),
        "color_sidebar": st.session_state.get("color_sidebar", "#f1f5f9"),
        "rivales_guardados": st.session_state.get("rivales_guardados", {}),
        "config_mapeo": st.session_state.get("config_mapeo", {}),
        "val_inicial": st.session_state.get("val_inicial", []),
        "val_rom": st.session_state.get("val_rom", []),
        "val_1rm": st.session_state.get("val_1rm", []),
    }
    payload = dict(payload_base)
    if incluir_extras:
        cols_cfg = st.session_state.get("_cfg_columnas_disponibles")
        for col_extra in ("lapreferente_comp_id", "lapreferente_copa_id"):
            if col_extra in st.session_state and (cols_cfg is None or col_extra in cols_cfg):
                payload[col_extra] = st.session_state.get(col_extra)
    return sanitizar_para_supabase(payload), sanitizar_para_supabase(payload_base)


def cargar_datos_equipo(equipo_id):
    try:
        eq_data, plan_data, ses_data, les_data, ant_data, cfg_data = fetch_datos_equipo_supabase(equipo_id)
        if eq_data:
            eq = eq_data[0]
            st.session_state.equipo_creado = True
            st.session_state.equipo_id = equipo_id
            st.session_state.nombre_equipo = eq.get("nombre", "")
            st.session_state.categoria_equipo = eq.get("categoria", "")
            st.session_state.division_equipo = eq.get("division", "")
            st.session_state.temporada_equipo = eq.get("temporada", "")
            st.session_state.escudo_equipo = eq.get("escudo_base64", None)
            st.session_state.color_sidebar = eq.get("color_sidebar", "#f1f5f9")
            invalidar_cache_media()

            raw_hashes_plan = {}
            plantilla = []
            for p in plan_data:
                pid = p.get("id")
                if pid is not None:
                    p_raw = _payload_plantilla(equipo_id, p)
                    raw_hashes_plan[pid] = {
                        "uid": _uid_registro("plantilla", p_raw),
                        "hash": _hash_payload(p_raw),
                    }
                plantilla.append({
                    "_db_id": pid,
                    "JUGADOR": p["jugador"], "POS": p["pos"], "pos_1": p["pos_1"],
                    "pos_2": p["pos_2"], "edad": p["edad"], "dorsal": p["dorsal"],
                    "altura": p["altura"], "lateralidad": p["lateralidad"],
                    "foto": p["foto_url"]
                })
            st.session_state.plantilla = plantilla

            raw_hashes_ses = {}
            sesiones = []
            for s in ses_data:
                sid = s.get("id")
                if sid is not None:
                    s_raw = _payload_sesion(equipo_id, s)
                    raw_hashes_ses[sid] = {
                        "uid": _uid_registro("sesiones", s_raw),
                        "hash": _hash_payload(s_raw),
                    }
                sesiones.append({
                    "_db_id": sid,
                    "fecha": s["fecha"], "tipo": s["tipo"], "descripcion": s["descripcion"],
                    "competicion": s["competicion"], "rival": s["rival"], "condicion": s["condicion"],
                    "ciudad_manual": s["ciudad_manual"], "goles_favor": s["goles_favor"],
                    "goles_contra": s["goles_contra"], "clima": s["clima"],
                    "disponibilidad": s["disponibilidad"] or {}, "estadisticas_partido": s["estadisticas_partido"] or {},
                    "estadisticas_invitados": s["estadisticas_invitados"] or [], "informe_generado": bool(s["informe_generado"]),
                    "datos_informe": s["datos_informe"] or []
                })
            st.session_state.sesiones = sesiones

            raw_hashes_les = {}
            lesiones = []
            for l in les_data:
                lid = l.get("id")
                if lid is not None:
                    l_raw = _payload_lesion(equipo_id, l)
                    raw_hashes_les[lid] = {
                        "uid": _uid_registro("lesiones_historial", l_raw),
                        "hash": _hash_payload(l_raw),
                    }
                les_item = dict(l)
                les_item["_db_id"] = lid
                lesiones.append(les_item)
            st.session_state.lesiones = lesiones

            raw_hashes_ant = {}
            antropometria = []
            for a in ant_data:
                if isinstance(a.get("datos"), dict):
                    aid = a.get("id")
                    ant_item = dict(a["datos"])
                    if aid is not None:
                        a_raw = _payload_antropometria(equipo_id, ant_item)
                        raw_hashes_ant[aid] = {
                            "uid": _uid_registro("antropometria_historial", a_raw),
                            "hash": _hash_payload(a_raw),
                        }
                    ant_item["_db_id"] = aid
                    antropometria.append(ant_item)
            st.session_state.antropometria = antropometria

            # --- DEDUPLICACIÓN INTELIGENTE CON FUSIÓN DE CAMPOS ---
            mapa_ses = {}
            for s in st.session_state.sesiones:
                uid = _uid_sesion(s)
                if uid not in mapa_ses:
                    mapa_ses[uid] = s
                else:
                    prev = mapa_ses[uid]
                    # Fusionar campos valiosos si una copia tiene stats y la otra tiene informe GPS
                    merged = s.copy() if _score_completitud_sesion(s) >= _score_completitud_sesion(prev) else prev.copy()
                    if not (merged.get("informe_generado") and merged.get("datos_informe")) and (prev.get("informe_generado") and prev.get("datos_informe")):
                        merged["informe_generado"] = True
                        merged["datos_informe"] = prev["datos_informe"]
                    if not merged.get("estadisticas_partido") and prev.get("estadisticas_partido"):
                        merged["estadisticas_partido"] = prev["estadisticas_partido"]
                        if merged.get("goles_favor") is None: merged["goles_favor"] = prev.get("goles_favor")
                        if merged.get("goles_contra") is None: merged["goles_contra"] = prev.get("goles_contra")
                    if not merged.get("disponibilidad") and prev.get("disponibilidad"):
                        merged["disponibilidad"] = prev["disponibilidad"]
                    if not merged.get("estadisticas_invitados") and prev.get("estadisticas_invitados"):
                        merged["estadisticas_invitados"] = prev["estadisticas_invitados"]
                    mapa_ses[uid] = merged
            st.session_state.sesiones = list(mapa_ses.values())

            mapa_plan = {}
            for p in st.session_state.plantilla:
                mapa_plan[p["JUGADOR"]] = p
            st.session_state.plantilla = list(mapa_plan.values())

            mapa_les = {}
            for l in st.session_state.lesiones:
                uid_les = f"{l.get('id_sesion','')}_{l.get('jugador','')}_{l.get('tipo','')}"
                mapa_les[uid_les] = l
            st.session_state.lesiones = list(mapa_les.values())

            mapa_ant = {}
            for a in st.session_state.antropometria:
                uid_ant = f"{a.get('fecha','')}_{a.get('jugador','')}"
                mapa_ant[uid_ant] = a
            st.session_state.antropometria = list(mapa_ant.values())

            cfg = cfg_data[0] if cfg_data else {}
            if cfg:
                st.session_state["_cfg_columnas_disponibles"] = set(cfg.keys())
                st.session_state["_cfg_row_id"] = cfg.get("id")
                st.session_state["_cfg_exists"] = True
            else:
                st.session_state.pop("_cfg_columnas_disponibles", None)
                st.session_state["_cfg_row_id"] = None
                st.session_state["_cfg_exists"] = False
            st.session_state.val_inicial = cfg.get("val_inicial", [])
            st.session_state.val_rom = cfg.get("val_rom", [])
            st.session_state.val_1rm = cfg.get("val_1rm", [])
            st.session_state.ubicacion_local = cfg.get("ubicacion_local", "Santiago de Compostela")
            st.session_state.rivales_guardados = cfg.get("rivales_guardados", {})
            if cfg.get("lapreferente_comp_id"):
                st.session_state.lapreferente_comp_id = cfg.get("lapreferente_comp_id")
            else:
                st.session_state.pop("lapreferente_comp_id", None)
            if cfg.get("lapreferente_copa_id"):
                st.session_state.lapreferente_copa_id = cfg.get("lapreferente_copa_id")
            else:
                st.session_state.pop("lapreferente_copa_id", None)

            st.session_state.config_mapeo = cfg.get("config_mapeo", {})
            if not st.session_state.config_mapeo:
                st.session_state.config_mapeo = get_default_config_mapeo()

            payload_cfg_ini, _ = _construir_payload_cfg(equipo_id, incluir_extras=True)
            st.session_state["_db_snapshots_equipo_id"] = equipo_id
            st.session_state["_db_snapshots"] = {
                "plantilla": {
                    p["_db_id"]: raw_hashes_plan[p["_db_id"]]
                    for p in st.session_state.plantilla
                    if p.get("_db_id") in raw_hashes_plan
                },
                "sesiones": {
                    s["_db_id"]: raw_hashes_ses[s["_db_id"]]
                    for s in st.session_state.sesiones
                    if s.get("_db_id") in raw_hashes_ses
                },
                "lesiones_historial": {
                    l["_db_id"]: raw_hashes_les[l["_db_id"]]
                    for l in st.session_state.lesiones
                    if l.get("_db_id") in raw_hashes_les
                },
                "antropometria_historial": {
                    a["_db_id"]: raw_hashes_ant[a["_db_id"]]
                    for a in st.session_state.antropometria
                    if a.get("_db_id") in raw_hashes_ant
                },
                "configuracion_equipo": _hash_payload(payload_cfg_ini) if cfg_data else None,
            }

            st.session_state.datos_cargados = True
            reconstruir_dataframes_globales()
            return True
    except Exception as e:
        st.error(f"Error al cargar desde Supabase: {e}")
    return False

def guardar_datos(modulo="todo", reconstruir=True):
    if "equipo_id" not in st.session_state: return False
    eq_id = st.session_state.equipo_id
    client = asegurar_sesion_supabase()

    if st.session_state.get("_db_snapshots_equipo_id") != eq_id:
        st.session_state["_db_snapshots_equipo_id"] = eq_id
        st.session_state["_db_snapshots"] = {}
    snapshots_all = st.session_state.setdefault("_db_snapshots", {})

    def _sync_diferencial(tabla, registros_mem, builder_fn):
        """Sincroniza solo cambios reales (UPDATE / INSERT / DELETE por ID) sin borrar la tabla."""
        snapshot = snapshots_all.setdefault(tabla, {})
        matched_ids = set()
        emparejados = []
        pendientes = []

        for item in (registros_mem or []):
            payload_clean = builder_fn(eq_id, item)
            uid = _uid_registro(tabla, payload_clean)
            p_hash = _hash_payload(payload_clean)
            mem_id = item.get("_db_id")
            if mem_id is None and tabla == "lesiones_historial":
                mem_id = item.get("id")
            if mem_id is not None and mem_id in snapshot and mem_id not in matched_ids:
                matched_ids.add(mem_id)
                emparejados.append((mem_id, item, payload_clean, uid, p_hash))
            else:
                pendientes.append((item, payload_clean, uid, p_hash))

        # Segunda pasada: empareja por clave lógica si una página reconstruyó los dicts sin `_db_id`
        uid_a_id_libre = {}
        for db_id, snap_info in snapshot.items():
            if db_id not in matched_ids:
                uid_snap = snap_info.get("uid")
                if uid_snap and uid_snap not in uid_a_id_libre:
                    uid_a_id_libre[uid_snap] = db_id

        nuevos_por_uid = {}
        for item, payload_clean, uid, p_hash in pendientes:
            db_id_rec = uid_a_id_libre.pop(uid, None)
            if db_id_rec is not None:
                matched_ids.add(db_id_rec)
                item["_db_id"] = db_id_rec
                if tabla == "lesiones_historial":
                    item["id"] = db_id_rec
                emparejados.append((db_id_rec, item, payload_clean, uid, p_hash))
            else:
                nuevos_por_uid[uid] = (item, payload_clean, uid, p_hash)

        to_update = [
            (db_id, payload_clean, uid, p_hash)
            for db_id, _, payload_clean, uid, p_hash in emparejados
            if p_hash != snapshot[db_id]["hash"]
        ]
        to_insert = list(nuevos_por_uid.values())
        to_delete = [db_id for db_id in list(snapshot.keys()) if db_id not in matched_ids]

        # 1. UPDATE únicamente registros modificados
        for db_id, payload_clean, uid, p_hash in to_update:
            client.table(tabla).update(payload_clean).eq("id", db_id).eq("equipo_id", eq_id).execute()
            snapshot[db_id] = {"uid": uid, "hash": p_hash}

        # 2. INSERT únicamente registros nuevos
        batch_size = 20 if tabla == "sesiones" else 50
        for i in range(0, len(to_insert), batch_size):
            lote = to_insert[i:i + batch_size]
            payloads = [entry[1] for entry in lote]
            res_ins = client.table(tabla).insert(payloads).execute()
            inserted_rows = res_ins.data if res_ins and res_ins.data else []
            if len(inserted_rows) == len(lote):
                for (item_mem, _, uid, p_hash), row_ins in zip(lote, inserted_rows):
                    new_id = row_ins.get("id")
                    if new_id is not None:
                        item_mem["_db_id"] = new_id
                        if tabla == "lesiones_historial":
                            item_mem["id"] = new_id
                        snapshot[new_id] = {"uid": uid, "hash": p_hash}
            elif inserted_rows:
                by_uid = {}
                for row_ins in inserted_rows:
                    r_payload = builder_fn(eq_id, row_ins) if tabla != "antropometria_historial" else sanitizar_para_supabase({
                        "equipo_id": eq_id,
                        "fecha": row_ins.get("fecha"),
                        "jugador": row_ins.get("jugador"),
                        "datos": row_ins.get("datos") or {},
                    })
                    by_uid[_uid_registro(tabla, r_payload)] = row_ins.get("id")
                for item_mem, _, uid, p_hash in lote:
                    new_id = by_uid.get(uid)
                    if new_id is not None:
                        item_mem["_db_id"] = new_id
                        if tabla == "lesiones_historial":
                            item_mem["id"] = new_id
                        snapshot[new_id] = {"uid": uid, "hash": p_hash}

        # 3. DELETE únicamente registros eliminados explícitamente en esta sesión
        if to_delete:
            for i in range(0, len(to_delete), 100):
                lote_del = to_delete[i:i + 100]
                client.table(tabla).delete().in_("id", lote_del).eq("equipo_id", eq_id).execute()
                for del_id in lote_del:
                    snapshot.pop(del_id, None)

    def _guardar_cfg_payload(payload_dict):
        cfg_row_id = st.session_state.get("_cfg_row_id")
        if cfg_row_id is not None:
            client.table("configuracion_equipo").update(payload_dict).eq("id", cfg_row_id).eq("equipo_id", eq_id).execute()
            return
        if st.session_state.get("_cfg_exists"):
            client.table("configuracion_equipo").update(payload_dict).eq("equipo_id", eq_id).execute()
            return
        res_exist = client.table("configuracion_equipo").select("*").eq("equipo_id", eq_id).limit(1).execute()
        if res_exist and res_exist.data:
            row_id = res_exist.data[0].get("id")
            st.session_state["_cfg_row_id"] = row_id
            st.session_state["_cfg_exists"] = True
            st.session_state["_cfg_columnas_disponibles"] = set(res_exist.data[0].keys())
            q = client.table("configuracion_equipo").update(payload_dict)
            if row_id is not None:
                q.eq("id", row_id).eq("equipo_id", eq_id).execute()
            else:
                q.eq("equipo_id", eq_id).execute()
        else:
            res_ins = client.table("configuracion_equipo").insert(payload_dict).execute()
            st.session_state["_cfg_exists"] = True
            if res_ins and res_ins.data:
                st.session_state["_cfg_row_id"] = res_ins.data[0].get("id")

    try:
        # 1. GUARDAR EQUIPO Y CONFIGURACIÓN
        if modulo in ["todo", "equipo", "configuracion"]:
            escudo_actual = st.session_state.get("escudo_equipo")
            if escudo_actual and not str(escudo_actual).startswith(("http", MEDIA_PREFIX)) and len(str(escudo_actual)) > 1000:
                try:
                    b64_clean = escudo_actual.split(",")[1] if str(escudo_actual).startswith("data:image") else str(escudo_actual)
                    img_bytes = base64.b64decode(b64_clean)
                    nombre_arch = f"{eq_id}/escudo_club.jpg"
                    client.storage.from_(MEDIA_BUCKET).upload(nombre_arch, img_bytes, file_options={"content-type": "image/jpeg", "upsert": "true"})
                    escudo_actual = f"{MEDIA_PREFIX}{nombre_arch}"
                    st.session_state.escudo_equipo = escudo_actual
                    invalidar_cache_media(nombre_arch)
                except Exception as e:
                    print(f"Error subiendo escudo: {e}")

            client.table("equipos").update({
                "nombre": st.session_state.nombre_equipo, "categoria": st.session_state.categoria_equipo,
                "division": st.session_state.division_equipo, "temporada": st.session_state.temporada_equipo,
                "escudo_base64": escudo_actual
            }).eq("id", eq_id).execute()

            if st.session_state.get("_cfg_columnas_disponibles") is None:
                try:
                    res_cols = client.table("configuracion_equipo").select("*").eq("equipo_id", eq_id).limit(1).execute()
                    if res_cols and res_cols.data:
                        st.session_state["_cfg_columnas_disponibles"] = set(res_cols.data[0].keys())
                        st.session_state["_cfg_row_id"] = res_cols.data[0].get("id")
                        st.session_state["_cfg_exists"] = True
                except Exception:
                    pass

            payload_cfg, payload_cfg_base = _construir_payload_cfg(eq_id, incluir_extras=True)
            cfg_hash_actual = _hash_payload(payload_cfg)
            if not (st.session_state.get("_cfg_exists") and snapshots_all.get("configuracion_equipo") == cfg_hash_actual):
                try:
                    _guardar_cfg_payload(payload_cfg)
                    snapshots_all["configuracion_equipo"] = cfg_hash_actual
                except Exception as cfg_err:
                    err_msg = str(cfg_err).lower()
                    if payload_cfg != payload_cfg_base and any(k in err_msg for k in ("lapreferente_comp_id", "lapreferente_copa_id", "pgrst204", "column")):
                        _guardar_cfg_payload(payload_cfg_base)
                        snapshots_all["configuracion_equipo"] = _hash_payload(payload_cfg_base)
                    else:
                        raise cfg_err

        # 2. GUARDAR PLANTILLA
        if modulo in ["todo", "plantilla"]:
            for p in st.session_state.plantilla:
                foto_url = p.get("foto")
                if foto_url and not str(foto_url).startswith(("http", MEDIA_PREFIX)) and len(str(foto_url)) > 1000:
                    try:
                        b64_clean = foto_url.split(",")[1] if str(foto_url).startswith("data:image") else str(foto_url)
                        img_bytes = base64.b64decode(b64_clean)
                        nombre_arch = f"{eq_id}/jugadores/{limpiar_nombre_archivo(p['JUGADOR'])}.jpg"
                        client.storage.from_(MEDIA_BUCKET).upload(nombre_arch, img_bytes, file_options={"content-type": "image/jpeg", "upsert": "true"})
                        foto_url = f"{MEDIA_PREFIX}{nombre_arch}"
                        p["foto"] = foto_url
                        invalidar_cache_media(nombre_arch)
                    except Exception as e:
                        print(f"Error subiendo foto al guardar: {e}")

            _sync_diferencial("plantilla", st.session_state.plantilla, _payload_plantilla)

        # 3. GUARDAR SESIONES
        if modulo in ["todo", "sesiones"]:
            _sync_diferencial("sesiones", st.session_state.sesiones, _payload_sesion)

        # 4. GUARDAR LESIONES
        if modulo in ["todo", "lesiones"]:
            _sync_diferencial("lesiones_historial", st.session_state.lesiones, _payload_lesion)

        # 5. GUARDAR ANTROPOMETRÍA
        if modulo in ["todo", "antropometria"]:
            _sync_diferencial("antropometria_historial", st.session_state.antropometria, _payload_antropometria)

        if reconstruir:
            reconstruir_dataframes_globales()
        return True

    except Exception as e:
        st.error(
            f"🚨 Error de conexión o guardado en Supabase ({modulo}). "
            f"Tus datos ya guardados en la nube se mantienen intactos; revisa tu conexión e inténtalo de nuevo. Detalle: {e}"
        )
        st.stop()
        return False

def reconstruir_dataframes_globales():
    """Construye todos los DataFrames pesados una sola vez en la RAM listos para usar"""

    # 1. DATAFRAME DE PLANTILLA
    if "plantilla" in st.session_state and st.session_state.plantilla:
        st.session_state.df_plantilla = pd.DataFrame(
            [{k: v for k, v in p.items() if k != "_db_id"} for p in st.session_state.plantilla]
        )
    else:
        st.session_state.df_plantilla = pd.DataFrame()

    # 2. DATAFRAME DE LESIONES
    if "lesiones" in st.session_state and st.session_state.lesiones:
        st.session_state.df_lesiones = pd.DataFrame(
            [{k: v for k, v in l.items() if k != "_db_id"} for l in st.session_state.lesiones]
        )
    else:
        st.session_state.df_lesiones = pd.DataFrame()

    # 3. DATAFRAME DE ANTROPOMETRÍA
    if "antropometria" in st.session_state and st.session_state.antropometria:
        st.session_state.df_antropometria = pd.DataFrame(
            [{k: v for k, v in a.items() if k != "_db_id"} for a in st.session_state.antropometria]
        )
    else:
        st.session_state.df_antropometria = pd.DataFrame()

    # 4. DATAFRAME DE SESIONES (Ligero, solo el calendario)
    if "sesiones" in st.session_state and st.session_state.sesiones:
        sesiones_ligero = []
        for s in st.session_state.sesiones:
            # Copiamos la sesión pero omitimos la lista pesada de 'datos_informe' y '_db_id'
            ses_copy = {k: v for k, v in s.items() if k not in ('datos_informe', '_db_id')}
            sesiones_ligero.append(ses_copy)
        st.session_state.df_sesiones = pd.DataFrame(sesiones_ligero)
    else:
        st.session_state.df_sesiones = pd.DataFrame()

    # 5. EL MAESTRO: GPS, Carga, Wellness y ESTADO
    datos_completos = []
    if "sesiones" in st.session_state:
        for s in st.session_state.sesiones:
            if s.get("informe_generado") and s.get("datos_informe"):
                disp_s = s.get("disponibilidad", {})
                disp_clean = {limpiar_nombre(k): v for k, v in disp_s.items()}

                for d in s["datos_informe"]:
                    row = d.copy() 
                    row["FECHA"] = s.get("fecha")
                    row["TIPO_SESION"] = s.get("tipo")
                    row["MD"] = "MD" if "Partido" in str(s.get("tipo", "")) else s.get("descripcion", "")
                    row["COMPETICION"] = s.get("competicion", "")
                    row["RIVAL"] = s.get("rival", "")

                    jug_key = limpiar_nombre(d["JUGADOR"])
                    estado_default = "No convocado" if "Partido" in str(s.get("tipo", "")) else "Disponible"
                    row["ESTADO"] = disp_clean.get(jug_key, estado_default)
                    
                    datos_completos.append(row)
                    
    if datos_completos:
        df_master = pd.DataFrame(datos_completos)
        
        # --- PARCHE DE COMPATIBILIDAD HISTÓRICA (+60 SESIONES ANTIGUAS) ---
        # Unifica las nomenclaturas antiguas (Excel) con las variables de cálculo EWMA
        if 'DIS AI' not in df_master.columns: df_master['DIS AI'] = np.nan
        if 'HID >21' in df_master.columns:
            hid21 = pd.to_numeric(df_master['HID >21'], errors='coerce')
            dis_ai_num = pd.to_numeric(df_master['DIS AI'], errors='coerce')
            df_master['DIS AI'] = dis_ai_num.where(dis_ai_num > 0, hid21)
        
        if 'ACC' not in df_master.columns: df_master['ACC'] = np.nan
        if 'ACC >3' in df_master.columns:
            acc3 = pd.to_numeric(df_master['ACC >3'], errors='coerce')
            acc_num = pd.to_numeric(df_master['ACC'], errors='coerce')
            df_master['ACC'] = acc_num.where(acc_num > 0, acc3)

        if 'DCC' not in df_master.columns: df_master['DCC'] = np.nan
        if 'DCC >3' in df_master.columns:
            dcc3 = pd.to_numeric(df_master['DCC >3'], errors='coerce')
            dcc_num = pd.to_numeric(df_master['DCC'], errors='coerce')
            df_master['DCC'] = dcc_num.where(dcc_num > 0, dcc3)
        
        # Blindaje matemático: forzar conversión a float para evitar que strings o columnas int64 rompan el EWMA en pandas 3+
        cols_numericas = [
            'CARGA', 'DIS AI', 'ACC', 'DCC', 'DIS', 'MIN', 'MIN_GPS', 'RPE',
            'TQR', 'WELLNESS', 'W_Fatiga', 'W_Sueño', 'W_Dolor', 'W_Estres', 'W_Humor',
            'VMAX', 'Nº SPR', 'HID >21', 'HID >24', 'SPR >24', 'SPR >27',
            'ACC >2', 'ACC >3', 'ACC >4', 'DCC >2', 'DCC >3', 'DCC >4',
            'V_Med', 'V_Max', 'ACC_Max',
            'COMP_MIN', 'COMP_DIS', 'COMP_DIS_AI', 'COMP_SPR', 'COMP_ACC', 'COMP_DCC',
            'Z1', 'Z2', 'Z3', 'Z4', 'Z5', 'Z6', 'R_24_27', 'R_27_30', 'R_30_45'
        ]
        for c in cols_numericas:
            if c in df_master.columns:
                df_master[c] = pd.to_numeric(df_master[c], errors='coerce').fillna(0.0).astype(float)
        # ------------------------------------------------------------------
        
        # --- MOTOR ÚNICO VECTORIZADO DE EWMA (CARGA, HSR, ACC, DCC, SPRINT) ---
        df_master['FECHA_DT'] = pd.to_datetime(df_master['FECHA'])
        df_master, ewma_cache = construir_motor_ewma(df_master, fecha_hasta=str(date.today()))
        df_master.drop(columns=['FECHA_DT'], inplace=True, errors='ignore')
        st.session_state.ewma_diario_cache = ewma_cache
        st.session_state.df_master_informes = df_master
    else:
        st.session_state.ewma_diario_cache = {}
        st.session_state.df_master_informes = pd.DataFrame()
    st.session_state["_data_version"] = int(st.session_state.get("_data_version", 0)) + 1
