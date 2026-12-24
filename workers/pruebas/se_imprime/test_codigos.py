"""Cada código de la lista cerrada, producido por la operación con un laminador falso (sin Bambu Studio): el que deja un
3MF laminado sintético cuyo G-code casa con su STL, el que falla, el que rechaza un valor. Y cuál gana cuando aplican
varios. Todo recibo se valida contra contracts/ (C.ConCarpeta.correr)."""

from __future__ import annotations

import json
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from gcode_fino import _comun as GC
from laminado import _comun as LC
from puerta import _comun as PC

from test_parts import bloque_hundido, proyecto_truncado, reglas_hueco_min_relajado, reglas_incoherentes
from talos_trabajadores.laminado import errores as LE
from talos_trabajadores.se_imprime import LaminadoPasajero, PeticionMal, SinLaminador, se_imprime

from . import _comun as C


def ficheros(carpeta: Path, fuera: Path) -> dict:
    """{ruta: (tamaño, mtime)} de todo lo que hay en `carpeta` salvo dentro de `fuera`."""
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in carpeta.rglob("*")
            if p.is_file() and fuera not in p.parents}


@PC.requiere_corte
class ConHecho(C.ConCarpeta):
    def hecho(self, forma: str = "cubo", **kw) -> tuple:
        """(3MF laminado sintético, nombre de su STL, ya en t/lanzar)."""
        d = self.t / f"hecho_{forma}"
        d.mkdir(exist_ok=True)
        if forma == "bloques":
            f, s = PC.bloques_3mf(d, kw.pop("hueco"), **kw)
        else:
            f, s = PC.cubo_3mf(d, **kw)
        shutil.copy(s, self.lanzar / s.name)
        return f, s.name

    def lamina(self, hecho: tuple, *, cabecera: dict | None = None, parametros: dict | None = None,
               ajustes: dict | None = None, mas=(), umbrales: dict | None = None, antes: str = "") -> tuple:
        proy = self.proyecto(ajustes=ajustes)
        falso = C.falso_que_deja(self.t, hecho[0], cabecera, antes)
        return self.correr([("pieza", hecho[1]), ("proyecto", proy), *mas], parametros, umbrales, appimage=falso)

    def sin_laminar(self, entradas: list, parametros: dict | None = None, **kw) -> dict:
        """La operación con un laminador falso que no debe llegar a llamarse."""
        falso = LC.falso_que_lamina(self.t)
        rec = self.correr(entradas, parametros, appimage=falso, **kw)[0]
        self.assertEqual(LC.llamadas(self.t), [], "llegó a lanzar el laminador")
        self.assertFalse(rec["completo"])
        return rec


class Pasa(ConHecho):
    def test_cubo_limpio_es_listo_con_capas_gramos_y_tiempo_y_completo(self):
        rec, _, salida = self.lamina(self.hecho())
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("pasa", "listo", True))
        self.assertEqual(rec["mensaje"], "It prints: 12 layers, 1.5 g, 10 min 00 s. No findings.")
        self.assertNotIn("que_si_funcionaria", rec)

    def test_deja_el_3mf_laminado_y_el_recibo_completo_de_la_puerta_en_salida_con_nombres_relativos(self):
        rec, trabajo, salida = self.lamina(self.hecho())
        lam, pu = rec["datos"]["laminado"], rec["datos"]["puerta"]
        # todas relativas a contexto.ruta_detalle (la carpeta del trabajo, la de encima de salida/), como datos.mallas
        self.assertEqual((lam["3mf"], lam["log"], lam["resultado"]),
                         ("salida/laminado/laminado.3mf", "salida/laminado/logs/laminado.log",
                          "salida/laminado/resultado.json"))
        self.assertEqual((pu["recibo"], pu["proceso"]), ("salida/puerta/gcode_fino.json", "salida/puerta/proceso.json"))
        # C7-R hallazgo 9: también la entrada de la puerta y las órdenes de `seguir`
        self.assertEqual(pu["entrada"]["3mf"], "salida/laminado/laminado.3mf")
        self.assertTrue(all("salida/puerta/gcode_fino.json" in o for o in pu["seguir"]), pu["seguir"])
        rutas = {r for _, r in C.rutas_en_cadenas(rec)}
        self.assertTrue({"salida/laminado/laminado.3mf", "salida/puerta/gcode_fino.json"} <= rutas, rutas)
        roto = {**rec, "datos": {**rec["datos"], "puerta": {**pu, "seguir": ["consultar puerta/gcode_fino.json"]}}}
        self.assertTrue(any("puerta/gcode_fino.json" in e for e in C.errores_de_contrato(roto, trabajo, salida)))
        for f in (lam["3mf"], lam["log"], lam["resultado"], pu["recibo"], pu["proceso"]):
            self.assertTrue((salida.parent / f).is_file(), f)
        self.assertEqual(lam["entrada"], "salida/laminado/laminado__entrada.3mf (deleted)")
        self.assertFalse((salida / "laminado" / "laminado__entrada.3mf").exists())
        self.assertEqual([p.name for p in salida.rglob(".bambu_*")], [])
        self.assertEqual((lam["proyecto"], lam["piezas"]), ("proyecto.3mf", ["cubo.stl"]))
        self.assertEqual(lam["ajustes"]["diferencias"], {})
        self.assertIn("escrito_distinto", lam["ajustes"]["explicadas_por_motivo"])
        self.assertEqual(json.loads((salida.parent / lam["resultado"]).read_text())["ajustes"]["diferencias"], {})

    def test_antes_de_laminar_quita_los_restos_de_un_trabajador_anterior_muerto_en_la_misma_salida(self):
        lam = self.t / "trabajo" / "salida" / "laminado"
        for d in (".bambu_home_viejo", ".bambu_tmp_viejo/bamboo_model", ".bambu_datadir_laminado_viejo"):
            (lam / d).mkdir(parents=True)
        (lam / ".bambu_grupo_999999").write_text('{"pid": 999999, "arranque": 1, "ejecutable": "x"}')
        rec, _, salida = self.lamina(self.hecho())
        self.assertEqual(rec["codigo"], "listo")
        self.assertEqual(sorted(p.name for p in lam.iterdir() if p.name.startswith(".bambu_")), [])

    def test_no_escribe_fuera_de_salida_ni_toca_las_entradas(self):
        hecho = self.hecho()
        proy = self.proyecto()
        (self.t / "falso").mkdir()
        falso = C.falso_que_deja(self.t / "falso", hecho[0])          # el falso apunta sus llamadas a su lado
        antes = ficheros(self.t, self.t / "trabajo" / "salida")
        antes = {k: v for k, v in antes.items() if not k.startswith(str(self.t / "falso"))}
        rec, trabajo, salida = self.correr([("pieza", hecho[1]), ("proyecto", proy)], appimage=falso)
        despues = {k: v for k, v in ficheros(self.t, salida).items() if not k.startswith(str(self.t / "falso"))}
        nuevas = sorted(set(despues) - set(antes))
        self.assertTrue(all(n.startswith(str(self.t / "trabajo" / "entradas")) for n in nuevas), nuevas)
        self.assertTrue(all(despues[k] == v for k, v in antes.items()))
        for e in trabajo["entradas"]:
            self.assertEqual(C.huella((self.t / "trabajo" / "entradas" / e["ruta"]).read_bytes()), e["sha256"])

    def test_umbrales_con_su_origen_del_enumerado_y_su_texto(self):
        rec = self.lamina(self.hecho())[0]
        u = rec["umbrales"]
        self.assertEqual((u["hueco_min"]["origen"], u["hueco_min"]["regla"], u["hueco_min"]["valor"]),
                         ("regla_de_ale", "hueco_min", 0.4))
        self.assertEqual((u["boquilla"]["origen"], u["boquilla"]["valor"], u["boquilla"]["unidad"]),
                         ("cabecera_gcode", 0.4, "mm"))
        self.assertEqual(u["zona_pared"]["origen"], "derivado")
        self.assertEqual(u["tolerancia_sobra"]["origen"], "derivado")
        self.assertEqual((u["nivel_hueco_abierto"]["origen"], u["nivel_hueco_abierto"]["valor"]),
                         ("propuesta", "a_mirar"))
        self.assertEqual(u["alto_capa"]["origen"], "cabecera_gcode")
        self.assertEqual((u["cama_xy"]["valor"], u["cama_xy"]["origen"]), ([0.0, 200.0, 0.0, 200.0], "proyecto"))
        self.assertEqual(u["alto_impresion"]["valor"], 150.0)
        self.assertTrue(all(x.get("detalle_origen") for x in u.values()))
        self.assertNotIn("regla_proceso", json.dumps(u))

    def test_herramientas_y_alcance(self):
        rec = self.lamina(self.hecho())[0]
        nombres = {h["nombre"]: h["version"] for h in rec["herramientas"]}
        self.assertLessEqual({"talos_trabajadores", "python", "numpy", "shapely", "scipy", "trimesh"}, set(nombres))
        self.assertEqual(nombres["BambuStudio"], "02.08.02.61")
        self.assertIn("BambuStudio 02.08.02.61 G-code", rec["alcance"]["medido_sobre"])
        self.assertIn("cubo.stl", rec["alcance"]["medido_sobre"])
        no_cubre = " | ".join(rec["alcance"]["no_cubre"])
        for palabra in ("nothing has been printed", "sloped in Z", "more than one object", "different offsets"):
            self.assertIn(palabra, no_cubre)


    def test_el_alcance_dice_lo_que_no_se_mira_de_tapas_relleno_balsa_y_soporte(self):
        rec = self.lamina(self.hecho())[0]
        no_cubre = " | ".join(rec["alcance"]["no_cubre"])
        self.assertIn("covers: it is checked that every top and bottom face wider than the walls has a layer",
                      no_cubre)
        self.assertIn("not how many solid layers it has or their thickness", no_cubre)
        self.assertIn("infill: it is checked that the interior of each layer is not empty", no_cubre)
        self.assertIn("raft and support: they are not compared with the CAD", no_cubre)
        self.assertNotIn("0% infill passes", no_cubre)
        self.assertTrue(rec["datos"]["tapas"]["mirado"])
        self.assertIn("overhangs, bridges and regions in mid-air: it is not checked whether there is anything under "
                      "each bead to hold it up; a whole piece that rests neither on the bed nor on another piece "
                      "comes out as to review (parte_sobre_soporte), but not whether the support holds it", rec["alcance"]["no_cubre"])


