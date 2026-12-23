"""La operación frente a contracts/: la lista de códigos del paquete es la de la declaración, la precedencia va del
veredicto peor al mejor, y la tabla de casos (contracts/casos/se_imprime.json) corre contra la operación. Aquí, sin
Bambu Studio, los casos que se paran antes de laminar, con la base montada como el corredor de casos (la probeta y
test_parts/ficheros_de_casos.py, por sus órdenes) y un proyecto mínimo hecho en la prueba en el sitio del neutro; todos
con Bambu Studio y el proyecto neutro están en test_bambu_real. Un caso con `espera.error` no se corre contra la
operación: lo da el núcleo antes de arrancarla (contracts/README.md); se salta contándolo aparte, y por el núcleo lo
corre test_ejecutor. Y los casos propuestos a la ventana A que aún no están en la tabla (Propuestos)."""

from __future__ import annotations

import unittest

from laminado import _comun as LC

from talos_trabajadores.se_imprime import CODIGOS, PRECEDENCIA

from . import _comun as C

ORDEN_VEREDICTOS = ("rechazado", "falla", "no_evaluable", "a_mirar", "pasa")
SALIDA = {"pasa": 0, "a_mirar": 0, "falla": 1, "no_evaluable": 2, "rechazado": 2}       # docs/arquitectura.md §4
# Los que se paran antes de lanzar Bambu Studio: los rechazos y la pieza que no cabe o no apoya; salvo el valor fuera
# de rango, que solo lo dice Bambu Studio al laminar
ANTES_DE_LAMINAR = {c for c, (v, _, _) in CODIGOS.items() if v == "rechazado"} | {"pieza_no_cabe", "pieza_no_apoya"}
LO_DICE_BAMBU = {"cambio-fuera-de-rango"}
PROYECTO = "proyecto.3mf"                # donde lo deja test_parts/ficheros_de_casos.py con Bambu Studio
CON_ERROR = [c for c in C.CASOS if "error" in c["espera"]]       # sin trabajo: no se corren contra la operación
SALTADOS = ("{n} casos con espera.error no se corren contra la operación (el error lo da el núcleo antes de "
            "arrancarla; por el núcleo, test_ejecutor): {ids}")


def contiene(dato, parte) -> bool:
    if isinstance(parte, dict):
        return isinstance(dato, dict) and all(k in dato and contiene(dato[k], v) for k, v in parte.items())
    return dato == parte


def montar_caso(caso: dict, lanzar) -> tuple:
    """(entradas, parámetros) del caso con su probeta escrita en `lanzar`, que ya tiene lo de ficheros_de_casos."""
    piezas = C.probeta(caso["probeta"], lanzar)
    pet = {"piezas": piezas, "proyecto": PROYECTO, **caso["peticion"]}
    return C.entradas_de(pet)


class CodigosDeLaDeclaracion(unittest.TestCase):
    def test_los_codigos_del_paquete_son_los_de_la_declaracion_con_su_veredicto_frase_y_remedio(self):
        declarados = {c["codigo"]: (c["veredicto"], c["frase"], c.get("que_si_funcionaria"))
                      for c in C.DECLARACION["codigos"] if not c.get("retirado")}
        self.assertEqual(CODIGOS, declarados)

    def test_la_precedencia_tiene_cada_codigo_una_vez_y_va_del_veredicto_peor_al_mejor(self):
        self.assertEqual(len(PRECEDENCIA), len(set(PRECEDENCIA)))
        self.assertEqual(set(PRECEDENCIA), set(CODIGOS))
        rango = [ORDEN_VEREDICTOS.index(CODIGOS[c][0]) for c in PRECEDENCIA]
        self.assertEqual(rango, sorted(rango))


class SinLaminar(C.ConCarpeta):
    def correr_caso_sin_laminar(self, caso: dict) -> dict:
        """El recibo del caso con la base del corredor, un proyecto mínimo en el sitio del neutro y un laminador falso
        que no debe llamarse."""
        d = self.t / caso["id"]
        lanzar = d / "lanzar"
        lanzar.mkdir(parents=True)
        hechos = C.ficheros_de_casos(lanzar, None)
        self.assertEqual(set(hechos["no_generados"]), {PROYECTO, "aceptados/uno.json", "proyectos/dos_filamentos.3mf"})
        LC.proyecto(lanzar / PROYECTO)
        entradas, parametros = montar_caso(caso, lanzar)
        for _papel, ruta in entradas:
            self.assertTrue((lanzar / ruta).is_file(), f"{ruta} no lo dejó ni la probeta ni ficheros_de_casos")
        falso = LC.falso_que_lamina(d)
        rec = self.correr(entradas, parametros, appimage=falso, nombre=f"{caso['id']}/trabajo", lanzar=lanzar)[0]
        self.assertEqual(LC.llamadas(d), [], "lanzó el laminador")
        return rec


