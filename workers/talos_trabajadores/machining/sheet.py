"""The process sheet: what a person takes to the machine, on paper. One HTML per language, with its styles and drawings inside, without
scripts or network, made to be printed in A4. Everything comes from plan.json (`plan` is always that dict); all its texts are escaped.

It is an aid and not a receipt: no step is said to be right, and the starting values say that they are (D-391)."""

from __future__ import annotations

import csv
import io
import math
import re
from html import escape
from types import SimpleNamespace

import numpy as np

from .. import __version__
from . import cutting
from .model import Text, to_json
from .post import tool_name

W = {k: Text(*v) for k, v in {
    "sheet": ("Process sheet", "Hoja de proceso"),
    "indicative": ("Starting values, to be adjusted on your machine. Nothing here has been tried on it.",
                   "Valores de partida orientativos, para ajustar en tu máquina. Nada de esto se ha probado en ella."),
    "notcut": ("Nothing TALOS writes has been cut on a real machine yet. The simulation does not see forces: bending, vibration, or a part "
               "that slips.", "Nada de lo que escribe TALOS se ha cortado todavía en una máquina real. La simulación no ve las fuerzas: ni la "
               "flexión, ni la vibración, ni si la pieza resbala."),
    "tabforce": ("How much force the tabs hold is not worked out.", "No está calculado cuánta fuerza aguantan los puentes."),
    "blocked": ("There is no G-code", "No hay G-code"),
    "material": ("Material", "Material"), "machine": ("Machine", "Máquina"), "block": ("Block", "Bloque"), "part": ("Part", "Pieza"),
    "plate": ("Sheet of material", "Plancha"),                      # «Sheet» alone is this paper: «what this sheet says»
    "time": ("Time", "Tiempo"), "cost": ("Cost", "Coste"), "made": ("Made", "Hecha"), "changes": ("Tool changes", "Cambios de herramienta"),
    "safety": ("Before pressing start", "Antes de darle a empezar"), "hazards": ("With this material", "Con este material"),
    "setup": ("Setup {} of {}", "Montaje {} de {}"), "above": ("Seen from above", "Desde arriba"),
    "front": ("Seen from the front", "Desde delante"),
    "hold": ("Hold it", "Sujétala"), "zero": ("Set the zero", "Pon el cero"), "reference": ("Reference faces", "Caras de referencia"),
    "grip": ("held by the bottom {} mm", "sujeta por los {} mm de abajo"), "holding": ("Work holding", "Sujeción"),
    "files": ("Files, in the order they are run", "Ficheros, en el orden en que se lanzan"), "file": ("File", "Fichero"),
    "steps": ("Steps", "Pasos"), "step": ("Step", "Paso"), "lines": ("Lines", "Líneas"), "tools": ("Tools", "Herramientas"),
    "tool": ("Tool", "Herramienta"), "cutlen": ("Flute", "Corte"), "stickout": ("Sticks out", "Sobresale"), "shank": ("Shank", "Mango"),
    "tipangle": ("Tip", "Punta"),
    "parameters": ("Parameters of each step", "Parámetros de cada paso"),
    "coolant": ("Coolant", "Refrigerante"), "why": ("Why here:", "Por qué aquí:"), "byhand": ("By hand", "A mano"),
    "change": ("Put in", "Pon"), "first": ("Begin with", "Empieza con"), "write": ("Z to write", "Z que se escribe"),
    "touchat": ("touching with the tool at", "tocando con la herramienta en"),
    "nozero": ("It is not 0: the top has already been cut.", "No es 0: la cara de arriba ya está cortada."),
    "sum": ("{} + (what the block measures − {})", "{} + (lo que mide el bloque − {})"),
    "example": ("For example: if it measures {}, write {}", "Por ejemplo: si mide {}, escribe {}"),
    "stays": ("Z stays as it is: the tool is the same one.", "Z se queda como está: la herramienta es la misma."),
    "as": ("as in step {}", "como en el paso {}"),
    "notouch": ("Nothing flat is left on top to touch: use the reference of the setup.",
                "Arriba ya no queda dónde tocar: usa la referencia del montaje."),
    "atc": ("The machine changes it by itself: its length has to be in the tool table.",
            "La cambia la máquina: su longitud tiene que estar en la tabla de herramientas."),
    "table": ("No Z is written: its length has to be in the tool table.",
              "No se escribe Z: su longitud tiene que estar en la tabla de herramientas."),
    "load": ("Then run", "Después lanza"), "check": ("Check", "Comprueba"), "with": ("With", "Con"), "nominal": ("Size", "Medida"),
    "measured": ("Measured", "Medido"), "limited": ("Limited by", "Limitado por"), "and": ("and", "y"),
    "numbers": ("Where the figures come from", "De dónde salen las cifras"),
    "simulation": ("What the simulation says", "Lo que dice la simulación"),
    "simclean": ("It has found no errors. What it does not look at is below.", "No ha encontrado errores. Lo que no mira está más abajo."),
    "simbad": ("It has found errors.", "Ha encontrado errores."), "second": ("CAMotics", "CAMotics"),
    "times": ("Times and cost", "Tiempos y coste"), "cut": ("Cutting", "Cortando"), "rapid": ("Rapids", "En rápido"),
    "changing": ("Changes", "Cambios"), "other": ("By hand", "A mano"), "total": ("Total", "Total"),
    "timenote": ("The machine is taken as instantaneous: with many short moves it takes longer.",
                 "Se cuenta que la máquina acelera al instante: con muchos movimientos cortos tarda más."),
    "nocost": ("Without prices there is no cost.", "Sin precios no hay coste."),
    "notcovered": ("What this sheet does not cover", "Lo que esta hoja no cubre"),
    "sources": ("Sources of the figures", "Fuentes de las cifras"),
    "notices": ("Notices", "Avisos"), "tabs": ("{} tabs of {} × {} mm", "{} puentes de {} × {} mm"),
}.items()}
LIMITS = {k: Text(*v) for k, v in {
    "rpm_max": ("the top speed of the machine", "el giro máximo de la máquina"),
    "rpm_min": ("the lowest speed of the machine", "el giro mínimo de la máquina"),
    "feed_max": ("its top feed", "su avance máximo"), "plunge_max": ("its top plunge feed", "su avance máximo al bajar"),
    "power": ("the power of the spindle", "la potencia del husillo"), "override": ("what you have set", "lo que has puesto tú")}.items()}
