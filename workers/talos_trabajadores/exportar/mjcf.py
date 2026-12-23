"""El MJCF de un `robot.Robot`: `robot.xml`, con las mallas en `mallas/` por ruta relativa.

Cuerpos, juntas, actuadores e `<inertial>` salen de las mismas funciones que el `modelo.xml` de `simula`. Cada forma va
en la clase `visual` y, si choca, otra vez en la clase `collision`: son los nombres que reconoce el importador de Newton
1.0.0. MuJoCo choca una malla por su envolvente convexa."""

from __future__ import annotations

from xml.sax.saxutils import quoteattr

from ..simula import modelo as MO
from ..simula.modelo import _n, _v
from .robot import CHOQUE, Cuerpo, Forma, Junta, Robot

MALLAS = "mallas"
TIPOS = {"malla": "mesh", "caja": "box", "cilindro": "cylinder", "esfera": "sphere"}
COLORES = {"pieza": "0.86 0.84 0.78 1", "componente": "0.16 0.17 0.2 1", "tornillo": "0.62 0.64 0.68 1",
           "carga": "0.9 0.25 0.1 1"}
SIN_GIRO = (1.0, 0.0, 0.0, 0.0)


def escribir(r: Robot) -> str:
    lineas = [f"<mujoco model={quoteattr(f'talos-exportado {r.nombre}')}>",
              "  <!-- Exported by TALOS: a demonstration, not a check (exportado.json says what it assumes and "
              "what it does not cover). m, kg, N·m, rad; the assembly, turned so that gravity points to -Z. -->",
              '  <compiler angle="radian" autolimits="true"/>',
              f'  <option timestep="{_n(r.paso_s)}" gravity="{_v(r.gravedad)}" integrator="RK4"/>',
              "  <default>",
              '    <default class="visual">',
              '      <geom contype="0" conaffinity="0" group="2" density="0"/>',
              "    </default>",
              '    <default class="collision">',
              '      <geom group="3" density="0" rgba="0.1 0.55 0.9 0.4"/>',
              "    </default>",
              "  </default>",
              "  <asset>"]
    lineas += [f'    <material name="{de}" rgba="{rgba}"/>' for de, rgba in COLORES.items()]
    lineas += [f'    <mesh name={quoteattr(p)} file={quoteattr(f"{MALLAS}/{p}.stl")}/>' for p in r.mallas]
    lineas += ["  </asset>", "  <worldbody>"]
    hijos: dict = {}
    for cu in r.cuerpos.values():
        hijos.setdefault(cu.padre, []).append(cu)

    def cuerpo(cu: Cuerpo, s: str):
        lineas.append(f'{s}<body name={quoteattr(cu.nombre)} pos="0 0 0">')
        if cu.junta is not None:
            lineas.append(f"{s}  {_junta(cu.junta)}")
        lineas.append(f"{s}  {MO.etiqueta_inercial(*cu.inercia)}")
        for f in cu.formas:
            lineas.append(f"{s}  {_forma(f, 'visual')}")
        for f in cu.formas:
            if f.choca:
                lineas.append(f"{s}  {_forma(f, 'collision')}")
        for h in hijos.get(cu.nombre, []):
            cuerpo(h, s + "  ")
        lineas.append(f"{s}</body>")
    for base in hijos[None]:
        cuerpo(base, "    ")
    lineas.append("  </worldbody>")
    if r.excluidos:
        lineas += ["  <!-- The pairs that do not push each other; the reason for each one is in exportado.json. -->", "  <contact>"]
        lineas += [f"    <exclude body1={quoteattr(a)} body2={quoteattr(b)}/>" for a, b in r.excluidos]
        lineas.append("  </contact>")
    juntas = [cu.junta for cu in r.cuerpos.values() if cu.junta is not None]
    kp = [f"kp (assumed) gives that torque at {MO.KP_GRADOS:g}° of error"] if any(j.dinamica is None for j in juntas) else []
    if any(j.dinamica is not None for j in juntas):
        kp.append("kp is the factory one in those whose datasheet says how they move (exportado.json, `motores`)")
    lineas += [f"  <!-- Position actuators: forcerange = ± stall torque; {'; '.join(kp)}. -->", "  <actuator>"]
    lineas += [f"    {MO.actuador(j.nombre, j.par, j.limites, j.dinamica.grados if j.dinamica else MO.KP_GRADOS)}" for j in juntas]
    return "\n".join([*lineas, "  </actuator>", "</mujoco>"]) + "\n"


def _junta(j: Junta) -> str:
    """La de `modelo.xml` y, además, su par máximo (Newton 1.0.0 pierde el `forcerange` del actuador y respeta este) y, si se sabe,
    cómo se mueve su motor."""
    texto = MO.articulacion(j.nombre, j.punto, j.eje, j.limites)
    x = f'{texto.removesuffix("/>")} actuatorfrcrange="{_n(-j.par)} {_n(j.par)}"'
    if j.dinamica is not None:
        d = j.dinamica
        x += f' armature="{_n(d.inercia)}" frictionloss="{_n(d.seco)}" damping="{_n(d.amortigua)}"'
    return x + "/>"



def _forma(f: Forma, clase: str) -> str:
    nombre = f.nombre + (CHOQUE if clase == "collision" else "")
    x = f'<geom name={quoteattr(nombre)} class="{clase}" type="{TIPOS[f.tipo]}"'
    if f.malla is not None:
        x += f" mesh={quoteattr(f.malla)}"
    else:
        x += f' pos="{_v(f.centro)}"' + ("" if f.giro == SIN_GIRO else f' quat="{_v(f.giro)}"')
        x += f' size="{" ".join(_n(m) for m in f.medidas)}"'
    return x + (f' material="{f.de}"/>' if clase == "visual" else "/>")
