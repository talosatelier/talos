"""La operación frente a contracts/: la lista de códigos del paquete es la de la declaración (frase a frase), la
precedencia nombra cada código una vez, los esquemas que viajan con el paquete son los de contracts/, y la tabla de
casos (contracts/casos/aguanta.json) contra la operación, con la base de cada caso montada como la monta el corredor
del núcleo (core/talos-mcp/tests/casos_aguanta.rs): la orden de su probeta y la petición base de la rodilla
(test_parts/_aguanta.py, PETICION) con lo que cambia el caso. Sin Bambu Studio, la probeta que lamina no deja
impresiones, medidas ni cargas: aquí se hacen con las impresiones sintéticas y el caso corre igual; por la terminal y
por MCP queda «NO CORRIDO»."""

from __future__ import annotations

import importlib
import json
import sys
import time
import unittest
from importlib import resources

from talos_trabajadores.aguanta import CODIGOS, PRECEDENCIA

from . import _comun as C
from ._comun import PA

# Lo que tiene que nombrar el mensaje de cada caso
NOMBRA = {
    "rodilla-sana": ("Por cálculo aguanta", "tibia"),
    "rodilla-sana-sintetica": ("Por cálculo aguanta", "tibia"),
    "rodilla-de-serie": ("La pieza tibia no aguanta", "bloqueo_rodilla"),
    "rodilla-pared-fina": ("La pieza tibia no aguanta", "ni el relleno 100 %, ni tumbarla"),
    "rodilla-capas-en-contra": ("La pieza tibia no aguanta", "tumbada", "coeficiente 1,1"),
    "rodilla-tornillo-al-borde": ("frente_3", "distancia al borde", "a 3 mm del borde"),
    "rodilla-material-desconocido": ("ABS", "tibia"),
    "rodilla-cargas-ajenas": ("otro conjunto",),
    "cargas-rotas": ("no se lee como JSON",),
    "cargas-que-no-cuadran": ("tibia–servo_rodilla", "sostener_rodilla", "no cuadra"),
    "rodilla-pieza-sin-impresion": ("tibia",),
    "materiales-sin-fuente": ("fuente",),
    "solido-sin-pasar": ("piezas/tibia.step",),
    "pata-dos-servos": ("La pieza tibia no aguanta", "bloqueo_rodilla"),
    "materiales-de-quien-pide": ("Por cálculo aguanta", "coeficiente mínimo 5,7", "tibia"),
    "cargas-retocadas": ("cargas.json", "recibos/simula.json"),
    "simulacion-de-otra-orden": ("recibos/tibia.se_imprime.json", "no de simula"),
    "coeficiente-de-quien-pide": ("Por cálculo aguanta", "coeficiente mínimo 0,57", "(mínimo 0,1)"),
    "brazos-estrechos": ("La pieza tibia no aguanta", "bloqueo_rodilla", "tibia en PETG"),
    "lengueta-entre-tornillos": ("La pieza tibia no aguanta", "sostener_rodilla", "veces la de la viga por el agujero de 2,4 mm"),
    "placa-con-agujero": ("La pieza tibia no aguanta", "2,23 veces la de la viga por el agujero de 8 mm"),
    "hueco-de-lados-torcidos": ("No se sabe si aguanta", "los dos lados del hueco", "podría bajar hasta 0,5", "no es el de la pieza"),
    "rodilla-puente-fino": ("La pieza tibia no aguanta", "bloqueo_rodilla"),
    "brazo-de-lado": ("La pieza tibia no aguanta", "sostener_rodilla"),
    "ranura-atravesada": ("La pieza tibia no aguanta", "veces la de la viga por el hueco de 13 mm de ancho"),
}

# Un caso que espera un error sin trabajo lo da el núcleo antes de llamar a la operación (contracts/README.md)
CORREN = [c for c in C.CASOS if "error" not in c["espera"]]