COOLANTS = {k: Text(*v) for k, v in {"flood": ("Flood", "Taladrina"), "mist": ("Mist", "Niebla"), "air": ("Air", "Aire"),
                                    "vacuum": ("Extraction", "Aspiración"), "dry": ("Dry", "En seco")}.items()}
HOLDINGS = {k: Text(*v) for k, v in {
    "vise": ("Vise", "Mordaza"), "clamps": ("Clamps", "Bridas"), "fixture_plate": ("Fixture plate", "Placa de fijación"),
    "vacuum": ("Vacuum table", "Mesa de vacío"), "tabs": ("Tabs in the sheet", "Puentes en la plancha")}.items()}
CONTROLLERS = {"linuxcnc": "LinuxCNC", "grbl": "grbl 1.1", "grblhal": "grblHAL", "fluidnc": "FluidNC"}
TOOL_MATERIALS = {"carbide": Text("carbide", "metal duro"), "hss": Text("HSS", "HSS"), "hss_e": Text("HSS-E", "HSS-E")}
INK = {"visible": "#16181d", "hidden": "#8a8f99", "centre": "#8a8f99", "dimension": "#5b616c", "section": "#8a5a00", "stock": "#8a8f99",
       "jaw": "#5b616c", "tool": "#1f55d6"}
MARGIN = 14.0                      # mm of the machine drawn around the block
GRIP = ("thin_grip", "short_grip", "hollow_grip", "no_rest", "low_grip", "round_outline")      # the notices of what holds the part


# ---------------------------------------------------------------------------------------------------- lists for the plan
def _listed(one: str, many: str, numbers: list, last: str) -> str:
    """«steps 1, 2 and 4»."""
    said = [str(n) for n in numbers]
    return f"{one if len(said) < 2 else many} " + (f" {last} ".join([", ".join(said[:-1]), said[-1]]) if len(said) > 1 else "".join(said))


def safety(plan: dict) -> list:
    """The check list, in the order it is gone through."""
    m, material = plan["request"]["machine"], plan["material"]["id"]
    manual = plan["gcode"]["mode"] == "split" and any(o["change"] == "manual" for o in plan["operations"])
    travel = " × ".join(f"{v:g}" for v in m["travel_mm"])
    out = [("estop", "The emergency stop is within reach and I have tried it.", "La parada de emergencia está a mano y la he probado."),
           ("held", "The block is tight: I have pulled at it by hand and it does not move.",
            "El bloque está bien sujeto: he tirado de él con la mano y no se mueve."),
           ("clear", "Jaws, clamps, screws and hoses are out of the way of the tool and of its holder.",
            "Mordazas, bridas, tornillos y mangueras están fuera del paso de la herramienta y de su portaherramientas.")]
    held = [n for n in plan["notices"] if n["code"] in GRIP]
    if held:                                                                       # a notice has no field for its setup: its text says it
        which = sorted({int(n) for x in held for n in re.findall(r"\bsetup (\d+)", x["text"]["en"])})
        out.append(("grip", f"I have looked at how {_listed('setup', 'setups', which, 'and')} {'are' if len(which) > 1 else 'is'} held: "
                            "there is a notice about it, and I have done what it says." if which else
                    "I have looked at how the part is held: there is a notice about it, and I have done what it says.",
                    f"He mirado la sujeción {_listed('del montaje', 'de los montajes', which, 'y')}: hay un aviso sobre ella, y he hecho "
                    "lo que dice." if which else
                    "He mirado cómo se sujeta la pieza: hay un aviso sobre ello, y he hecho lo que dice."))
    risky = [o["n"] for o in plan["operations"] if any(n["code"] == "dangerous_value" for n in o["notices"])]
    if risky:
        out.append(("by_hand_values",
                    f"{_listed('Step', 'Steps', risky, 'and')} {'have' if len(risky) > 1 else 'has'} values set by hand outside what is "
                    "published: I have read the notice, and I start slowly with a hand on the stop.",
                    f"{_listed('El paso', 'Los pasos', risky, 'y')} {'llevan' if len(risky) > 1 else 'lleva'} valores puestos a mano fuera "
                    "de lo publicado: he leído el aviso, y empiezo despacio y con la mano en la parada."))
    if plan["second_opinion"]["state"] == "differs":
        out.append(("second_opinion", "CAMotics, the other simulator, does not leave the same material as TALOS. I have looked at the place this "
                                      "sheet gives and I know what it is; if I do not, I do not cut.",
                    "CAMotics, el otro simulador, no deja el mismo material que TALOS. He mirado el sitio que da esta hoja y sé a qué se "
                    "debe; si no lo sé, no corto."))
    out.append(("limits", f"The machine is homed and the job fits in its travel ({travel} mm).",
                f"La máquina ha hecho su referencia y el trabajo cabe en su recorrido ({travel} mm).") if m["homing"] else
               ("limits", "This machine does not stop at its ends: with the tool up, I have gone round the corners of the block and it "
                          f"fits ({travel} mm).",
                "Esta máquina no se para en sus topes: con la herramienta arriba, he recorrido las esquinas del bloque y cabe "
                f"({travel} mm)."))
    out.append(("zero", "X, Y and Z are at the zero of this setup (G54), and no offset of another job is left on (G92, tool length).",
                "X, Y y Z están en el cero de este montaje (G54) y no queda ningún desplazamiento de otro trabajo (G92, longitud de "
                "herramienta)."))
    belt = (cutting.spindle_row(SimpleNamespace(**m)) or {}).get("belt")
    if belt:
        out.append(("belt", belt["en"], belt["es"]))
    if manual:
        out.append(("z_each_tool", "After each tool change I write the Z this sheet says, which is not always 0.",
                    "Tras cada cambio de herramienta escribo la Z que dice esta hoja, que no siempre es 0."))
    if m["controller"] == "linuxcnc" and plan["gcode"]["mode"] == "m6":
        out.append(("tool_table", "Each tool is in the tool table with its number and its measured length.",
                    "Cada herramienta está en la tabla con su número y su longitud medida."))
        out.append(("change_height", "At each change of tool my machine raises Z by itself (in LinuxCNC, TOOL_CHANGE_QUILL_UP = 1 or "
                                     "TOOL_CHANGE_POSITION in its INI file). If it does not, I use one file per tool.",
                    "En cada cambio de herramienta mi máquina sube la Z sola (en LinuxCNC, TOOL_CHANGE_QUILL_UP = 1 o "
                    "TOOL_CHANGE_POSITION en su fichero INI). Si no la sube, uso un fichero por herramienta."))
    out += [("tool", "The tool is the one of the file, it is sharp, clean and tight, and it sticks out what this sheet says.",
             "La herramienta es la del fichero, está afilada, limpia y apretada, y sobresale lo que dice esta hoja."),
            ("dry_run", "Each file on its own: first in the air, with the Z zero raised, looking at where it goes; then I put the zero back "
                        "and cut it, before going on to the next. Never all of them in the air first.",
             "Cada fichero, por separado: primero en el aire, con el cero de Z más alto, mirando por dónde va; luego devuelvo el cero a su "
             "sitio y lo corto, antes de pasar al siguiente. Nunca todos seguidos en el aire."),
            ("ppe", "Glasses and hearing protection on; hair and sleeves tied back. No gloves near the spindle: only to clean, with it "
                    "stopped.",
             "Gafas y protección para los oídos puestas; pelo y mangas recogidos. Sin guantes cerca del husillo: solo para limpiar, con él "
             "parado.")]
    if material in ("mdf", "cfrp"):
        out.append(("dust", "The dust extraction is on and I am wearing a mask for fine dust.",
                    "La aspiración está en marcha y llevo mascarilla para polvo fino."))
    if material == "cfrp":
        out.append(("electronics", "The electronics are closed: carbon dust conducts electricity.",
                    "La electrónica está cerrada: el polvo de carbono conduce la electricidad."))
    if material in ("al6061", "al7075", "brass", "steel"):
        out.append(("chips", "The chips come off hot and sharp: I clear them with a brush and the spindle stopped, never by hand.",
                    "La viruta sale caliente y corta: la quito con una brocha y el husillo parado, nunca con la mano."))
    if material in ("mdf", "pom"):
        out.append(("fire", "Chips and dust do not pile up, and there is an extinguisher at hand: this material burns.",
                    "No se acumulan virutas ni polvo y hay un extintor a mano: este material arde."))
    if m["controller"] != "linuxcnc":
        out.append(("laser", "The laser mode of the controller is off ($32=0): with it on, it does not wait for the spindle.",
                    "El modo láser del control está apagado ($32=0): encendido, no espera al husillo."))
    out.append(("watched", "I stay by the machine until it ends.", "Me quedo junto a la máquina hasta que acabe."))
    return [{"id": i, "text": {"en": en, "es": es}} for i, en, es in out]


