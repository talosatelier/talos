"""The good example, to break it on purpose: the biped, worked out once for all the tests."""
import copy
import functools

from talos_trabajadores.electronics import examples, library, rules

EN_ES = {"en": "Made up", "es": "Inventado"}


@functools.lru_cache(maxsize=1)
def _biped():
    return examples.design("foc_biped")


class Bench:
    """A copy of the example that can be changed, or a design with nothing in it, and what the rules say of it."""
    def __init__(self, empty=False):
        self.design, self.parts = copy.deepcopy(_biped()), copy.deepcopy(library.parts())
        if empty:
            self.design.update(components=[], nets=[], cables=[], wires=[])
        self.components = {c["id"]: c for c in self.design["components"]}
        self.nets = {n["id"]: n for n in self.design["nets"]}

    def check(self):
        return rules.check(self.design, self.parts)

    def of(self, code):
        return [f for f in self.check()["findings"] if f["code"] == code]

    def lit(self, code):
        """What the findings of a rule light up."""
        return {a["id"] for f in self.of(code) for a in f["at"]}

    def put(self, ident, part, **settings):
        c = {"id": ident, "part": part, "label": dict(EN_ES), "position_mm": [0, 0, 0], "rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
             "body": None, "settings": settings}
        self.design["components"].append(c)
        self.components[ident] = c

    def net(self, ident, function, *pins, volts=None):
        n = {"id": ident, "name": ident.upper(), "function": function, "voltage_v": volts, "pins": list(pins)}
        self.design["nets"].append(n)
        self.nets[ident] = n

    def off(self, *pins):
        """Takes these pins off their lines, with their wires."""
        for n in self.design["nets"]:
            n["pins"] = [p for p in n["pins"] if p not in pins]
        self.design["wires"] = [w for w in self.design["wires"] if w["from"] not in pins and w["to"] not in pins]

    def drop(self, component):
        self.off(*(p for n in self.design["nets"] for p in n["pins"] if p.startswith(f"{component}:")))
        self.design["components"].remove(self.components.pop(component))

    def wire(self, ident):
        return next(w for w in self.design["wires"] if w["id"] == ident)