# Líneas de Bambu Studio 02.08.02.61 tal cual (medidas con el proyecto neutro: voladizo_10, banco_rasgos)
VOLADIZO = ("[warning] plate 1: found NON_CRITICAL slicing warnings: It seems object probeta has floating cantilever. "
            "Please re-orient the object or enable support generation.")
REGIONES = VOLADIZO.replace("floating cantilever", "floating regions")


class AvisosDelLaminador(ConHecho):
    def aviso(self, *lineas: str) -> str:
        return "".join(f"echo '{ln}'\n" for ln in lineas)

    def test_un_aviso_de_voladizo_o_de_partes_en_el_aire_nunca_pasa_y_dice_el_aviso(self):
        for linea in (VOLADIZO, REGIONES):
            with self.subTest(linea=linea):
                rec = self.lamina(self.hecho(), antes=self.aviso(linea))[0]
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                                 ("no_evaluable", "aviso_del_laminador", False), rec["mensaje"])
                texto = linea.split("slicing warnings: ")[1]
                self.assertEqual(rec["mensaje"], f"The slicer warns about something this command does not check: “{texto}” "
                                                 "(overhang or region in mid-air without support).")
                self.assertEqual(rec["que_si_funcionaria"], C.DECLARADOS["aviso_del_laminador"]["que_si_funcionaria"])
                self.assertIn(f"what the slicer warns about, “{texto}” (overhang or region in mid-air without support): "
                              "this command does not check overhangs or regions in mid-air", rec["alcance"]["no_cubre"])
                shutil.rmtree(self.t / "trabajo")

    def test_un_aviso_de_laminado_que_la_orden_no_conoce_tampoco_pasa_y_va_tal_cual(self):
        for linea in ("[warning] plate 1: found NON_CRITICAL slicing warnings: Algo nuevo de otra versión.",
                      "[error] plate 1: found CRITICAL slicing warnings: Otra cosa.",
                      "[warning] plate 1: found slicing warnings: Sin nivel."):
            with self.subTest(linea=linea):
                rec = self.lamina(self.hecho(), antes=self.aviso(linea))[0]
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "aviso_del_laminador"))
                texto = linea.split("slicing warnings: ")[1]
                self.assertEqual(rec["mensaje"], f"The slicer warns about something this command does not check: “{texto}” (a "
                                                 "warning this command does not know).")
                shutil.rmtree(self.t / "trabajo")

    def test_dos_avisos_van_los_dos_en_el_mensaje(self):
        rec = self.lamina(self.hecho(), antes=self.aviso(VOLADIZO, REGIONES))[0]
        self.assertEqual(rec["codigo"], "aviso_del_laminador")
        self.assertIn("floating cantilever", rec["mensaje"])
        self.assertIn("floating regions", rec["mensaje"])

    def test_con_fallas_en_el_g_code_y_un_aviso_de_voladizo_es_falla(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.2), antes=self.aviso(VOLADIZO))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "parcial_con_fallas", False))

    def test_un_aviso_gana_a_una_comprobacion_sin_mirar_y_a_mirar_solo_unas_capas(self):
        # codigos.PRECEDENCIA: de los no evaluables, el aviso es el que habla de la pieza
        for k, kw in enumerate(({"cabecera": {"line_width": None}}, {"parametros": {"capas": [1, 3]}})):
            with self.subTest(kw=kw):
                rec = self.lamina(self.hecho(), antes=self.aviso(VOLADIZO), **kw)[0]
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                                 ("no_evaluable", "aviso_del_laminador", False), rec["mensaje"])
                shutil.rmtree(self.t / "trabajo")

    def test_avisos_que_no_son_de_laminado_no_cambian_el_veredicto(self):
        rec = self.lamina(self.hecho(), antes=self.aviso(
            "[warning] load_nozzle_infos_with_compatibility: building nozzle list from filament map and volume types",
            "[warning] run:2873, can not find system preset file: x.json"))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("pasa", "listo"))
        self.assertEqual(len(rec["datos"]["laminado"]["avisos"]), 2)