class CodigosDeLaDeclaracion(unittest.TestCase):
    def test_los_codigos_del_paquete_son_los_de_la_declaracion_con_su_veredicto_frase_y_remedio(self):
        declarados = {c["codigo"]: (c["veredicto"], c["frase"], c.get("que_si_funcionaria"))
                      for c in C.DECLARACION["codigos"]}
        self.assertEqual(CODIGOS, declarados)
        self.assertEqual(len(CODIGOS), 24)

    def test_la_precedencia_tiene_cada_codigo_una_vez_con_los_que_paran_delante(self):
        self.assertEqual(len(PRECEDENCIA), len(set(PRECEDENCIA)))
        self.assertEqual(set(PRECEDENCIA), set(CODIGOS))
        paran = [c for c in PRECEDENCIA if CODIGOS[c][0] in ("rechazado", "no_evaluable")]
        self.assertEqual(list(PRECEDENCIA[:len(paran)]), paran)
        self.assertEqual(PRECEDENCIA[-5:], ("union_no_aguanta", "seccion_no_aguanta", "zona_sin_calcular", "aguanta_sin_contrastar",
                                            "aguanta"))

    def test_ningun_codigo_es_uno_de_los_del_nucleo(self):
        """El mismo nombre con dos remedios distintos: quien lo lea hace lo que dice el otro."""
        nucleo = json.loads((C.CONTRATOS / "nucleo" / "codigos.json").read_text(encoding="utf-8"))["codigos"]
        self.assertEqual({c["codigo"] for c in nucleo} & set(CODIGOS), set())

    def test_el_alcance_dice_lo_que_la_concentracion_no_cubre(self):
        """D-174: lo que sigue sin cubrir va en cada recibo, también en los que se paran antes de calcular."""
        from talos_trabajadores.aguanta import recibo as RB
        for que in ("cortante y la torsión junto a un cambio de forma se toman sin concentrar", "dos cambios de forma cercanos no se suman",
                    "lo que va de capa a capa a media hondura junto a la esquina", "Un resalte en el grueso",
                    "en sus cantos, a media hondura, es de 2,3 a 4,6 veces eso",
                    "la parte de la pieza por la que no va el camino de ninguna carga declarada no se mira",
                    "se traba donde el conjunto no declara ninguna carga no se mira", "entra por lo que tiene más cerca",
                    "se mira desde el borde de su cabeza", "los dos lados de un hueco que no es redondo",
                    "una esquina viva: en el papel su tensión no tiene límite", "sin probetas con agujeros"):
            with self.subTest(que=que):
                self.assertTrue(any(que in x for x in RB.alcance(None)["no_cubre"]))

    def test_los_de_leer_el_conjunto_son_los_de_simula_con_la_misma_frase(self):
        from talos_trabajadores.simula import CODIGOS as SIMULA
        for c in ("conjunto_invalido", "sin_juntas", "referencia_sin_entrada", "ficha_invalida", "ficha_sin_actuador",
                  "solido_ilegible", "medida_invalida", "medida_de_otro_solido", "pieza_sin_masa", "ficha_incompleta"):
            self.assertEqual(CODIGOS[c], SIMULA[c])

    def test_los_esquemas_que_viajan_con_el_paquete_son_los_de_contratos(self):
        for nombre in ("cargas.schema.json", "materiales.schema.json"):
            paquete = resources.files("talos_trabajadores.aguanta").joinpath(nombre).read_text(encoding="utf-8")
            self.assertEqual(json.loads(paquete), json.loads((C.CONTRATOS / nombre).read_text(encoding="utf-8")))

    def test_la_tabla_de_serie_cumple_su_esquema_y_no_dice_contrastado(self):
        tabla = json.loads(resources.files("talos_trabajadores.aguanta").joinpath("materiales.json").read_text(
            encoding="utf-8"))
        esquema = json.loads((C.CONTRATOS / "materiales.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(C.errores_de_esquema(tabla, esquema), [])
        self.assertEqual(sorted(tabla["materiales"]), ["PETG", "PLA"])
        for m in tabla["materiales"].values():
            self.assertFalse(m["contrastado_con_probeta"])
        pla, petg = tabla["materiales"]["PLA"], tabla["materiales"]["PETG"]
        self.assertEqual([pla[k]["valor"] for k in ("traccion_xy_mpa", "traccion_z_mpa", "alargamiento_rotura_z_pct")],
                         [39, 35, 7.5])
        self.assertEqual([petg[k]["valor"] for k in ("traccion_xy_mpa", "traccion_z_mpa", "alargamiento_rotura_z_pct")],
                         [48, 39, 5.7])

    def test_la_tabla_de_casos_solo_espera_codigos_declarados(self):
        self.assertEqual({c["espera"]["codigo"] for c in CORREN} - set(CODIGOS), set())


class TablaDeCasos(C.ConCarpeta):
    def montar_caso(self, caso: dict) -> tuple:
        """(entradas, parámetros) del caso, con su base en t/lanzar/<id> montada por la orden de su probeta."""
        lanzar = self.lanzar / caso["id"]
        lanzar.mkdir()
        r = C.EC.probeta(caso["probeta"], lanzar)
        if r.get("no_generados"):
            mod = importlib.import_module("test_parts." + caso["probeta"].split("/")[-1][:-3])
            self.assertEqual(set(r["no_generados"]), set(mod.no_generados()))
            PA.sin_bambu(lanzar, getattr(mod, "AJUSTES_SIN_BAMBU", None))
        return C.entradas_de({**PA.PETICION, **caso["peticion"]})

    def test_cada_caso_de_la_tabla_da_el_veredicto_el_codigo_y_la_salida_que_espera(self):
        self.assertEqual(len(C.CASOS), 26)
        t0 = time.monotonic()
        for caso in CORREN:
            with self.subTest(caso=caso["id"]):
                self.assertEqual(set(caso["peticion"]) - set(PA.PETICION) - {"materiales", "coeficiente_min",
                                                                              "paso_seccion_mm"}, set())
                entradas, parametros = self.montar_caso(caso)
                lanzar = self.lanzar / caso["id"]
                rec = self.correr(entradas, parametros, nombre=caso["id"], lanzar=lanzar)[0]
                e = caso["espera"]
                self.assertEqual((rec["veredicto"], rec["codigo"]), (e["veredicto"], e["codigo"]), rec["mensaje"])
                self.assertEqual(C.SALIDA[rec["veredicto"]], e["salida"])
                for palabra in NOMBRA[caso["id"]]:
                    self.assertIn(palabra, rec["mensaje"])
        print(f"\n[aguanta] tabla de casos contra la operación: {len(CORREN)} casos en {time.monotonic() - t0:.0f} s",
              file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