def cost(plan: dict, request) -> dict | None:
    """With the prices the person gives and nothing else: what has no price is not counted. None without any."""
    prices, lines = to_json(request)["cost"], []
    if (eur := prices.get("material_eur_kg")) is not None and plan["part"]["mass_g"] and plan["setups"]:
        kg = math.prod(plan["setups"][0]["stock_mm"]) * plan["part"]["mass_g"] / plan["part"]["volume_mm3"] / 1000
        lines.append((f"Material: the whole block, {kg:.3f} kg at {eur:g} €/kg",
                      f"Material: el bloque entero, {_n(kg, 3, 'es')} kg a {_n(eur, 2, 'es')} €/kg", kg * eur))
    if (eur := prices.get("machine_eur_h")) is not None:
        t = plan["times"]["total"]
        lines.append((f"Machine: {duration(t)} at {eur:g} €/h", f"Máquina: {duration(t)} a {_n(eur, 2, 'es')} €/h", t / 60 * eur))
    for t in plan["tools"]:
        if (eur := (prices.get("tool_eur") or {}).get(t["id"])) is not None:
            name = _tool(t)
            lines.append((f"{name.en}: its whole price, for how long it lasts is not known",
                          f"{name.es}: su precio entero, porque no se sabe cuánto dura", eur))
    if not lines:
        return None
    out = [{"what": {"en": en, "es": es}, "eur": round(eur, 2)} for en, es, eur in lines]
    return {"total_eur": round(sum(x["eur"] for x in out), 2), "lines": out}


def tools_csv(plan: dict) -> str:
    columns = ("number", "id", "kind", "d_mm", "flutes", "flute_length_mm", "stickout_mm", "shank_d_mm", "holder_d_mm", "material",
               "coating", "tip_angle_deg", "corner_radius_mm", "thread")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow((*columns, "steps"))
    for t in sorted(plan["tools"], key=lambda t: t["number"]):
        row = [t.get(c) for c in columns]
        row = ["" if v is None else f"'{v}" if str(v)[:1] in tuple("=+-@") else v for v in row]              # a spreadsheet would run it
        w.writerow((*row, " ".join(str(o["n"]) for o in plan["operations"] if o["tool"] == t["id"])))
    return out.getvalue()


# ---------------------------------------------------------------------------------------------------- how things are said
def alone(o: dict) -> str:
    """What a step takes, as it is said. Its tool change goes before it and has its own line in the times: with it, the step would not agree
    with its file."""
    return duration(max(0.0, o["time"].get("total", 0.0) - o["time"].get("change", 0.0)))


def duration(minutes: float) -> str:
    s = round(minutes * 60)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min" + (f" {s % 60} s" if s % 60 else "")
    return f"{s // 3600} h" + (f" {s % 3600 // 60} min" if s % 3600 >= 60 else "")


def _n(v, digits: int, lang: str) -> str:
    s = f"{v:.{digits}f}"
    s = s.rstrip("0").rstrip(".") if "." in s else s
    s = "0" if s == "-0" else s.replace("-", "−")
    return s.replace(".", ",") if lang == "es" else s


def _tool(t: dict) -> Text:
    name = tool_name(SimpleNamespace(**t))
    return Text(name.en[0].upper() + name.en[1:], name.es[0].upper() + name.es[1:])