class AMirarYFalla(ConHecho):
    def test_hueco_abierto_de_0_38_es_listo_con_a_mirar(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.38))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("a_mirar", "listo_con_a_mirar", True))
        n = sum(f["cuentan"] for f in rec["datos"]["puerta"]["tabla"] if f["nivel"] == "a_mirar")
        self.assertGreater(n, 0)
        self.assertEqual(rec["mensaje"], f"It prints, with {n} findings to review.")

    def test_hueco_de_0_20_es_falla_con_la_peor_zona_en_el_mensaje(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.2))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "fallas_en_gcode", True))
        n = rec["datos"]["puerta"]["n_zonas_falla"]
        self.assertGreater(n, 0)
        self.assertTrue(rec["mensaje"].startswith(f"It does not print as it is: {n} zones with failures. The worst: huecos in "
                                                  "layers "), rec["mensaje"])

    def test_un_cambio_de_resolution_no_afloja_el_umbral_de_ruido_y_el_hueco_de_0_20_sigue_en_falla(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.2), ajustes={**LC.AJUSTES, "resolution": "0.012"},
                          parametros={"cambios": {"resolution": "0.5"}}, cabecera={"resolution": "0.5"})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "fallas_en_gcode", True))
        u = rec["umbrales"]["ancho_hueco_ruido"]
        self.assertEqual((u["valor"], u["origen"]), (0.05, "decision_herramienta"))
        self.assertIn("the header gave 1 and 0.05 is used", u["detalle_origen"])
        self.assertTrue(any("tool's limit" in a for a in rec["datos"]["puerta"]["avisos"]))

    def test_regla_relajada_sin_aceptar_es_falla_y_su_umbral_viene_de_la_peticion(self):
        (self.lanzar / "reglas").mkdir()
        reglas_hueco_min_relajado.generar(self.lanzar / "reglas")
        rec = self.lamina(self.hecho(), mas=[("reglas", "reglas/hueco_min_relajado.json")])[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "regla_relajada_sin_aceptar"))
        self.assertEqual(rec["mensaje"], "The rules hueco_min are relaxed compared with the default ones and "
                                         "nobody has accepted it.")
        self.assertEqual((rec["umbrales"]["hueco_min"]["valor"], rec["umbrales"]["hueco_min"]["origen"]),
                         (0.35, "peticion"))

    def test_ajuste_que_no_llega_al_g_code_es_falla(self):
        rec = self.lamina(self.hecho(), cabecera={"sparse_infill_speed": "100"})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "ajuste_no_llego"))
        self.assertEqual(rec["mensaje"], "Sliced, but 1 settings of the project did not reach the G-code.")
        self.assertEqual(rec["datos"]["laminado"]["ajustes"]["diferencias"],
                         {"sparse_infill_speed": {"proyecto": '["270", "370"]', "cabecera": "100"}})

    def test_miles_de_ajustes_que_no_llegan_caben_en_el_recibo_con_cuantos_son_y_enteros_en_el_fichero(self):
        nuevas = {f"ajuste_nuevo_{i:05d}": "x" * 300 for i in range(4000)}
        rec, _, salida = self.lamina(self.hecho(), ajustes={**LC.AJUSTES, **nuevas},
                                     cabecera={k: None for k in nuevas})
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "ajuste_no_llego"))
        self.assertEqual(rec["mensaje"], "Sliced, but 4000 settings of the project did not reach the G-code.")
        a = rec["datos"]["laminado"]["ajustes"]
        self.assertEqual((len(a["diferencias"]), a["n_diferencias"]), (50, 4000))
        self.assertIn("the full lists are in salida/laminado/resultado.json", rec["datos"]["laminado"]["recortado"])
        entero = json.loads((salida / "laminado" / "resultado.json").read_text())
        self.assertEqual(len(entero["ajustes"]["diferencias"]), 4000)

    def test_ajuste_sin_causa_es_a_mirar(self):
        rec = self.lamina(self.hecho(), ajustes={**LC.AJUSTES, "filament_prime_volume": ["30"]},
                          cabecera={"filament_prime_volume": "50"})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("a_mirar", "ajustes_sin_causa", True))
        self.assertEqual(list(rec["datos"]["laminado"]["ajustes"]["sin_causa"]), ["filament_prime_volume"])

    def test_con_un_filamento_y_la_cabecera_45_el_volumen_de_purga_no_es_sin_causa(self):
        rec = self.lamina(self.hecho(), ajustes={**LC.AJUSTES, "filament_prime_volume": ["30"]},
                          cabecera={"filament_prime_volume": "45"})[0]
        self.assertEqual(rec["codigo"], "listo")
        por_motivo = rec["datos"]["laminado"]["ajustes"]["explicadas_por_motivo"]
        self.assertEqual(por_motivo["la_ignora_la_linea_de_ordenes"], 1)


class Parcial(ConHecho):
    def test_solo_unas_capas_sin_fallas_es_parcial_sin_fallas_y_nunca_pasa(self):
        rec = self.lamina(self.hecho(), parametros={"capas": [1, 3]})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "parcial_sin_fallas", False))
        self.assertIn("the layers outside 1–3 (out of 12): they were not checked", rec["alcance"]["no_cubre"])

    def test_capas_que_cubren_todo_el_g_code_tambien_son_parcial_y_nunca_pasa(self):
        rec = self.lamina(self.hecho(), parametros={"capas": [0, 1000000]})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "parcial_sin_fallas", False))
        self.assertIn("the whole part: with `capas` the receipt is partial even if 0–1000000 covers the 12 layers of the G-code",
                      rec["alcance"]["no_cubre"])

    def test_capas_justas_del_g_code_con_algo_a_mirar_tampoco_es_listo_con_a_mirar(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.38), parametros={"capas": [1, 3]})[0]
        self.assertEqual((rec["codigo"], rec["completo"]), ("parcial_sin_fallas", False))

    def test_solo_unas_capas_con_fallas_es_parcial_con_fallas(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.2), parametros={"capas": [1, 1]})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "parcial_con_fallas", False))
        self.assertTrue(rec["mensaje"].startswith("Only a portion was checked and there are already "), rec["mensaje"])

    def test_una_comprobacion_sin_mirar_es_comprobacion_sin_mirar(self):
        rec = self.lamina(self.hecho(), cabecera={"line_width": None})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "comprobacion_sin_mirar", False))
        self.assertEqual(rec["mensaje"], "Could not be checked: paredes (the header has no line_width).")
        self.assertIn("not checked: paredes (the header has no line_width)", rec["alcance"]["no_cubre"])

    def test_una_capa_que_no_se_pudo_mirar_con_hallazgos_a_mirar_en_las_demas_es_comprobacion_sin_mirar(self):
        from talos_trabajadores.gcode_fino import analisis
        original = analisis.comprobar_huecos

        def rota_en_la_2(capa, *a, **k):
            if capa["n"] == 2:
                raise RuntimeError("capa rota a propósito")
            return original(capa, *a, **k)

        with mock.patch.object(analisis, "comprobar_huecos", rota_en_la_2):
            rec = self.lamina(self.hecho("bloques", hueco=0.38))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "comprobacion_sin_mirar", False))
        self.assertEqual(rec["mensaje"], "Could not be checked: huecos (1 layers with an error).")

    def test_huecos_abiertos_sin_ancho_minimo_son_comprobacion_sin_mirar(self):
        from talos_trabajadores.gcode_fino import analisis
        original = analisis.comprobar_huecos

        def sin_ancho_min(*a, **k):
            hs = original(*a, **k)
            for h in hs:
                h["detalle"].pop("ancho_hueco_min_mm", None)
            return hs

        with mock.patch.object(analisis, "comprobar_huecos", sin_ancho_min):
            rec = self.lamina(self.hecho("bloques", hueco=0.38))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "comprobacion_sin_mirar", False))
        self.assertEqual(rec["mensaje"], "Could not be checked: huecos (3 open gaps with no minimum width).")

    def test_un_g_code_que_no_se_puede_mirar_es_comprobacion_sin_mirar(self):
        sin_ancho = ["; FEATURE: Outer wall", "G1 X100.2 Y100.2 F30000", "G1 X109.8 Y100.2 E0.05"]
        rec = self.lamina(self.hecho(lineas_capa=lambda n: sin_ancho))[0]
        self.assertEqual((rec["codigo"], rec["completo"]), ("comprobacion_sin_mirar", False))
        self.assertEqual(rec["mensaje"], "Could not be checked: the G-code has no “; LINE_WIDTH:”: the width of the "
                                         "beads is unknown.")
        self.assertIn("it could not be checked", rec["alcance"]["medido_sobre"])

    def test_un_tipo_de_linea_desconocido_es_tipo_de_linea_desconocido(self):
        rec = self.lamina(self.hecho(lineas_capa=lambda n: GC.loop(100, 100, 110, 110, tipo="Rara")))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "tipo_de_linea_desconocido"))
        self.assertEqual(rec["mensaje"], "The G-code has a line type that the command does not know: “Rara”.")


