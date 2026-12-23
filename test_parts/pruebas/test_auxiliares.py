"""Pruebas de los ficheros auxiliares de los casos (test_parts.AUXILIARES): cada guion escribe el fichero con el nombre
que le da su caso, sin dejar nada a medias, con los mismos bytes cada vez, con la ficha del contrato común y su
ejecutable; y lo que escribe es lo que dice (reglas incoherentes o relajadas, 3MF que no se abre o no se admite,
aceptados a medias). aceptados_uno y proyecto_dos_filamentos los escribe Bambu Studio: los prueba
workers/pruebas/se_imprime/test_bambu_real (casos aceptados-cambian-el-id y dos-filamentos-purga-sin-causa);
aquí, solo que sin proyecto o sin Bambu Studio dan un error llano. Y los de los casos propuestos
(test_parts.PROPUESTOS)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from unittest import mock

from test_parts import AUXILIARES, PROBETAS, PROPUESTOS
from test_parts import _malla
from test_parts.pruebas.test_probetas import CASOS, RAIZ, ConCarpeta, cargar, sha

from talos_trabajadores.gcode_fino import proceso as PR

SIN_BAMBU = [n for n in AUXILIARES.values() if n not in ("aceptados_uno", "proyecto_dos_filamentos")]


class Auxiliares(ConCarpeta):
    def test_cada_auxiliar_lo_nombra_su_caso_y_escribe_el_fichero_con_ese_nombre(self):
        casos = {c["id"]: c for c in json.loads(CASOS.read_text(encoding="utf-8"))["cases"]}
        for ruta, nombre in AUXILIARES.items():
            with self.subTest(auxiliar=nombre):
                self.assertNotIn(nombre, PROBETAS)
                ficha = cargar(nombre).FICHA
                self.assertEqual(ficha["name"], nombre)
                self.assertTrue(ficha["what_it_tests"] and ficha["upper_bounds"])
                pet = casos[ficha["case"]]["request"]
                self.assertIn(ruta, [*pet.get("parts", []), *[pet.get(k) for k in ("project", "rules", "accepted")]])
                primero = next(i for i, c in casos.items() if ruta in [*c["request"].get("parts", []), *[
                    c["request"].get(k) for k in ("project", "rules", "accepted")]])
                self.assertEqual(ficha["case"], primero, "the datasheet carries the first case of the table that "
                                                         "names it")
                if nombre in SIN_BAMBU:
                    self.assertEqual([p.name for p in self.generar(nombre)], [Path(ruta).name])

    def test_mismos_bytes_en_dos_pasadas_y_sin_parciales(self):
        for nombre in SIN_BAMBU:
            with self.subTest(auxiliar=nombre):
                a, b = self.generar(nombre), self.generar(nombre)
                self.assertEqual([sha(x) for x in a], [sha(x) for x in b])
                self.assertEqual([p.name for p in a[0].parent.iterdir()], [a[0].name])

    def test_las_reglas_son_las_de_serie_salvo_la_cambiada(self):
        serie = {r["rule"]: r["value"] for r in PR.generar({}) if r["rule"] not in PR.DEL_3MF}
        for nombre, cambio in (("reglas_incoherentes", {"min_printable_gap": 0.5}),
                               ("reglas_hueco_min_relajado", {"min_gap": 0.35})):
            with self.subTest(auxiliar=nombre):
                ruta = self.generar(nombre)[0]
                reglas = {r["rule"]: r["value"] for r in PR.cargar(ruta)}
                self.assertEqual(reglas, {**serie, **cambio})

    def test_las_incoherentes_no_pasan_y_las_relajadas_si(self):
        with self.assertRaisesRegex(PR.ProcesoRoto, "cannot exceed min_gap"):
            PR.efectivas({}, self.generar("reglas_incoherentes")[0], None)
        reglas, _ = PR.efectivas({}, self.generar("reglas_hueco_min_relajado")[0], None)
        self.assertEqual(PR.valor(reglas, "min_gap"), 0.35)

    def test_el_proyecto_truncado_no_se_abre_y_es_la_mitad_del_origen(self):
        origen = self.tmp / "origen.3mf"
        with zipfile.ZipFile(origen, "w") as z:
            z.writestr("Metadata/project_settings.config", "{}" * 500)
        for opciones in ({}, {"origen": origen}):
            with self.subTest(opciones=opciones):
                ruta = self.generar("proyecto_truncado", **opciones)[0]
                self.assertFalse(zipfile.is_zipfile(ruta))
        self.assertEqual(ruta.stat().st_size, origen.stat().st_size // 2)

    def test_el_ejecutable_de_cada_auxiliar_imprime_json_y_sale_con_0(self):
        for nombre in SIN_BAMBU:
            with self.subTest(auxiliar=nombre):
                salida = self.tmp / nombre
                salida.mkdir()
                r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / f"{nombre}.py"), "--output", str(salida)],
                                   capture_output=True, text=True, timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr)
                res = json.loads(r.stdout)
                self.assertEqual((res["test_part"], res["datasheet"]), (nombre, json.loads(json.dumps(cargar(nombre).FICHA))))

    def test_aceptados_uno_sin_proyecto_es_error_llano(self):
        with self.assertRaisesRegex(_malla.ErrorProbeta, "--project is required"):
            self.generar("aceptados_uno")
        r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / "aceptados_uno.py"), "--output", str(self.tmp)],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)

    def test_el_proyecto_de_dos_objetos_se_abre_y_no_se_admite(self):
        from talos_trabajadores.laminado import errores as LE
        from talos_trabajadores.laminado.proyecto import ajustes_objeto_proyecto, ajustes_proyecto

        ruta = self.generar("proyecto_dos_objetos")[0]
        self.assertTrue(zipfile.is_zipfile(ruta))
        self.assertIsInstance(ajustes_proyecto(ruta), dict)
        with self.assertRaisesRegex(LE.ProyectoNoAdmitido, "2 <item> and 2 objects"):
            ajustes_objeto_proyecto(ruta)

    def test_los_aceptados_a_medias_no_se_leen_y_son_la_mitad_de_un_fichero_que_si(self):
        from talos_trabajadores import puerta as PU

        mod = cargar("aceptados_a_medias")
        ruta = self.generar("aceptados_a_medias")[0]
        with self.assertRaisesRegex(PU.Error, "damaged or incomplete"):
            PU.leer_aceptados(ruta, ruta.name)
        entero = self.tmp / "entero.json"
        entero.write_text(json.dumps(mod.ENTERO, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        self.assertEqual(len(PU.leer_aceptados(entero)), 1)
        self.assertEqual(ruta.stat().st_size, entero.stat().st_size // 2)
        self.assertEqual(mod.FORMATO, PU.aceptados.FORMATO_ACEPTADOS)

    def test_proyecto_dos_filamentos_sin_bambu_es_error_llano(self):
        env = {k: v for k, v in os.environ.items() if k != "BAMBU_APPIMAGE"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(_malla.ErrorProbeta, "the two-filament project was not generated"):
                self.generar("proyecto_dos_filamentos")
        salida = self.tmp / "vacia"
        salida.mkdir()
        r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / "proyecto_dos_filamentos.py"), "--output",
                            str(salida)], capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(list(salida.iterdir()), [])


SIN_BAMBU_PROPUESTOS = list(PROPUESTOS.values())


class Propuestos(ConCarpeta):
    """Los auxiliares de los casos propuestos a la ventana A (test_parts.PROPUESTOS): mismo contrato, sin caso en la
    tabla todavía. Su caso, contra la operación: workers/pruebas/se_imprime/test_contrato (Propuestos)."""

    def test_cada_propuesto_tiene_ficha_sin_caso_y_escribe_el_fichero_con_el_nombre_de_su_ruta(self):
        for ruta, nombre in PROPUESTOS.items():
            with self.subTest(auxiliar=nombre):
                self.assertNotIn(nombre, PROBETAS)
                self.assertNotIn(ruta, AUXILIARES)
                ficha = cargar(nombre).FICHA
                self.assertEqual(ficha["name"], nombre)
                self.assertTrue(ficha["what_it_tests"] and ficha["upper_bounds"])
                self.assertIsNone(ficha["case"])
                if nombre in SIN_BAMBU_PROPUESTOS:
                    self.assertEqual([p.name for p in self.generar(nombre)], [Path(ruta).name])

    def test_mismos_bytes_en_dos_pasadas_y_sin_parciales(self):
        for nombre in SIN_BAMBU_PROPUESTOS:
            with self.subTest(auxiliar=nombre):
                a, b = self.generar(nombre), self.generar(nombre)
                self.assertEqual([sha(x) for x in a], [sha(x) for x in b])
                self.assertEqual([p.name for p in a[0].parent.iterdir()], [a[0].name])

    def test_el_ejecutable_de_cada_propuesto_imprime_json_y_sale_con_0(self):
        for nombre in SIN_BAMBU_PROPUESTOS:
            with self.subTest(auxiliar=nombre):
                salida = self.tmp / nombre
                salida.mkdir()
                r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / f"{nombre}.py"), "--output", str(salida)],
                                   capture_output=True, text=True, timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr)
                res = json.loads(r.stdout)
                self.assertEqual((res["test_part"], res["datasheet"]), (nombre, json.loads(json.dumps(cargar(nombre).FICHA))))

    def test_el_proyecto_escalado_se_abre_y_no_se_admite_por_la_escala(self):
        from talos_trabajadores.laminado import errores as LE
        from talos_trabajadores.laminado.proyecto import ajustes_objeto_proyecto, minimo_objeto_proyecto

        mod = cargar("proyecto_escalado")
        ruta = self.generar("proyecto_escalado")[0]
        self.assertTrue(zipfile.is_zipfile(ruta))
        ajustes_objeto_proyecto(ruta)
        with self.assertRaisesRegex(LE.ProyectoNoAdmitido, "the object of the project is scaled"):
            minimo_objeto_proyecto(ruta)
        # a escala 1 el mismo 3MF sí se admite: lo que se rechaza es la escala, no otra cosa del proyecto mínimo
        with mock.patch.object(mod, "ESCALA", 1):
            uno = self.generar("proyecto_escalado")[0]
        self.assertEqual(minimo_objeto_proyecto(uno).tolist(), [100.0, 100.0, 0.0])