class _Page:
    def __init__(self, plan: dict, lang: str, solid=None):
        self.plan, self.lang, self.solid = plan, lang, solid
        self.tools = {t["id"]: t for t in plan["tools"]}
        self.told = {}                                             # what has been said already, and in which step

    def t(self, text) -> str:
        """A text of the plan or of ours, escaped."""
        return escape(text[self.lang] if isinstance(text, dict) else getattr(text, self.lang) if isinstance(text, Text) else str(text))

    def w(self, key: str) -> str:
        return self.t(W[key])

    def n(self, v, digits: int = 2, unit: str = "") -> str:
        return "–" if v is None else _n(v, digits, self.lang) + (f" {unit}" if unit else "")

    def size(self, v) -> str:
        return " × ".join(self.n(x, 2) for x in v) + " mm"

    def list(self, items: list, tag: str = "ol") -> str:
        return f"<{tag}>{''.join(f'<li>{self.t(x)}</li>' for x in items)}</{tag}>" if items else ""

    def code(self, file: str) -> str:
        return f"<code>{escape(file.rpartition('/')[2])}</code>"

    def table(self, head: list, rows: list, kind: str = "") -> str:
        """Cells come already as HTML; a column whose heading ends in «#» is of numbers."""
        right = [h.endswith("#") for h in head]
        th = "".join(f"<th{' class=n' if r else ''}>{h.rstrip('#')}</th>" for h, r in zip(head, right))
        cells = ("".join(f"<td{' class=n' if r else ''}>{c}</td>" for c, r in zip(row, right)) for row in rows)
        body = "".join(f"<tr>{row}</tr>" for row in cells)
        return f"<table class='{kind}'><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"

    def notices(self, items: list) -> str:
        return "".join(f"<p class='notice {x['level']}'>{self.t(x['text'])}</p>" for x in items)

    # ------------------------------------------------------------------------------------------------ the parts of the sheet
    def head(self) -> str:
        p, m = self.plan, self.plan["request"]["machine"]
        first = p["setups"][0] if p["setups"] else None
        times = p["times"]
        turns = f"{self.n(m['rpm_min'], 0)}–{self.n(m['rpm_max'], 0)} rpm"
        machine = " · ".join(x for x in (m["name"], CONTROLLERS[m["controller"]], turns) if x)
        grams = f" · {self.n(p['part']['mass_g'], 1)} g" if p["part"]["mass_g"] else ""
        facts = [(self.w("part"), self.size(p["part"]["box_mm"]) + grams),
                 (self.w("material"), self.t(p["material"]["name"])), (self.cut_from(first), self.size(first["stock_mm"]) if first else "–"),
                 (self.w("machine"), self.t(machine)),
                 (self.w("time"), f"{duration(times['total'])} ({self.w('cut').lower()} {duration(times['cut'])})")]
        if p.get("cost"):
            facts.append((self.w("cost"), f"{self.n(p['cost']['total_eur'], 2)} €"))
        facts.append((self.w("made"), f"{self.t(p.get('made_at', ''))[:16].replace('T', ' ')} UTC · TALOS {__version__}"))
        facts = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)
        out = (f"<header><p class=kind>{self.w('sheet')}</p><h1>{self.t(p['part']['name'])}</h1>"
               f"<p class=id>{self.t(p.get('id', ''))}</p></header>")
        if p["gcode"]["blocked"]:
            out += f"<div class='notice error'><b>{self.w('blocked')}.</b> {' '.join(self.t(x) for x in p['gcode']['blocked'])}</div>"
        return out + f"<p class=starting>{self.w('indicative')}<span>{self.not_cut()}</span></p><dl class=facts>{facts}</dl>"

    def cut_from(self, s: dict | None) -> str:
        return self.w("plate" if s and s["holding"] == "tabs" else "block")

    def not_cut(self) -> str:
        """Clamps leave tabs too, not only a sheet held by them: it is the steps that say it."""
        tabs = any(o.get("tabs") for o in self.plan["operations"])
        return self.w("notcut") + (f" {self.w('tabforce')}" if tabs else "")

    def safety(self) -> str:
        items = "".join(f"<li><span class=box></span><span>{self.t(x['text'])}</span></li>" for x in self.plan["safety"])
        hazards = self.plan["material"]["hazards"]
        more = f"<h3>{self.w('hazards')}: {self.t(self.plan['material']['name'])}</h3>{self.list(hazards, 'ul')}" if hazards else ""
        return f"<section><h2>{self.w('safety')}</h2><ul class=checks>{items}</ul>{more}</section>"

    def files(self) -> str:
        n = {o["id"]: o["n"] for o in self.plan["operations"]}
        rows = [[str(k), self.code(f["file"]), self.t(_tool(self.tools[f["tool"]])) if f["tool"] in self.tools else "–",
                 ", ".join(str(n[i]) for i in f["operations"]), duration(f["minutes"])]
                for k, f in enumerate((f for f in self.plan["gcode"]["files"] if f["kind"] == "run"), 1)]
        head = ["", self.w("file"), self.w("tool"), self.w("steps"), self.w("time") + "#"]
        return f"<section class=keep><h2>{self.w('files')}</h2>{self.table(head, rows)}</section>" if rows else ""

    def tool_list(self) -> str:
        rows = []
        for t in sorted(self.plan["tools"], key=lambda t: t["number"]):
            made = self.t(TOOL_MATERIALS[t["material"]]) + ("" if t["coating"] == "none" else f", {self.t(t['coating']).upper()}")
            mm = [self.n(t[k], 2) if t.get(k) else "–" for k in ("d_mm", "flute_length_mm", "stickout_mm", "shank_d_mm")]
            tip = self.n(t["tip_angle_deg"], 0) + "°" if t.get("tip_angle_deg") else "–"
            steps = ", ".join(str(o["n"]) for o in self.plan["operations"] if o["tool"] == t["id"])
            rows.append([f"T{t['number']}", self.t(_tool(t)), made, *mm, tip, steps])
        head = ["", self.w("tool"), self.w("material"), "Ø mm#", *(self.w(k) + " mm#" for k in ("cutlen", "stickout", "shank")),
                self.w("tipangle") + "#", self.w("steps")]
        return f"<section><h2>{self.w('tools')}</h2>{self.table(head, rows)}</section>"

    def parameters(self) -> str:
        rows = []
        for o in self.plan["operations"]:
            begin = [str(o["n"]), self.t(o["title"]), f"T{self.tools[o['tool']]['number']}"]
            if o["manual"]:
                rows.append([*begin, self.w("byhand"), *["–"] * 7, alone(o)])
                continue
            names = {"rpm": 0, "feed_mm_min": 0, "plunge_mm_min": 0, "vc_m_min": 0, "fz_mm": 4, "ap_mm": 2, "ae_mm": 2}
            rows.append([*begin, *(self.n(o[k], d) if o[k] else "–" for k, d in names.items()), self.t(COOLANTS[o["coolant"]]),
                         alone(o)])
        head = ["", self.w("step"), "", "rpm#", "F mm/min#", "F↓ mm/min#", "Vc m/min#", "fz mm#", "ap mm#", "ae mm#", self.w("coolant"),
                self.w("time") + "#"]
        return (f"<section><h2>{self.w('parameters')}</h2><p class=starting>{self.w('indicative')}</p>"
                f"{self.table(head, rows, 'tight')}</section>")

    def setup(self, s: dict) -> str:
        steps = [o for o in self.plan["operations"] if o["setup"] == s["id"]]
        hold = f"{self.t(HOLDINGS[s['holding']])}" + (f", {self.w('grip').format(self.n(s['grip_mm'], 2))}" if s["grip_mm"] else "")
        about = [f"<p><b>{self.cut_from(s)}:</b> {self.size(s['stock_mm'])}. <b>{self.w('holding')}:</b> {hold}.</p>"]
        if s.get("reference"):
            about.append(f"<p><b>{self.w('reference')}:</b> {self.t(s['reference'])}</p>")
        n = self.w("setup").format(s["n"], len(self.plan["setups"]))
        out = f"<section class=setup><h2>{n} · {self.t(s['title'])}</h2>"
        out += svg(sketch(self.plan, s, self.solid), self.lang) + "".join(about)
        if s["clamping"]:
            out += f"<h3>{self.w('hold')}</h3>{self.list(s['clamping'])}"
        if s["zero"]:
            out += f"<h3>{self.w('zero')} ({self.t(s['wcs'])})</h3>{self.list(s['zero'])}"
        return out + "</section>" + "".join(self.step(o, k == 0) for k, o in enumerate(steps))

    def change(self, o: dict, begins: bool) -> str:
        """The tool that goes in and the Z to write with it, big: it is the number that does most harm if it is wrong."""
        tool, touch = self.tools[o["tool"]], o.get("touch")
        run = next((f["file"] for f in self.plan["gcode"]["files"] if f["kind"] == "run" and f["operations"][:1] == [o["id"]]), None)
        stays = o["change"] == "none" and not begins
        if stays and run is None:
            return ""
        z, more = "", ""
        if o["change"] == "atc":
            more = f"<p>{self.w('atc')}</p>"
        elif o["manual"]:
            pass
        elif self.plan["gcode"]["mode"] == "m6":
            more = f"<p>{self.w('table')}</p>"
        elif stays:
            more = f"<p>{self.w('stays')}</p>"
        elif touch is None:
            z = f"<div class=z><span>{self.w('write')}</span><b>?</b><span>{self.w('notouch')}</span></div>"
        else:
            at, value, high = f"X{_plain(touch['x'], 2)} Y{_plain(touch['y'], 2)}", touch["z_mm"], touch.get("measure_mm")
            what, example = f"<b>{_plain(value, 3)}</b>", ""
            if high is not None:                                    # a raw face: it is as high as the block of each one
                what = f"<b class=sum>{self.w('sum').format(_plain(value, 3), _plain(high, 3))}</b>"
                example = f"<span>{self.w('example').format(_plain(high + 0.4, 2), _plain(value + 0.4, 3))}</span>"
            z = (f"<div class=z><span>{self.w('write')}</span>{what}{example}<span>{self.w('touchat')}</span>"
                 f"<span>{at}</span></div>")
            more = f"<p class=not0>{self.w('nozero')}</p>" if value < -5e-4 else ""
        load = f"<p>{self.w('load')} {self.code(run)}</p>" if run else ""
        return (f"<div class=change><div><h3>{self.w('first' if begins else 'change')} T{tool['number']}: {self.t(_tool(tool))}</h3>"
                f"{self.list(o['change_steps'])}{more}{load}</div>{z}</div>")

    def step(self, o: dict, begins: bool) -> str:
        coolant = f"<b>{self.w('coolant')}:</b> {self.t(COOLANTS[o['coolant']])}"
        why = self.t(o["coolant_why"]) if o.get("coolant_why") else ""
        if why:
            told = self.told.setdefault(why, o["n"])
            coolant += f". {why}" if told == o["n"] else f" ({self.w('as').format(told)})"
        out = [f"<h3><span class=num>{o['n']}</span> {self.t(o['title'])} <small>T{self.tools[o['tool']]['number']}"
               f"{' · ' + self.w('byhand').lower() if o['manual'] else ''} · {alone(o)}</small></h3>",
               f"<p>{self.t(o['goal'])} <b>{self.w('why')}</b> {self.t(o['why_here'])}</p>"]
        if not o["manual"]:
            out.append(f"<p class=values>{self.values(o)}</p>")
            out.append(f"<p>{coolant}</p>")
        out.append(self.notices(o["notices"]))
        if o["quality"]:
            rows = [[self.t(q["what"]), self.measure(q), self.t(q["with"]), ""] for q in o["quality"]]
            out.append(self.table([self.w("check"), self.w("nominal"), self.w("with"), self.w("measured")], rows, "quality"))
        return f"{self.change(o, begins)}<article class=step>{''.join(out)}</article>"

    def values(self, o: dict) -> str:
        said = [f"{self.n(o['rpm'], 0)} rpm", f"F {self.n(o['feed_mm_min'], 0)} mm/min", f"F↓ {self.n(o['plunge_mm_min'], 0)} mm/min"]
        said += [f"{k} {self.n(o[f], 2)} mm" for k, f in (("ap", "ap_mm"), ("ae", "ae_mm")) if o[f]]
        if o.get("tabs"):
            said.append(self.w("tabs").format(o["tabs"]["count"], self.n(o["tabs"]["width_mm"]), self.n(o["tabs"]["height_mm"])))
        text = " · ".join(said)
        if o["limited_by"]:
            by = [self.t(LIMITS[x]) for x in o["limited_by"]]
            text += f". {self.w('limited')} " + f" {self.w('and')} ".join(x for x in (", ".join(by[:-1]), by[-1]) if x)
        return text + "."

    def measure(self, q: dict) -> str:
        if q.get("nominal_mm") is None:
            return "–"
        out = self.n(q["nominal_mm"], 3)
        if q.get("plus_mm") is not None or q.get("minus_mm") is not None:
            plus, minus = q.get("plus_mm") or 0.0, q.get("minus_mm") or 0.0
            out += f" <small>+{self.n(abs(plus), 3)} / {self.n(-abs(minus), 3) if minus else '0'}</small>"
        return out + " mm"

    def numbers(self) -> str:
        """The formulas with their numbers, once for all the steps that share them."""
        steps = {}
        for o in self.plan["operations"]:
            if o["formulas"]:
                each = "; ".join(" = ".join(self.t(f[k]) for k in ("name", "formula", "with"))
                                 + f" = {_n(f['value'], 4 if abs(f['value']) < 10 else 0, 'en')} {self.t(f['unit'])}"
                                 for f in o["formulas"])
                steps.setdefault(each, []).append(str(o["n"]))
        rows = "".join(f"<p class=small><b>{self.w('step' if len(n) == 1 else 'steps')} {', '.join(n)}:</b> {each}</p>"
                       for each, n in steps.items())
        return f"<section><h2>{self.w('numbers')}</h2>{rows}</section>" if rows else ""

    def simulation(self) -> str:
        x, second = self.plan["simulation"], self.plan["second_opinion"]
        out = f"<p>{self.w('simclean' if x['ok'] else 'simbad')}</p>"
        out += "".join(f"<p class='notice {c['level']}'>{self.t(c['text'])}{self.where(c)}</p>" for c in x["checks"])
        return f"<section><h2>{self.w('simulation')}</h2>{out}<p><b>{self.w('second')}:</b> {self.t(second['text'])}</p></section>"

    def where(self, c: dict) -> str:
        n = next((o["n"] for o in self.plan["operations"] if o["id"] == c.get("op")), None)
        said = [f"{self.w('step').lower()} {n}"] if n else []
        if c.get("at"):
            said.append(" ".join(f"{a}{round(v, 1) + 0.0:.1f}" for a, v in zip("XYZ", c["at"])))
        return f" <small>({', '.join(said)})</small>" if said else ""

    def times(self) -> str:
        t, c = self.plan["times"], self.plan.get("cost")
        other = t["total"] - t["cut"] - t["rapid"] - t["change"]
        parts = (("cut", t["cut"]), ("rapid", t["rapid"]), ("changing", t["change"]), ("other", other))
        rows = [[self.w(k), duration(v)] for k, v in parts if v > 0.005]
        rows.append([f"<b>{self.w('total')}</b>", f"<b>{duration(t['total'])}</b>"])
        time, note = self.table([self.w("time"), "#"], rows), f"<p class=small>{self.w('timenote')}</p>"
        if c:
            lines = [[self.t(x["what"]), f"{self.n(x['eur'], 2)} €"] for x in c["lines"]]
            lines.append([f"<b>{self.w('total')}</b>", f"<b>{self.n(c['total_eur'], 2)} €</b>"])
        money = self.table([self.w("cost"), "#"], lines) if c else f"<p class=small>{self.w('nocost')}</p>"
        return f"<section class=keep><h2>{self.w('times')}</h2><div class=two><div>{time}</div><div>{money}</div></div>{note}</section>"

    def end(self) -> str:
        out = f"<section><h2>{self.w('notcovered')}</h2>{self.list(self.plan['not_covered'], 'ul')}</section>"
        links = []
        for s in self.plan["sources"].values():
            url = s["url"]
            safe = url.startswith(("https://", "http://"))
            links.append(f"<li><a href='{escape(url)}'>{self.t(s['title'])}</a> <small>{escape(url)}</small></li>" if safe
                         else f"<li>{self.t(s['title'])}</li>")
        return out + (f"<section class=sources><h2>{self.w('sources')}</h2><ul>{''.join(links)}</ul></section>" if links else "")

    def whole(self) -> str:
        notices = f"<section><h2>{self.w('notices')}</h2>{self.notices(self.plan['notices'])}</section>" if self.plan["notices"] else ""
        body = [self.head(), notices, self.safety(), self.files(), self.tool_list(), *(self.setup(s) for s in self.plan["setups"]),
                self.parameters(), self.simulation(), self.times(), self.numbers(), self.end()]
        return (f"<!doctype html><html lang={self.lang}><head><meta charset=utf-8><meta http-equiv=Content-Security-Policy "
                f"content=\"default-src 'none'; style-src 'unsafe-inline'\">"
                f"<title>{self.t(self.plan['part']['name'])} · {self.w('sheet')}</title><style>{STYLE}</style></head>"
                f"<body>{''.join(body)}</body></html>\n")