class CadFueraDelGcode(ConHecho):
    """El G-code (sintético) acaba antes que el CAD o no corta una parte: nunca «pasa»."""

    def con_encima(self, nombre: str, encima: tuple) -> tuple:
        """Cubo de 10 × 10 × 2,4 con su perímetro y su relleno macizo en sus 12 capas y, en la misma parte, la caja
        `encima` (x0, y0, x1, y1, alto) apoyada en su cara de arriba, sin ningún cordón. → (3MF laminado sintético,
        nombre de su STL)."""
        d = self.t / f"hecho_{nombre}"
        d.mkdir()
        x0, y0, x1, y1, alto = encima
        cama = GC._malla.unir(GC.caja(100, 100, 110, 110, 2.4), GC.caja(x0 + 100, y0 + 100, x1 + 100, y1 + 100, alto, 2.4))
        f = GC.tmf(d / f"{nombre}.3mf", [{"partes": [(nombre, cama)]}], GC.gcode(
            [GC.loop(100, 100, 110, 110) + GC.macizo(100, 100, 110, 110, GC.tipo_macizo(n, 12)) for n in range(1, 13)]))
        GC.stl(self.lanzar / f"{nombre}.stl", GC._malla.unir(GC.caja(0, 0, 10, 10, 2.4), GC.caja(x0, y0, x1, y1, alto, 2.4)))
        return f, f"{nombre}.stl"

    def test_un_pasador_por_encima_de_la_ultima_capa_es_falla_y_el_mensaje_dice_las_capas_que_faltan(self):
        rec = self.lamina(self.con_encima("pasador", (4.875, 4.875, 5.125, 5.125, 0.6)))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "fallas_en_gcode", True))
        self.assertIn("the CAD goes on above the last layer of the G-code (out of 12): layers 13–15 (z 2.4–3 mm) are "
                      "not in the G-code", rec["mensaje"])

    def test_con_capas_el_alcance_dice_que_capas_sin_g_code_se_miraron_y_cuales_no(self):
        hecho = self.con_encima("pasador", (4.875, 4.875, 5.125, 5.125, 0.6))
        # la 12 del G-code y la 13 sin G-code (el pasador, sin cordones): se ve la falla; 14–15 no se miran
        rec = self.lamina(hecho, parametros={"capas": [12, 13]})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "parcial_con_fallas"))
        no_cubre = rec["alcance"]["no_cubre"]
        self.assertIn("the layers of the G-code outside 12–12 (out of 12): they were not checked", no_cubre)
        self.assertIn("layers 13–13 with no G-code (the CAD goes on above the last layer of the G-code): they were "
                      "checked, as layers with no beads", no_cubre)
        self.assertIn("layers 14–15 with no G-code (the CAD goes on above the last layer of the G-code): they were not checked "
                      "(outside `capas`)", no_cubre)
        shutil.rmtree(self.t / "trabajo")
        # todas las del G-code y ninguna sin G-code: la falla del pasador queda fuera, y se dice
        rec = self.lamina(hecho, parametros={"capas": [0, 12]})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "parcial_sin_fallas"), rec["mensaje"])
        self.assertIn("layers 13–15 with no G-code (the CAD goes on above the last layer of the G-code): they were not checked "
                      "(outside `capas`)", rec["alcance"]["no_cubre"])

    def test_un_relieve_de_menos_de_media_capa_encima_pasa_y_el_alcance_dice_que_no_se_mira(self):
        rec = self.lamina(self.con_encima("relieve", (2.5, 2.5, 7.5, 7.5, 0.09)))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("pasa", "listo"))
        self.assertIn("what the CAD extends above the last layer of the G-code (0.09 mm, less than half a layer): "
                      "below the resolution in z, it is not checked", rec["alcance"]["no_cubre"])

    def test_una_parte_que_no_corta_ninguna_capa_del_g_code_nunca_pasa(self):
        # las dos piezas de la petición apoyan en la cama; el 3MF que deja el laminador trae la b entera bajo ella
        d = self.t / "hecho_bajo"
        d.mkdir()
        f = GC.tmf(d / "bajo.3mf", [{"partes": [("a", GC.caja(100, 100, 110, 110, 2.4)),
                                                ("b", GC.caja(120, 100, 130, 110, 0.6, -5))]}],
                   GC.gcode(
            [GC.loop(100, 100, 110, 110) + GC.macizo(100, 100, 110, 110, GC.tipo_macizo(n, 12)) for n in range(1, 13)]))
        GC.stl(self.lanzar / "a.stl", GC.caja(0, 0, 10, 10, 2.4))
        GC.stl(self.lanzar / "b.stl", GC.caja(20, 0, 30, 10, 0.6))
        proy = self.proyecto()
        rec = self.correr([("pieza", "a.stl"), ("pieza", "b.stl"), ("proyecto", proy)],
                          appimage=C.falso_que_deja(self.t, f))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "comprobacion_sin_mirar", False))
        self.assertIn("b: no layer of the G-code cuts this piece", rec["mensaje"])


