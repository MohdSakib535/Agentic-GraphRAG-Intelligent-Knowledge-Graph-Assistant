"""Shared look and feel for the Streamlit UI.

Everything visual that more than one page needs lives here, so pages stay about content:

* :func:`page_setup`   page config, global CSS, auth gate, sidebar and header in one call
* small HTML building blocks: chips, key/value cards, usage meters, the ingestion stepper, empty states

Rules every helper follows
* Dynamic text (file names, entity names, e-mails...) is always HTML-escaped; only the helpers' own markup is trusted.
* Status colours are never the only signal: every chip carries an icon and a label.
* Icons are Material Symbols, the font Streamlit already ships, so nothing is fetched from a CDN.
* Colours come from CSS variables with a light and a dark set (see ``_LIGHT`` / ``_DARK``); the chart palette
  lives in ``components/charts.py`` and ``.streamlit/config.toml``.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any, Literal

import streamlit as st

from services.api_client import APIClient, APIError
from utils.session import handle_api_error, logout, require_admin, require_auth

ASSETS = Path(__file__).resolve().parents[1] / "assets"
BRAND = "Agentic GraphRAG"
Tone = Literal["brand", "ok", "warn", "bad", "info", "neutral"]

# ------------------------------------------------------------------ palettes
_LIGHT: dict[str, str] = {
    "brand": "#6C4BD8", "brand-ink": "#5B3FC7", "brand-soft": "rgba(108,75,216,.09)",
    "brand-soft-2": "rgba(108,75,216,.17)",
    "border": "#E3E0EE", "muted": "#5F6479", "faint": "#8A8FA3",
    "bg": "#FFFFFF", "surface": "#FFFFFF", "surface-2": "#F8F7FC",
    "shadow": "0 1px 2px rgba(29,27,47,.05), 0 6px 18px rgba(29,27,47,.05)",
    "ok-fg": "#0B6B1F", "ok-bg": "rgba(10,172,35,.12)",
    "warn-fg": "#7A5600", "warn-bg": "rgba(251,179,21,.22)",
    "bad-fg": "#B42318", "bad-bg": "rgba(220,60,61,.12)",
    "info-fg": "#1B5DB5", "info-bg": "rgba(37,125,224,.12)",
    "neutral-fg": "#4F546A", "neutral-bg": "rgba(138,143,163,.16)",
    "brand-fg": "#5B3FC7", "brand-bg": "rgba(108,75,216,.12)",
    "track": "rgba(108,75,216,.14)", "fill-warn": "#FBB315", "fill-bad": "#DC3C3D",
}
_DARK: dict[str, str] = {
    "brand": "#7B5FE6", "brand-ink": "#B2A3F5", "brand-soft": "rgba(123,95,230,.16)",
    "brand-soft-2": "rgba(123,95,230,.30)",
    "border": "#2B2C3D", "muted": "#A0A4BA", "faint": "#7E8296",
    "bg": "#0F1016", "surface": "#171822", "surface-2": "#1D1E2B",
    "shadow": "0 1px 2px rgba(0,0,0,.35), 0 6px 18px rgba(0,0,0,.25)",
    "ok-fg": "#53C556", "ok-bg": "rgba(10,172,35,.20)",
    "warn-fg": "#FBC74A", "warn-bg": "rgba(251,179,21,.20)",
    "bad-fg": "#FF8B8C", "bad-bg": "rgba(220,60,61,.24)",
    "info-fg": "#7DB7F5", "info-bg": "rgba(51,140,237,.22)",
    "neutral-fg": "#A9AEC2", "neutral-bg": "rgba(138,143,163,.20)",
    "brand-fg": "#B2A3F5", "brand-bg": "rgba(123,95,230,.26)",
    "track": "rgba(152,135,239,.22)", "fill-warn": "#FBB315", "fill-bad": "#DC3C3D",
}

_BASE_CSS = """
/* ---- frame ---- */
[data-testid="stMainBlockContainer"]{padding-top:2.25rem;padding-bottom:5rem;max-width:1360px}
[data-testid="stHeader"]{background:transparent}
.stElementContainer:has(> .stHtml > style:only-child),
.stElementContainer:has(> .stHtml > .ui-css-only){display:none}

/* ---- type ---- */
h1,h2,h3{letter-spacing:-.015em}
h1 span[role="img"]{color:var(--ui-brand)}
[data-testid="stCaptionContainer"]{color:var(--ui-muted);opacity:1}

/* ---- sidebar ---- */
[data-testid="stSidebarNavLink"]{border-radius:.6rem;padding:.42rem .7rem;margin:1px 0}
[data-testid="stSidebarNavLink"][aria-current="page"]{background:var(--ui-brand-soft)}
[data-testid="stSidebarNavLink"][aria-current="page"] *{color:var(--ui-brand-ink)!important;font-weight:600}
[data-testid="stNavSectionHeader"]{font-size:.7rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;
  color:var(--ui-faint)}
