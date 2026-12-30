"""Charts (Vega-Lite) that follow the data-viz rules used across the app.

* One series -> one accent hue; bars are ranked, <= 24px thick, rounded at the data end only, with the value
  printed at the tip. Several series -> the categorical palette, in a fixed order, by *entity*: a system keeps
  its colour whatever subset is shown (never recoloured by rank, never cycled past eight).
* Hairline, solid, recessive grid; no border drawn around marks (a surface-coloured stroke makes the gap).
* Light and dark steps come from ``.streamlit/config.toml`` (``chartCategoricalColors``) and are repeated here
  because Vega-Lite needs the literal colours for per-series mapping.
* Every chart sits next to its data table (or has value labels), so a hover tooltip is never the only way to
  read a value.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd
import streamlit as st

from components.ui import theme_type

# Categorical slots 1-8 (validated: adjacent CVD separation and normal-vision floor pass in both modes).
CATEGORICAL = {
    "light": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
    "dark": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
}
ACCENT = {"light": "#6C4BD8", "dark": "#9887EF"}
# "surface" is the page background the charts sit on (cards are outlined, not filled): used for the gap between marks.
CHROME = {
    "light": {"text": "#1D1B2F", "muted": "#5F6479", "grid": "#ECEAF4", "baseline": "#CFCCE0", "surface": "#FFFFFF"},
    "dark": {"text": "#ECEAF7", "muted": "#A0A4BA", "grid": "#2A2B3A", "baseline": "#3B3D52", "surface": "#0F1016"},
}
# Fixed identity of the three compared systems; their colour never depends on which ones are on screen.
SYSTEM_ORDER = ("vector_rag", "graph_rag", "agentic_graphrag")


def accent() -> str:
    return ACCENT[theme_type()]


def series_colors(names: Sequence[str], order: Sequence[str]) -> list[str]:
    """Colour per entity from its fixed slot in ``order`` (unknown names take the next free slots)."""
    palette = CATEGORICAL[theme_type()]
    slots = {name: i for i, name in enumerate(order)}
    extra = len(slots)
    colors = []
    for name in names:
        if name not in slots:
            slots[name] = extra
            extra += 1
        colors.append(palette[slots[name] % len(palette)])
    return colors


def _base_config(chrome: Mapping[str, str]) -> dict[str, Any]:
    return {
        "view": {"stroke": None},
        "background": None,
        "axis": {"gridColor": chrome["grid"], "gridWidth": 1, "domainColor": chrome["baseline"],
                 "tickColor": chrome["baseline"], "labelColor": chrome["muted"], "titleColor": chrome["muted"],
                 "labelFontSize": 12, "titleFontSize": 12, "titleFontWeight": 500, "labelFont": "Source Sans, sans-serif"},
        "legend": {"labelColor": chrome["muted"], "titleColor": chrome["muted"], "labelFontSize": 12,
                   "symbolType": "square", "symbolSize": 90, "orient": "top", "direction": "horizontal",
                   "padding": 0, "offset": 6},
    }


def _number(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"


def ranked_bars(data: Mapping[str, float], *, label: str = "Count", key: str | None = None,
                colors: Mapping[str, str] | None = None, unit: str = "") -> None:
    """Horizontal bars, largest first, value at the tip.

    One accent hue by default. Pass ``colors`` (name -> colour) when each bar is a fixed entity, e.g. a compared
    system: the colour then follows the entity, not its rank. ``unit`` is appended to the printed value.
    """
    rows = [{"name": str(k), "value": v, "text": _number(v) + unit}
            for k, v in sorted(data.items(), key=lambda kv: kv[1], reverse=True)]
    if not rows:
        return
    chrome = CHROME[theme_type()]
    top = max(float(r["value"]) for r in rows) or 1.0
    whole = all(float(r["value"]).is_integer() for r in rows)
    bar: dict[str, Any] = {"type": "bar", "cornerRadiusEnd": 4, "size": 16}
    encoding: dict[str, Any] = {
        "x": {"field": "value", "type": "quantitative", "scale": {"domain": [0, top * 1.16], "nice": False},
              "axis": {"title": None, "tickCount": 4, "format": "d" if whole else ".2~f", "domain": False}},
        "tooltip": [{"field": "name", "title": "Name"}, {"field": "text", "title": label}],
    }
    if colors:
        names = [r["name"] for r in rows]
        encoding["color"] = {"field": "name", "type": "nominal", "legend": None,
                             "scale": {"domain": names, "range": [colors.get(n, accent()) for n in names]}}
    else:
        bar["color"] = accent()
    spec: dict[str, Any] = {
        "data": {"values": rows},
        "height": {"step": 30},
        "encoding": {"y": {"field": "name", "type": "nominal", "sort": "-x",
                           "axis": {"title": None, "domain": False, "ticks": False, "labelPadding": 8, "labelLimit": 170,
                                    "labelColor": chrome["text"]}}},
        "layer": [
            {"mark": bar, "encoding": encoding},
            {"mark": {"type": "text", "align": "left", "dx": 7, "fontSize": 12, "fontWeight": 600,
                      "color": chrome["text"]},
             "encoding": {"x": {"field": "value", "type": "quantitative"}, "text": {"field": "text", "type": "nominal"}}},
        ],
        "config": _base_config(chrome),
    }
    st.vega_lite_chart(spec, width="stretch", key=key)


def grouped_bars(frame: pd.DataFrame, *, x: str, series: str, value: str, series_order: Sequence[str],
                 x_order: Sequence[str] | None = None, y_title: str = "", y_max: float | None = None,
                 y_format: str = ",.2f", series_labels: Mapping[str, str] | None = None,
                 key: str | None = None) -> None:
    """Vertical grouped columns: one group per ``x`` value, one bar per series, colour by entity."""
    if frame.empty:
        return
    chrome = CHROME[theme_type()]
    labels = dict(series_labels or {})
    present = [s for s in series_order if s in set(frame[series])]
    colors = series_colors(present, series_order)
    data = frame.assign(**{series: frame[series].map(lambda s: labels.get(s, s))})
    names = [labels.get(s, s) for s in present]
    y_scale: dict[str, Any] = {"domain": [0, y_max]} if y_max else {"zero": True}
    spec: dict[str, Any] = {
        "data": {"values": data.to_dict("records")},
        "height": 260,
        "mark": {"type": "bar", "cornerRadiusEnd": 4, "size": 18, "stroke": chrome["surface"], "strokeWidth": 2},
        "encoding": {
            "x": {"field": x, "type": "nominal", "sort": list(x_order) if x_order else None,
                  "axis": {"title": None, "labelAngle": 0, "labelLimit": 150, "ticks": False, "labelPadding": 8,
                           "labelColor": chrome["text"]}},
            "xOffset": {"field": series, "type": "nominal", "sort": names},
            "y": {"field": value, "type": "quantitative", "scale": y_scale,
                  "axis": {"title": y_title or None, "tickCount": 5, "format": y_format, "domain": False}},
            "color": {"field": series, "type": "nominal", "scale": {"domain": names, "range": colors},
                      "legend": {"title": None}},
            "tooltip": [{"field": x, "title": "Group"}, {"field": series, "title": "System"},
                        {"field": value, "title": y_title or "Value", "format": y_format}],
        },
        "config": _base_config(chrome),
    }
    st.vega_lite_chart(spec, width="stretch", key=key)