class Laminado(ConHecho):
    def test_bambu_que_falla_es_laminado_fallido_con_el_registro_en_datos(self):
        cubo = self.hecho()
        proy = self.proyecto()
        rec, _, salida = self.correr([("pieza", cubo[1]), ("proyecto", proy)], appimage=LC.falso_que_falla(self.t))
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "laminado_fallido", False))
        self.assertEqual(rec["mensaje"], "The slicer did not finish: slicing of proyecto.3mf: Bambu Studio exited "
                                         "with code 3.")
        self.assertEqual(rec["datos"]["laminado"]["error"], "LaminadoFallido")
        self.assertTrue((salida.parent / rec["datos"]["laminado"]["log"]).is_file())
        self.assertIsNone(rec["datos"]["puerta"])
        self.assertNotIn("BambuStudio", {h["nombre"] for h in rec["herramientas"]})

    def test_bambu_muerto_por_una_senal_o_sin_sitio_no_deja_recibo_es_pasajero(self):
        cubo = self.hecho()
        proy = self.proyecto()
        for nombre, cuerpo in (("segv", "kill -SEGV $$"), ("disco", 'echo "No space left on device"; exit 1')):
            with self.subTest(nombre):
                d = self.t / nombre
                d.mkdir()
                base, salida = self.t / nombre / "entradas", self.t / nombre / "salida"
                base.mkdir()
                trabajo = C.montar(self.lanzar, base, [("pieza", cubo[1]), ("proyecto", proy)])
                with self.assertRaisesRegex(LaminadoPasajero, "Bambu Studio") as e:
                    se_imprime(trabajo, base, salida, appimage=LC.falso(d, cuerpo), reloj=C.reloj)
                self.assertNotIn(str(self.t), str(e.exception))
                self.assertEqual(list((salida / "laminado").glob("*__entrada.3mf")), [])

    def test_bambu_que_dice_invalid_value_de_un_valor_pedido_es_cambio_invalido(self):
        cubo = self.hecho()
        proy = self.proyecto()
        falso = LC.falso(self.t, 'echo "Param values in 3mf/config error: "; echo "layer_height: invalid value '
                                 '-1.000000"; echo "run found error, return -18, exit..."; exit 238')
        rec = self.correr([("pieza", cubo[1]), ("proyecto", proy)], {"cambios": {"layer_height": -1}},
                          appimage=falso)[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "cambio_invalido"))
        self.assertEqual(rec["mensaje"], "The change layer_height = -1 is not valid.")

    def test_un_texto_que_no_es_numero_donde_el_proyecto_tiene_un_numero_se_rechaza_sin_laminar(self):
        cubo = self.hecho()
        rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", self.proyecto())],
                               {"cambios": {"layer_height": "abc"}})
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "cambio_invalido"))
        self.assertEqual(rec["mensaje"], "The change layer_height = abc is not valid.")

    def test_un_cambio_de_un_ajuste_de_la_impresora_se_rechaza_sin_laminar(self):
        cubo = self.hecho()
        proy = self.proyecto(ajustes={**LC.AJUSTES, "nozzle_diameter": ["0.4"]})
        for k, (clave, valor) in enumerate((("nozzle_diameter", "0.2"), ("printable_area", "0x0,600x0,600x600,0x600"),
                                            ("printable_height", "6"))):
            with self.subTest(clave):
                rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", proy)], {"cambios": {clave: valor}},
                                       nombre=f"m{k}")
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["mensaje"]),
                                 ("rechazado", "cambio_invalido", f"The change {clave} = {valor} is not valid."))
                self.assertEqual(rec["datos"]["laminado"]["motivo"],
                                 f"{clave} is a setting of the project's printer: it cannot be changed from the "
                                 "request")

    def test_un_g_code_para_otra_boquilla_que_la_de_la_impresora_nunca_pasa(self):
        rec = self.lamina(self.hecho(), cabecera={"printer_variant": "0.4", "nozzle_diameter": "0.2"})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "comprobacion_sin_mirar"))
        self.assertEqual(rec["mensaje"], "Could not be checked: the G-code says nozzle 0.2 and the project's printer "
                                         "has 0.4 (printer_variant): it cannot be printed like that on it.")

    def test_bambu_que_dice_que_un_valor_pedido_esta_fuera_de_rango_es_cambio_invalido(self):
        cubo = self.hecho()
        proy = self.proyecto()
        falso = C.falso_que_rechaza_un_valor(self.t, "layer_height", "0")
        rec = self.correr([("pieza", cubo[1]), ("proyecto", proy)], {"cambios": {"layer_height": 0}},
                          appimage=falso)[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "cambio_invalido"))
        self.assertEqual(rec["mensaje"], "The change layer_height = 0 is not valid.")

    def test_pieza_mayor_que_la_cama_es_falla_sin_laminar_con_la_cama_en_umbrales(self):
        LC.stl_caja(self.lanzar / "placa.stl", 0, 0, 0, 400, 400, 2)
        rec = self.sin_laminar([("pieza", "placa.stl"), ("proyecto", self.proyecto())])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "pieza_no_cabe"))
        self.assertEqual(rec["mensaje"], "The part does not fit on the project's bed.")
        self.assertEqual(rec["umbrales"]["cama_xy"]["valor"], [0.0, 200.0, 0.0, 200.0])
        self.assertEqual(rec["datos"]["laminado"]["error"], "PiezaNoCabe")
        self.assertIn("bed 0…200", rec["datos"]["laminado"]["motivo"])

    def test_pieza_medio_hundida_bajo_la_cama_es_falla_sin_laminar_con_su_punto_mas_bajo(self):
        bloque_hundido.generar(self.lanzar)
        rec = self.sin_laminar([("pieza", "bloque_hundido.stl"), ("proyecto", self.proyecto())])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "pieza_no_apoya"))
        self.assertEqual(rec["mensaje"], "The part does not rest on the bed: the lowest point is at z = −2.00 mm and the "
                                         "bed at z = 0 (sunk: only what is above would be sliced).")
        lam = rec["datos"]["laminado"]
        self.assertEqual(lam["error"], "PiezaNoApoya")
        self.assertIn("the lowest point is at z = −2.00 mm", lam["motivo"])
        self.assertIn("does not rest on the bed", " ".join(rec["alcance"]["no_cubre"]))
        self.assertEqual(rec["umbrales"]["cama_xy"]["valor"], [0.0, 200.0, 0.0, 200.0])

    def test_una_parte_entera_bajo_la_cama_tampoco_apoya_aunque_la_otra_si(self):
        LC.stl_caja(self.lanzar / "a.stl", 0, 0, 0, 10, 10, 3)
        LC.stl_caja(self.lanzar / "b.stl", 10.38, 0, -5, 10, 10, 4)
        rec = self.sin_laminar([("pieza", "a.stl"), ("pieza", "b.stl"), ("proyecto", self.proyecto())])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "pieza_no_apoya"))
        self.assertIn("z = −5.00 mm", rec["mensaje"])
        self.assertNotIn("a.stl", rec["mensaje"])

    def test_bambu_que_no_saca_ninguna_capa_es_sin_capas_con_el_registro_en_datos(self):
        cubo = self.hecho()
        proy = self.proyecto()
        aviso = ("No layers were detected. You might want to repair your STL file(s) or check their size or thickness "
                 "and retry.")
        falso = LC.falso(self.t, f'echo "[2026-11-29 10:00:00.000000] [0x1] [error]   {aviso}"; exit 156')
        rec, _, salida = self.correr([("pieza", cubo[1]), ("proyecto", proy)], appimage=falso)
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "sin_capas", False))
        self.assertEqual(rec["mensaje"], f"The slicer produces no layers for the part: Bambu Studio says “{aviso}” "
                                         "(it does the same with a part thinner than one layer and with a broken mesh).")
        lam = rec["datos"]["laminado"]
        self.assertEqual(lam["error"], "LaminadoFallido")
        self.assertTrue((salida.parent / lam["log"]).is_file())
        self.assertIsNone(rec["datos"]["puerta"])
        self.assertIn("the G-code: the slicer produced no layers", rec["alcance"]["no_cubre"])

    def test_un_error_del_laminado_con_la_ruta_del_equipo_sale_sin_ella(self):
        cubo = self.hecho()
        proy = self.proyecto()
        base = self.t / "trabajo" / "entradas"

        def roto(proyecto, *a, **k):
            raise LE.ProyectoInvalido(f"[Errno 5] Input/output error: '{proyecto}'")

        with mock.patch("talos_trabajadores.se_imprime.operacion.laminar_proyecto", roto):
            rec = self.correr([("pieza", cubo[1]), ("proyecto", proy)], appimage=LC.falso_que_lamina(self.t))[0]
        self.assertEqual(rec["codigo"], "proyecto_invalido")
        self.assertIn("'proyecto.3mf'", rec["mensaje"])
        self.assertNotIn(str(base), json.dumps(rec, ensure_ascii=False))

    def test_bambu_que_no_arranca_o_una_salida_que_su_appimage_no_aguanta_no_dejan_recibo(self):
        cubo = self.hecho()
        proy = self.proyecto()
        app = self.t / "Bambu.AppImage"           # solo su cabecera: «AI\x02» en el byte 8
        app.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\x00" * 64)
        app.chmod(0o755)
        (self.t / "f").mkdir()
        for nombre, carpeta, programa, texto in (
                ("espacio", "a b", app, "the work folder has spaces and the Bambu Studio AppImage does not start "
                                        "from there"),
                ("127", "x", LC.falso(self.t / "f", "exit 127"), r"did not start: code 127")):
            with self.subTest(nombre):
                base, salida = self.t / nombre / "entradas", self.t / nombre / carpeta / "salida"
                base.mkdir(parents=True)
                trabajo = C.montar(self.lanzar, base, [("pieza", cubo[1]), ("proyecto", proy)])
                with self.assertRaisesRegex(SinLaminador, texto) as e:
                    se_imprime(trabajo, base, salida, appimage=programa, reloj=C.reloj)
                self.assertNotIn(str(self.t), str(e.exception))
                self.assertEqual(list((salida / "laminado").glob("*__entrada.3mf")), [])
                self.assertFalse((salida / "recibo.json").exists())

    def test_sin_laminador_no_hay_recibo(self):
        cubo = self.hecho()
        proy = self.proyecto()
        base, salida = self.t / "x" / "entradas", self.t / "x" / "salida"
        base.mkdir(parents=True)
        trabajo = C.montar(self.lanzar, base, [("pieza", cubo[1]), ("proyecto", proy)])
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BAMBU_APPIMAGE", None)
            with self.assertRaises(SinLaminador):
                se_imprime(trabajo, base, salida)