def html(plan: dict, lang: str, part_stl: bytes | None = None) -> str:
    """The sheet in "en" or "es". With `part_stl` (that of the folder of the plan) the part is drawn with its outline, not as a box."""
    return _Page(plan, lang, _solid(part_stl)).whole()


# ---------------------------------------------------------------------------------------------------- the sketch of a setup
def _solid(stl: bytes | None):
    if not stl:
        return None
    from manifold3d import Manifold, Mesh64
    rows = np.frombuffer(stl, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), offset=84)
    points, index = np.unique(rows["v"].reshape(-1, 3).astype(float), axis=0, return_inverse=True)
    solid = Manifold(Mesh64(vert_properties=points, tri_verts=index.reshape(-1, 3).astype(np.uint64)))
    return None if solid.is_empty() else solid


def _plain(v: float, digits: int) -> str:
    """As it is typed in the machine: with a point and an ordinary minus."""
    s = f"{v:.{digits}f}"
    return s[1:] if s.startswith("-") and not s.strip("-0.") else s


def _d(points) -> str:
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in points) + "Z"


def _box(x0, y0, x1, y1) -> str:
    return _d(((x0, y0), (x1, y0), (x1, y1), (x0, y1)))


def _round(x, y, r) -> str:
    return f"M{x - r:.2f} {y:.2f}A{r:.2f} {r:.2f} 0 1 0 {x + r:.2f} {y:.2f}A{r:.2f} {r:.2f} 0 1 0 {x - r:.2f} {y:.2f}Z"