class TablaSinBambu(SinLaminar):
    def test_los_casos_que_se_paran_antes_de_laminar_dan_lo_que_espera_la_tabla_sin_lanzar_el_laminador(self):
        casos = [c for c in C.CASOS if c["espera"].get("codigo") in ANTES_DE_LAMINAR and c["id"] not in LO_DICE_BAMBU]
        self.assertEqual(sorted(c["id"] for c in casos),
                         ["aceptados-a-medias", "ajuste-desconocido", "bloque-hundido", "cambio-de-tipo-que-no-vale",
                          "capas-al-reves", "pieza-en-obj", "pieza-en-step", "pieza-no-cabe",
                          "proyecto-de-dos-objetos", "proyecto-escalado", "proyecto-truncado", "reglas-incoherentes"])
        for caso in casos:
            with self.subTest(caso=caso["id"]):
                rec = self.correr_caso_sin_laminar(caso)
                e = caso["espera"]
                self.assertEqual((rec["veredicto"], rec["codigo"]), (e["veredicto"], e["codigo"]), rec["mensaje"])
                self.assertEqual(SALIDA[rec["veredicto"]], e["salida"])
                if "completo" in e:
                    self.assertEqual(rec["completo"], e["completo"])
                if "datos_contiene" in e:
                    self.assertTrue(contiene(rec["datos"], e["datos_contiene"]))
                if caso["id"] == "proyecto-escalado":           # por la escala, no por otra cosa del 3MF mínimo
                    self.assertIn("el objeto del proyecto está escalado", rec["mensaje"])

    def test_los_casos_con_espera_error_no_se_corren_contra_la_operacion(self):
        # Se saltan, nunca cuentan como pasados: cada uno es un error del núcleo sin trabajo y con salida 3
        for caso in CON_ERROR:
            self.assertEqual(set(caso["espera"]), {"error", "salida"}, caso["id"])
            self.assertEqual(caso["espera"]["salida"], 3, caso["id"])
        self.assertEqual([c["id"] for c in CON_ERROR], ["pieza-no-existe"])
        self.skipTest(SALTADOS.format(n=len(CON_ERROR), ids=", ".join(c["id"] for c in CON_ERROR)))

    def test_un_proyecto_truncado_desde_otro_origen_tambien_es_proyecto_invalido(self):
        # ficheros_de_casos corta siempre el 3MF mínimo de proyecto_truncado; cortar otro proyecto (aquí el mínimo de
        # las pruebas, en test_bambu_real el neutro) no cambia el código
        from test_parts import proyecto_truncado

        caso = next(c for c in C.CASOS if c["id"] == "proyecto-truncado")
        LC.proyecto(self.lanzar / "otro.3mf")
        (self.lanzar / "proyectos").mkdir()
        proyecto_truncado.generar(self.lanzar / "proyectos", origen=self.lanzar / "otro.3mf")
        entradas, parametros = montar_caso(caso, self.lanzar)
        rec = self.correr(entradas, parametros, appimage=LC.falso_que_lamina(self.t))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "proyecto_invalido"), rec["mensaje"])
        self.assertEqual(LC.llamadas(self.t), [], "lanzó el laminador")


# Propuestos a la ventana A; cuando entren en la tabla, pasar sus auxiliares de test_parts.PROPUESTOS a AUXILIARES y
# quitar de aquí. La fila, en el formato de contracts/casos/se_imprime.json.
# proyecto-escalado entró en la tabla (A17, 29-11-2026): su mensaje se mira en TablaSinBambu.
PROPUESTOS = []


class Propuestos(SinLaminar):
    def test_cada_propuesto_es_nuevo_con_un_codigo_declarado_su_veredicto_y_su_salida(self):
        en_la_tabla = {c["id"] for c in C.CASOS}
        for caso in PROPUESTOS:
            with self.subTest(caso=caso["id"]):
                self.assertNotIn(caso["id"], en_la_tabla, "ya está en la tabla: quitarlo de aquí")
                e = caso["espera"]
                self.assertEqual(C.DECLARADOS[e["codigo"]]["veredicto"], e["veredicto"])
                self.assertEqual(SALIDA[e["veredicto"]], e["salida"])
                self.assertTrue((C.RAIZ / caso["probeta"]).is_file())

    def test_entre_la_tabla_y_los_propuestos_sale_cada_codigo_declarado_salvo_laminado_fallido(self):
        # laminado_fallido no lo provoca ningún caso desde la v0.4 (el de la lámina fina es ahora sin_capas); falta
        # buscar una entrada con la que Bambu Studio falle de otra manera (dicho a la ventana A, 29-11-2026). Lo
        # provoca test_codigos con un laminador falso.
        provocados = {c["espera"]["codigo"] for c in C.CASOS + PROPUESTOS if "codigo" in c["espera"]}
        self.assertEqual(set(CODIGOS) - provocados, {"laminado_fallido"})

    def test_cada_propuesto_da_lo_que_espera_contra_la_operacion_sin_lanzar_el_laminador(self):
        for caso in PROPUESTOS:
            with self.subTest(caso=caso["id"]):
                rec = self.correr_caso_sin_laminar(caso)
                e = caso["espera"]
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"], SALIDA[rec["veredicto"]]),
                                 (e["veredicto"], e["codigo"], e["completo"], e["salida"]), rec["mensaje"])
                if caso["id"] == "proyecto-escalado":           # por la escala, no por otra cosa del 3MF mínimo
                    self.assertIn("el objeto del proyecto está escalado", rec["mensaje"])


if __name__ == "__main__":
    unittest.main()