class Rechazos(ConHecho):
    def test_una_entrada_que_no_esta_en_la_carpeta_de_entradas_es_un_fallo_interno_sin_recibo(self):
        # pieza_no_existe está retirado (D-027): por el núcleo es entrada_ilegible antes de arrancar la operación
        cubo = self.hecho()
        proy = self.proyecto()
        (self.lanzar / "reglas").mkdir()
        reglas_hueco_min_relajado.generar(self.lanzar / "reglas")
        for k, entradas in enumerate(([("pieza", "no/existe.stl"), ("proyecto", proy)],
                                      [("pieza", cubo[1]), ("proyecto", "no_existe.3mf")],
                                      [("pieza", cubo[1]), ("proyecto", proy), ("reglas", "reglas/no_existe.json")],
                                      [("pieza", cubo[1]), ("proyecto", proy), ("aceptados", "no_existe.json")])):
            with self.subTest(entradas=entradas):
                base, salida = self.t / f"f{k}" / "entradas", self.t / f"f{k}" / "salida"
                base.mkdir(parents=True)
                trabajo = C.montar(self.lanzar, base, entradas)
                with self.assertRaisesRegex(PeticionMal, "internal failure: the copy of the input"):
                    se_imprime(trabajo, base, salida, appimage=LC.falso_que_lamina(self.t))
                self.assertFalse((salida / "recibo.json").exists())
        self.assertEqual(LC.llamadas(self.t), [])

    def test_capas_con_desde_mayor_que_hasta_es_capas_invalidas_con_recibo(self):
        cubo = self.hecho()
        rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", self.proyecto())], {"capas": [5, 1]})
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["mensaje"]),
                         ("rechazado", "capas_invalidas",
                          "The requested layers are not valid: from (5) is greater than to (1)."))
        self.assertEqual(rec["que_si_funcionaria"], C.DECLARADOS["capas_invalidas"]["que_si_funcionaria"])
        self.assertEqual(rec["datos"], {"laminado": None, "puerta": None})

    def test_pieza_en_obj_y_stl_ilegible_son_formato_no_admitido_y_un_step_sin_solido_es_solido_no_valido(self):
        # Hasta la 0.5.0 un STEP era formato_no_admitido; ahora se lee (test_step) y este no trae ningún sólido
        (self.lanzar / "pieza.step").write_text("ISO-10303-21;\n")
        rec = self.sin_laminar([("pieza", "pieza.step"), ("proyecto", self.proyecto())])
        self.assertEqual(rec["codigo"], "solido_no_valido", rec["mensaje"])
        (self.lanzar / "pieza.obj").write_text("v 0 0 0\n")
        rec = self.sin_laminar([("pieza", "pieza.obj"), ("proyecto", self.proyecto())], nombre="obj")
        self.assertEqual((rec["codigo"], rec["mensaje"]),
                         ("formato_no_admitido", "The part pieza.obj is neither an STL nor a STEP."))
        (self.lanzar / "roto.stl").write_bytes(b"\x00" * 30)
        rec = self.sin_laminar([("pieza", "roto.stl"), ("proyecto", self.proyecto())], nombre="otro")
        self.assertEqual((rec["codigo"], rec["datos"]["laminado"]["error"]),
                         ("formato_no_admitido", "FormatoNoAdmitido"))

    def test_proyecto_truncado_es_proyecto_invalido(self):
        cubo = self.hecho()
        (self.lanzar / "proyectos").mkdir()
        proyecto_truncado.generar(self.lanzar / "proyectos", origen=self.lanzar / self.proyecto())
        rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", "proyectos/truncado.3mf")])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "proyecto_invalido"))
        self.assertTrue(rec["mensaje"].startswith("The project cannot be read: truncado.3mf is damaged or truncated"))

    def test_proyecto_de_dos_objetos_es_proyecto_no_admitido(self):
        cubo = self.hecho()
        rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", self.proyecto(items=2))])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "proyecto_no_admitido"))

    def test_proyecto_con_su_objeto_escalado_o_girado_es_proyecto_no_admitido_sin_laminar(self):
        cubo = self.hecho()
        for k, (item, que) in enumerate((("2 0 0 0 2 0 0 0 2 95 95 0", "scaled"),
                                         ("1 0 0 0 0 1 0 -1 0 95 95 0", "rotated"))):
            with self.subTest(que):
                modelo = LC.MODELO.replace("{items}", LC.ITEM.replace("1 0 0 0 1 0 0 0 1 95 95 0", item))
                proy = self.proyecto(f"p{k}.3mf", extra={"3D/3dmodel.model": modelo})
                rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", proy)], nombre=f"t{k}")
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "proyecto_no_admitido"))
                self.assertIn(f"the object of the project is {que}", rec["mensaje"])

    def test_reglas_incoherentes_y_umbrales_en_la_peticion_son_reglas_invalidas(self):
        cubo = self.hecho()
        (self.lanzar / "reglas").mkdir()
        reglas_incoherentes.generar(self.lanzar / "reglas")
        rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", self.proyecto()),
                                ("reglas", "reglas/incoherentes.json")])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "reglas_invalidas"))
        self.assertIn("hueco_min_imprimible (0.5) cannot exceed hueco_min (0.4)", rec["mensaje"])
        pedido = {"hueco_min": {"valor": 0.3, "unidad": "mm", "origen": "peticion", "detalle_origen": "lo pide"}}
        rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", self.proyecto())], umbrales=pedido, nombre="otro")
        self.assertEqual(rec["codigo"], "reglas_invalidas")
        self.assertEqual(rec["umbrales"], pedido)

    def test_ajuste_desconocido_y_cambios_que_no_valen(self):
        cubo = self.hecho()
        proy = self.proyecto()
        rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", proy)], {"cambios": {"ajuste_que_no_existe": 1}})
        self.assertEqual((rec["codigo"], rec["mensaje"]),
                         ("ajuste_desconocido", "The setting ajuste_que_no_existe does not exist in the slicer."))
        for k, (cambios, mensaje) in enumerate((({"sparse_infill_speed": "1,2,3"},
                                                 "The change sparse_infill_speed = 1,2,3 is not valid."),
                                                ({"layer_height": None}, "The change layer_height = null is not valid."),
                                                ({"wall_loops": True}, "The change wall_loops = true is not valid."))):
            with self.subTest(cambios=cambios):
                rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", proy)], {"cambios": cambios}, nombre=f"c{k}")
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["mensaje"]),
                                 ("rechazado", "cambio_invalido", mensaje))

    def test_texto_en_una_clave_que_vale_1_y_valores_enormes_son_cambio_invalido_sin_laminar_y_el_recibo_cabe(self):
        cubo = self.hecho()
        proy = self.proyecto(ajustes={**LC.AJUSTES, "print_flow_ratio": "1"})
        largo = "a" * 1_100_000
        enorme = json.dumps({"x": largo})
        lista = json.dumps(["1"] * 50_000)
        for k, (cambios, mensaje) in enumerate((
                ({"print_flow_ratio": "abc"}, "The change print_flow_ratio = abc is not valid."),
                ({"wall_loops": largo}, f"The change wall_loops = {'a' * 300}… (1100000 characters) is not valid."),
                ({"wall_loops": {"x": largo}}, f"The change wall_loops = {enorme[:300]}… ({len(enorme)} characters) "
                                               "is not valid."),
                ({"sparse_infill_speed": ["1"] * 50_000}, f"The change sparse_infill_speed = {lista[:300]}… "
                                                          f"({len(lista)} characters) is not valid."))):
            with self.subTest(clave=list(cambios)[0]):
                rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", proy)], {"cambios": cambios}, nombre=f"g{k}")
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["mensaje"]),
                                 ("rechazado", "cambio_invalido", mensaje))
                self.assertLess(len(json.dumps(rec, ensure_ascii=False).encode()), 10_000)

    def test_aceptados_rotos_son_aceptados_invalido(self):
        cubo = self.hecho()
        (self.lanzar / "aceptados.json").write_text("{")
        rec = self.sin_laminar([("pieza", cubo[1]), ("proyecto", self.proyecto()), ("aceptados", "aceptados.json")])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "aceptados_invalido"))
        self.assertTrue(rec["mensaje"].startswith("The file of accepted findings cannot be read: file of accepted "
                                                  "findings aceptados.json damaged or incomplete"), rec["mensaje"])

    def test_una_peticion_sin_la_forma_de_la_orden_no_da_recibo(self):
        cubo = self.hecho()
        proy = self.proyecto()
        for k, (entradas, parametros) in enumerate((
                ([("pieza", cubo[1]), ("proyecto", proy)], {"cambio": {}}),
                ([("pieza", cubo[1]), ("proyecto", proy)], {"capas": [0, "5"]}),
                ([("pieza", cubo[1]), ("proyecto", proy)], {"capas": [-1, 5]}),
                ([("pieza", cubo[1]), ("proyecto", proy)], {"capas": [1, 2, 3]}),
                ([("pieza", cubo[1])], {}),
                ([("pieza", cubo[1]), ("proyecto", proy), ("plano", proy)], {}))):
            with self.subTest(entradas=entradas, parametros=parametros):
                base = self.t / f"m{k}" / "entradas"
                base.mkdir(parents=True)
                trabajo = C.montar(self.lanzar, base, entradas, parametros)
                with self.assertRaises(PeticionMal):
                    se_imprime(trabajo, base, self.t / f"m{k}" / "salida", appimage=LC.falso_que_lamina(self.t))

    def test_una_copia_que_no_es_la_que_peso_el_nucleo_no_da_recibo(self):
        cubo = self.hecho()
        base = self.t / "x" / "entradas"
        base.mkdir(parents=True)
        trabajo = C.montar(self.lanzar, base, [("pieza", cubo[1]), ("proyecto", self.proyecto())])
        (base / cubo[1]).chmod(0o600)
        with open(base / cubo[1], "ab") as f:
            f.write(b"\0")
        with self.assertRaisesRegex(PeticionMal, "fingerprint"):
            se_imprime(trabajo, base, self.t / "x" / "salida", appimage=LC.falso_que_lamina(self.t))
        self.assertEqual(LC.llamadas(self.t), [])