.ui-user{display:flex;gap:.65rem;align-items:center;padding:.6rem .7rem;margin:.15rem 0 .5rem;
  border:1px solid var(--ui-border);border-radius:.8rem;background:var(--ui-surface)}
.ui-avatar{flex:none;width:2.15rem;height:2.15rem;border-radius:50%;display:grid;place-items:center;
  background:var(--ui-brand-soft-2);color:var(--ui-brand-ink);font-weight:700;font-size:.8rem}
.ui-user__name{font-weight:600;font-size:.9rem;line-height:1.2;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ui-user__meta{color:var(--ui-muted);font-size:.76rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ui-user > div:last-child{min-width:0}

/* ---- cards, tiles ---- */
[data-testid="stMetric"] [data-testid="stMetricLabel"]{color:var(--ui-muted)}
[data-testid="stMetric"] [data-testid="stMetricLabel"] *{font-size:.84rem}
[data-testid="stExpander"] details{border-radius:.8rem}
[data-testid="stExpander"] summary{font-weight:600}

/* ---- icons and chips ---- */
.ui-ico{font-family:"Material Symbols Rounded";font-weight:400;font-style:normal;line-height:1;display:inline-block;
  vertical-align:-.2em;letter-spacing:normal;text-transform:none;white-space:nowrap;direction:ltr;
  -webkit-font-smoothing:antialiased;user-select:none;font-size:1.2em}
.ui-chips{display:flex;flex-wrap:wrap;gap:.35rem .4rem;align-items:center;margin:.15rem 0 .35rem}
.ui-chip{display:inline-flex;align-items:center;gap:.3rem;padding:.14rem .6rem .14rem .5rem;border-radius:999px;
  font-size:.78rem;font-weight:600;line-height:1.4;white-space:nowrap;max-width:100%}
.ui-chip .ui-ico{font-size:1.15em;vertical-align:0}
.ui-chip--text{overflow:hidden;text-overflow:ellipsis}
.ui-chip--ok{color:var(--ui-ok-fg);background:var(--ui-ok-bg)}
.ui-chip--warn{color:var(--ui-warn-fg);background:var(--ui-warn-bg)}
.ui-chip--bad{color:var(--ui-bad-fg);background:var(--ui-bad-bg)}
.ui-chip--info{color:var(--ui-info-fg);background:var(--ui-info-bg)}
.ui-chip--brand{color:var(--ui-brand-fg);background:var(--ui-brand-bg)}
.ui-chip--neutral{color:var(--ui-neutral-fg);background:var(--ui-neutral-bg)}
.ui-spin{animation:ui-spin 1.1s linear infinite}
@keyframes ui-spin{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.ui-spin{animation:none}}

/* ---- key/value cards ---- */
.ui-kv{border:1px solid var(--ui-border);border-radius:.9rem;background:var(--ui-surface);box-shadow:var(--ui-shadow);
  padding:1rem 1.1rem;height:100%}
.ui-kv h4{margin:0 0 .65rem;display:flex;gap:.45rem;align-items:center;font-size:.98rem;font-weight:650}
.ui-kv h4 .ui-ico{color:var(--ui-brand)}
.ui-kv dl{margin:0;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:.5rem 1rem}
.ui-kv dt{color:var(--ui-muted);font-size:.88rem}
.ui-kv dd{margin:0;font-weight:600;font-size:.9rem;text-align:right;overflow-wrap:anywhere}
.ui-kv p{margin:.7rem 0 0;color:var(--ui-muted);font-size:.8rem}
.ui-kv--plain{border:0;box-shadow:none;background:none;padding:.2rem .35rem}

/* ---- usage meters ---- */
.ui-meter{margin:.1rem 0 .95rem}
.ui-meter__row{display:flex;justify-content:space-between;gap:1rem;font-size:.88rem;margin-bottom:.35rem}
.ui-meter__row span:first-child{font-weight:600}
.ui-meter__row span:last-child{color:var(--ui-muted)}
.ui-meter__track{height:8px;border-radius:999px;background:var(--ui-track);overflow:hidden}
.ui-meter__fill{height:100%;border-radius:999px}

/* ---- ingestion stepper ---- */
.ui-pipe{display:flex;flex-wrap:wrap;gap:.4rem .3rem;align-items:center;margin:.5rem 0 .3rem}
.ui-step{display:inline-flex;align-items:center;gap:.3rem;padding:.2rem .65rem .2rem .5rem;border-radius:999px;
  font-size:.8rem;border:1px solid var(--ui-border);color:var(--ui-muted);background:var(--ui-surface)}
.ui-step .ui-ico{font-size:1.1em;vertical-align:0}
.ui-step--done{color:var(--ui-ok-fg);background:var(--ui-ok-bg);border-color:transparent}
.ui-step--now{color:var(--ui-brand-fg);background:var(--ui-brand-bg);border-color:var(--ui-brand);font-weight:650}
.ui-step--fail{color:var(--ui-bad-fg);background:var(--ui-bad-bg);border-color:transparent;font-weight:650}
.ui-pipe__sep{color:var(--ui-faint);font-size:.9rem}

/* ---- empty states and callouts ---- */
.ui-empty{display:flex;flex-direction:column;align-items:center;text-align:center;gap:.3rem;padding:2.1rem 1.2rem;
  border:1px dashed var(--ui-border);border-radius:1rem;background:var(--ui-surface-2)}
.ui-empty__icon{width:3rem;height:3rem;border-radius:.9rem;display:grid;place-items:center;
  background:var(--ui-brand-soft-2);color:var(--ui-brand-ink);margin-bottom:.35rem}
.ui-empty__icon .ui-ico{font-size:1.7rem;vertical-align:0}
.ui-empty h3{margin:.1rem 0 0;font-size:1.15rem}
.ui-empty p{margin:0;color:var(--ui-muted);max-width:36rem;font-size:.93rem}

/* ---- timeline (agent trace) ---- */
.ui-timeline{list-style:none;margin:.2rem 0 0;padding:0}
.ui-timeline li{position:relative;padding:0 0 .85rem 1.55rem}
.ui-timeline li::before{content:"";position:absolute;left:.4rem;top:.35rem;bottom:-.1rem;width:2px;background:var(--ui-border)}
.ui-timeline li:last-child::before{display:none}
.ui-timeline li::after{content:"";position:absolute;left:.1rem;top:.3rem;width:.7rem;height:.7rem;border-radius:50%;
  background:var(--ui-brand);box-shadow:0 0 0 3px var(--ui-bg)}
.ui-timeline li.is-fail::after{background:var(--ui-bad-fg)}
.ui-timeline li.is-warn::after{background:var(--ui-warn-fg)}
.ui-timeline b{font-weight:650}
.ui-timeline .ui-t-ms{color:var(--ui-muted);font-size:.8rem;margin-left:.35rem}
.ui-timeline .ui-t-detail{color:var(--ui-muted);font-size:.86rem;margin-top:.1rem;overflow-wrap:anywhere}
.ui-timeline code{font-size:.82em}

/* ---- chat ---- */
[data-testid="stChatMessage"]{border-radius:1rem;padding:.9rem 1.05rem;gap:.85rem}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]){background:var(--ui-surface-2)}
[data-testid="stChatInput"]{border-radius:1rem;box-shadow:var(--ui-shadow)}
.ui-source{display:inline-flex;align-items:center;gap:.35rem;max-width:100%}
.ui-source b{color:var(--ui-brand-ink)}
.ui-source span{overflow:hidden;text-overflow:ellipsis}
.ui-label{font-size:.7rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--ui-faint);
  margin:.2rem 0 .3rem}