def sketch(plan: dict, setup: dict, solid=None) -> dict:
    """A «drawing» of the contract: the block, the part, the jaws and the zero, from above and from the front."""
    sx, sy, sz = setup["stock_mm"]
    m = np.asarray(setup["matrix"], dtype=float)
    above, front = _outlines(plan, m, solid)
    room_low, room_high = (-MARGIN, -MARGIN, -sz - MARGIN / 2), (sx + MARGIN, sy + MARGIN, MARGIN)
    boxes = [(*map(max, b[:3], room_low), *map(min, b[3:], room_high)) for b in setup["keepout"]]
    seen = [n for n, b in enumerate(boxes) if all(b[i] < b[i + 3] for i in range(3))]
    loose = [n > 1 and setup["grip_mm"] > 0 for n in seen]           # after the two jaws, the blocks that the person puts by a thin wall
    boxes = [boxes[n] for n in seen]
    x0, x1 = min([0.0, *(b[0] for b in boxes)]), max([sx, *(b[3] for b in boxes)])
    y0, y1 = min([0.0, *(b[1] for b in boxes)]), max([sy, *(b[4] for b in boxes)])
    z0, z1 = min([-sz, *(b[2] for b in boxes)]), max([0.0, *(b[5] for b in boxes)])
    wide, deep, high = x1 - x0, y1 - y0, z1 - z0
    beside = wide <= deep * 1.6                                     # both views in a row, unless the block is long
    k = min(72.0 / wide, 66.0 / max(deep, high)) if beside else min(156.0 / wide, 92.0 / (deep + high))
    k = min(k, 2.5)
    left, top = 9.0, 9.0
    ax, ay = left - x0 * k, top + y1 * k                            # where X0 Y0 falls in the view from above
    fx = ax + wide * k + 17.0 if beside else ax
    fz = (top if beside else ay - y0 * k + 13.0) + max(z1 * k, 10.0)
    paths, texts = [], []

    def text(x, y, en, es=None, anchor="middle", size=2.8, angle=0):
        said = {"en": en, "es": en if es is None else es}
        texts.append({"x": round(x, 2), "y": round(y, 2), "text": said, "anchor": anchor, "size": size, "angle": angle})

    def put(kind, d):
        paths.append({"d": d, "kind": kind})
    for b, put_there in zip(boxes, loose):
        kind = "section" if put_there else "jaw"
        put(kind, _box(ax + b[0] * k, ay - b[4] * k, ax + b[3] * k, ay - b[1] * k))
        put(kind, _box(fx + b[0] * k, fz - b[5] * k, fx + b[3] * k, fz - b[2] * k))
        if put_there:
            text(ax + (b[0] + b[3]) / 2 * k, ay - (b[1] + b[4]) / 2 * k + 0.9, "block", "taco", size=2.4)
    for line in above:
        put("visible", _d([(ax + x * k, ay - y * k) for x, y in line]))
    for line in front:
        put("visible", _d([(fx + x * k, fz - z * k) for x, z in line]))
    for h in _holes(plan, m):
        put("visible", _round(ax + h[0] * k, ay - h[1] * k, h[2] * k))
    for p in setup["pins"]:
        put("jaw", _round(ax + p["x"] * k, ay - p["y"] * k, p["d_mm"] / 2 * k))
    put("stock", _box(ax, ay - sy * k, ax + sx * k, ay))
    put("stock", _box(fx, fz, fx + sx * k, fz + sz * k))
    for x, y in ((ax, ay), (fx, fz)):                               # the zero, and where X, Y and Z grow
        put("tool", _round(x, y, 1.5))
        put("tool", f"M{x:.2f} {y:.2f}L{x + 9:.2f} {y:.2f}M{x + 7:.2f} {y - 1:.2f}L{x + 9:.2f} {y:.2f}L{x + 7:.2f} {y + 1:.2f}")
        put("tool", f"M{x:.2f} {y:.2f}L{x:.2f} {y - 9:.2f}M{x - 1:.2f} {y - 7:.2f}L{x:.2f} {y - 9:.2f}L{x + 1:.2f} {y - 7:.2f}")
    low = ay - min(y0, 0.0) * k
    text(ax + x0 * k, top - 4.5, W["above"].en, W["above"].es, "start", 3.0)
    text(fx + x0 * k, fz - max(z1 * k, 10.0) - 4.5, W["front"].en, W["front"].es, "start", 3.0)
    text(ax + sx * k / 2, ay + 4.0, f"{sx:g}", _n(sx, 2, "es"))
    text(ax + sx * k + 4.0, ay - sy * k / 2, f"{sy:g}", _n(sy, 2, "es"), angle=-90)
    text(fx + sx * k + 4.0, fz + sz * k / 2, f"{sz:g}", _n(sz, 2, "es"), angle=-90)
    text(ax - 2.2, ay + 4.2, "X0 Y0", size=2.4)
    text(fx - 2.4, fz + 0.9, "Z0", anchor="end", size=2.4)
    width, height = fx + x1 * k + 8.0, max(low + 6.0, fz - z0 * k + 3.0)
    return {"size": [round(width, 2), round(height, 2)], "paths": paths, "texts": texts}