class Precedencia(ConHecho):
    def test_fallas_en_el_g_code_ganan_a_un_ajuste_sin_causa_que_sigue_en_datos(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.2), ajustes={**LC.AJUSTES, "filament_prime_volume": ["30"]},
                          cabecera={"filament_prime_volume": "50"})[0]
        self.assertEqual(rec["codigo"], "fallas_en_gcode")
        self.assertEqual(list(rec["datos"]["laminado"]["ajustes"]["sin_causa"]), ["filament_prime_volume"])

    def test_un_ajuste_que_no_llega_gana_a_un_g_code_limpio(self):
        rec = self.lamina(self.hecho(), cabecera={"sparse_infill_speed": "100"})[0]
        self.assertEqual(rec["codigo"], "ajuste_no_llego")
        self.assertEqual(rec["datos"]["puerta"]["codigo"], 0)

    def test_hallazgos_a_mirar_ganan_a_un_ajuste_sin_causa(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.38), ajustes={**LC.AJUSTES, "filament_prime_volume": ["30"]},
                          cabecera={"filament_prime_volume": "50"})[0]
        self.assertEqual(rec["codigo"], "listo_con_a_mirar")

    def test_fallas_con_una_comprobacion_sin_mirar_son_parcial_con_fallas(self):
        rec = self.lamina(self.hecho("bloques", hueco=0.2), cabecera={"line_width": None})[0]
        self.assertEqual((rec["codigo"], rec["completo"]), ("parcial_con_fallas", False))
        self.assertIn("not checked: paredes (the header has no line_width)", rec["alcance"]["no_cubre"])


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------------------------------------------------------------
# C7: tapas y relleno mirados en el G-code, y datos.impresion de la cabecera
# ------------------------------------------------------------------------------------------------------------------
def _capa(n: int, capas: int = 12, *, suelo=True, tapa=True, relleno="macizo") -> list:
    """Líneas de la capa n del cubo sintético (100…110): perímetro y, según la capa, suelo, tapa o relleno (macizo,
    ralo: una línea de cada 8, o nada)."""
    out = GC.loop(100, 100, 110, 110)
    if n == 1:
        return out + (GC.macizo(100, 100, 110, 110, "Bottom surface") if suelo else [])
    if n == capas:
        return out + (GC.macizo(100, 100, 110, 110, "Top surface") if tapa else [])
    if relleno == "macizo":
        return out + GC.macizo(100, 100, 110, 110)
    if relleno == "ralo":
        return out + GC.macizo(100, 100, 110, 110, "Sparse infill", ancho=0.42)[:2] + \
            [ln for i, ln in enumerate(GC.macizo(100, 100, 110, 110, "Sparse infill")[3:]) if i % 16 < 2]
    return out


@PC.requiere_corte
class TapasYRelleno(ConHecho):
    """Un sólido macizo que sale del laminador sin tapa no es la pieza del CAD (falta_tapa, falla); sin nada dentro,
    se imprime pero no aguanta como ella (relleno_vacio, a mirar). Se mira en el G-code, no en los ajustes."""

    def test_sin_tapa_arriba_es_falta_tapa_con_la_cara_la_capa_y_lo_cubierto(self):
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, tapa=False)))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "falta_tapa", True))
        self.assertIn("The solid layer is missing on 1 faces of the part (the worst: the top one in layer 12", rec["mensaje"])
        [c] = rec["datos"]["tapas"]["caras_sin_tapa"]
        self.assertEqual((c["lado"], c["capa"], c["cubierta"]), ("arriba", 12, 0.0))
        self.assertGreater(c["area_mm2"], 50)
        self.assertEqual(rec["umbrales"]["tapa_cubierta_min"]["origen"], "decision_herramienta")

    def test_sin_suelo_es_falta_tapa_abajo(self):
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, suelo=False)))[0]
        self.assertEqual(rec["codigo"], "falta_tapa")
        self.assertEqual([c["lado"] for c in rec["datos"]["tapas"]["caras_sin_tapa"]], ["abajo"])

    def test_con_tapas_y_sin_nada_dentro_es_relleno_vacio_a_mirar(self):
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, relleno=None)))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "relleno_vacio"))
        self.assertEqual(rec["mensaje"], "It prints, but it is empty inside in 10 of 12 layers: it does not "
                                         "spread the mass or hold like the solid of the CAD.")
        self.assertEqual(rec["datos"]["tapas"]["n_capas_vacias"], 10)

    def test_con_relleno_ralo_pasa(self):
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, relleno="ralo")))[0]
        self.assertEqual(rec["codigo"], "listo", rec["mensaje"])
        self.assertEqual(rec["datos"]["tapas"]["n_capas_vacias"], 0)

    def test_relleno_combinado_cada_dos_capas_no_es_pieza_vacia(self):
        # C7-R hallazgo 5 (infill_combination 1): relleno en las capas pares y nada en las impares; antes relleno_vacio
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, relleno="ralo" if n % 2 == 0 else None)))[0]
        self.assertEqual(rec["codigo"], "listo", rec["mensaje"])
        self.assertEqual(rec["datos"]["tapas"]["n_capas_vacias"], 0)

    def test_relleno_solo_en_una_capa_de_cada_cuatro_sigue_siendo_vacia_donde_no_llega(self):
        # la ventana es la boquilla (0,4 mm = 2 capas): una capa con relleno no tapa las que están a 3 capas
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, relleno="ralo" if n == 6 else None)))[0]
        self.assertEqual(rec["codigo"], "relleno_vacio", rec["mensaje"])
        self.assertEqual(rec["datos"]["tapas"]["n_capas_vacias"], 10 - 3)

    def test_sin_tapa_y_vacia_gana_falta_tapa_y_el_relleno_sigue_en_datos(self):
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, tapa=False, relleno=None)))[0]
        self.assertEqual(rec["codigo"], "falta_tapa")
        self.assertEqual(rec["datos"]["tapas"]["n_capas_vacias"], 11)          # la de arriba, sin tapa, también

    def test_la_tapa_que_falta_es_falla_aunque_el_laminador_avise_de_otra_cosa(self):
        # un «no se imprime» medido decide aunque falte mirar algo (el aviso deja el recibo incompleto)
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, tapa=False)),
                          antes=AvisosDelLaminador.aviso(None, VOLADIZO))[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("falla", "falta_tapa", False))
        self.assertIn("overhang", " ".join(rec["alcance"]["no_cubre"]))

    def test_un_ajuste_que_no_llego_gana_a_la_tapa_que_falta(self):
        # el modo jarrón, por ejemplo: la causa (el ajuste) va primero; la tapa que falta sigue en datos.tapas
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, tapa=False)),
                          cabecera={"sparse_infill_speed": "100"})[0]
        self.assertEqual(rec["codigo"], "ajuste_no_llego")
        self.assertEqual(rec["datos"]["tapas"]["n_caras_sin_tapa"], 1)

    def test_con_capas_no_se_miran_y_el_alcance_lo_dice(self):
        rec = self.lamina(self.hecho(lineas_capa=lambda n: _capa(n, tapa=False)), parametros={"capas": [0, 12]})[0]
        self.assertEqual(rec["codigo"], "parcial_sin_fallas")
        self.assertEqual(rec["datos"]["tapas"]["mirado"], False)
        self.assertTrue(rec["datos"]["tapas"]["parcial"])
        self.assertIn("covers and infill: not checked with `capas`", rec["alcance"]["no_cubre"])

    def test_las_paredes_se_cuentan_en_el_g_code_y_mandan_sobre_el_ajuste(self):
        # C7-R hallazgo 4: con el ancho de 2 paredes del ajuste, las paredes 3 a 6 del G-code contaban como relleno
        def tres(n):
            return _capa(n, relleno=None) + GC.loop(100.42, 100.42, 109.58, 109.58, tipo="Inner wall") + \
                GC.loop(100.84, 100.84, 109.16, 109.16, tipo="Inner wall")
        rec = self.lamina(self.hecho(lineas_capa=tres))[0]
        t = rec["datos"]["tapas"]
        self.assertEqual((t["perimetros"]["ajuste"], t["perimetros"]["en_gcode"]), (2, 3))
        self.assertGreater(t["ancho_paredes_mm"], 3 * 0.42 - 1e-9)
        self.assertEqual(rec["codigo"], "relleno_vacio")

    def test_con_un_solo_perimetro_en_el_g_code_cuenta_uno(self):
        rec = self.lamina(self.hecho())[0]
        p = rec["datos"]["tapas"]["perimetros"]
        self.assertEqual((p["ajuste"], p["en_gcode"]), (2, 1))
        self.assertGreater(p["capas_contadas"], 0)

    def test_con_top_shell_layers_0_y_lineas_de_top_surface_no_se_decide_y_no_pasa(self):
        # C7-R hallazgo 6: el ajuste deja 0 capas macizas arriba y la pieza tiene cara hacia arriba; el G-code trae
        # «Top surface» (aquí la tapa plana entera): no se puede decir que cierre las caras que no se miran capa a capa
        rec = self.lamina(self.hecho(cabecera={"top_shell_layers": "0"}), cabecera={"top_shell_layers": "0"})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "comprobacion_sin_mirar", False), rec["mensaje"])
        self.assertIn("top_shell_layers 0", rec["mensaje"])
        [m] = rec["datos"]["tapas"]["sin_capas_macizas"]
        self.assertEqual(m["lado"], "arriba")
        self.assertGreater(m["lineas"], 0)

    def test_sin_wall_loops_en_la_cabecera_no_se_miran_y_no_pasa(self):
        rec = self.lamina(self.hecho(), ajustes={k: v for k, v in LC.AJUSTES.items() if k != "wall_loops"},
                          cabecera={"wall_loops": None})[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "comprobacion_sin_mirar"))
        self.assertIn("covers and infill (the header does not have wall_loops", rec["mensaje"])


