"""Cancionero Caná v0.5.1 — Popurrís (estado local y persistencia opcional en Notion).

El motor musical y el Auto Scroll se reutilizan sin modificarlos.
La persistencia compartida en Notion se activará cuando exista otra base con
permisos apropiados y control de acceso para guardar repertorios.
"""
import html
import json
import uuid

from musica import CSS, FLATS, PREFERRED, SHARPS, pitch_class, render_song
from cana_interactions import render_autoscroll_song
from cana_deeplinks import notion_id, set_route, matching_saved_popurri

MAX_SONGS = 30
KEYS = SHARPS + [note + "m" for note in SHARPS]


def semitone_difference(original: str, target: str) -> int:
    """Devuelve el desplazamiento cromático mínimo (hasta 6 semitonos)."""
    diff = (pitch_class(target.removesuffix("m")) - pitch_class(original)) % 12
    return diff - 12 if diff > 6 else diff


def effective_steps(item: dict, page: dict, mode: str, common: str, root_key) -> int:
    root, original = root_key(page)
    if mode == "Originales":
        return 0
    if mode == "Unificar tono" and root:
        if original.endswith("m") == common.endswith("m"):
            return semitone_difference(root, common)
        return 0  # No convierte automáticamente una canción mayor en menor.
    return int(item.get("steps", 0))


def target_name(page: dict, steps: int, root_key, notation: str) -> str:
    root, original = root_key(page)
    if not root:
        return "Sin nota original"
    names = {"sostenidos": SHARPS, "bemoles": FLATS, "auto": PREFERRED}[notation]
    label = names[(pitch_class(root) + steps) % 12]
    return label + ("m" if original.endswith("m") else "")