.ui-chips .ui-label{margin:0 .15rem 0 0}
.ui-note{color:var(--ui-muted);font-size:.85rem;margin:.1rem 0 .45rem;overflow-wrap:anywhere}
.ui-note .ui-ico{vertical-align:-.25em;color:var(--ui-faint)}
.ui-subject{display:flex;align-items:center;gap:.55rem;padding:.6rem .8rem;margin:.1rem 0 .6rem;font-weight:600;
  border:1px solid var(--ui-border);border-radius:.65rem;background:var(--ui-surface-2);overflow-wrap:anywhere}
.ui-subject .ui-ico{flex:none;color:var(--ui-brand)}
ul.ui-evid,ul.ui-timeline{padding-left:0!important}
.ui-evid{list-style:none;margin:.1rem 0 0;padding:0;display:grid;gap:.8rem}
.ui-evid li{border-left:3px solid var(--ui-brand-soft-2);padding:.1rem 0 .1rem .8rem}
.ui-evid__head{display:flex;flex-wrap:wrap;gap:.1rem .6rem;align-items:baseline;font-weight:600;font-size:.9rem}
.ui-evid__head b{color:var(--ui-brand-ink)}
.ui-evid__meta{color:var(--ui-muted);font-weight:400;font-size:.8rem}
.ui-evid p{margin:.2rem 0 0;color:var(--ui-muted);font-size:.86rem;line-height:1.5;overflow-wrap:anywhere}
/* the choice of documents and language stays in view while the conversation scrolls; in a small window it would cover
   the logo and the button that opens the sidebar */
.st-key-chat-scope{padding:.6rem 0}
@media (min-width:1200px){
  [data-testid="stLayoutWrapper"]:has(> .st-key-chat-scope){position:sticky;top:0;z-index:5;background:var(--ui-bg)}
}