class Impresion(ConHecho):
    """datos.impresion: los ajustes como llegaron a la cabecera del G-code, en unidades fijas y con la clave de la que
    sale cada uno (forma de la cabecera de Bambu Studio 02.08.02.61)."""

    CAB = {"filament_type": "PLA", "filament_settings_id": '"Bambu PLA Basic @BBL X1C"', "filament_density": "1.26",
           "filament_diameter": "1.75", "sparse_infill_density": "15%", "sparse_infill_pattern": "grid",
           "top_shell_layers": "5", "bottom_shell_layers": "3", "top_shell_thickness": "1",
           "bottom_shell_thickness": "0", "enable_support": "0", "support_type": "tree(auto)",
           "support_on_build_plate_only": "0", "brim_type": "auto_brim", "brim_width": "5", "raft_layers": "0",
           "nozzle_temperature": "220", "nozzle_temperature_initial_layer": "220",
           "curr_bed_type": "Textured PEI Plate", "textured_plate_temp": "55", "spiral_mode": "0",
           "sparse_infill_line_width": "0.45", "internal_solid_infill_line_width": "0.42",
           "top_surface_line_width": "0.42", "initial_layer_line_width": "0.5", "support_line_width": "0.42"}

    def test_cada_campo_sale_de_su_clave_de_la_cabecera_en_unidades_fijas(self):
        rec = self.lamina(self.hecho(), cabecera=self.CAB)[0]           # (el perfil difiere del proyecto: no importa)
        i = rec["datos"]["impresion"]
        self.assertEqual(i["material"], {"tipo": "PLA", "perfil": "Bambu PLA Basic @BBL X1C", "densidad_g_cm3": 1.26,
                                         "diametro_mm": 1.75})
        self.assertEqual((i["altura_capa_mm"], i["altura_primera_capa_mm"], i["boquilla_mm"]), (0.2, 0.2, 0.4))
        self.assertEqual(i["ancho_linea_mm"], {"general": 0.42, "primera_capa": 0.5, "pared_exterior": 0.42,
                                               "pared_interior": 0.45, "relleno": 0.45, "relleno_macizo": 0.42,
                                               "superficie_superior": 0.42, "soporte": 0.42})
        self.assertEqual((i["perimetros"], i["relleno_pct"], i["relleno_patron"]), (2, 15.0, "grid"))
        self.assertEqual((i["capas_macizas_arriba"], i["capas_macizas_abajo"], i["grosor_macizo_min_arriba_mm"],
                          i["grosor_macizo_min_abajo_mm"]), (5, 3, 1.0, 0.0))
        self.assertEqual(i["soportes"], {"activados": False, "tipo": "tree(auto)", "solo_desde_la_cama": False})
        self.assertEqual((i["borde"], i["balsa"]), ({"tipo": "auto_brim", "ancho_mm": 5.0}, {"capas": 0}))
        self.assertEqual((i["temperatura_boquilla_c"], i["temperatura_cama_c"], i["cama"]),
                         (220.0, 55.0, "Textured PEI Plate"))
        self.assertEqual((i["modo_jarron"], i["orientacion"]), (False, "la del fichero de la pieza: +Z hacia arriba"))
        self.assertEqual((i["claves"]["relleno_pct"], i["claves"]["temperatura_cama_c"],
                          i["claves"]["ancho_linea_mm.pared_exterior"]),
                         ("sparse_infill_density", "textured_plate_temp", "outer_wall_line_width"))
        self.assertEqual(i["faltan"], [])
        # los de datos.laminado (los que lee medir) son los mismos
        lam = rec["datos"]["laminado"]
        self.assertEqual((lam["filamento_densidad_g_cm3"], lam["filamento_diametro_mm"]),
                         (i["material"]["densidad_g_cm3"], i["material"]["diametro_mm"]))

    def test_un_ancho_en_porcentaje_va_en_mm_y_lo_que_falta_es_null_y_se_dice(self):
        cab = {**self.CAB, "inner_wall_line_width": "112.5%", "curr_bed_type": "Cama Rara", "filament_type": None}
        i = self.lamina(self.hecho(), cabecera=cab)[0]["datos"]["impresion"]
        self.assertEqual(i["ancho_linea_mm"]["pared_interior"], 0.45)
        self.assertIsNone(i["material"]["tipo"])
        self.assertIsNone(i["temperatura_cama_c"])
        self.assertIn("material.tipo", i["faltan"])
        self.assertIn("temperatura_cama_c", i["faltan"])

    def test_con_dos_filamentos_lo_que_es_por_filamento_va_en_lista(self):
        cab = {**self.CAB, "filament_type": "PLA;PETG", "filament_settings_id": '"A";"B"',
               "filament_density": "1.26,1.27", "nozzle_temperature": "220,250", "textured_plate_temp": "55,70"}
        i = self.lamina(self.hecho(), cabecera=cab)[0]["datos"]["impresion"]
        self.assertEqual(i["material"], {"tipo": ["PLA", "PETG"], "perfil": ["A", "B"], "densidad_g_cm3": [1.26, 1.27],
                                         "diametro_mm": 1.75})
        self.assertEqual((i["temperatura_boquilla_c"], i["temperatura_cama_c"]), ([220.0, 250.0], [55.0, 70.0]))

    def test_lo_que_el_objeto_pone_por_encima_manda_y_se_dice_de_donde_sale(self):
        # C7-R hallazgo 4: el objeto anula wall_loops y el relleno; la cabecera trae los globales (2 y 15 %)
        hecho = self.hecho(ajustes_objeto={"wall_loops": "3", "sparse_infill_density": "0%"},
                           lineas_capa=lambda n: _capa(n, relleno=None), cabecera={"sparse_infill_density": "15%"})
        rec = self.lamina(hecho, cabecera={"sparse_infill_density": "15%"})[0]
        i = rec["datos"]["impresion"]
        self.assertEqual((i["perimetros"], i["relleno_pct"]), (3, 0.0))
        self.assertEqual((i["fuentes"]["perimetros"], i["fuentes"]["relleno_pct"], i["fuentes"]["altura_capa_mm"]),
                         ("objeto", "objeto", "cabecera"))
        self.assertEqual(i["sin_resolver"], {})
        self.assertIn("object", i["origen"])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "relleno_vacio"))

    def test_un_ajuste_por_parte_que_no_se_resuelve_va_a_null_a_faltan_y_no_pasa(self):
        rec = self.lamina(self.hecho(ajustes_parte={"wall_loops": "4"}))[0]
        i = rec["datos"]["impresion"]
        self.assertIsNone(i["perimetros"])
        self.assertIn("perimetros", i["faltan"])
        self.assertIn("piece", i["sin_resolver"]["perimetros"])
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "comprobacion_sin_mirar", False))
        self.assertIn("wall_loops", rec["mensaje"])

    def test_sin_laminado_no_hay_impresion(self):
        (self.lanzar / "no.obj").write_text("solid x\n")
        rec = self.sin_laminar([("pieza", "no.obj"), ("proyecto", self.proyecto())])
        self.assertNotIn("impresion", rec["datos"])
