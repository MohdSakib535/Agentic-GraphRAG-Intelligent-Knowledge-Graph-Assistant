"""Knowledge-graph explorer: interactive visualisation, entity search, connections, details and curation."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from components import ui
from components.citations import render_source_list
from components.connection import render_connection
from components.graph import TYPE_COLORS, legend_html, render_graph
from services.api_client import APIError
from utils.session import handle_api_error, is_admin

client = ui.page_setup("Knowledge Graph", icon_name="hub",
                       subtitle="Explore the entities and relationships the agent extracted from your documents.")

TYPES = list(TYPE_COLORS)
try:
    stats = client.graph_stats()
except APIError as exc:
    handle_api_error(exc)
    st.stop()

ui.chips([
    ui.chip(f"{stats['entities']:,} entities", "brand", "hub"),
    ui.chip(f"{stats['relationships']:,} relationships", "neutral", "share"),
    ui.chip(f"{stats['chunks']:,} text chunks", "neutral", "segment"),
    ui.chip(f"{stats['documents']:,} documents", "neutral", "description"),
])


# ------------------------------------------------------------- two entities
LISTED = 500  # the most entities a list shows; a bigger graph gets a search field as well


def pick_one(title: str, key: str, entities: list[dict[str, Any]]) -> dict[str, Any] | None:
    if stats["entities"] > LISTED:
        name = st.text_input(f"Search {title.lower()}", key=f"{key}-search", placeholder="Type a name", icon=":material/search:")
        entities = client.graph_entities(q=name, limit=LISTED) if name else entities
    by_id = {e["id"]: e for e in entities}
    chosen = st.selectbox(title, list(by_id), index=None, key=key, placeholder="Choose a name", filter_mode="contains",
                          format_func=lambda i: f"{by_id[i]['name']} ({by_id[i]['type']})" if i in by_id else i)
    return by_id.get(chosen)


def connection_view() -> None:
    try:
        entities = client.graph_entities(limit=LISTED)
        with st.container(border=True):
            first_column, second_column, steps_column = st.columns([2, 2, 1.3], gap="medium")
            with first_column:
                first = pick_one("First name", "connect-first", entities)
            with second_column:
                second = pick_one("Second name", "connect-second", entities)
            with steps_column:
                max_hops = st.slider("Longest chain", 1, 6, 4, key="connect-hops",
                                     help="How many facts may lie between the two. “Rahul manages Project Alpha, which "
                                          "uses Kafka” is a chain of 2.")
        if first is None or second is None:
            ui.empty_state("route", "How are these two connected?",
                           "Choose two names, for example a person and a technology. You will see the shortest chain of "
                           "facts between them, with the sentences that state it.")
        elif first["id"] == second["id"]:
            st.info("Choose two different names.")
        else:
            with st.spinner("Looking for the shortest connection…"):
                result = client.graph_connection(first["id"], second["id"], max_hops)
            render_connection(result)
    except APIError as exc:
        handle_api_error(exc)


VIEWS = {"explore": ":material/hub: Explore the graph", "connect": ":material/route: How are two connected?"}
if stats["entities"] > 1 and st.segmented_control(
        "View", list(VIEWS), default="explore", required=True, key="graph-view", format_func=lambda key: VIEWS[key],
        label_visibility="collapsed") == "connect":
    connection_view()
    st.stop()

# ------------------------------------------------------------------ explore
controls, canvas = st.columns([1, 2.4], gap="medium")
with controls, st.container(border=True):
    ui.label("Find an entity")
    query = st.text_input("Search by name", placeholder="e.g. Rahul, Kafka, Project Alpha", icon=":material/search:")
    type_filter = st.pills("Entity types", TYPES, selection_mode="multi", help="Show only these types") or []
    try:
        entities = client.graph_entities(q=query or None, types=type_filter or None, limit=200)
    except APIError as exc:
        handle_api_error(exc)
        entities = []
    options = {f"{e['name']} ({e['type']}) · {e['degree']} links": e for e in entities}
    selected_label = st.selectbox("Focus on an entity", ["— whole graph —", *options])
    selected = options.get(selected_label)
    depth = st.slider("Neighbourhood depth", 1, 3, 1, disabled=selected is None,
                      help="How many hops away from the chosen entity to draw")
    with st.expander("More options"):
        limit = st.slider("Max relationships", 50, 1000, 300, step=50)

with canvas, st.container(border=True):
    try:
        sub = client.graph_subgraph(entity_id=selected["id"] if selected else None,
                                    types=None if selected else (type_filter or None), limit=limit, depth=depth)
    except APIError as exc:
        handle_api_error(exc)
        st.stop()
    if sub["nodes"]:
        st.html(legend_html(sub["nodes"]))
        render_graph(sub["nodes"], sub["edges"], highlight={selected["id"]} if selected else frozenset())
        st.caption("Click a node to highlight its neighbours · scroll to zoom · drag to rearrange · hover for details.")
    else:
        ui.empty_state("hub", "No graph data yet",
                       "Upload documents and let them finish processing. Entities and relationships appear here.")

if selected:
    try:
        detail = client.graph_entity(selected["id"])
    except APIError as exc:
        handle_api_error(exc)
        st.stop()
    ent = detail["entity"]
    with st.container(border=True):
        st.subheader(ent["name"])
        ui.chips([ui.chip(ent["type"], "brand", "label")]
                 + [ui.chip(alias, "neutral", "sell", title="Alias", text_only=True) for alias in ent.get("aliases") or []])
        if ent.get("description"):
            st.write(ent["description"])
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.markdown("**Relationships**")
            if detail["relationships"]:
                st.dataframe(
                    pd.DataFrame([{"source": r["source"], "relationship": r["relationship"], "target": r["target"],
                                   "origin": "Added manually" if r.get("manual") else "Extracted"}
                                  for r in detail["relationships"]]),
                    hide_index=True, width="stretch",
                    column_config={"source": "From", "relationship": "Relationship", "target": "To", "origin": "Origin"})
            else:
                st.caption("No relationships yet.")
            st.markdown("**Connected entities**")
            if detail["neighbors"]:
                st.dataframe(pd.DataFrame([{"name": n["name"], "type": n["type"]} for n in detail["neighbors"]]),
                             hide_index=True, width="stretch", column_config={"name": "Name", "type": "Type"})
            else:
                st.caption("Nothing is connected to this entity yet.")
        with right:
            st.markdown("**Source documents**")
            if detail["sources"]:
                render_source_list(detail["sources"], marks=(ent["name"], *(ent.get("aliases") or [])), key=ent["id"])
            else:
                st.caption("No source documents recorded.")

    if is_admin():
        st.subheader(":material/edit: Curate")
        st.caption("Fix extraction mistakes. Edits are audited, apply immediately to search and chat, and survive "
                   "document re-processing (renamed and merged names map onto this entity).")

        def done(message: str) -> None:
            st.toast(message)
            st.rerun()

        def pick_entity(label: str, key: str, exclude: str) -> dict | None:
            q = st.text_input(f"Find {label}", key=f"{key}-q", placeholder="type a name", icon=":material/search:")
            try:
                found = [e for e in client.graph_entities(q=q or None, limit=50) if e["id"] != exclude] if q else []
            except APIError as exc:
                handle_api_error(exc)
                found = []
            opts = {f"{e['name']} ({e['type']})": e for e in found}
            choice = st.selectbox(label.capitalize(), ["—", *opts], key=f"{key}-sel")
            return opts.get(choice)

        edit_tab, merge_tab, rel_tab, delete_tab = st.tabs([
            ":material/edit: Edit", ":material/merge: Merge duplicates", ":material/share: Relationships",
            ":material/delete: Delete"])
        with edit_tab, st.form(f"edit-{ent['id']}", border=False):
            name = st.text_input("Name", ent["name"])
            etype = st.selectbox("Type", TYPES, index=TYPES.index(ent["type"]) if ent["type"] in TYPES else 0)
            description = st.text_area("Description", ent.get("description") or "")
            aliases = st.text_input("Aliases (comma-separated)", ", ".join(ent.get("aliases") or []))
            if st.form_submit_button("Save changes", type="primary", icon=":material/save:"):
                try:
                    client.update_entity(ent["id"], name=name.strip(), type=etype, description=description,
                                         aliases=[a.strip() for a in aliases.split(",") if a.strip()])
                except APIError as exc:
                    st.error(str(exc))
                else:
                    done("Entity updated")
        with merge_tab:
            st.caption(f"Fold a duplicate into **{ent['name']}**: its relationships, mentions and aliases move here.")
            dup = pick_entity("duplicate", f"merge-{ent['id']}", ent["id"])
            if dup and st.button(f"Merge '{dup['name']}' into '{ent['name']}'", type="primary", icon=":material/merge:"):
                try:
                    client.merge_entities(ent["id"], [dup["id"]])
                except APIError as exc:
                    st.error(str(exc))
                else:
                    done("Entities merged")
        with rel_tab:
            try:
                schema = client.graph_schema()
            except APIError:
                schema = {}
            direction_col, type_col = st.columns([1, 2])
            direction = direction_col.radio("Direction", ["outgoing", "incoming"], key=f"dir-{ent['id']}")
            rel_type = type_col.selectbox("Relationship", list(schema), key=f"rt-{ent['id']}",
                                          help="\n".join(schema.values()))
            other = pick_entity("other entity", f"rel-{ent['id']}", ent["id"])
            evidence = st.text_input("Evidence / note (optional)", key=f"ev-{ent['id']}")
            if other and st.button("Add relationship", type="primary", icon=":material/add_link:"):
                src, dst = (ent, other) if direction == "outgoing" else (other, ent)
                try:
                    client.add_relationship(src["id"], rel_type, dst["id"], evidence)
                except APIError as exc:
                    st.error(str(exc))
                else:
                    done("Relationship added")
            rels = [r for r in detail["relationships"] if r.get("source_id") and r.get("target_id")]
            if rels:
                labels = {f"{r['source']} -[{r['relationship']}]-> {r['target']}": r for r in rels}
                victim = st.selectbox("Remove a relationship", ["—", *labels], key=f"rm-{ent['id']}")
                if victim != "—" and st.button("Remove relationship", icon=":material/link_off:"):
                    r = labels[victim]
                    try:
                        client.delete_relationship(r["source_id"], r["relationship"], r["target_id"])
                    except APIError as exc:
                        st.error(str(exc))
                    else:
                        done("Relationship removed")
        with delete_tab:
            st.warning("Deleting removes the entity and all its relationships. Re-processing a document that "
                       "mentions it will create it again.")
            if st.checkbox("I understand", key=f"del-ok-{ent['id']}") and st.button(
                    "Delete entity", type="primary", icon=":material/delete:"):
                try:
                    client.delete_entity(ent["id"])
                except APIError as exc:
                    st.error(str(exc))
                else:
                    done("Entity deleted")
