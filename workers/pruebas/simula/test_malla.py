"""Una pieza en STL en simula (F2b): simula lee cada pieza en STEP (comprueba que es un sólido y toma su huella para
casar la medida). Con una pieza en malla, aunque llegue con el recibo de `medir` de esa malla, se rechaza con
`solido_ilegible` y un motivo que dice que es un STL y que simula pide el STEP; nunca cae ni da «sostiene». Lo mismo
en aguanta, que lee el conjunto por el mismo camino (aguanta sobre mallas queda fuera de F2b)."""

from __future__ import annotations

import json

import cadquery as cq

from . import _comun as C

from aguanta import _comun as AC
from test_parts import _aguanta as PA  # noqa: E402
from test_parts import _rodilla as R  # noqa: E402
from test_parts import _simula as PS  # noqa: E402

MUSLO_STL = "piezas/muslo.stl"


def stl_de_step(step: bytes, carpeta) -> bytes:
    """El STEP teselado fino (0,01 mm) en STL binario."""
    (carpeta / "x.step").write_bytes(step)
    forma = cq.importers.importStep(str(carpeta / "x.step"))
    cq.exporters.export(forma, str(carpeta / "x.stl"), tolerance=0.01, angularTolerance=0.1)
    return (carpeta / "x.stl").read_bytes()


def con_muslo_stl(ficheros: dict, carpeta) -> tuple:
    """(ficheros, conjunto) de la rodilla con el muslo en STL en lugar de su STEP."""
    c = json.loads(ficheros[R.CONJUNTO])
    for p in c["piezas"]:
        if p["solido"] == R.MUSLO:
            p["solido"] = MUSLO_STL
    out = {k: v for k, v in ficheros.items() if k != R.MUSLO}
    out[MUSLO_STL] = stl_de_step(ficheros[R.MUSLO], carpeta)
    out[R.CONJUNTO] = (json.dumps(c, ensure_ascii=False, indent=1) + "\n").encode()
    return out, c


class SimulaConMalla(C.ConCarpeta):

    def test_muslo_en_stl_con_su_medida_se_rechaza_diciendo_que_simula_pide_el_step(self):
        ficheros, no = PS.ficheros(modo="sin_masa")
        self.assertEqual(no, {})
        ficheros, _ = con_muslo_stl(ficheros, self.t)
        # la medida del muslo: el recibo de medir de esa misma malla (medir 0.2.0 la mide)
        ficheros[PS.MEDIDAS[R.MUSLO]] = PS.recibo_de_medir(MUSLO_STL, ficheros[MUSLO_STL])
        self.assertEqual("medir", json.loads(ficheros[PS.MEDIDAS[R.MUSLO]])["orden"])
        self.dejar(ficheros)
        pet = {**PS.PETICION, "solidos": [MUSLO_STL, R.TIBIA]}
        entradas, extra = C.entradas_de(pet)
        rec, _, _ = self.correr(entradas, extra)
        self.assertEqual(("rechazado", "solido_ilegible"), (rec["veredicto"], rec["codigo"]), rec["mensaje"])
        self.assertIn(MUSLO_STL, rec["mensaje"])
        self.assertIn("aguanta read each part as a STEP", rec["mensaje"])
        self.assertIn("STL", rec["mensaje"])
        self.assertIn("simula and aguanta read each part as a STEP", rec["mensaje"])
        self.assertNotIn("cut short", rec["mensaje"])


class AguantaConMalla(AC.ConCarpeta):

    def test_muslo_en_stl_se_rechaza_con_codigo_sin_caer(self):
        ficheros, no = PA.ficheros(modo="sintetico")
        self.assertEqual(no, {})
        ficheros, _ = con_muslo_stl(ficheros, self.t)
        rec, _ = self.con(ficheros, {"solidos": [MUSLO_STL, R.TIBIA]})
        self.assertEqual("rechazado", rec["veredicto"], rec["mensaje"])
        self.assertEqual("solido_ilegible", rec["codigo"], rec["mensaje"])
        self.assertIn(MUSLO_STL, rec["mensaje"])
        self.assertIn("aguanta read each part as a STEP", rec["mensaje"])
