"""El juez, contra los errores que podría tener quien escribe: se estropea lo que hace cada uno y nada de lo que sale se da por
bueno. Los que se ven cambiando `robot.xml` a mano están en test_orden.py."""

from __future__ import annotations

import shutil
import unittest
from dataclasses import replace
from unittest import mock

import numpy as np

from talos_trabajadores.comun import solido as SO
from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.exportar import __main__ as X
from talos_trabajadores.exportar import mallas, mjcf, paso, robot

from ._comun import ConProyecto, cambiado, gemelas, girar
from ._comun import proyecto as ficheros


class Juez(ConProyecto):
    def no_pasa(self, motivo: str, *cambios):
        """Con esos cambios puestos (mock.patch), la orden para por el juez y por ese motivo."""
        for c in cambios:
            c.start()
        try:
            with self.assertRaises(Fallo) as e:
                self.exportar()
        finally:
            for c in cambios:
                c.stop()
            shutil.rmtree(self.p / "exported", ignore_errors=True)
        self.assertEqual("mismatch", e.exception.codigo, e.exception.texto)
        self.assertRegex(e.exception.texto, motivo)

    def al_mallar(self, cambiar) -> mock.mock._patch:
        """`cambiar(pieza, sólido, colocación)` → los que se mallan de verdad."""
        hacer = mallas.hacer
        return mock.patch.object(mallas, "hacer", lambda S, pieza, solido, colocacion, *mas: hacer(
            S, pieza, *cambiar(pieza, solido, colocacion), *mas))

    def test_una_pieza_en_el_sitio_o_con_la_forma_de_otra(self):
        for nombre, f in (("rodilla", ficheros("rodilla")), ("cadena", ficheros("cadena"))):
            shutil.rmtree(self.p, ignore_errors=True)
            self.exportar(f)
            vistas: dict = {}
            with self.subTest(nombre, que="sitio"):
                self.no_pasa("the mesh of (muslo|tibia)", self.al_mallar(
                    lambda p, s, c: (s, vistas.setdefault("sitio", c))))              # todas, donde la primera
            with self.subTest(nombre, que="shape"):
                self.no_pasa("the mesh of (muslo|tibia)", self.al_mallar(
                    lambda p, s, c: (vistas.setdefault("shape", s), c)))

    def test_la_misma_pieza_en_dos_sitios(self):
        e = self.exportar(gemelas())
        for pieza, z in (("muslo", (-40, 0)), ("tibia", (-80, -40))):
            np.testing.assert_allclose(e.caja(pieza), [[-2, -2, z[0]], [2, 2, z[1]]], atol=1e-4, err_msg=pieza)
        self.assertEqual(e.modelo.mesh("muslo").vertnum[0], e.modelo.mesh("tibia").vertnum[0])
        primera: dict = {}
        self.no_pasa("the mesh of tibia", self.al_mallar(
            lambda p, s, c: (s, c if p == "pelvis" else primera.setdefault("sitio", c))))

    def test_el_solido_con_que_compara_lo_lee_el_y_es_el_que_se_peso(self):
        # si leyera otro, o lo colocara en otro sitio, no serían ni el volumen ni el centro ni los momentos de `medir`
        self.exportar(ficheros("rodilla"))
        from talos_trabajadores.exportar import juez
        colocar = juez.colocar
        for que, malo in (("sitio", lambda s, c: colocar(s, {**c, "position_mm": [0, 0, 6.001]})),
                          ("rotation", lambda s, c: colocar(s, {**c, "rotation": {"axis": [0, 0, 1], "degrees": 0.01}}))):
            with self.subTest(que):
                self.no_pasa("(muslo|tibia) is not the solid that was weighed", mock.patch.object(juez, "colocar", malo))

    def test_una_caja_o_un_cilindro_al_espejo_con_todo_torcido(self):
        # la caja que envuelve una forma inclinada es también la de su espejo: solo se ven por sus esquinas y sus bordes
        self.exportar(cambiado("rodilla", lambda c: girar(c, [0, 0, 1], 30)))
        de_ficha, giro_entre = robot._de_ficha, robot.giro_entre

        def al_reves(*a):
            f = de_ficha(*a)
            f.giro = tuple(np.array(f.giro) * (1, -1, -1, -1))
            return f
        self.no_pasa("servo_rodilla.body.0", mock.patch.object(robot, "_de_ficha", al_reves))
        shutil.rmtree(self.p)
        self.exportar(cambiado("rodilla", lambda c: girar(c, [1, 2, 3], 40)))
        self.no_pasa(r"(frente_3|servo_rodilla)\.", mock.patch.object(
            robot, "giro_entre", lambda a, b: giro_entre(a, np.array(b) * (1, -1, 1))))

    def test_una_forma_del_mismo_sitio_y_otro_tamano(self):
        self.exportar(ficheros("rodilla"))
        de_ficha, cilindro = robot._de_ficha, robot._cilindro

        def fina(nombre, f, colocacion):
            """Una placa que toca las mismas esquinas de arriba y no llega abajo."""
            return de_ficha(nombre, {**f, "min": [f["min"][0], f["min"][1], f["max"][2] - 1]} if f["type"] == "box" else f,
                            colocacion)
        self.no_pasa("servo_rodilla.body.0", mock.patch.object(robot, "_de_ficha", fina))
        self.no_pasa("servo_rodilla.output.1", mock.patch.object(
            robot, "_cilindro", lambda n, de, *a: cilindro(n, de, *a[:-1], a[-1] - (0.01 if de == "component" else 0))))

    def test_dos_cargas_con_el_mismo_id_en_el_mismo_sitio(self):
        def dos(c):
            [pie] = c["payloads"]
            c["payloads"] = [pie, {**pie, "position_mm": [0, 0, -30]}]
        self.exportar(cambiado("pata", dos))
        cargas = robot._cargas

        def juntas(masas, nombres):
            suyas = list(cargas(masas, nombres))
            self.assertEqual(["payload.pie", "payload.pie.2"], [f.nombre for _, f in suyas])
            return [(cuerpo, replace(f, centro=suyas[0][1].centro)) for cuerpo, f in suyas]
        self.no_pasa("payload.pie.2 is not in its place", mock.patch.object(robot, "_cargas", juntas))

    def test_lo_que_no_se_empuja(self):
        self.exportar(ficheros("pata"))
        excluir = X._excluir

        def todos(r, tocan):
            suyos = excluir(r, tocan)
            n = list(r.cuerpos)
            faltan = [[a, b] for i, a in enumerate(n) for b in n[i + 1:] if [a, b] not in [x["bodies"] for x in suyos]]
            self.assertTrue(faltan)
            return suyos + [{**suyos[0], "bodies": par} for par in faltan]
        self.no_pasa("the pairs that do not push each other", mock.patch.object(X, "_excluir", todos))
        self.no_pasa("the pairs that do not push each other", mock.patch.object(X, "_excluir", lambda r, tocan: excluir(r, tocan)[1:]))
        # escritos los que son, y publicado uno de menos
        escribir = mjcf.escribir

        def con_todos(r):
            if r.excluidos:
                r.excluidos = [tuple(x["bodies"]) for x in excluir(r, {})]
            return escribir(r)
        self.no_pasa("the pairs that do not push each other", mock.patch.object(mjcf, "escribir", con_todos),
                     mock.patch.object(X, "_excluir", lambda r, tocan: excluir(r, tocan)[:1]))

    def test_nada_apagado_ni_cambiado_en_las_opciones(self):
        self.exportar(ficheros("rodilla"))
        escribir = mjcf.escribir
        for que, opcion in {"contactos": '<flag contact="disable"/>', "motors": '<flag actuation="disable"/>',
                            "gravity": '<flag gravity="disable"/>', "límites": '<flag limit="disable"/>'}.items():
            with self.subTest(que):
                self.no_pasa("disableflags", mock.patch.object(mjcf, "escribir", lambda r: escribir(r).replace(
                    "  <default>\n", f"  <option>{opcion}</option>\n  <default>\n", 1)))
        self.no_pasa("viscosity", mock.patch.object(mjcf, "escribir", lambda r: escribir(r).replace(
            "<option ", '<option viscosity="0.1" ', 1)))

    def test_un_paso_de_tiempo_con_la_frecuencia_mal_calculada(self):
        self.exportar(ficheros("pata"))
        frecuencia = paso.frecuencia
        self.no_pasa("is long for how fast it oscillates", mock.patch.object(paso, "frecuencia", lambda m: frecuencia(m) / 4))

    def test_una_malla_con_otra_tolerancia_u_otro_angulo_que_los_que_se_publican(self):
        exportar_stl = SO.exportar_stl
        for nombre in ("rodilla", "pata"):
            shutil.rmtree(self.p, ignore_errors=True)
            self.exportar(ficheros(nombre))
            # con la tolerancia sola no cambia nada: en piezas tan pequeñas manda el ángulo
            for que, malo in (("más basta", lambda s, d, tol, ang: exportar_stl(s, d, tol * 20, ang * 5)),
                              ("ángulo", lambda s, d, tol, ang: exportar_stl(s, d, tol, ang * 2)),
                              ("más fina", lambda s, d, tol, ang: exportar_stl(s, d, tol, ang / 2))):
                with self.subTest(nombre, que=que):
                    self.no_pasa("the mesh of tibia is not that of its part" if (nombre, que) == ("rodilla", "más basta") else
                                 "the mesh of (muslo|tibia|cadera) is not the one OCCT gives at 0.05 mm and 0.2 rad",
                                 mock.patch.object(SO, "exportar_stl", malo))


if __name__ == "__main__":
    unittest.main()
