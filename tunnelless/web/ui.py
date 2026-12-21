"""GUI pages in NiceGUI (pure Python). The logic lives in app.App; this module only draws.
Performance criteria:
  - the geometry reaches the browser as cached binary STLs (one URL per solid), not
    through the websocket; recoloring only sends the color;
  - the global state is cached 1 s on the server (App.state) and every tab asks for it every 3 s;
  - the monitor refreshes every 4 s and only while the run is active;
  - no animations or transitions (CSS).
Login: handled by web/auth.py (middleware on the FastAPI app); here only the logout button.
Language and theme: cookies set by /prefs (app.py), read once per page (i18n.py). Every text
goes through t(), with the English text as key.
Own JavaScript: a single line (read the target and zoom of the viewer camera, which
ui.scene does not expose in get_camera).
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from nicegui import run, ui

from ..run import Run, is_active
from .app import NAME_RE, App, logo_file
from .i18n import LANGS, THEMES, prefs, set_client_prefs, t, theme

ACC, ACC2 = "#7a1426", "#9b1f35"
OK, BAD, WARN = "#5fd38d", "#ff3b30", "#ffb020"
ZC0 = {"fw": "#ffd400", "rw": "#b07cff", "fl": "#3fcf9f", "ch_main": "#d8d8d4", "ch_morro": "#9fd3ff",
       "ch_percy": "#ff9f40", "ch_rods": "#8c8c86", "fsw_wheel": "#2f6fd6", "fsw_rods": "#6fb6ff",
       "rsw_wheel": "#1f9e8a", "rsw_rods": "#7fe0d0"}
PAL = ["#e377c2", "#bcbd22", "#17becf", "#ff7f0e", "#9467bd", "#8c564b", "#7f7f7f"]
RED = "#ff2020"
WALL = {"stationary": ("#9a9a94", "Wall"), "rotating": ("#4aa8ff", "Rotating wall"),
        "ground": ("#ff8a3d", "Moving with the ground")}
STC = {"ok": ("#7c8a80", "Explicit rule"), "def": (WARN, "Default rule"), "bad": (RED, "Unassigned")}
# Names renamed when the project moved to English: runs made before keep the Spanish names,
# so side-by-side comparisons look the name up both ways.
LEGACY = {"bottom": "abajo", "left": "izquierda", "top": "arriba", "rear": "detras", "front": "delante",
          "E5_low_oq": "E5_oq_mala", "mesh_quality": "calidad_malla", "histogram": "histograma"}
LEGACY.update({v: k for k, v in list(LEGACY.items())})


def _alias(name: str, available) -> str | None:
    """name, or its old/new equivalent, if it is in available (scenes or cameras of the other run)."""
    if name in available:
        return name
    alt = LEGACY.get(name)
    return alt if alt in available else None


def css(p: dict) -> str:
    return f"""
*,*::before,*::after{{transition:none!important;animation:none!important;scroll-behavior:auto!important}}
body{{background:{p['bg']};color:{p['text']};font:14px/1.45 system-ui,"Segoe UI",Roboto,Arial,sans-serif}}
.q-header{{background:{p['panel']}!important;color:{p['text']}!important;border-bottom:1px solid {p['line']}}}
.mono{{font-family:ui-monospace,Consolas,monospace;font-variant-numeric:tabular-nums}}
.mute{{color:{p['mute']}}}
.pnl{{background:{p['panel']}}}
.pbg{{background:{p['bg']}}}
.stg{{background:{p['stage']}}}
.hov{{background:{p['hover']}}}
.bd{{border-color:{p['line']}!important}}
.bd2{{border-color:{p['line2']}!important}}
.card{{background:{p['panel']};border:1px solid {p['line']};border-radius:2px;padding:12px 14px}}
.wfh{{display:flex;align-items:center;gap:10px;width:100%;padding:10px 14px;min-height:44px;cursor:pointer;
  background:{p['panel']};border-bottom:1px solid {p['line']};color:{p['mute']};font-weight:600}}