def _outlines(plan: dict, m: np.ndarray, solid) -> tuple:
    """The outline of the part from above (x, y) and from the front (x, z), in the frame of the setup."""
    if solid is not None:
        there = solid.transform(m[:3])
        front = there.transform(((1, 0, 0, 0), (0, 0, 1, 0), (0, -1, 0, 0)))               # Y of the drawing is Z of the setup
        return tuple([[tuple(q) for q in line] for line in x.project().simplify(0.02).to_polygons()] for x in (there, front))
    f = plan["features"]
    ends = np.array([m[:3, :3] @ f[k] + m[:3, 3] for k in ("box_min", "box_max")])
    (ax, ay, az), (bx, by, bz) = ends.min(axis=0), ends.max(axis=0)
    return [[(ax, ay), (bx, ay), (bx, by), (ax, by)]], [[(ax, az), (bx, az), (bx, bz), (ax, bz)]]


def _holes(plan: dict, m: np.ndarray) -> list:
    """(x, y, radius) of those seen round from above, and only from above."""
    out = []
    for h in plan["features"]["holes"]:
        axis = m[:3, :3] @ h["axis"]
        if axis[2] > 0.999 or h["through"] and axis[2] < -0.999:
            x, y, _ = m[:3, :3] @ h["position"] + m[:3, 3]
            out.append((x, y, h["d_mm"] / 2))
    return out