def show_popurri(st, songs, api, root_key, content_from_notion,
                 show_chords, font_size, notation_code, prevent_overlap, font_code):
    """Presenta constructor, transposición individual y visor concatenado."""
    song_by_id = {s["id"]: s for s in songs}
    state = st.session_state
    state.setdefault("cana_pop_items", [])
    state.setdefault("cana_pop_mode", "Originales")
    state.setdefault("cana_pop_target", "Bm")
    state.setdefault("cana_pop_title", "Popurrí de alabanzas")
    state.setdefault("cana_pop_revision", 0)

    def restore_saved_row(row):
        """Restaura una copia guardada sin cambiar los datos originales de Notion."""
        data = row["data"]
        state["cana_pop_items"] = [
            {"song_id": item["song_id"], "steps": int(item["steps"]),
             "uid": uuid.uuid4().hex}
            for item in data["songs"]
        ]
        state["cana_pop_mode"] = "Personalizado"
        state["cana_pop_title"] = data["name"]
        state["cana_pop_target"] = (
            data["target"] if data["target"] in KEYS else "Bm")
        state["cana_pop_selected_notion"] = row["id"]
        set_route(st.query_params, "popurri", row["id"])

    # Restaurar antes de instanciar los widgets (nombre, modo, tonalidad).
    # Streamlit no permite asignar st.session_state de un widget ya creado.
    pending = state.pop("cana_restore_popurri_id", None)
    if pending:
        from popurri_notion import (
            configured as notion_ready, list_saved as notion_list,
            PopurriNotionError,
        )
        if notion_ready(st):
            try:
                rows = notion_list(st, set(song_by_id))
                state["cana_pop_notion_rows"] = rows
                state["cana_pop_notion_load_attempted"] = True
                state["cana_pop_notion_error"] = ""
                match = next(
                    (row for row in rows if notion_id(row["id"]) == pending),
                    None,
                )
                if match:
                    restore_saved_row(match)
                    state["cana_pop_restore_notice"] = "success"
                else:
                    state["cana_pop_restore_notice"] = "missing"
                    set_route(st.query_params)
            except (PopurriNotionError, ValueError):
                state["cana_pop_restore_notice"] = "error"
                state["cana_pop_notion_error"] = (
                    "No fue posible restaurar el repertorio desde Notion. "
                    "Inténtalo con Actualizar lista de popurrís."
                )
        else:
            state["cana_pop_restore_notice"] = "error"
            set_route(st.query_params)

    # Nunca mantengas referencias a cantos borrados de Notion.
    state["cana_pop_items"] = [
        s for s in state["cana_pop_items"] if s.get("song_id") in song_by_id
    ]

    def add_song():
        song_id = state.get("cana_pop_new_song")
        if song_id in song_by_id and len(state["cana_pop_items"]) < MAX_SONGS:
            state["cana_pop_items"].append({
                "song_id": song_id, "steps": 0, "uid": uuid.uuid4().hex
            })
            state["cana_pop_revision"] += 1

    def move(uid: str, direction: int):
        items = state["cana_pop_items"]
        i = next((n for n, x in enumerate(items) if x["uid"] == uid), -1)
        j = i + direction
        if 0 <= i < len(items) and 0 <= j < len(items):
            items[i], items[j] = items[j], items[i]

    def remove(uid: str):
        state["cana_pop_items"] = [
            x for x in state["cana_pop_items"] if x["uid"] != uid
        ]

    def manual_shift(uid: str, change: int):
        items = state["cana_pop_items"]
        mode = state["cana_pop_mode"]
        target = state["cana_pop_target"]
        # Conservamos exactamente el tono que actualmente muestra cada canto.
        for item in items:
            item["steps"] = effective_steps(
                item, song_by_id[item["song_id"]], mode, target, root_key
            )
        state["cana_pop_mode"] = "Personalizado"
        for item in items:
            if item["uid"] == uid:
                item["steps"] += change
                break

    st.markdown('<div class="cana-song-title">Modo Popurrí · v0.5.1</div>',
                unsafe_allow_html=True)
    st.caption("Crea un repertorio continuo. Los cambios aquí no modifican Notion ni las canciones originales.")

    st.text_input("Nombre del popurrí", key="cana_pop_title", max_chars=100)

    # Filtrar solo el selector de nuevos cantos; no se eliminan los ya elegidos.
    categories = sorted({
        tag.get("name", "")
        for song in songs
        for field in ("Categoria", "Categoría")
        for tag in song.get("properties", {}).get(field, {}).get("multi_select", [])
        if tag.get("name")
    })

    def change_pop_category():
        # Permite volver a buscar desde cero al cambiar la categoría.
        state["cana_pop_new_song"] = None

    category = st.selectbox(
        "Filtrar canciones por categoría",
        ["Todas"] + categories, key="cana_pop_category",
        on_change=change_pop_category,
    )

    def in_category(song):
        if category == "Todas":
            return True
        return any(
            tag.get("name") == category
            for field in ("Categoria", "Categoría")
            for tag in song.get("properties", {}).get(field, {}).get("multi_select", [])
        )

    filtered_ids = [
        song_id for song_id, song in song_by_id.items()
        if in_category(song)
    ]
    picker = st.selectbox(
        "Añadir canción", options=filtered_ids,
        format_func=lambda song_id: api.song_title(song_by_id[song_id]),
        index=None, placeholder="Busca por título…", key="cana_pop_new_song",
    )
    if not filtered_ids:
        st.caption("No hay canciones publicadas en esta categoría.")
    st.button("＋ Añadir canto", on_click=add_song,
              disabled=not picker or len(state["cana_pop_items"]) >= MAX_SONGS)
    if not state["cana_pop_items"]:
        st.info("Elige un canto o carga un popurrí guardado en Notion.")

    # Streamlit ejecuta los callbacks antes de reconstruir los widgets.
    st.radio(
        "Tonalidades", ["Originales", "Unificar tono", "Personalizado"],
        key="cana_pop_mode", horizontal=True,
        help="Si modificas un canto con −1/+1, pasa automáticamente a Personalizado."
    )
    mode = state["cana_pop_mode"]
    target = st.selectbox(
        "Tonalidad común", KEYS, key="cana_pop_target",
        disabled=mode != "Unificar tono",
    )
    if mode == "Unificar tono":
        incompatible = [
            song_by_id[s["song_id"]]
            for s in state["cana_pop_items"]
            if (root_key(song_by_id[s["song_id"]])[1].endswith("m")
                != target.endswith("m"))
        ]
        if incompatible:
            st.warning(
                f"{len(incompatible)} canto(s) con modo mayor/menor distinto se "
                "mantienen en su tonalidad original. Revisa su armonía manualmente."
            )

    st.caption(f"{len(state['cana_pop_items'])} canciones · Orden de interpretación")
    st.markdown("""
    <style>
    .cana-pop-item {padding:.3rem 0 .15rem;color:#f4c58d;font-weight:750}
    .cana-pop-key {font-size:.8rem;color:#b6b4c7}
    .cana-popurri-body {padding:8px 15px 24px!important}
    .cana-popurri-body > .cana-song {
        overflow:visible!important;background:transparent!important;
        border:0!important;box-shadow:none!important;
        padding:8px 2px 18px!important;margin:0!important;
    }
    .cana-pop-header{font-weight:800;font-size:1.15em;color:#f4c58d;
        padding:20px 2px 4px;border-top:1px solid #716f94}
    .cana-pop-subtitle{color:#b4b1c4;font-size:.78em;margin-bottom:10px}
    /* Mantener cinco controles compactos en una sola fila del celular. */
    .st-key-cana_pop_builder_list [data-testid="stHorizontalBlock"]{
        flex-wrap:nowrap!important;
        gap:.25rem!important;
        align-items:center!important;
    }
    .st-key-cana_pop_builder_list [data-testid="stColumn"]{
        min-width:0!important;width:auto!important;
    }
    .st-key-cana_pop_builder_list [data-testid="stButton"] button{
        width:100%!important;
        min-height:38px!important;
        height:38px!important;
        padding:.15rem .2rem!important;
        font-size:.93rem!important;
        white-space:nowrap!important;
    }
    </style>
    """, unsafe_allow_html=True)

    with st.container(key="cana_pop_builder_list"):
        for position, item in enumerate(state["cana_pop_items"]):
            song = song_by_id[item["song_id"]]
            steps = effective_steps(item, song, mode, target, root_key)
            _root, original = root_key(song)
            now = target_name(song, steps, root_key, notation_code)
            name = api.song_title(song)
            st.markdown(
                f'<div class="cana-pop-item">{position+1}. {html.escape(name)}</div>'
                f'<div class="cana-pop-key">Original: {html.escape(original or "—")} '
                f'· Actual: {html.escape(now)} · {steps:+d} semitonos</div>',
                unsafe_allow_html=True
            )
            a,b,c,d,e = st.columns([1,1,1,1,1])
            with a:
                st.button("−1", key="pop_down_"+item["uid"],
                          on_click=manual_shift,args=(item["uid"], -1),
                          use_container_width=True)
            with b:
                st.button("+1", key="pop_up_"+item["uid"],
                          on_click=manual_shift,args=(item["uid"], 1),
                          use_container_width=True)
            with c:
                st.button("↑", key="pop_move_up_"+item["uid"],disabled=position==0,
                          on_click=move,args=(item["uid"], -1),
                          use_container_width=True)
            with d:
                st.button("↓", key="pop_move_down_"+item["uid"],
                          disabled=position==len(state["cana_pop_items"])-1,
                          on_click=move,args=(item["uid"], 1),
                          use_container_width=True)
            with e:
                st.button("✕", key="pop_remove_"+item["uid"],
                          on_click=remove,args=(item["uid"],),
                          use_container_width=True)

    # Compartir manualmente con archivo mientras configuramos la base de Notion.
    # No escribir desde una app pública con el token de lectura actual.
    saved = {
        "format": "cana-popurri-v1",
        "name": state["cana_pop_title"],
        "mode": mode,
        "target": target,
        "songs": [
            {"song_id":i["song_id"],
             "steps":effective_steps(i, song_by_id[i["song_id"]],mode,target,root_key)}
            for i in state["cana_pop_items"]
        ],
    }
    st.download_button(
        "Guardar copia del popurrí (.json)",
        json.dumps(saved, ensure_ascii=False, indent=2),
        file_name="popurri-cana.json", mime="application/json",
        help="Copia local para compartir o recuperar el popurrí.",
        disabled=not state["cana_pop_items"]
    )

    def import_saved():
        # Callback: se ejecuta antes de crear text_input y radio, por lo que
        # podemos restaurar sus estados sin StreamlitAPIException.
        uploaded = state.get("cana_pop_import")
        if uploaded is None:
            return
        try:
            data = json.loads(uploaded.getvalue().decode("utf-8"))
            if not isinstance(data, dict) or data.get("format") != "cana-popurri-v1":
                raise ValueError("Formato desconocido")
            selections = data.get("songs", [])
            if not isinstance(selections, list) or len(selections) > MAX_SONGS:
                raise ValueError("Cantidad de cantos inválida")
            valid = []
            for song in selections:
                if not isinstance(song, dict):
                    continue
                if song.get("song_id") in song_by_id:
                    valid.append({
                        "song_id": song["song_id"],
                        "steps": max(-24, min(24, int(song.get("steps", 0)))),
                        "uid": uuid.uuid4().hex,
                    })
            state["cana_pop_items"] = valid
            state["cana_pop_mode"] = "Personalizado"
            state["cana_pop_title"] = str(data.get("name", "Popurrí"))[:100]
            state["cana_pop_import_error"] = ""
        except (ValueError, TypeError, UnicodeError, KeyError, AttributeError):
            state["cana_pop_import_error"] = "No pude leer el archivo. Usa uno exportado desde Caná."

    with st.expander("Cargar popurrí desde archivo"):
        uploaded = st.file_uploader(
            "Archivo .json de Caná", type=["json"], key="cana_pop_import")
        st.button("Importar repertorio", on_click=import_saved,
                  disabled=uploaded is None)
        if state.get("cana_pop_import_error"):
            st.error(state["cana_pop_import_error"])

    # Guardado compartido en base separada; nunca se escribe en Canciones Caná.
    from popurri_notion import (
        configured as notion_ready, setting as notion_setting,
        list_saved as notion_list, create_saved as notion_save,
        PopurriNotionError,
    )
    import hmac

    with st.expander("Popurrís guardados en Notion"):
        st.caption("Los músicos pueden cargar repertorios; guardar nuevos "
                   "requiere clave de administración y permisos en una base aparte.")
        if not notion_ready(st):
            st.info("Para activar este guardado, crea la base «Popurrís Caná» "
                    "y configura su conexión en Streamlit Secrets.")
        else:
            
            def actualizar_popurris():
                try:
                    state["cana_pop_notion_rows"] = notion_list(st, set(song_by_id))
                    state["cana_pop_notion_error"] = ""
                except PopurriNotionError as err:
                    state["cana_pop_notion_error"] = str(err)

            # Carga automática al entrar por primera vez
            if not state.get("cana_pop_notion_load_attempted", False):
                state["cana_pop_notion_load_attempted"] = True
                with st.spinner("Cargando repertorios desde Notion..."):
                    actualizar_popurris()

            # Mantener la actualización manual
            if st.button("Actualizar lista de popurrís", key="cana_pop_refresh_notion"):
                with st.spinner("Actualizando repertorios..."):
                    actualizar_popurris()


            if state.get("cana_pop_notion_error"):
                st.error(state["cana_pop_notion_error"])

            rows = state.get("cana_pop_notion_rows", [])
            by_saved_id = {row["id"]: row for row in rows}

            # Información de la restauración inicial, sin volver a cargarla
            # en los siguientes reruns del usuario.
            notice = state.pop("cana_pop_restore_notice", None)
            if notice == "success":
                st.success("Popurrí recuperado automáticamente desde Notion.")
            elif notice == "missing":
                st.warning(
                    "El enlace apunta a un repertorio que no está disponible. "
                    "Puedes seleccionar otro desde la lista."
                )
            selected = st.selectbox(
                "Repertorio guardado", list(by_saved_id), index=None,
                format_func=lambda item_id: by_saved_id[item_id]["name"],
                placeholder="Selecciona un popurrí guardado…",
                key="cana_pop_selected_notion",
            )

            def load_notion_popurri():
                saved_id = state.get("cana_pop_selected_notion")
                if saved_id not in by_saved_id:
                    return
                restore_saved_row(by_saved_id[saved_id])

            st.button("Abrir repertorio", on_click=load_notion_popurri,
                      disabled=not selected)

            admin_secret = notion_setting(st, "POPURRIS_ADMIN_PASSWORD")
            if admin_secret:
                password = st.text_input("Clave para guardar (administración)",
                                         type="password",key="cana_pop_admin_password")
                if st.button("Guardar nuevo popurrí en Notion",
                             disabled=not password or not state["cana_pop_items"]):
                    if not hmac.compare_digest(password,admin_secret):
                        st.error("La clave de administración es incorrecta.")
                    else:
                        try:
                            link = notion_save(st, saved, set(song_by_id))
                            st.success("Popurrí guardado en Notion.")
                            # El nuevo repertorio ya puede restaurarse con este enlace.
                            # No escribir URLs hasta comprobar el ID creado: refrescamos
                            # la lista y buscamos el registro correspondiente.
                            if link:
                                st.link_button("Ver en Notion",link)
                            state["cana_pop_notion_rows"] = notion_list(
                                st, set(song_by_id))
                        except (PopurriNotionError, ValueError) as err:
                            st.error(str(err))
            else:
                st.caption("El guardado requiere configurar POPURRIS_ADMIN_PASSWORD.")

            # Sincronizar la URL en CADA ejecución, no solo al pulsar
            # «Abrir repertorio». De este modo se recuperan sesiones previas
            # al despliegue y se conserva la ruta tras actualizar el navegador.
            # Una edición local invalida el enlace hasta guardar de nuevo.
            if not state.get("cana_pop_notion_error"):
                linked_id = matching_saved_popurri(
                    saved, state.get("cana_pop_notion_rows", []),
                    state.get("cana_pop_selected_notion"),
                )
                if linked_id:
                    set_route(st.query_params, "popurri", linked_id)
                    st.caption("Enlace permanente activo: puedes copiar la URL "
                               "para compartir este repertorio.")
                else:
                    set_route(st.query_params)
        # Sin base configurada no podemos garantizar la recuperación por URL.
        if not notion_ready(st):
            set_route(st.query_params)

    st.divider()
    # Dejamos el lector inmediatamente junto a los controles Auto Scroll:
    # ningún título adicional reduce la zona de lectura en el celular.
    parts=[]
    for i,item in enumerate(state["cana_pop_items"]):
        page=song_by_id[item["song_id"]]
        steps=effective_steps(item,page,mode,target,root_key)
        try:
            music=content_from_notion(item["song_id"])
        except Exception:
            st.warning("No se pudo cargar uno de los cantos. Actualiza las canciones e inténtalo nuevamente.")
            continue
        current=target_name(page,steps,root_key,notation_code)
        name=html.escape(api.song_title(page))
        parts.append(
            f'<div class="cana-pop-header">{i+1}. {name}</div>'
            f'<div class="cana-pop-subtitle">Tono: {html.escape(current)}</div>'
            +render_song(music,steps,show_chords,font_size,notation_code,
                         prevent_overlap,font_code)
        )
    if not parts:
        return
    st.markdown(CSS, unsafe_allow_html=True)
    continuous='<div class="cana-song cana-popurri-body" style="--fz:{}px">'.format(font_size)+''.join(parts)+'</div>'
    st.html(render_autoscroll_song(continuous),unsafe_allow_javascript=True)