.wfh:hover,.wfh.open{{background:{p['hover']};color:{p['text']}}}
.wn{{font:600 12px ui-monospace,Consolas,monospace;width:22px;height:22px;display:grid;place-items:center;border:1px solid {p['line']}}}
.wfh.open .wn{{border-color:{ACC2};color:{p['acct']}}}
.wfb{{padding:10px 16px 16px;border-bottom:1px solid {p['line']}}}
.h3{{font-size:13px;font-weight:600;color:{p['mute']};margin:14px 0 6px;border-top:1px solid {p['line']};padding-top:10px;width:100%}}
.it{{padding:3px 8px 3px 22px;cursor:pointer;font-size:13px;width:100%}}
.it:hover,.it.cur{{background:{p['line']}}}
.zh{{padding:4px 8px;background:{p['hover']};font-weight:600;font-size:13px;width:100%}}
.sw{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}}
table.t{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
table.t th{{text-align:left;font-weight:600;color:{p['mute']};font-size:13px;padding:6px 8px;border-bottom:1px solid {p['line']}}}
table.t td{{padding:4px 8px;font-family:ui-monospace,Consolas,monospace;font-size:13px;border-bottom:1px solid {p['line2']}}}
table.t .n{{text-align:right}}
.kpi .v{{font:600 26px ui-monospace,Consolas,monospace}}
.bar{{position:relative;height:14px;background:{p['line2']};border-radius:2px}}
.bar b{{position:absolute;top:0;bottom:0;border-radius:2px}}
.bar i{{position:absolute;left:50%;top:-3px;bottom:-3px;width:1px;background:#77776f}}
.gal{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:8px;width:100%}}
.gal img{{display:block;width:100%;aspect-ratio:16/9;object-fit:contain;background:#fff}}
.gal .pair{{grid-column:span 2;display:grid;grid-template-columns:1fr 1fr;gap:2px}}
.galv{{width:100%;display:grid;gap:2px}}
.galv.two{{grid-template-columns:1fr 1fr}}
.galv img{{display:block;width:100%;max-height:calc(100vh - 220px);object-fit:contain;background:#fff}}
.legend{{position:absolute;right:10px;top:10px;font-size:12px;background:{p['bg']}e6;border:1px solid {p['line']};padding:6px 9px;z-index:2}}
.hud{{position:absolute;left:12px;top:10px;font-size:13px;color:{p['mute']};z-index:2;pointer-events:none}}
.vtools{{position:absolute;left:12px;bottom:12px;z-index:2}}
.q-btn{{border-radius:2px}}
"""


def _zc(g: str | None, groups: list[str]) -> str:
    if not g:
        return RED
    return ZC0.get(g) or PAL[(groups.index(g) if g in groups else 0) % len(PAL)]


def human_size(n: float) -> str:
    for u in ("B", "kB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def f(x, d=3) -> str:
    try:
        return "—" if x is None or not math.isfinite(float(x)) else f"{float(x):.{d}f}"
    except (TypeError, ValueError):
        return "—"


def status_text(r: dict) -> str:
    s = r.get("status") or ""
    if s == "done":
        return t("finished")
    if s == "queued":
        return t("queued")
    if s == "cancelled":
        return t("cancelled")
    if s.startswith("failed"):
        return t("error in {stage}").format(stage=t(s.split(":", 1)[-1]))
    if s.startswith("running"):
        st = s.split(":", 1)[-1]
        it = f" {r['iteration']}/{r.get('iterations') or '?'}" if st == "solve" and r.get("iteration") else ""
        return t(st) + it
    return s


def mount(api: FastAPI) -> None:
    core: App = api.state.core
    _pages(core)
    logo = logo_file()
    ui.run_with(api, title="Tunnelless", dark=None, favicon=logo or "▲", show_welcome_message=False)


def _g5() -> str:
    """Grey of the secondary outline buttons, readable on both themes."""
    return "grey-5" if theme() == "dark" else "grey-8"


def _input_props(extra: str = "") -> str:
    """Quasar props of the text inputs (dark comes from the page theme, see _frame)."""
    return ("dense outlined " + extra).strip()


# ---------------------------------------------------------------------------- common frame
def _frame(core: App, active: str):
    req = ui.context.client.request
    lang, th = prefs(req.cookies)
    set_client_prefs(lang, th)
    p = THEMES[th]
    ui.dark_mode(th == "dark")
    ui.add_css(css(p))
    ui.colors(primary=ACC, secondary=ACC2, accent=p["acct"], positive=OK, negative=BAD, warning=WARN)
    ui.query(".nicegui-content").classes("p-0 gap-0")
    here = req.url.path + (f"?{req.url.query}" if req.url.query else "")

    def go_prefs(**kw):
        q = "&".join(f"{k}={v}" for k, v in kw.items())
        ui.navigate.to(f"/prefs?{q}&next={quote(here, safe='')}")

    on, off = p["btn_on"], p["btn_off"]
    with ui.header().classes("items-center gap-1 px-4 py-1"):
        logo = logo_file(th)
        if logo:
            ui.html(f'<img src="/assets/{logo.name}" alt="" style="height:22px;display:block">', sanitize=False)
        ui.label("Tunnelless").classes("text-base font-bold mr-4")
        for key, text in (("new", t("New run")), ("runs", t("Runs"))):
            b = ui.button(text, on_click=lambda k=key: ui.navigate.to("/" + k)).props(
                "flat no-caps dense " + (f"color={on}" if active == key else f"color={off}"))
            b.classes("px-3" + (" hov" if active == key else ""))
        ui.space()
        with ui.row().classes("items-center gap-2 text-[13px] mute"):
            dot = ui.element("span").classes("inline-block w-[9px] h-[9px] rounded-full")
            wlabel = ui.label("Worker: —")
        with ui.button(LANGS[lang]["short"]).props(f"flat dense no-caps color={off}").classes("ml-2 text-[12px]"):
            with ui.menu():
                for k, v in LANGS.items():
                    ui.menu_item(v["name"], on_click=lambda k=k: go_prefs(lang=k)).classes(
                        "font-semibold" if k == lang else "")
        ui.button(icon="light_mode" if th == "dark" else "dark_mode",
                  on_click=lambda: go_prefs(theme="light" if th == "dark" else "dark")).props(
            f"flat dense color={off}").tooltip(t("Light theme") if th == "dark" else t("Dark theme"))
        ui.button(icon="settings", on_click=lambda: ui.navigate.to("/settings")).props(
            "flat dense" + (f" color={on}" if active == "settings" else f" color={off}"))
        user = req.session.get("user") if "session" in req.scope else None
        if user:
            ui.label(user).classes("text-[13px] mute ml-3")
            ui.button(icon="logout", on_click=lambda: ui.navigate.to("/logout")).props(f"flat dense color={off}")

    def tick():
        st = core.state()
        w = st["worker"]
        alive = bool(w and w.get("alive"))
        dot.style(f"background:{OK if alive else BAD}")
        cur = next((r for r in st["runs"] if (r["status"] or "").startswith("running")), None)
        txt = "Worker: " + ((t("idle") if not cur else f"{cur['name']} {status_text(cur)}") if alive else t("stopped"))
        if alive and w.get("dry_run"):
            txt += " (dry-run)"
        q = sum(r["status"] == "queued" for r in st["runs"])
        wlabel.text = txt + (" · " + t("{n} queued").format(n=q) if q else "")
    tick()
    ui.timer(3.0, tick)
    return tick


# ---------------------------------------------------------------------------- pages
def _pages(core: App) -> None:

    @ui.page("/")
    def index():
        ui.navigate.to("/runs")

    # old (Spanish) addresses, in case they are bookmarked
    @ui.page("/nuevo")
    def old_new(clone: str = ""):
        ui.navigate.to("/new" + (f"?clone={quote(clone, safe='/')}" if clone else ""))

    @ui.page("/ajustes")
    def old_settings():
        ui.navigate.to("/settings")

    @ui.page("/runs")
    def runs_page():
        _frame(core, "runs")
        with ui.column().classes("w-full max-w-[1400px] mx-auto px-6 py-4 gap-3"):
            ui.label(t("Runs")).classes("text-xl font-semibold")
            with ui.row().classes("items-center gap-2"):
                ui.button(t("New run"), on_click=lambda: ui.navigate.to("/new")).props("no-caps unelevated")
                filt = ui.input(placeholder=t("Filter")).props(_input_props()).classes("w-72")
                state = ui.select({"": t("All"), "done": t("finished"), "running": t("running"), "queued": t("queued"),
                                   "failed": t("error"), "cancelled": t("cancelled"), "hidden": t("deleted")},
                                  value="").props(_input_props())
            cols = [{"name": n, "label": l, "field": n, "align": a, "sortable": True} for n, l, a in (
                ("name", t("Run"), "left"), ("project", t("Project"), "left"), ("step", t("Geometry"), "left"),
                ("note", t("Note"), "left"), ("status", t("Status"), "left"), ("CL", "CL", "right"),
                ("CD", "CD", "right"), ("LD", "L/D", "right"), ("bal", t("Front bal."), "right"),
                ("date", t("Date"), "left"))]
            table = ui.table(columns=cols, rows=[], row_key="key", pagination=0).props(
                "dense flat separator=horizontal hide-bottom").classes("w-full mono")
            table.on("rowClick", lambda e: ui.navigate.to("/run/" + e.args[1]["key"]))

            def fill():
                st = core.state()
                q, fs = (filt.value or "").lower(), state.value or ""
                rows = []
                for r in sorted(st["runs"], key=lambda r: str(r.get("queued") or r.get("created") or r["id"]), reverse=True):
                    if q and q not in f"{r['name']} {r['note']} {r['step']} {r['project']}".lower():
                        continue
                    if r.get("hidden") != (fs == "hidden"):
                        continue
                    if fs and fs != "hidden" and not (r["status"] or "").startswith(fs):
                        continue
                    rows.append({"key": r["key"], "name": r["name"] + (" ★" if st["reference"] == r["key"] else ""),
                                 "project": r["project"], "step": r["step"] or "", "note": r["note"] or "",
                                 "status": status_text(r) + (" · dry-run" if r.get("dry_run") else ""),
                                 "CL": f(r["CL"]), "CD": f(r["CD"]), "LD": f(r["LD"], 2),
                                 "bal": "—" if r["balance"] is None else f"{100 * r['balance']:.1f} %",
                                 "date": (r.get("queued") or r.get("created") or "").replace("T", " ")[:16]})
                if rows != table.rows:
                    table.rows = rows
                    table.update()
            filt.on_value_change(fill)
            state.on_value_change(fill)
            fill()
            ui.timer(3.0, fill)

    @ui.page("/run/{project}/{rid}")
    def run_page(project: str, rid: str):
        _frame(core, "runs")
        try:
            run0 = core.run_by_key(project, rid)
        except HTTPException:
            ui.label(t("Run not found")).classes("p-6")
            return
        RunPage(core, run0).build()

    @ui.page("/new")
    async def new_page(clone: str = ""):
        _frame(core, "new")
        page = NewRun(core)
        page.build()
        # when the page closes (after the reconnection margin) its uploaded STEP is deleted
        ui.context.client.on_delete(lambda: core.release_uploads(id(page)))
        if clone:
            await page.load_clone(clone)

    @ui.page("/settings")
    def settings_page():
        _frame(core, "settings")
        texts = core.settings()
        cur = {"name": "case"}
        with ui.column().classes("w-full max-w-[1400px] mx-auto px-6 py-4 gap-2"):
            ui.label(t("Settings")).classes("text-xl font-semibold")
            tog = ui.toggle({k: f"{k}.yaml" for k in texts}, value="case").props("no-caps dense unelevated")
            area = ui.textarea(value=texts["case"]).props("outlined spellcheck=false").classes(
                "w-full mono").style("font-size:12.5px")
            area.props('input-style="min-height:68vh;white-space:pre"')
            with ui.row().classes("items-center gap-3"):
                msg = ui.label("").classes("text-[13px]")

                req = ui.context.client.request
                user = req.session.get("user") if "session" in req.scope else None

                async def save():
                    msg.text = t("Saving…")
                    msg.classes(replace="text-[13px] mute")
                    try:  # in a thread: the push can take a few seconds
                        st = await run.io_bound(core.save_settings, cur["name"], area.value, user)
                        texts[cur["name"]] = area.value
                        msg.text = t(st)
                        msg.classes(replace="text-[13px] " + ("text-negative" if "failed" in st else "text-positive"))
                    except ValueError as e:
                        msg.text = t(str(e))
                        msg.classes(replace="text-[13px] text-negative")
                ui.button(t("Save"), on_click=save).props("no-caps unelevated")
                msg.move(target_index=-1)  # message to the right of the button

            def switch(e):
                texts[cur["name"]] = area.value
                cur["name"] = e.value
                area.value = texts[e.value]
                msg.text = ""
            tog.on_value_change(switch)


# ---------------------------------------------------------------------------- run page
class RunPage:
    def __init__(self, core: App, run: Run):
        self.core = core
        self.key = core.key(run)
        self.d = core.detail(run)
        self.tab = "res" if self._done() else "mon"

    def _done(self) -> bool:
        return bool((self.d.get("results") or {}).get("summary"))

    def build(self):
        with ui.column().classes("w-full max-w-[1400px] mx-auto px-6 py-4 gap-3"):
            with ui.row().classes("w-full items-start justify-between border-b bd pb-2"):
                with ui.column().classes("gap-0"):
                    with ui.row().classes("gap-1 text-[13px]"):
                        ui.link(t("Runs"), "/runs").classes("mute")
                        ui.label("/ " + self.d["summary"]["project"]).classes("mute")
                    self.title = ui.label().classes("text-xl font-semibold")
                    self.sub = ui.label().classes("mute text-[13px]")
                with ui.row().classes("gap-2"):
                    btn = "no-caps dense outline color=grey-" + ("5" if theme() == "dark" else "8")
                    self.b_star = ui.button("★ " + t("Reference"), on_click=self.star).props(btn)
                    self.b_clone = ui.button(t("Clone"), on_click=lambda: ui.navigate.to("/new?clone=" + self.key)).props(btn)
                    ui.button(t("Download"), on_click=self.download).props(btn)
                    self.b_requeue = ui.button(t("Requeue"), on_click=self.requeue).props(btn)
                    self.b_cancel = ui.button(t("Cancel run"), on_click=self.cancel).props("no-caps dense outline color=negative")
                    self.b_hide = ui.button(t("Delete"), on_click=self.hide).props("no-caps dense outline color=negative")
                    self.b_unhide = ui.button(t("Restore"), on_click=self.unhide).props(btn)
            self.tog = ui.toggle({"mon": t("Monitor"), "res": t("Results")}, value=self.tab,
                                 on_change=lambda e: self.show(e.value)).props("no-caps dense unelevated")
            self.mon = ui.column().classes("w-full gap-3")
            self.res = ui.column().classes("w-full gap-3")
        self.build_monitor()
        self.header()
        self.show(self.tab)
        ui.timer(4.0, self.refresh)

    def header(self):
        s = self.d["summary"]
        ref = self.core.state()["reference"]
        self.title.text = s["name"] + (" ★" if ref == self.key else "")
        parts = [s.get("step") or "", status_text(s), (s.get("queued") or s.get("created") or "").replace("T", " ")[:16],
                 s.get("note") or "", "dry-run" if s.get("dry_run") else ""]
        self.sub.text = " · ".join(p for p in parts if p)
        self.b_cancel.visible = is_active(s["status"])
        self.b_clone.visible = bool(s.get("step"))
        self.b_requeue.visible = not is_active(s["status"]) and not self.d["meta"].get("synthetic") and s["status"] != "done"
        self.b_star.visible = s["status"] == "done" and ref != self.key and not s.get("hidden")
        self.b_hide.visible = not is_active(s["status"]) and not s.get("hidden")
        self.b_unhide.visible = bool(s.get("hidden"))
        if s.get("hidden"):
            self.sub.text = t("deleted") + " · " + self.sub.text

    def show(self, tab: str):
        if tab == "res" and not self._done():
            tab = "mon"
            self.tog.value = "mon"
        self.tab = tab
        self.mon.visible = tab == "mon"
        self.res.visible = tab == "res"
        if tab == "res" and not getattr(self, "_res_built", False):
            self.build_results()

    def refresh(self):
        if not is_active(self.d["summary"]["status"]):
            return
        was_done = self._done()
        self.d = self.core.detail(self.core.run_by_key(*self.key.split("/", 1)))
        self.header()
        self.update_monitor()
        if (self._done() and not was_done) or not is_active(self.d["summary"]["status"]):
            self._res_built = False
            if self._done():
                self.tog.value = "res"
                self.show("res")

    # ------------------------------------------------------------------ actions
    def star(self):
        self.core.set_reference(self.core.run_by_key(*self.key.split("/", 1)))
        ui.navigate.reload()

    async def download(self):
        run_ = self.core.run_by_key(*self.key.split("/", 1))
        sizes = {k: sum(p.stat().st_size for p in self.core.download_files(run_, k == "res", k == "cas"))
                 for k in ("res", "cas")}
        with ui.dialog() as dlg, ui.card().classes("gap-2"):
            ui.label(t("Download")).classes("font-semibold")
            c_res = ui.checkbox(f"{t('Results')} ({human_size(sizes['res'])})", value=sizes["res"] > 0).props("dense")
            c_cas = ui.checkbox(f"{t('Case')} .cas/.dat ({human_size(sizes['cas'])})", value=False).props("dense")
            c_res.enabled, c_cas.enabled = sizes["res"] > 0, sizes["cas"] > 0
            with ui.row():
                b = ui.button(t("Download"), on_click=lambda: dlg.submit((c_res.value, c_cas.value))).props(
                    "no-caps unelevated")
                ui.button(t("Back"), on_click=lambda: dlg.submit(None)).props("no-caps flat")
            b.bind_enabled_from(c_res, "value", backward=lambda v: v or c_cas.value)
            c_cas.on_value_change(lambda: setattr(b, "enabled", c_res.value or c_cas.value))
        sel = await dlg
        if sel and any(sel):
            p, r = self.key.split("/", 1)
            ui.download.from_url(f"/api/runs/{quote(p)}/{quote(r)}/download?results={str(sel[0]).lower()}"
                                 f"&case={str(sel[1]).lower()}")

    async def hide(self):
        with ui.dialog() as dlg, ui.card():
            ui.label(t("Delete the run from the GUI? The folder is kept on disk."))
            with ui.row():
                ui.button(t("Delete"), on_click=lambda: dlg.submit(True)).props("no-caps unelevated color=negative")
                ui.button(t("Back"), on_click=lambda: dlg.submit(False)).props("no-caps flat")
        if await dlg:
            try:
                self.core.set_hidden(self.core.run_by_key(*self.key.split("/", 1)), True)
            except HTTPException as e:
                ui.notify(t(str(e.detail)), type="negative")
                return
            ui.navigate.to("/runs")

    def unhide(self):
        self.core.set_hidden(self.core.run_by_key(*self.key.split("/", 1)), False)
        ui.navigate.reload()

    def requeue(self):
        self.core.requeue(self.core.run_by_key(*self.key.split("/", 1)))
        ui.navigate.reload()

    async def cancel(self):
        with ui.dialog() as dlg, ui.card():
            ui.label(t("Cancel the run? If it is running, Fluent is closed."))
            with ui.row():
                ui.button(t("Cancel run"), on_click=lambda: dlg.submit(True)).props("no-caps unelevated color=negative")
                ui.button(t("Back"), on_click=lambda: dlg.submit(False)).props("no-caps flat")
        if await dlg:
            try:
                self.core.cancel(self.core.run_by_key(*self.key.split("/", 1)))
            except HTTPException as e:
                ui.notify(t(str(e.detail)), type="negative")

    # ------------------------------------------------------------------ monitor
    @staticmethod
    def _chart_opts(log: bool) -> dict:
        p = THEMES[theme()]
        return {"animation": False, "backgroundColor": "transparent", "grid": {"left": 56, "right": 12, "top": 28, "bottom": 26},
                "legend": {"top": 0, "textStyle": {"color": p["mute"]}, "itemWidth": 14},
                "tooltip": {"trigger": "axis"},
                "xAxis": {"type": "value", "axisLabel": {"color": p["mute"]}, "splitLine": {"show": False}},
                "yAxis": {"type": "log" if log else "value", "scale": True, "axisLabel": {"color": p["mute"]},
                          "splitLine": {"lineStyle": {"color": p["line"]}}},
                "series": []}

    def build_monitor(self):
        with self.mon:
            with ui.row().classes("w-full gap-4 no-wrap"):
                with ui.column().classes("card flex-1 gap-1"):
                    ui.label(t("Residuals")).classes("font-semibold")
                    self.c_res = ui.echart(self._chart_opts(True)).classes("w-full h-[240px]")
                with ui.column().classes("card flex-1 gap-1"):
                    self.c_mon_t = ui.label(t("CL and CD")).classes("font-semibold")
                    self.c_mon = ui.echart(self._chart_opts(False)).classes("w-full h-[240px]")
            ui.label("Log").classes("font-semibold")
            self.logarea = ui.scroll_area().classes("w-full h-[340px] card p-0")
            with self.logarea:
                self.log = ui.label().classes("mono text-[12px] whitespace-pre")
        self.update_monitor()

    def update_monitor(self):
        m = self.d["monitor"]
        r = m["residuals"]
        self.c_res.options["series"] = [{"name": k, "type": "line", "showSymbol": False, "lineStyle": {"width": 1.2},
                                         "data": [[x, v] for x, v in zip(r["iter"], r[k]) if v and v > 0]}
                                        for k in r if k != "iter"] if r else []
        self.c_res.update()
        c = m["coefficients"]
        keys = [k for k in c if k != "iter"]
        self.c_mon_t.text = t("CL and CD") if "CL" in c else t("Lift and drag (N)")
        self.c_mon.options["series"] = [{"name": k, "type": "line", "showSymbol": False, "lineStyle": {"width": 1.2},
                                         "data": list(zip(c["iter"], c[k]))} for k in keys]
        self.c_mon.update()
        if self.log.text != self.d["log"]:
            self.log.text = self.d["log"] or ""
            self.logarea.scroll_to(percent=1.0)

    # ------------------------------------------------------------------ results
    def build_results(self):
        self._res_built = True
        self.res.clear()
        d = self.d
        st = self.core.state()
        cmp_key = (d["meta"].get("gui") or {}).get("compare_to") or st["reference"]
        R = None
        if cmp_key and cmp_key != self.key:
            try:
                R = self.core.detail(self.core.run_by_key(*cmp_key.split("/", 1)))
            except HTTPException:
                R = None
        s = d["results"]["summary"]
        rs = (R or {}).get("results", {}) or {}
        rs = rs.get("summary") or {}
        groups = self.core.gui_config()["groups"]
        mute = THEMES[theme()]["mute"]
        K = [("CL", s.get("CL"), rs.get("CL"), 3, -1), ("CD", s.get("CD"), rs.get("CD"), 3, -1),
             ("L/D", s.get("efficiency_L_D"), rs.get("efficiency_L_D"), 2, 1),
             (t("Front balance (%)"), _pct(s.get("front_balance")), _pct(rs.get("front_balance")), 1, 0),
             ("CLA (m²)", s.get("CLA_m2"), rs.get("CLA_m2"), 3, -1),
             (t("Mean y+"), s.get("yplus_avg"), rs.get("yplus_avg"), 1, 0)]
        with self.res:
            with ui.grid(columns=6).classes("w-full gap-2"):
                for lab, v, r, dd, sg in K:
                    with ui.column().classes("card kpi gap-0"):
                        ui.label(lab).classes("mute text-[13px]")
                        ui.label(f(v, dd)).classes("v")
                        if v is not None and r is not None:
                            dl = v - r
                            good = None if sg == 0 else sg * dl > 0
                            ui.label(f"{'+' if dl > 0 else ''}{f(dl, dd)} {t('vs reference')}").classes(
                                "text-[13px]").style(f"color:{mute if good is None else OK if good else BAD}")
            G = d["results"]["groups"]
            tot = G.get("total", {})
            names = [g for g in G if g != "total"]
            lift = tot.get("lift_N") or 0.0
            rows = "".join(
                f"<tr><td><span class='sw' style='background:{_zc(g, groups)}'></span>{html.escape(g)}</td>"
                f"<td class='n'>{f(G[g].get('lift_N'), 2)}</td><td class='n'>{f(G[g].get('drag_N'), 2)}</td>"
                f"<td class='n'>{f(100 * G[g]['lift_N'] / lift, 1) if lift and G[g].get('lift_N') is not None else '—'}</td>"
                f"<td class='n'>{f(G[g].get('yplus_avg'), 1)}</td></tr>" for g in names)
            rows += (f"<tr><td><b>Total</b></td><td class='n'><b>{f(tot.get('lift_N'), 2)}</b></td>"
                     f"<td class='n'><b>{f(tot.get('drag_N'), 2)}</b></td><td class='n'>100.0</td>"
                     f"<td class='n'>{f(tot.get('yplus_avg'), 1)}</td></tr>")
            ssum = sum(G[g].get("lift_N") or 0 for g in names) - lift
            with ui.row().classes("w-full gap-4 no-wrap items-start"):
                with ui.column().classes("card flex-1 gap-1"):
                    ui.label(t("Forces per zone (half car)")).classes("font-semibold")
                    ui.html(f"<table class='t'><thead><tr><th>{t('Zone')}</th><th class='n'>Fz (N)</th>"
                            f"<th class='n'>Fx (N)</th><th class='n'>{t('% load')}</th><th class='n'>{t('Mean y+')}</th>"
                            "</tr></thead><tbody>" + rows + "</tbody></table>", sanitize=False).classes("w-full")
                    ui.label(f"Σ {t('zones')} − total: ΔFz = {ssum:.1e} N").classes("mute text-[13px]")
                if R and R.get("results", {}).get("groups"):
                    RG = R["results"]["groups"]
                    dz = [(g, (G[g].get("lift_N") or 0) - ((RG.get(g) or {}).get("lift_N") or 0)) for g in names]
                    mx = max([abs(v) for _, v in dz] + [1e-9])
                    bars = "".join(
                        f"<div style='display:grid;grid-template-columns:90px 1fr 70px;gap:8px;align-items:center;font-size:13px;margin:4px 0'>"
                        f"<span>{html.escape(g)}</span><span class='bar'><i></i><b style='background:{OK if v < 0 else BAD};"
                        f"left:{50 - abs(v) / mx * 50 if v < 0 else 50}%;width:{abs(v) / mx * 50}%'></b></span>"
                        f"<span class='mono' style='text-align:right'>{'+' if v > 0 else ''}{f(v, 2)}</span></div>" for g, v in dz)
                    with ui.column().classes("card flex-1 gap-1"):
                        ui.label(t("ΔFz per zone relative to the reference (N)")).classes("font-semibold")
                        ui.html(bars, sanitize=False).classes("w-full")
            ui.label(t("Images")).classes("font-semibold mt-2")
            imgs = d["images"]
            if not imgs:
                ui.label(t("No images")).classes("mute")
                return
            rimgs = (R or {}).get("images") or {}
            with ui.row().classes("items-center gap-3"):
                sc = ui.toggle(list(imgs), value=list(imgs)[0]).props("no-caps dense unelevated")
                mode = ui.toggle({"mos": t("Mosaic"), "gal": t("Gallery")}, value="mos").props("no-caps dense unelevated")
                side = ui.checkbox(t("Side by side with the reference")).props("dense")
                side.visible = bool(R)
            box = ui.column().classes("w-full gap-2")
            pos = {"i": 0}
            src = lambda k, scn, c: f"/api/runs/{k}/file/post/{scn}/{c}.png"  # noqa: E731

            def ref_scene(scn: str) -> str | None:
                return _alias(scn, rimgs) if side.value and R else None

            def img(k, scn, c):
                return ui.element("img").props(f'src="{src(k, scn, c)}" loading=lazy')

            def ref_img(rk, rscn, c):
                rc = _alias(c, rimgs[rscn])
                return img(rk, rscn, rc) if rc else ui.element("span")

            def draw():
                scn = sc.value
                cams = imgs[scn]
                rscn = ref_scene(scn)
                both = rscn is not None
                rk = R["summary"]["key"] if R else None
                box.clear()
                with box:
                    if mode.value == "mos":
                        with ui.element("div").classes("gal"):
                            for c in cams:
                                with ui.element("figure").classes("pair" if both else "").style("margin:0"):
                                    img(self.key, scn, c)
                                    if both:
                                        ref_img(rk, rscn, c)
                                    ui.label(c).classes("mute text-[12px]").style(
                                        "grid-column:span 2" if both else "")
                        return
                    i = pos["i"] = pos["i"] % len(cams)
                    c = cams[i]
                    with ui.row().classes("items-center gap-2"):
                        ui.button(icon="chevron_left", on_click=lambda: step(-1)).props("flat dense")
                        ui.label(f"{i + 1} / {len(cams)}").classes("mono text-[13px]")
                        ui.button(icon="chevron_right", on_click=lambda: step(1)).props("flat dense")
                        ui.label(c).classes("text-[13px]")
                    with ui.element("div").classes("galv" + (" two" if both else "")):
                        img(self.key, scn, c)
                        if both:
                            ref_img(rk, rscn, c)
                    # preload the next one so the step is instantaneous
                    img(self.key, scn, cams[(i + 1) % len(cams)]).style("display:none")

            def step(dv: int):
                pos["i"] += dv
                draw()

            def key(e):
                if (mode.value == "gal" and self.res.visible and e.action.keydown and not e.action.repeat
                        and (e.key.arrow_left or e.key.arrow_right)):
                    step(-1 if e.key.arrow_left else 1)

            ui.keyboard(on_key=key, ignore=["input", "select", "textarea"])
            sc.on_value_change(lambda: (pos.update(i=0), draw()))
            mode.on_value_change(draw)
            side.on_value_change(draw)
            draw()


def _pct(v):
    return None if v is None else 100 * v


# ---------------------------------------------------------------------------- new run
class NewRun:
    STEPS = [("geo", "Geometry and names"), ("case", "Case: mesh and solver"), ("post", "Post-processing"),
             ("cams", "Cameras"), ("rev", "Review and enqueue")]

    def __init__(self, core: App):
        self.core = core
        self.cfg = core.gui_config()
        self.rep: dict | None = None
        self.parts: list[dict] = []
        self.objs: dict[int, object] = {}
        self.color = "zone"
        self.half = False
        self.onlybad = False
        self.sel: int | None = None
        self.confirmed = False
        self.tpl = "base"
        self.fields: dict = {}
        self.scn = {s: True for s in self.cfg["scenes"]}
        self.cam_mode = "def"
        self.custom_cams: dict | None = None
        self.cam_off: set[str] = set()
        self.step: str | None = None

    # ------------------------------------------------------------------ layout
    def build(self):
        with ui.row().classes("w-full no-wrap gap-0").style("height:calc(100vh - 52px)"):
            with ui.column().classes("gap-0 h-full overflow-y-auto pnl border-r bd").style(
                    "width:430px;min-width:430px"):
                self.heads, self.bodies, self.marks, self.tips = {}, {}, {}, {}
                for i, (k, title) in enumerate(self.STEPS, 1):
                    with ui.element("div").classes("wfh") as h:
                        ui.html(f"<span class='wn'>{i}</span>", sanitize=False)
                        ui.label(t(title)).classes("flex-1")
                        self.marks[k] = ui.label("").classes("text-base font-bold")
                        with self.marks[k]:
                            self.tips[k] = ui.tooltip("")
                    h.on("click", lambda k=k: self.open(k))
                    self.heads[k] = h
                    self.bodies[k] = ui.column().classes("wfb w-full gap-1 pbg")
            self.stage = ui.element("div").classes("relative h-full flex-1 stg")
        self.build_geo()
        self.build_case()
        self.build_post()
        self.build_cams()
        self.build_rev()
        self.build_stage()
        self.open("geo")

    def open(self, k: str):
        self.step = None if self.step == k and self.bodies[k].visible else k
        for key, b in self.bodies.items():
            b.visible = key == self.step
            self.heads[key].classes(add="open" if key == self.step else "", remove="" if key == self.step else "open")
        if self.step == "case":
            self.draw_case()
        elif self.step == "cams":
            self.draw_cams()
        elif self.step == "rev":
            self.draw_rev()
        self.status()

    def status(self):
        nc, ns = len(self.cameras_on()), sum(self.scn.values())
        nbad = sum(p["status"] == "bad" for p in self.parts)
        g = bool(self.rep) and not self.rep["blocked"] and self.confirmed
        st = {"geo": (g, t("no STEP") if not self.rep else t("{n} parts without zone").format(n=nbad)
                      if self.rep["blocked"] else t("confirmed") if g else t("not confirmed")),
              "case": (True, t("{n} changes over {tpl}").format(n=len(self.fields), tpl=self.tpl)
                       if self.fields else self.tpl),
              "post": (ns > 0, t("{n} scenes").format(n=ns)), "cams": (nc > 0, t("{n} cameras").format(n=nc)),
              "rev": (g and ns > 0 and nc > 0 and self.valid_names(), t("{n} images").format(n=nc * ns))}
        for k, (ok, tip) in st.items():
            m = self.marks[k]
            m.text = "✓" if ok else "✗"
            m.style(f"color:{OK if ok else BAD}")
            self.tips[k].text = tip
        if hasattr(self, "b_enqueue"):
            self.b_enqueue.enabled = st["rev"][0]
        if hasattr(self, "ccount"):
            self.ccount.text = f"{nc} × {ns} = " + t("{n} images").format(n=nc * ns)

    # ------------------------------------------------------------------ 1 geometry
    def build_geo(self):
        with self.bodies["geo"]:
            self.upload = ui.upload(on_upload=self.on_upload, auto_upload=True, max_files=1).props(
                'accept=".step,.stp,.STEP,.STP" flat bordered label="STEP"').classes("w-full")
            self.upmsg = ui.label("").classes("text-[13px]")
            self.geobody = ui.column().classes("w-full gap-1")
            self.geobody.visible = False

    async def on_upload(self, e):
        name = Path(e.file.name or "geometry.step").name
        if not name.lower().endswith((".step", ".stp")):
            self.upmsg.text = t("A .step or .stp file is expected")
            return
        tmp = self.core.runs_dir / "_uploads" / "_tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        dest = tmp / name
        await e.file.save(dest)
        self.upmsg.text = t("Reading {name}…").format(name=name)
        self.upmsg.classes(replace="text-[13px] mute")
        try:
            rep = await run.io_bound(self.core.analyze_step, dest)
        except Exception as ex:  # noqa: BLE001
            self.upmsg.text = t("Could not read the STEP: {error}").format(error=ex)
            self.upmsg.classes(replace="text-[13px] text-negative")
            return
        finally:
            dest.unlink(missing_ok=True)
        self.upload.reset()
        self.upmsg.text = ""
        self.load_report(rep)

    def load_report(self, rep: dict):
        self.core.hold_upload(rep["sha256"], id(self))
        self.rep = rep
        self.parts = [dict(p, i=i) for i, p in enumerate(rep["parts"])]
        self.confirmed = False
        self.sel = None
        self.custom_cams, self.cam_mode = None, "def"
        if not self.rname.value:
            self.rname.value = Path(rep["step"]).stem
        self.load_scene()
        self.draw_geo()
        self.fit()

    def draw_geo(self):
        rep, groups = self.rep, self.cfg["groups"]
        self.geobody.clear()
        self.geobody.visible = True
        with self.geobody:
            ui.label(t("Checks")).classes("h3")
            for c in rep["checks"]:
                sym, col = {"ok": ("✓", OK), "bad": ("✗", BAD), "warn": ("!", WARN)}[c["level"]]
                with ui.row().classes("w-full no-wrap gap-2 border-b bd2 py-1"):
                    ui.label(sym).classes("font-bold w-4 text-center").style(f"color:{col}")
                    with ui.column().classes("gap-0"):
                        ui.label(t(c["tpl"]).format(**c["args"]) if "tpl" in c else c["text"])
                        for dline in c["detail"][:12]:
                            ui.label(dline).classes("mute text-[12px]")
            self.selbox = ui.column().classes("w-full card gap-0 mt-2")
            ui.label(t("Parts per zone")).classes("h3")
            byg: dict[str, list[dict]] = {}
            for p in self.parts:
                byg.setdefault(p["group"] or "_bad", []).append(p)
            order = ["_bad"] + groups + [g for g in byg if g != "_bad" and g not in groups]
            with ui.column().classes("w-full gap-0 border bd max-h-[340px] overflow-y-auto"):
                self.items = {}
                for g in order:
                    if g not in byg:
                        continue
                    lab = f"<span style='color:#ff3b30'>{t('Unassigned')}</span>" if g == "_bad" else html.escape(g)
                    ui.html(f"<span class='sw' style='background:{_zc(None if g == '_bad' else g, groups)}'></span>{lab}"
                            f" <span class='mute' style='float:right'>{len(byg[g])}</span>", sanitize=False).classes("zh")
                    for p in byg[g]:
                        tag = {"bad": t("no rule"), "def": t("default")}.get(p["status"], p["selection"] or "")
                        col = {"bad": BAD, "def": WARN}.get(p["status"], THEMES[theme()]["mute"])
                        it = ui.html(f"{html.escape(p['component'])} / <b>{html.escape(p['solid'])}</b>"
                                     f"<span style='float:right;font-size:11px;color:{col}'>{html.escape(tag)}</span>",
                                     sanitize=False).classes("it")
                        it.on("click", lambda i=p["i"]: self.select(i))
                        self.items[p["i"]] = it
            ui.label(t("Derived quantities")).classes("h3")
            self.derived = ui.column().classes("w-full gap-0")
            self.b_confirm = ui.button(t("Confirm"), on_click=self.confirm).props("no-caps unelevated").classes("w-full mt-3")
            self.b_confirm.enabled = not rep["blocked"]
        self.draw_sel()
        self.draw_derived()
        self.status()

    def confirm(self):
        self.confirmed = True
        self.open("case")

    def select(self, i: int | None):
        prev = self.sel
        self.sel = i
        for j in (prev, i):
            if j is not None and j in self.items:
                self.items[j].classes(add="cur" if j == i else "", remove="" if j == i else "cur")
        self.draw_sel()
        self.paint([j for j in (prev, i) if j is not None])

    def draw_sel(self):
        box = self.selbox
        box.clear()
        p = self.parts[self.sel] if self.sel is not None else None
        box.visible = p is not None
        if not p:
            return
        with box:
            ui.html(f"<b>{html.escape(p['solid'])}</b> <span class='mute'>{html.escape(p['component'])}</span>", sanitize=False)
            rows = [("Family", p["family"] or t("none")), ("Fluent zone", p["selection"] or t("unassigned")),
                    ("Force group", p["group"] or "—"), ("Boundary", t(WALL.get(p["wall"], (0, p["wall"]))[1])),
                    ("Rule", p["rule"]), ("y ≥ 0", t("yes") if p["kept"] else t("no (clipped)"))]
            ui.html("<table class='t' style='font-size:13px'>" + "".join(
                f"<tr><td class='mute' style='font-family:inherit;border:0'>{t(a)}</td><td style='font-family:inherit;border:0;"
                f"{'color:#ff3b30' if p['status'] == 'bad' and a in ('Rule', 'Fluent zone') else ''}'>{html.escape(str(b))}</td></tr>"
                for a, b in rows) + "</table>", sanitize=False)

    def _drow(self, label: str, value: str, unit: str, info: str | None = None):
        with ui.row().classes("w-full no-wrap items-center gap-2 text-[13px] border-b bd2 py-[2px]"):
            ui.label(label).classes("mute flex-1")
            if info:
                ui.icon("info_outline", size="14px").classes("mute").tooltip(info)
            ui.label(value).classes("mono w-40 text-right")
            ui.label(unit).classes("mute w-12")

    def _U(self) -> float:
        return float(self.fields.get("U", self._fval("U")))

    def draw_derived(self):
        if not self.rep:
            return
        d, U = self.rep["derived"], self._U()
        b = d["bbox"]
        self.derived.clear()
        with self.derived:
            self._drow("x min / max", f"{b[0]:.1f} / {b[3]:.1f}", "mm")
            self._drow("y min / max", f"{b[1]:.1f} / {b[4]:.1f}", "mm")
            self._drow("z min / max", f"{b[2]:.1f} / {b[5]:.1f}", "mm")
            self._drow("L", f"{d['L_mm']:.1f}", "mm", t("x max − x min of the global bounding box of all the parts."))
            self._drow("A_ref", f(d.get("A_ref_m2"), 4), "m²",
                       t("Frontal projection (plane normal to x) of the full car, union of all the parts."))
            self._drow(t("Domain floor"), f"{d['ground_z_mm']:.1f}", "mm", t("Global minimum z (bottom face of RAD)."))
            for k, w in d["wheels"].items():
                self._drow(f"{k}: R", f"{w['R_mm']:.2f}", "mm")
                self._drow(f"{k}: {t('axle')} x, z", f"{w['x_mm']:.1f}, {w['z_mm']:.2f}", "mm")
                self._drow(f"{k}: ω = U/R", f"{U / (w['R_mm'] / 1000):.1f}", "rad/s",
                           t("Axis +y. Contact velocity = −U î, same as the ground."))

    # ------------------------------------------------------------------ viewer
    def build_stage(self):
        with self.stage:
            self.scene = ui.scene(grid=(8000, 40), background_color=THEMES[theme()]["stage"], fps=30,
                                  camera=ui.scene.perspective_camera(fov=30, near=10, far=200000),
                                  on_click=self.on_click).classes("absolute inset-0 w-full h-full")
            self.hud = ui.label(t("No geometry")).classes("hud")
            self.legend = ui.html("", sanitize=False).classes("legend")
            self.legend.visible = False
            with ui.row().classes("vtools gap-1") as self.tools:
                self.tbtn = {}
                for k, txt in (("zone", "Color: force zone"), ("bc", "Color: boundary type"), ("st", "Color: status")):
                    self.tbtn[k] = ui.button(t(txt), on_click=lambda k=k: self.set_color(k)).props("no-caps dense outline size=sm color=" + _g5())
                self.b_half = ui.button(t("Half car (y ≥ 0)"), on_click=self.toggle_half).props("no-caps dense outline size=sm color=" + _g5())
                self.b_bad = ui.button(t("Problems only"), on_click=self.toggle_bad).props("no-caps dense outline size=sm color=" + _g5())
                ui.button(t("Fit"), on_click=self.fit).props("no-caps dense outline size=sm color=grey")
            self.tools.visible = False
            self.gen = ui.row().classes("absolute inset-0 no-wrap gap-0 pbg z-10")
            self.gen.visible = False
        self.mark_tools()

    def mark_tools(self):
        for k, b in self.tbtn.items():
            b.props(f"color={'accent' if k == self.color else 'grey'}")
        self.b_half.props(f"color={'accent' if self.half else 'grey'}")
        self.b_bad.props(f"color={'accent' if self.onlybad else 'grey'}")

    def set_color(self, k):
        self.color = k
        self.mark_tools()
        self.paint()

    def toggle_half(self):
        self.half = not self.half
        self.mark_tools()
        self.load_scene()

    def toggle_bad(self):
        self.onlybad = not self.onlybad
        self.mark_tools()
        self.paint()

    def load_scene(self):
        if not self.rep:
            return
        sha = self.rep["sha256"]
        self.scene.delete_objects()
        self.objs = {}
        with self.scene:
            for p in self.parts:
                if self.half and not p["kept"]:
                    continue
                url = f"/api/step/{sha}/{'half' if self.half else 'parts'}/{p['i']}.stl"
                self.objs[p["i"]] = self.scene.stl(url).with_name(str(p["i"]))
        self.tools.visible = True
        self.legend.visible = True
        nbad = sum(p["status"] == "bad" for p in self.parts)
        self.hud.text = (f"{self.rep['step']} · " + t("{n} solids").format(n=len(self.parts)) + " · "
                         + t("{n} unassigned").format(n=nbad))
        self.paint()

    def part_color(self, p: dict) -> str:
        groups = self.cfg["groups"]
        if self.color == "zone":
            col = _zc(p["group"], groups)
        elif self.color == "bc":
            col = WALL.get(p["wall"], ("#9a9a94",))[0] if p["selection"] else RED
        else:
            col = STC[p["status"]][0]
        if self.onlybad and p["status"] == "ok":
            col = THEMES[theme()]["line"]
        if self.sel == p["i"]:
            col = "#ffffff"
        return col

    def paint(self, only: list[int] | None = None):
        for i, obj in self.objs.items():
            if only is None or i in only:
                obj.material(self.part_color(self.parts[i]), side="both")
        if only is None:
            groups = self.cfg["groups"]
            if self.color == "zone":
                present = [g for g in groups if any(p["group"] == g for p in self.parts)]
                L = [(_zc(g, groups), g) for g in present]
            elif self.color == "bc":
                L = list(WALL.values())
            else:
                L = [STC["ok"], STC["def"]]
            tr_ = (lambda n: n) if self.color == "zone" else t
            self.legend.content = "".join(f"<div><span class='sw' style='background:{c}'></span>{html.escape(tr_(n))}</div>"
                                          for c, n in L) + f"<div><span class='sw' style='background:{RED}'></span>" \
                                                           f"<b style='color:{RED}'>{t('Unassigned')}</b></div>"

    def on_click(self, e):
        for h in e.hits:
            if h.object_name and h.object_name.isdigit():
                self.select(int(h.object_name))
                return

    def fit(self):
        if not self.rep:
            return
        b = self.rep["derived"]["bbox"]
        cx, cz, L = (b[0] + b[3]) / 2, (b[2] + b[5]) / 2, b[3] - b[0]
        self.scene.move_camera(cx + 1.3 * L, 1.4 * L, cz + 0.9 * L, cx, 0, cz, 0, 0, 1, duration=0)

    # ------------------------------------------------------------------ 2 case
    def _fields(self):
        return self.cfg["fields"]["solver"] + self.cfg["fields"]["mesh"]

    def _fval(self, k):
        return next(x for x in self._fields() if x["key"] == k)["values"][self.tpl]

    def build_case(self):
        with self.bodies["case"]:
            with ui.row().classes("w-full no-wrap items-center gap-2"):
                self.tpl_sel = ui.select(self.cfg["templates"], value=self.tpl, on_change=self.set_tpl).props(
                    "dense outlined").classes("flex-1")
                ui.button(t("Reset"), on_click=self.reset_fields).props("no-caps dense outline color=" + _g5())
            ui.label(t("Conditions and solver")).classes("h3")
            self.f_solver = ui.grid(columns=2).classes("w-full gap-2")
            self.d_solver = ui.column().classes("w-full gap-0 mt-1")
            ui.label(t("Mesh")).classes("h3")
            self.f_mesh = ui.grid(columns=2).classes("w-full gap-2")
            ui.label(t("Domain and BOIs")).classes("h3")
            self.dom = ui.html("", sanitize=False).classes("w-full")
            ui.button(t("Next"), on_click=lambda: self.open("post")).props("no-caps unelevated").classes("w-full mt-3")

    def set_tpl(self, e):
        self.tpl = e.value
        self.fields = {}
        self.draw_case()
        self.status()

    def reset_fields(self):
        self.fields = {}
        self.draw_case()
        self.status()

    def draw_case(self):
        for grid, sec in ((self.f_solver, "solver"), (self.f_mesh, "mesh")):
            grid.clear()
            with grid:
                for fd in self.cfg["fields"][sec]:
                    d = fd["values"][self.tpl]
                    v = self.fields.get(fd["key"], d)
                    lab = t(fd["label"]) + (" *" if fd["key"] in self.fields else "")
                    if fd["options"]:
                        ui.select(fd["options"], value=v, label=lab,
                                  on_change=lambda e, k=fd["key"]: self.set_field(k, e.value)).props("dense outlined")
                    else:
                        ui.number(lab, value=v, on_change=lambda e, k=fd["key"]: self.set_field(k, e.value)).props(
                            "dense outlined debounce=400")
        self.draw_case_derived()
        self.draw_domain()

    def set_field(self, k, v):
        if v is None:
            return
        changed_flag = k in self.fields
        if v == self._fval(k):
            self.fields.pop(k, None)
        else:
            self.fields[k] = v
        if (k in self.fields) != changed_flag:
            self.draw_case()  # updates the asterisk
        else:
            self.draw_case_derived()
        if k == "U":
            self.draw_derived()
        self.status()

    def draw_case_derived(self):
        U = self._U()
        rho, mu = self.cfg["flow"]["density"], self.cfg["flow"]["viscosity"]
        self.d_solver.clear()
        with self.d_solver:
            self._drow("q∞ = ½ρU²", f"{0.5 * rho * U * U:.1f}", "Pa")
            if self.rep:
                L = self.rep["derived"]["L_mm"] / 1000
                self._drow("Re_L", f"{rho * U * L / mu / 1e6:.2f}·10⁶", "", t("With L from the geometry and ρ, μ from case.yaml."))
            self._drow(t("Coefficients"), "C = 2F/(q∞ A_ref)", "",
                       t("Factor 2: Fluent integrates half the car and A_ref is that of the full car."))

    def draw_domain(self):
        if not self.rep:
            self.dom.content = ""
            return
        W, H = 390, 150
        d = self.rep["derived"]
        b, D = d["bbox"], d["domain"]
        x0, x1, zt = D[3], D[0], D[5]
        sx, sz = (W - 20) / (x0 - x1), (H - 40) / (zt - b[2])
        X = lambda x: 10 + (x0 - x) * sx  # noqa: E731
        Z = lambda z: H - 20 - (z - b[2]) * sz  # noqa: E731

        def rect(bx, col):
            return (f"<rect x='{X(bx[3]):.1f}' y='{Z(bx[5]):.1f}' width='{X(bx[0]) - X(bx[3]):.1f}' "
                    f"height='{Z(max(bx[2], b[2])) - Z(bx[5]):.1f}' fill='none' stroke='{col}' stroke-width='1.5'/>")
        dm, bn, bw = self.cfg["domain"], self.cfg["boi"]["near"], self.cfg["boi"]["wake"]
        ts = f"font-size:11px;fill:{THEMES[theme()]['mute']}"
        acct = THEMES[theme()]["acct"]
        svg = (f"<svg width='100%' viewBox='0 0 {W} {H}' style='{ts}'>" + rect(D, "#77776f")
               + f"<text x='{X(x0) + 4:.0f}' y='{Z(zt) - 4:.0f}' style='{ts}'>{dm['upstream']}L · {dm['downstream']}L · {dm['top']}L · {dm['lateral']}L</text>"
               + rect(d["boi"]["wake"], "#6fb6ff")
               + f"<text x='{X(d['boi']['wake'][0]) + 4:.0f}' y='{Z(d['boi']['wake'][5]) - 4:.0f}' style='font-size:11px;fill:#6fb6ff'>{bw['front']}L / {bw['rear']}L / {bw['top']}L · {bw['size']} mm</text>"
               + rect(d["boi"]["near"], acct)
               + f"<rect x='{X(b[3]):.1f}' y='{Z(b[5]):.1f}' width='{max(1, X(b[0]) - X(b[3])):.1f}' height='{Z(b[2]) - Z(b[5]):.1f}' fill='#d8d8d4'/>"
               + f"<text x='{X(d['boi']['near'][3]):.0f}' y='{H - 6}' style='font-size:11px;fill:{acct}'>{bn['front']}L · {bn['size']} mm</text>"
               + f"<text x='{X(x0) + 4:.0f}' y='{Z(b[2] + (zt - b[2]) * 0.5):.0f}' style='{ts}'>U →</text>"
               + f"<text x='{X(x1) - 40:.0f}' y='{Z(b[2]) - 6:.0f}' style='{ts}'>p = 0</text>"
               + f"<line x1='{X(x0):.1f}' x2='{X(x1):.1f}' y1='{Z(b[2]):.1f}' y2='{Z(b[2]):.1f}' stroke='#ff8a3d' stroke-width='3'/></svg>")
        self.dom.content = svg

    # ------------------------------------------------------------------ 3 post
    def build_post(self):
        with self.bodies["post"]:
            for s in self.cfg["scenes"]:
                ui.checkbox(s, value=True, on_change=lambda e, s=s: self.set_scene(s, e.value)).props("dense").classes("mono")
            ui.button(t("Next"), on_click=lambda: self.open("cams")).props("no-caps unelevated").classes("w-full mt-3")

    def set_scene(self, s, v):
        self.scn[s] = bool(v)
        self.status()

    # ------------------------------------------------------------------ 4 cameras
    def all_cams(self) -> list[dict]:
        return (self.custom_cams if self.cam_mode == "cus" and self.custom_cams else self.cfg["cameras"])["cameras"]

    def cameras_on(self) -> list[str]:
        return [c["name"] for c in self.all_cams() if c["name"] not in self.cam_off]

    def build_cams(self):
        with self.bodies["cams"]:
            self.cam_radio = ui.radio({"def": f"{t('Default')} ({self.cfg['cameras_file']})", "cus": t("Own for this run")},
                                      value="def", on_change=self.set_cam_mode).props("dense")
            ui.button(t("Edit"), on_click=self.open_generator).props("no-caps outline color=" + _g5()).classes("w-full my-2")
            with ui.row().classes("w-full items-center gap-2 text-[13px]"):
                self.ccount = ui.label("").classes("mute flex-1")
                ui.button(t("All"), on_click=lambda: self.set_all_cams(True)).props("no-caps dense outline size=sm color=" + _g5())
                ui.button(t("None"), on_click=lambda: self.set_all_cams(False)).props("no-caps dense outline size=sm color=" + _g5())
            self.camlist = ui.column().classes("w-full gap-0 border bd max-h-[300px] overflow-y-auto px-2")
            ui.button(t("Next"), on_click=lambda: self.open("rev")).props("no-caps unelevated").classes("w-full mt-3")

    def set_cam_mode(self, e):
        self.cam_mode = e.value
        if self.cam_mode == "cus" and not self.custom_cams:
            self.custom_cams = json.loads(json.dumps(self.cfg["cameras"]))
        self.draw_cams()

    def set_all_cams(self, on: bool):
        self.cam_off = set() if on else {c["name"] for c in self.all_cams()}
        self.draw_cams()

    def draw_cams(self):
        self.cam_radio.value = self.cam_mode
        self.camlist.clear()
        with self.camlist:
            for c in self.all_cams():
                with ui.row().classes("w-full no-wrap items-center gap-2 text-[13px]"):
                    ui.checkbox(c["name"], value=c["name"] not in self.cam_off,
                                on_change=lambda e, n=c["name"]: self.toggle_cam(n, e.value)).props("dense").classes("flex-1")
                    ui.label(f"{'orto' if c.get('projection') == 'orthographic' else 'persp'} · "
                             f"{float(c['field'][0]):.2f}×{float(c['field'][1]):.2f} m").classes("mute text-[11px]")
        self.status()

    def toggle_cam(self, n, v):
        (self.cam_off.discard if v else self.cam_off.add)(n)
        self.status()

    def open_generator(self):
        if not self.rep:
            ui.notify(t("Load the geometry first"), type="warning")
            return
        self.cam_mode = "cus"
        if not self.custom_cams:
            self.custom_cams = json.loads(json.dumps(self.cfg["cameras"]))
        self.draw_cams()
        self.scene.visible = False  # do not render two scenes at once
        CameraGenerator(self).build()

    # ------------------------------------------------------------------ 5 review
    def build_rev(self):
        with self.bodies["rev"]:
            with ui.grid(columns=2).classes("w-full gap-2"):
                self.rname = ui.input(t("Name"), on_change=lambda: self.status()).props("dense outlined")
                self.rproj = ui.input(t("Project"), value=(self.cfg["projects"] or ["default"])[0],
                                      autocomplete=self.cfg["projects"], on_change=lambda: self.status()).props("dense outlined")
            self.rref = ui.select({}, label=t("Compare with"), clearable=True).props("dense outlined").classes("w-full")
            self.rnote = ui.textarea(t("Note")).props("dense outlined autogrow").classes("w-full")
            with ui.expansion("run.json").props("dense").classes("w-full mute text-[13px]"):
                self.rjson = ui.code("", language="json").classes("w-full text-[12px]")
            self.b_enqueue = ui.button(t("Enqueue"), on_click=self.enqueue).props("no-caps unelevated").classes("w-full mt-3")
            self.enqmsg = ui.label("").classes("text-[13px] text-negative")

    def valid_names(self) -> bool:
        return bool(NAME_RE.match((self.rname.value or "").strip()) and NAME_RE.match((self.rproj.value or "").strip()))

    def request(self) -> dict:
        return {"sha": self.rep["sha256"] if self.rep else None, "name": (self.rname.value or "").strip(),
                "project": (self.rproj.value or "").strip(), "note": self.rnote.value or "", "template": self.tpl,
                "fields": dict(self.fields), "scenes": [s for s in self.cfg["scenes"] if self.scn.get(s)],
                "cameras": self.cameras_on(), "cameras_custom": self.custom_cams if self.cam_mode == "cus" else None,
                "compare_to": self.rref.value or None}

    def draw_rev(self):
        st = self.core.state()
        done = {r["key"]: r["name"] + (" ★" if st["reference"] == r["key"] else "") for r in st["runs"] if r["status"] == "done" and not r.get("hidden")}
        self.rref.options = done
        if self.rref.value not in done:
            self.rref.value = st["reference"] if st["reference"] in done else None
        self.rref.update()
        r = self.request()
        if r["cameras_custom"]:
            r["cameras_custom"] = t("{n} own cameras").format(n=len(r["cameras_custom"]["cameras"]))
        self.rjson.content = json.dumps(r, indent=2, ensure_ascii=False)
        self.status()

    async def enqueue(self):
        req = self.request()
        self.b_enqueue.enabled = False
        try:
            s = await run.io_bound(self.core.create_run, req)
        except HTTPException as e:
            self.enqmsg.text = t(str(e.detail))
            self.b_enqueue.enabled = True
            return
        ui.navigate.to("/run/" + s["key"])

    async def load_clone(self, key: str):
        try:
            c = await run.io_bound(self.core.clone_info, self.core.run_by_key(*key.split("/", 1)))
        except HTTPException as e:
            ui.notify(t("Could not clone: {error}").format(error=t(str(e.detail))), type="negative")
            return
        self.tpl = c["template"] if c["template"] in self.cfg["templates"] else "base"
        self.tpl_sel.value = self.tpl
        self.fields = dict(c.get("fields") or {})
        for s in self.cfg["scenes"]:
            self.scn[s] = not c.get("scenes") or s in c["scenes"]
        for cb in self.bodies["post"]:
            if hasattr(cb, "text") and cb.text in self.scn:
                cb.value = self.scn[cb.text]
        self.rname.value = (c.get("name") or "run") + "_b"
        self.rproj.value = c.get("project") or self.rproj.value
        self.rnote.value = c.get("note") or ""
        self.load_report(c["report"])
        self.custom_cams = c.get("cameras_custom")
        self.cam_mode = "cus" if self.custom_cams else "def"
        if isinstance(c.get("cameras"), list):
            self.cam_off = {cm["name"] for cm in self.all_cams() if cm["name"] not in c["cameras"]}
        self.status()


# ---------------------------------------------------------------------------- camera generator
REFS = {"Iso front L": (1, 1, 0.6), "Iso front R": (1, -1, 0.6), "Front": (1, 0, 0), "Iso rear L": (-1, 1, 0.6),
        "Iso rear R": (-1, -1, 0.6), "Rear": (-1, 0, 0), "Left": (0, 1, 0), "Right": (0, -1, 0),
        "Top": (0, 0, 1), "Iso bottom front": (1, 1, -0.6), "Bottom": (0, 0, -1)}


class CameraGenerator:
    """Fluent cameras in Python. Preview in ui.scene with the chosen projection; on save the
    actual viewer pose is read (get_camera + target and zoom of the controls)."""

    def __init__(self, page: NewRun):
        self.p = page
        self.cams: list[dict] = page.custom_cams["cameras"]
        self.proj = "orthographic"
        self.res = [1920, 1080]
        b = page.rep["derived"]["bbox"]
        self.c = [(b[0] + b[3]) / 2, 0.0, (b[2] + b[5]) / 2]  # mm
        self.L = b[3] - b[0]

    def build(self):
        g = self.p.gen
        g.clear()
        g.visible = True
        with g:
            with ui.column().classes("h-full flex-1 items-center justify-center p-2"):
                self.view = ui.element("div").classes("relative w-full")
            with ui.column().classes("h-full overflow-y-auto gap-1 p-3 pnl border-l bd").style("width:360px"):
                with ui.row().classes("w-full items-center"):
                    ui.label(t("Run cameras")).classes("font-semibold flex-1")
                    ui.button(t("Done"), on_click=self.close).props("no-caps unelevated dense")
                ui.label(t("Reference views")).classes("h3")
                with ui.grid(columns=3).classes("w-full gap-1"):
                    for name, d in REFS.items():
                        ui.button(t(name), on_click=lambda d=d: self.ref_view(d)).props("no-caps dense outline size=sm color=" + _g5())
                ui.label(t("Camera for Fluent (m)")).classes("h3")
                self.sel_proj = ui.select(["orthographic", "perspective"], value=self.proj,
                                          on_change=self.set_proj).props("dense outlined").classes("w-full")
                self.inp = {}
                for row, keys in (("position", "px py pz"), ("target", "tx ty tz"), ("up_vector", "ux uy uz"),
                                  ("field", "fw fh"), ("resolution", "rx ry")):
                    with ui.row().classes("w-full no-wrap items-center gap-1"):
                        ui.label(row).classes("mute text-[12px] w-20")
                        for k in keys.split():
                            self.inp[k] = ui.number(value=0, format="%.4f" if row != "resolution" else "%.0f").props(
                                "dense outlined hide-bottom-space").classes("flex-1")
                ui.button(t("Apply"), on_click=self.apply).props("no-caps unelevated dense").classes("w-full")
                ui.label(t("Saved cameras")).classes("h3")
                with ui.row().classes("w-full no-wrap gap-1"):
                    self.newname = ui.input(placeholder=t("Name")).props("dense outlined").classes("flex-1")
                    ui.button(t("Save view"), on_click=self.save_new).props("no-caps unelevated dense")
                self.list = ui.column().classes("w-full gap-1")
        self.make_scene()
        self.draw_list()
        if self.cams:
            self.go(self.cams[0])
        else:
            self.ref_view(REFS["Iso front L"])

    def close(self):
        self.p.custom_cams = {**self.p.custom_cams, "cameras": self.cams}
        self.p.gen.clear()
        self.p.gen.visible = False
        self.p.scene.visible = True
        self.p.draw_cams()

    # ------------------------------------------------------------------ scene
    def make_scene(self, field_h_mm: float | None = None):
        self.view.clear()
        r = self.current()["resolution"] if hasattr(self, "inp") and self.inp["rx"].value else self.res
        self.view.style(f"aspect-ratio:{r[0]}/{r[1]};max-height:100%;max-width:calc((100vh - 70px)*{r[0]}/{r[1]})")
        p = self.p
        size = field_h_mm or 1.2 * self.L * 9 / 16
        cam = (ui.scene.orthographic_camera(size=size, near=-200000, far=200000) if self.proj == "orthographic"
               else ui.scene.perspective_camera(fov=30, near=10, far=200000))
        with self.view:
            self.scene = ui.scene(grid=(8000, 40), background_color=THEMES[theme()]["stage"], fps=30, camera=cam).classes(
                "absolute inset-0 w-full h-full")
            with self.scene:
                for part in p.parts:
                    url = f"/api/step/{p.rep['sha256']}/parts/{part['i']}.stl"
                    self.scene.stl(url).material(_zc(part["group"], p.cfg["groups"]), side="both")
            self.hud = ui.label("").classes("hud")
        self.size = size

    def set_proj(self, e):
        self.proj = e.value
        self.apply()

    # ------------------------------------------------------------------ camera
    def ref_view(self, d):
        n = math.sqrt(sum(x * x for x in d))
        dist = 2.0 * self.L
        pos = [self.c[i] + d[i] / n * dist for i in range(3)]
        up = [0, 0, 1] if abs(d[2]) / n < 0.99 else [1 if d[2] > 0 else -1, 0, 0]
        fh = 1.1 * self.L * 9 / 16 / 1000
        self.set_inputs(pos=[x / 1000 for x in pos], tgt=[x / 1000 for x in self.c], up=up, field=[fh * 16 / 9, fh])
        self.apply()

    def set_inputs(self, pos, tgt, up, field, res=None):
        for k, v in zip(("px", "py", "pz", "tx", "ty", "tz", "ux", "uy", "uz", "fw", "fh"), [*pos, *tgt, *up, *field]):
            self.inp[k].value = round(float(v), 5)
        r = res or self.res
        self.inp["rx"].value, self.inp["ry"].value = r[0], r[1]

    def current(self) -> dict:
        v = {k: float(self.inp[k].value or 0) for k in self.inp}
        return {"projection": self.proj, "position": [v["px"], v["py"], v["pz"]], "target": [v["tx"], v["ty"], v["tz"]],
                "up_vector": [v["ux"], v["uy"], v["uz"]], "field": [v["fw"], v["fh"]],
                "resolution": [int(v["rx"] or 1920), int(v["ry"] or 1080)]}

    def apply(self):
        c = self.current()
        fh_mm = c["field"][1] * 1000
        if self.proj == "orthographic":
            self.make_scene(fh_mm)  # the size of the orthographic camera is a creation parameter
        else:
            self.make_scene()
        pos = [x * 1000 for x in c["position"]]
        tgt = [x * 1000 for x in c["target"]]
        if self.proj == "perspective":  # distance so the field (at the target) fills the view with fov 30°
            dvec = [pos[i] - tgt[i] for i in range(3)]
            n = math.sqrt(sum(x * x for x in dvec)) or 1.0
            dist = fh_mm / 2 / math.tan(math.radians(15))
            pos = [tgt[i] + dvec[i] / n * dist for i in range(3)]
        self.scene.move_camera(*pos, *tgt, *c["up_vector"], duration=0)
        self.hud.text = f"{self.proj} · field {c['field'][0]:.2f} × {c['field'][1]:.2f} m · {c['resolution'][0]}×{c['resolution'][1]}"

    async def read_view(self) -> dict | None:
        """Current viewer pose (as left by the mouse). ui.scene.get_camera does not give the
        controls target or the zoom: they are read with one line of JS."""
        try:
            cam = await self.scene.get_camera()
            tgt, zoom = await ui.run_javascript(
                f"const s=getElement({self.scene.id});return [s.controls.target.toArray(), s.camera.zoom||1]", timeout=3)
        except Exception as e:  # noqa: BLE001
            ui.notify(t("Could not read the camera: {error}").format(error=e), type="negative")
            return None
        pos = [cam["position"]["x"], cam["position"]["y"], cam["position"]["z"]]
        up = [cam["up"]["x"], cam["up"]["y"], cam["up"]["z"]]
        c = self.current()
        aspect = c["resolution"][0] / c["resolution"][1]
        if self.proj == "orthographic":
            fh = self.size / zoom
        else:
            dist = math.sqrt(sum((pos[i] - tgt[i]) ** 2 for i in range(3)))
            fh = 2 * dist * math.tan(math.radians(15))
        return {"projection": self.proj, "position": [round(x / 1000, 5) for x in pos],
                "target": [round(x / 1000, 5) for x in tgt], "up_vector": [round(x, 5) for x in up],
                "field": [round(fh * aspect / 1000, 5), round(fh / 1000, 5)], "resolution": c["resolution"]}

    async def save_new(self):
        v = await self.read_view()
        if not v:
            return
        name = (self.newname.value or "").strip() or f"cam_{len(self.cams) + 1}"
        if not NAME_RE.match(name):  # it becomes post/<scene>/<name>.png
            ui.notify(t("invalid camera name (letters, digits, _ . -)"), type="negative")
            return
        self.cams = [c for c in self.cams if c["name"] != name] + [{"name": name, **v}]
        self.newname.value = ""
        self.set_inputs(v["position"], v["target"], v["up_vector"], v["field"], v["resolution"])
        self.draw_list()

    async def update(self, i: int):
        v = await self.read_view()
        if v:
            self.cams[i] = {"name": self.cams[i]["name"], **v}
            self.draw_list()

    def go(self, cam: dict):
        self.proj = cam.get("projection", "orthographic")
        self.sel_proj.value = self.proj
        self.set_inputs(cam["position"], cam["target"], cam["up_vector"], cam["field"], cam.get("resolution"))
        self.apply()

    def delete(self, i: int):
        self.cams.pop(i)
        self.draw_list()

    def draw_list(self):
        self.list.clear()
        with self.list:
            for i, c in enumerate(self.cams):
                with ui.row().classes("w-full no-wrap items-center gap-1 text-[13px]"):
                    ui.label(c["name"]).classes("flex-1 mono")
                    ui.button(t("Go"), on_click=lambda c=c: self.go(c)).props("no-caps dense outline size=sm color=" + _g5())
                    ui.button(t("Update"), on_click=lambda i=i: self.update(i)).props("no-caps dense outline size=sm color=" + _g5())
                    ui.button(t("Delete"), on_click=lambda i=i: self.delete(i)).props("no-caps dense outline size=sm color=negative")