/* sources that can be opened: a chip that is a button */
[class*="st-key-sources-"]{gap:.35rem .4rem}
[class*="st-key-sources-"] button{min-height:1.7rem;padding:.1rem .65rem;border-radius:999px;border-color:transparent;
  background:var(--ui-neutral-bg);color:var(--ui-neutral-fg)}
[class*="st-key-sources-"] button p{font-size:.78rem;font-weight:600}
[class*="st-key-sources-"] button strong{color:var(--ui-brand-ink)}
[class*="st-key-sources-"] button:hover{background:var(--ui-brand-bg);color:var(--ui-brand-fg);border-color:var(--ui-brand)}
.ui-quote{border-left:3px solid var(--ui-brand);padding:.1rem 0 .1rem .8rem;margin:.1rem 0 .4rem;font-size:.92rem;
  overflow-wrap:anywhere}
.ui-passage{border:1px solid var(--ui-border);border-radius:.8rem;background:var(--ui-surface-2);padding:.9rem 1.1rem;
  font-size:.93rem;line-height:1.6;overflow-wrap:anywhere}
.ui-passage p{margin:0 0 .7rem;white-space:pre-wrap}
.ui-passage h5{margin:.2rem 0 .5rem;padding:0;font-size:1rem}
.ui-passage table{border-collapse:collapse;margin:.2rem 0 .8rem;font-size:.88rem}
.ui-passage :is(th,td){border:1px solid var(--ui-border);padding:.3rem .6rem;text-align:left;vertical-align:top}
.ui-passage > :last-child{margin-bottom:0}
.ui-passage mark,.ui-passage tr.is-marked{background:rgba(251,179,21,.38);color:inherit;border-radius:.2rem}
[data-testid="stDialog"] [data-testid="stImage"] img{border:1px solid var(--ui-border);border-radius:.5rem}

.st-key-suggestions button{border-radius:999px;font-size:.86rem;padding:.35rem .9rem;text-align:left}
.st-key-convlist{gap:.15rem}
.st-key-convlist button{justify-content:flex-start;text-align:left;min-height:2.2rem}
.st-key-convlist button p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.st-key-convlist [data-testid="stBaseButton-secondary"]{background:var(--ui-brand-soft);border-color:transparent;
  color:var(--ui-brand-ink);font-weight:600}

/* ---- chain of facts between two entities ---- */
.ui-chain{display:flex;flex-wrap:wrap;align-items:center;gap:.4rem .5rem;margin:.1rem 0 .5rem}
.ui-node{display:inline-flex;align-items:center;gap:.4rem;padding:.25rem .75rem;border-radius:999px;font-weight:650;
  font-size:.92rem;border:1px solid var(--ui-border);background:var(--ui-surface-2)}
.ui-node i{width:.65rem;height:.65rem;border-radius:50%;flex:none}
.ui-link{color:var(--ui-muted);font-size:.86rem;white-space:nowrap}

/* ---- legend dots ---- */
.ui-legend{display:flex;flex-wrap:wrap;gap:.3rem 1rem;font-size:.85rem;color:var(--ui-muted);margin:.2rem 0 .6rem}
.ui-legend i{display:inline-block;width:.7rem;height:.7rem;border-radius:50%;margin-right:.35rem;vertical-align:-.05rem}
.ui-legend__note{margin-left:auto;color:var(--ui-faint)}

/* ---- tiles (home, features) ---- */
.ui-tile__icon{width:2.4rem;height:2.4rem;border-radius:.7rem;display:grid;place-items:center;
  background:var(--ui-brand-soft-2);color:var(--ui-brand-ink);margin-bottom:.55rem}
.ui-tile__icon .ui-ico{font-size:1.4rem;vertical-align:0}
.ui-tile h4{margin:0 0 .2rem;font-size:1rem;font-weight:650;display:flex;align-items:center;gap:.5rem;flex-wrap:wrap}
.ui-tile p{margin:0;color:var(--ui-muted);font-size:.9rem;line-height:1.45}
.ui-flow{display:flex;flex-wrap:wrap;align-items:center;gap:.45rem .35rem}
.ui-flow__arrow{color:var(--ui-faint)}

