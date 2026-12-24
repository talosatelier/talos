"""Una pieza en STL en simula (F2b): simula lee cada pieza en STEP (comprueba que es un sólido y toma su huella para
casar la medida). Con una pieza en malla, aunque llegue con el recibo de `measure` de esa malla, se rechaza con
`unreadable_solid` y un motivo que dice que es un STL y que simula pide el STEP; nunca cae ni da «sostiene». Lo mismo
en aguanta, que lee el conjunto por el mismo camino (aguanta sobre mallas queda fuera de F2b)."""

from __future__ import annotations

import json

import cadquery as cq

from . import _comun as C

from aguanta import _comun as AC
from test_parts import _aguanta as PA  # noqa: E402
from test_parts import _rodilla as R  # noqa: E402
from test_parts import _simula as PS  # noqa: E402

MUSLO_STL = "parts/muslo.stl"


def stl_de_step(step: bytes, carpeta) -> bytes:
    """El STEP teselado fino (0,01 mm) en STL binario."""
    (carpeta / "x.step").write_bytes(step)
    forma = cq.importers.importStep(str(carpeta / "x.step"))
    cq.exporters.export(forma, str(carpeta / "x.stl"), tolerance=0.01, angularTolerance=0.1)
    return (carpeta / "x.stl").read_bytes()


def con_muslo_stl(ficheros: dict, carpeta) -> tuple:
    """(ficheros, conjunto) de la rodilla con el muslo en STL en lugar de su STEP."""
    c = json.loads(ficheros[R.CONJUNTO])
    for p in c["parts"]:
        if p["solid"] == R.MUSLO:
            p["solid"] = MUSLO_STL
    out = {k: v for k, v in ficheros.items() if k != R.MUSLO}
    out[MUSLO_STL] = stl_de_step(ficheros[R.MUSLO], carpeta)
    out[R.CONJUNTO] = (json.dumps(c, ensure_ascii=False, indent=1) + "\n").encode()
    return out, c


class SimulaConMalla(C.ConCarpeta):

    def test_muslo_en_stl_con_su_medida_se_rechaza_diciendo_que_simula_pide_el_step(self):
        ficheros, no = PS.ficheros(modo="no_mass")
        self.assertEqual(no, {})
        ficheros, _ = con_muslo_stl(ficheros, self.t)
        # la medida del muslo: el recibo de medir de esa misma malla (medir 0.2.0 la mide)
        ficheros[PS.MEDIDAS[R.MUSLO]] = PS.recibo_de_medir(MUSLO_STL, ficheros[MUSLO_STL])
        self.assertEqual("measure", json.loads(ficheros[PS.MEDIDAS[R.MUSLO]])["command"])
        self.dejar(ficheros)
        pet = {**PS.PETICION, "solids": [MUSLO_STL, R.TIBIA]}
        entradas, extra = C.entradas_de(pet)
        rec, _, _ = self.correr(entradas, extra)
        self.assertEqual(("rejected", "unreadable_solid"), (rec["verdict"], rec["code"]), rec["message"])
        self.assertIn(MUSLO_STL, rec["message"])
        self.assertIn("holds read each part as a STEP", rec["message"])
        self.assertIn("STL", rec["message"])
        self.assertIn("simulate and holds read each part as a STEP", rec["message"])
        self.assertNotIn("cut short", rec["message"])


class AguantaConMalla(AC.ConCarpeta):

    def test_muslo_en_stl_se_rechaza_con_codigo_sin_caer(self):
        ficheros, no = PA.ficheros(modo="sintetico")
        self.assertEqual(no, {})
        ficheros, _ = con_muslo_stl(ficheros, self.t)
        rec, _ = self.con(ficheros, {"solids": [MUSLO_STL, R.TIBIA]})
        self.assertEqual("rejected", rec["verdict"], rec["message"])
        self.assertEqual("unreadable_solid", rec["code"], rec["message"])
        self.assertIn(MUSLO_STL, rec["message"])
        self.assertIn("holds read each part as a STEP", rec["message"])