def svg(drawing: dict, lang: str) -> str:
    """A «drawing» of the contract as SVG, in its size in mm."""
    w, h = drawing["size"]
    out = [f"<svg class=sketch width='{w:g}mm' height='{h:g}mm' viewBox='0 0 {w:g} {h:g}' role=img>"]
    for p in drawing["paths"]:
        kind = p["kind"]
        fill = {"jaw": "#e3e5ea", "section": "#f3cf8a"}.get(kind, "none")
        dash = {"hidden": "1.4 0.8", "stock": "2 1", "centre": "4 0.8 0.8 0.8"}.get(kind)
        width = {"visible": 0.35, "tool": 0.4, "stock": 0.3}.get(kind, 0.18)
        dashed = f" stroke-dasharray='{dash}'" if dash else ""
        out.append(f"<path d='{escape(p['d'])}' fill='{fill}' stroke='{INK[kind]}' stroke-width='{width}'{dashed}/>")
    for t in drawing["texts"]:
        turn = f" transform='rotate({t['angle']:g} {t['x']:g} {t['y']:g})'" if t["angle"] else ""
        out.append(f"<text x='{t['x']:g}' y='{t['y']:g}' font-size='{t['size']:g}' text-anchor='{t['anchor']}' fill='#2a2d34'{turn}>"
                   f"{escape(t['text'][lang])}</text>")
    return "".join(out) + "</svg>"


STYLE = """
@page { size: A4; margin: 14mm 14mm 16mm; @bottom-right { content: counter(page) " / " counter(pages); font: 8pt sans-serif;
color: #5b616c } }
* { box-sizing: border-box }
body { margin: 0; font: 9.5pt/1.42 Inter, "Liberation Sans", Arial, sans-serif; color: #16181d }
h1 { font-size: 21pt; line-height: 1.15; margin: 0 }
h2 { font-size: 13pt; margin: 7mm 0 2mm; padding-top: 2mm; border-top: 0.4mm solid #16181d; break-after: avoid }
h3 { font-size: 10.5pt; margin: 3.5mm 0 1mm; break-after: avoid }
p { margin: 0 0 1.4mm; orphans: 3; widows: 3 }
ol, ul { margin: 0 0 2mm; padding-left: 5mm } li { margin: 0 0 0.8mm; break-inside: avoid }
small, .small { font-size: 8pt; color: #5b616c } h3 small { font-weight: 400 }
code { font-family: "JetBrains Mono", "Liberation Mono", Consolas, monospace; font-size: 8.8pt }
a { color: inherit }
header { display: flex; flex-wrap: wrap; justify-content: space-between; margin-bottom: 3mm } h1 { order: 1; flex: 0 0 100% }
.kind { font-weight: 600; margin: 0 0 0.5mm } .id { color: #5b616c; margin: 0 }
.starting { padding: 2mm 3mm; background: #fdf1d6; font-weight: 600 }
.starting span { display: block; font-size: 8.5pt; line-height: 1.3; font-weight: 400 }
.facts { display: grid; grid-template-columns: 1fr 1fr; gap: 0 8mm; margin: 3mm 0 0 }
.facts div { display: flex; gap: 3mm; padding: 1.1mm 0; border-bottom: 0.2mm solid #d6d9df } dt { flex: 0 0 20mm; color: #5b616c }
dd { margin: 0 }
.checks { list-style: none; padding: 0 } .checks li { display: flex; gap: 2.5mm; margin-bottom: 0.7mm }
.box { flex: 0 0 3.6mm; height: 3.6mm; margin-top: 0.5mm; border: 0.35mm solid #16181d }
table { width: 100%; border-collapse: collapse; margin: 0 0 2mm } thead { display: table-header-group } tr { break-inside: avoid }
th { text-align: left; font-size: 8pt; font-weight: 600; color: #5b616c; vertical-align: bottom }
th, td { padding: 1mm 1.6mm 1mm 0; border-bottom: 0.2mm solid #d6d9df }
td { vertical-align: top } .n { text-align: right; font-variant-numeric: tabular-nums } .tight { font-size: 8.3pt }
.tight th { font-size: 7.4pt }
.two { display: flex; gap: 10mm } .two > div { flex: 1 } .two table { font-size: 8.6pt; margin-bottom: 1mm } .quality { font-size: 8.6pt }
.quality th:last-child, .quality td:last-child { width: 26mm; border-left: 0.2mm solid #d6d9df; padding-left: 1.6mm }
.notice { padding: 1.4mm 2.5mm; border-left: 1mm solid #8a8f99; background: #f3f4f6; break-inside: avoid; margin-bottom: 1.4mm }
.notice.warning { border-color: #c98500; background: #fdf6e6 } .notice.error { border-color: #b3261e; background: #fbeceb }
.sketch { display: block; max-width: 100%; margin: 1mm 0 3mm; break-inside: avoid }
.keep { break-inside: avoid }
.step { break-inside: avoid; margin: 0 0 3mm; padding-top: 1mm } .step h3 { margin-top: 1mm }
.values { font-variant-numeric: tabular-nums; font-weight: 600 }
.num { display: inline-block; min-width: 6mm; padding: 0 1.4mm; margin-right: 0.8mm; background: #16181d; color: #fff;
text-align: center }
.change { display: flex; gap: 6mm; justify-content: space-between; break-inside: avoid; break-after: avoid; margin: 4mm 0 2mm;
padding: 2mm 3mm; border: 0.4mm solid #16181d }
.change h3 { margin-top: 0 } .change ol { font-size: 9pt } .not0 { font-weight: 700; color: #b3261e }
.z { flex: 0 0 44mm; text-align: center; align-self: center }
.z b { display: block; font: 700 25pt/1.15 "JetBrains Mono", "Liberation Mono", monospace; white-space: nowrap }
.z b.sum { font-size: 11pt; line-height: 1.3; white-space: normal; margin: 1mm 0 }
.z span { display: block; font-size: 8.4pt }
.sources { font-size: 7.8pt } .sources small { font-size: 7pt; overflow-wrap: anywhere } .sources li { margin-bottom: 0.3mm }
"""