/* ---- sign-in hero ---- */
.ui-hero{position:relative;overflow:hidden;border-radius:1.25rem;padding:2.4rem 2.2rem;color:#fff;
  background:linear-gradient(140deg,#7B5CF0 0%,#5636C4 55%,#33207F 100%)}
.ui-hero h2{color:#fff;font-size:1.75rem;margin:.9rem 0 .5rem;line-height:1.2}
.ui-hero p{color:rgba(255,255,255,.86);margin:0;font-size:1rem;line-height:1.55;max-width:30rem}
.ui-hero ul{list-style:none;padding:0;margin:1.5rem 0 0;display:grid;gap:.85rem;position:relative}
.ui-hero li{display:flex;gap:.7rem;align-items:flex-start;color:rgba(255,255,255,.92);font-size:.95rem;line-height:1.4}
.ui-hero li b{color:#fff;display:block}
.ui-hero li .ui-ico{flex:none;width:2rem;height:2rem;border-radius:.6rem;display:grid;place-items:center;
  background:rgba(255,255,255,.16);font-size:1.2rem;vertical-align:0}
.ui-hero__logo{width:3rem;height:3rem}
.ui-hero__art{position:absolute;right:-2.5rem;bottom:-2.5rem;width:15rem;opacity:.16;pointer-events:none}
"""

_NARROW_CSS = """
[data-testid="stMainBlockContainer"],[data-testid="stBottomBlockContainer"]{max-width:58rem;margin-inline:auto}
"""

_LOGIN_CSS = """
[data-testid="stMainBlockContainer"]{max-width:1080px;margin-inline:auto;padding-top:2.5rem}
"""


# --------------------------------------------------------------------- theme
THEME_MODES = ("Auto", "Light", "Dark")
THEME_ICONS = {"Auto": "brightness_auto", "Light": "light_mode", "Dark": "dark_mode"}
THEME_COOKIE = "ui_theme"  # written by _THEME_JS under the same name, read back by theme_mode()

# Runs in the browser (``st.html(..., unsafe_allow_javascript=True)``). Streamlit decides between its light and dark
# theme from ``matchMedia('(prefers-color-scheme: dark)')`` and asks again whenever it sees an ``afterprint`` event.
# Answering that one question with the visitor's choice therefore flips every native widget at once, only in this
# tab and without a reload (a reload would end the session). The choice is also left in a cookie so that the server
# can start the next session with it. Pinned to the Streamlit version in requirements.txt; "Auto" removes the override.
_THEME_JS = r"""
(() => {
  const mode = "__MODE__";
  const forced = mode === "auto" ? null : mode;
  try {
    document.cookie = "ui_theme=" + mode + "; path=/; max-age=31536000; SameSite=Lax" +
      (location.protocol === "https:" ? "; Secure" : "");
  } catch (e) { /* cookies blocked: the choice is simply not remembered */ }
  let state = window.__uiTheme;
  if (!state) {
    if (!forced) return;
    const real = window.matchMedia.bind(window);
    state = window.__uiTheme = { forced: null };
    window.matchMedia = (query) => {
      const list = real(query);
      const asked = /prefers-color-scheme\s*:\s*(dark|light)/.exec(String(query));
      if (!state.forced || !asked) return list;
      return new Proxy(list, {
        get(target, key) {
          if (key === "matches") return asked[1] === state.forced;
          const value = target[key];
          return typeof value === "function" ? value.bind(target) : value;
        },
      });
    };
  }
  if (state.forced !== forced) {
    state.forced = forced;
    window.dispatchEvent(new Event("afterprint"));
  }
})();
"""


def theme_mode() -> str:
    """The visitor's choice: ``Auto`` (follow the device), ``Light`` or ``Dark``.

    It lives in the session; a new session starts from the cookie that :data:`_THEME_JS` leaves behind."""
    mode = st.session_state.get("ui_theme_mode")
    if mode not in THEME_MODES:
        try:
            saved = str(st.context.cookies.get(THEME_COOKIE, "")).strip().title()
        except Exception:  # bare mode / older Streamlit
            saved = ""
        mode = saved if saved in THEME_MODES else "Auto"
        st.session_state["ui_theme_mode"] = mode
    return str(mode)


def _reported_scheme() -> str | None:
    """The scheme the browser says it is showing. It travels with every click; a server-side ``st.rerun()`` re-sends
    the last one, so it can be a little out of date."""
    try:
        value = st.context.theme.type
    except Exception:  # bare mode / older Streamlit
        return None
    return value if value in ("light", "dark") else None


def _next_device_scheme(device: str | None, stale: str | None, *, seen: str | None, mode: str,
                        reported: str | None) -> tuple[str, str | None]:
    """What ``Auto`` follows: the scheme the *device* prefers, returned with the stale report to ignore.

    While a mode is forced the browser reports the forced scheme, not the device's. So a report is believed on a fresh
    page and under ``Auto``, except the forced value that keeps being re-sent just after switching back to ``Auto``
    (``stale``). ``seen`` is the mode the browser was told on the previous run, ``None`` on a new session."""
    if seen is None:  # fresh page: nothing is forced yet
        return reported or device or "light", None
    if seen == "Auto":
        if reported and reported != stale:
            return reported, None
        return device or "light", stale
    return device or "light", (seen.lower() if mode == "Auto" else stale)


def theme_type() -> str:
    """'light' or 'dark', for everything drawn from Python (CSS variables, charts, the graph).

    A chosen mode always wins; under ``Auto`` it is the device's scheme (see :func:`_next_device_scheme`)."""
    mode = theme_mode()
    if mode != "Auto":
        return mode.lower()
    return st.session_state.get("ui_device_scheme") or _reported_scheme() or "light"


def _on_theme_choice() -> None:
    choice = st.session_state.get("ui_theme_choice")
    if choice in THEME_MODES:
        st.session_state["ui_theme_mode"] = choice
    else:  # the selected segment was clicked again, which would clear it: keep the current choice
        st.session_state["ui_theme_choice"] = theme_mode()


def theme_switch(*, width: Literal["stretch", "content"] = "stretch") -> None:
    """Auto / Light / Dark switch. Changing it re-runs the page and flips the whole UI (see :data:`_THEME_JS`).

    A widget forgets its value when the page changes, so the choice is put back from the session on every run."""
    st.session_state["ui_theme_choice"] = theme_mode()
    st.segmented_control(
        "Theme", THEME_MODES, selection_mode="single", required=True, key="ui_theme_choice",
        on_change=_on_theme_choice, format_func=lambda m: f":material/{THEME_ICONS[m]}: {m}",
        label_visibility="collapsed", width=width)


def palette() -> dict[str, str]:
    """The active UI colour set (for the few places that need a literal colour, e.g. dataframe styling)."""
    return _DARK if theme_type() == "dark" else _LIGHT


def _vars(values: dict[str, str]) -> str:
    return ";".join(f"--ui-{k}:{v}" for k, v in values.items())


def apply_theme(*, narrow: bool = False, login: bool = False) -> None:
    """Inject the CSS variables and component styles, and tell the browser which theme to show.

    Safe to call on every rerun; it has to be the first thing a run does (it books the theme for the whole run)."""
    state, mode = st.session_state, theme_mode()
    state["ui_device_scheme"], state["ui_stale_report"] = _next_device_scheme(
        state.get("ui_device_scheme"), state.get("ui_stale_report"),
        seen=state.get("ui_theme_seen"), mode=mode, reported=_reported_scheme())
    state["ui_theme_seen"] = mode
    light, dark = f":root{{{_vars(_LIGHT)}}}", f":root{{{_vars(_DARK)}}}"
    variables = dark if theme_type() == "dark" else light
    css = variables + _BASE_CSS + (_NARROW_CSS if narrow else "") + (_LOGIN_CSS if login else "")
    st.html(f"<style>{css}</style>")
    script = _THEME_JS.replace("__MODE__", mode.lower())  # the mode is one of three fixed words
    st.html(f'<div class="ui-css-only"></div><script>{script}</script>', unsafe_allow_javascript=True)


def favicon() -> str:
    path = ASSETS / "favicon.png"
    return str(path) if path.exists() else "🕸️"


def brand_sidebar() -> None:
    wordmark, icon = ASSETS / "logo.svg", ASSETS / "logo-icon.svg"
    if wordmark.exists() and icon.exists():
        st.logo(str(wordmark), icon_image=str(icon), size="large")


# ----------------------------------------------------------------- page frame
def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


_MARKDOWN = re.compile(r"([!-/:-@\[-`{-~])")  # every ASCII punctuation mark


def md(value: Any) -> str:
    """Text for a widget label or a caption. Streamlit reads those as Markdown; names from documents are shown as is."""
    escaped = _MARKDOWN.sub(r"\\\1", "" if value is None else str(value))
    return re.sub(r":(?=\w)", ":\u2060", escaped)  # an invisible joiner keeps ":smile:" from becoming a picture


def icon(name: str, *, spin: bool = False) -> str:
    """Inline Material icon (decorative: hidden from screen readers)."""
    cls = "ui-ico ui-spin" if spin else "ui-ico"
    return f'<span class="{cls}" aria-hidden="true" translate="no">{esc(name)}</span>'


def initials(name: str) -> str:
    parts = [p for p in name.replace("@", " ").replace(".", " ").split() if p]
    return ("".join(p[0] for p in parts[:2]) or "?").upper()


def sidebar_user_box() -> None:
    user = st.session_state.get("user") or {}
    if not user:
        return
    tenant = st.session_state.get("tenant") or {}
    name = user.get("full_name") or user.get("email") or ""
    role = "Admin" if user.get("role") == "admin" else "Member"
    meta = " · ".join(x for x in (tenant.get("name"), role) if x)
    with st.sidebar:
        st.html(
            f'<div class="ui-user"><div class="ui-avatar" aria-hidden="true">{esc(initials(name))}</div>'
            f'<div><div class="ui-user__name">{esc(name)}</div><div class="ui-user__meta">{esc(meta)}</div></div></div>'
        )
        if st.button("Log out", icon=":material/logout:", width="stretch", key="sidebar-logout"):
            logout()
            st.rerun()
        label("Theme")
        theme_switch()


def page_header(title: str, icon_name: str, subtitle: str = "") -> None:
    st.title(f":material/{icon_name}: {title}")
    if subtitle:
        st.caption(subtitle)


def page_setup(title: str, *, icon_name: str, subtitle: str = "", admin: bool = False, narrow: bool = False,
               header: bool = True) -> APIClient:
    """One call at the top of every signed-in page. Returns the authenticated API client."""
    st.set_page_config(page_title=f"{title} · {BRAND}", page_icon=favicon(), layout="wide")
    apply_theme(narrow=narrow)
    brand_sidebar()
    client = require_admin() if admin else require_auth()
    sidebar_user_box()
    if header:
        page_header(title, icon_name, subtitle)
    return client


# ---------------------------------------------------------------- components
def chip(label: str, tone: Tone = "neutral", icon_name: str | None = None, *, title: str | None = None,
         spin: bool = False, text_only: bool = False) -> str:
    """HTML for one status chip. Always icon + label for status; ``title`` becomes a hover tooltip."""
    ico = icon(icon_name, spin=spin) if icon_name else ""
    tip = f' title="{esc(title)}"' if title else ""
    cls = f"ui-chip ui-chip--{tone}" + (" ui-chip--text" if text_only else "")
    return f'<span class="{cls}"{tip}>{ico}{esc(label)}</span>'


def chips(items: Iterable[str], label: str = "") -> None:
    """Render a wrapped row of chips (HTML produced by :func:`chip`), optionally led by a small caption."""
    body = "".join(items)
    if body:
        lead = f'<span class="ui-label">{esc(label)}</span>' if label else ""
        st.html(f'<div class="ui-chips">{lead}{body}</div>')


STATUS: dict[str, tuple[Tone, str, str, bool]] = {
    "COMPLETED": ("ok", "check_circle", "Completed", False),
    "PROCESSING": ("brand", "progress_activity", "Processing", True),
    "RUNNING": ("brand", "progress_activity", "Running", True),
    "PENDING": ("warn", "schedule", "Pending", False),
    "QUEUED": ("warn", "schedule", "Queued", False),
    "FAILED": ("bad", "error", "Failed", False),
    "IDLE": ("neutral", "check_circle", "Idle", False),
    "DISABLED": ("neutral", "block", "Disabled", False),
}


def status_chip(status: str | None) -> str:
    tone, ico, label, spin = STATUS.get((status or "").upper(), ("neutral", "help", str(status or "Unknown"), False))
    return chip(label, tone, ico, spin=spin)


STATUS_TEXT = {
    "COMPLETED": "✓ Completed", "PROCESSING": "◔ Processing", "RUNNING": "◔ Running", "PENDING": "◷ Pending",
    "QUEUED": "◷ Queued", "FAILED": "✕ Failed", "ACTIVE": "✓ Active", "INACTIVE": "– Inactive",
}


def status_text(status: str | None) -> str:
    """Plain-text status for tables (symbol + word, so colour is never the only cue)."""
    return STATUS_TEXT.get((status or "").upper(), str(status or "").title())


def status_cell_style(value: object) -> str:
    """pandas Styler rule colouring a status cell with the active theme's status text colour."""
    text, colors = str(value), palette()
    for word, tone in (("Completed", "ok"), ("Failed", "bad"), ("Processing", "brand"), ("Running", "brand"),
                       ("Pending", "warn"), ("Queued", "warn"), ("Inactive", "neutral"), ("Active", "ok")):
        if word in text:
            return f"color:{colors[tone + '-fg']};font-weight:600"
    return ""


def confidence_chip(value: float | None) -> str:
    score = float(value or 0)
    tone: Tone = "ok" if score >= 0.75 else ("warn" if score >= 0.5 else "bad")
    ico = {"ok": "verified", "warn": "rule", "bad": "gpp_maybe"}[tone]
    return chip(f"Confidence {score:.2f}", tone, ico, title="How strongly the evidence supports the answer (0 to 1)")


def section(title: str, hint: str = "") -> None:
    st.subheader(title)
    if hint:
        st.caption(hint)


def label(text: str) -> None:
    """Small uppercase caption that names a group of controls (same style as the sidebar section headers)."""
    st.html(f'<div class="ui-label">{esc(text)}</div>')


def empty_state(icon_name: str, title: str, body: str = "") -> None:
    text = f"<p>{esc(body)}</p>" if body else ""
    st.html(f'<div class="ui-empty"><div class="ui-empty__icon">{icon(icon_name)}</div><h3>{esc(title)}</h3>{text}</div>')


def tile_html(icon_name: str, title: str, body: str, badge: str = "") -> str:
    return (f'<div class="ui-tile"><div class="ui-tile__icon">{icon(icon_name)}</div>'
            f'<h4>{esc(title)}{badge}</h4><p>{esc(body)}</p></div>')


def kv_card(title: str, rows: Sequence[tuple[str, Any]], icon_name: str = "", note: str = "", *,
            plain: bool = False) -> None:
    """Titled list of label/value pairs. ``plain`` drops the card frame, for use inside a bordered container."""
    items = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows)
    head = f"{icon(icon_name)}" if icon_name else ""
    foot = f"<p>{esc(note)}</p>" if note else ""
    st.html(f'<div class="ui-kv{" ui-kv--plain" if plain else ""}"><h4>{head}{esc(title)}</h4><dl>{items}</dl>{foot}</div>')


def meter(label: str, used: float | None, limit: float | None, unit: str = "") -> str:
    """One usage meter row: the fill carries severity (accent, then warning, then danger)."""
    suffix = f" {unit}" if unit else ""
    if used is None or used < 0:
        return (f'<div class="ui-meter"><div class="ui-meter__row"><span>{esc(label)}</span><span>unknown</span></div></div>')
    if not limit:
        return (f'<div class="ui-meter"><div class="ui-meter__row"><span>{esc(label)}</span>'
                f'<span>{used:,.0f}{esc(suffix)} · no limit</span></div></div>')
    ratio = max(0.0, min(1.0, used / limit))
    color = "var(--ui-fill-bad)" if ratio >= 0.9 else ("var(--ui-fill-warn)" if ratio >= 0.7 else "var(--ui-brand)")
    return (f'<div class="ui-meter"><div class="ui-meter__row"><span>{esc(label)}</span>'
            f'<span>{used:,.0f} of {limit:,.0f}{esc(suffix)} · {ratio:.0%}</span></div>'
            f'<div class="ui-meter__track" role="meter" aria-label="{esc(label)}" aria-valuemin="0" '
            f'aria-valuemax="{limit:g}" aria-valuenow="{used:g}"><div class="ui-meter__fill" '
            f'style="width:{ratio * 100:.1f}%;background:{color}"></div></div></div>')


def pipeline_html(stages: Sequence[tuple[str, str]], *, current: int, failed: bool, completed: bool) -> str:
    """Horizontal ingestion stepper. ``stages`` are (key, label); every state has an icon, not only a colour."""
    parts: list[str] = []
    for i, (_, label) in enumerate(stages):
        if failed and i == current:
            cls, ico, spin = "fail", "error", False
        elif completed or i < current:
            cls, ico, spin = "done", "check", False
        elif i == current:
            cls, ico, spin = "now", "progress_activity", True
        else:
            cls, ico, spin = "todo", "radio_button_unchecked", False
        parts.append(f'<span class="ui-step ui-step--{cls}">{icon(ico, spin=spin)}{esc(label)}</span>')
        if i < len(stages) - 1:
            parts.append('<span class="ui-pipe__sep" aria-hidden="true">›</span>')
    return f'<div class="ui-pipe" role="list">{"".join(parts)}</div>'


def suggestions(options: Sequence[str], *, key: str, align: Literal["left", "center"] = "center") -> str | None:
    """Row of clickable example prompts. Returns the clicked text (one-shot), else None."""
    clicked: str | None = None
    with st.container(horizontal=True, horizontal_alignment=align, key="suggestions", gap="small"):
        for i, text in enumerate(options):
            if st.button(md(text), key=f"{key}-{i}", icon=":material/north_east:", type="secondary", wrap=True):
                clicked = text
    return clicked


def confirm_dialog(title: str, subject: str, message: str, action: Callable[..., None], *,
                   icon_name: str = "delete", confirm_label: str = "Delete permanently", option: str | None = None,
                   done: str = "") -> None:
    """Ask in a modal before a destructive action; on confirm run ``action`` and reload the page.

    Use this instead of ``st.popover`` for deletes. A popover keeps its open state in the browser across reruns, so
    after a delete it can still be open over the *next* row or card and aim its button at a different item. Here the
    target is fixed when the modal opens (build ``action`` with ``functools.partial`` so its arguments are bound at
    that moment) and the rerun closes the modal.

    ``subject`` names what will be removed, ``option`` adds one checkbox whose value is passed to ``action``, and
    ``done`` is the toast shown after success.
    """

    @st.dialog(title)
    def _ask() -> None:
        st.html(f'<div class="ui-subject">{icon(icon_name)}<span>{esc(subject)}</span></div>')
        st.markdown(message)
        checked = st.checkbox(option, key="dialog-option") if option else False
        cancel, confirm = st.columns(2)
        if cancel.button("Cancel", key="dialog-cancel", width="stretch"):
            st.rerun()
        if confirm.button(confirm_label, key="dialog-confirm", type="primary", icon=":material/delete:",
                          width="stretch"):
            try:
                if option:
                    action(checked)
                else:
                    action()
            except APIError as exc:
                handle_api_error(exc)
            else:
                if done:
                    st.toast(done)
                st.rerun()

    _ask()
