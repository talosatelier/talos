"""«explicar»: la puerta contada sin mirar nada (qué mira cada comprobación, las reglas con su valor y origen, los
códigos de salida y qué es cada campo). Cada tema, menos de TOPE (8000) caracteres; las reglas salen de
gcode_fino.proceso, no de un texto fijo."""

from __future__ import annotations

from ..gcode_fino import proceso as PR
from ..gcode_fino import rule_texts as RT
from .comun import CADUCA_SI, ORDEN, ORDEN_ANALISIS, TOPE, _fmt
from .niveles import _cab, _completas

TEMAS = ("comprobaciones", "reglas", "codigos", "campos")
EXPLICA_COMPROBACIONES = (
    f"What each check looks at (raw analysis, {ORDEN_ANALISIS}) and with what method; the level is set by the gate "
    f"({ORDEN} explicar reglas):",
    "paredes   — areas of the CAD cross section thinner than zona_pared; medial axis by Voronoi and cross lines: it "
    "counts the full perimeters (width ≥ min_bead_width; gap infill does not count unless relleno_cuenta) that "
    "cross each one. Finding if there are fewer than pared_min_lineas. It fails with < nivel_pared_perimetros_min, "
    "except for a feature thinner than resolucion_cordon_rasgo_grosor in ≤ resolucion_cordon_rasgo_capas layers, or "
    "a covered sliver (astilla_cubierta: feature with CAD thickness < tolerancia_detalle in all its findings, "
    "coverage of the feature itself (cobertura_rasgo) ≥ astilla_cobertura_min and falta_grosor_mm < "
    "tolerancia_detalle in all of them; with no data, it fails; DISABLED in 2.5.0: it lowers nothing, a sliver is "
    "accepted by hand with a reason).",
    "huecos    — morphological closing of the cross section (radius hueco_min/2) minus the cross section: fine gap "
    "= patch with two CAD walls facing each other. Width = median of the distance between the points of the two "
    "walls that face each other most directly (edge sampled every 0.003–0.03 mm; in the receipt, rounded to 0.001 "
    "mm). Fused = mm of centerline covered by beads (elongated) or part of the inscribed circle covered (compact). "
    "2.5.0: minimum width = 2 × distance to the CAD along the centerline (not rounded; compact: the median between "
    "walls) and length of the stretch narrower than hueco_min_imprimible. It fails (open or fused) if the minimum "
    "width < hueco_min_imprimible over a stretch ≥ largo_hueco_ruido of the analysis (or the median is already < "
    "hueco_min_imprimible), or if it is fused; open: a_mirar. Finding of an open gap without a minimum width: rc 2 "
    "(check again).",
    "detalle   — band of the CAD contour, shrunk by what the slicer removes on purpose (cad_encogido_mm), with no "
    "plastic of the part: patch wider than detalle_min and more than tolerancia_detalle from the plastic. It fails, "
    "except for a sharp corner (area ≤ resolucion_cordon_esquina) or a patch in one layer below "
    "resolucion_cordon_detalle(_area).",
    "detalle_z — CAD at 0.005 mm from the bottom or the top of the layer that does not fall on the mid plane of "
    "that layer or the next one and has no plastic (fin thinner than the layer). Same level as detalle.",
    "sobra     — plastic of the part outside the CAD (all the pieces; outside the fine gaps) wider than detalle_min "
    "and more than tolerancia_sobra away: shifted layer, hole that closes or shrinks. It always fails.",
    "anchos    — stretches with “; LINE_WIDTH:” less than ancho_linea_min × nozzle, by layer and line type. Always "
    "a_mirar.",
    "coverage (paredes and detalle) — in the layer of the finding, square window with half side cobertura_ventana: "
    "what fraction of the piece's CAD is covered by the part beads with their width, and what is left uncovered "
    "next to the point (area and thickness = diameter of the largest inscribed circle). It is information only. "
    "cobertura_rasgo (paredes “rasgo”): the same on the feature itself (the CAD in the window thinner than "
    "tolerancia_detalle, next to the point): the one that would decide in astilla_cubierta (disabled in 2.5.0).",
    "Findings of one same feature (same piece, ≤ 2 mm in plan, up to rasgo_salto_capas_max layers without a finding "
    "in between) form a group G-…; equal groups (check, level, shape, measurement, range of layers) a family F-…. A "
    "zone Z-… is a place on the part: groups of any check and level with findings ≤ zona_distancia apart in plan "
    f"and ≤ 1 + rasgo_salto_capas_max layers apart ({ORDEN} consultar RECIBO --que zonas).")
EXPLICA_CODIGOS = (
    "mirar and resumen:",
    "  rc 0 = everything was checked and no `falla` or relaxed rule is left without being accepted. With a_mirar "
    "findings the 1st line says “PASSES WITH n TO REVIEW [rc 0]” (without them: “PASSES [rc 0]”). a_mirar does not "
    f"block, but “ready to print” also requires that somebody has read them ({ORDEN} consultar RECIBO --nivel "
    "a_mirar --que familias).",
    "  rc 1 = there is some `falla` not accepted (in the header: families / groups / findings = sum of `cuentan` in "
    "the falla rows), a relaxed rule not accepted, a new group in an accepted family or an accepted group that has "
    "got worse.",
    "  rc 2 = it could not be evaluated: analysis not evaluable (damaged 3MF, STL that does not match…), layer or "
    "check not checked, damaged proceso.json or file of accepted findings, disk error.",
    "  Checked only in part (--solo-stl or --capas; the 1st line says PARTIAL): rc 1 if there is already some "
    "failure in what was checked, rc 2 if there is none; never rc 0. The accepted findings are not evaluated (`no "
    "evaluable (análisis parcial)`, they do not count) and the file of accepted findings is not touched.",
    "consultar, aceptar, aceptados, explicar: rc 0 = done; rc 2 = error (one line with the reason).",
    f"{ORDEN_ANALISIS} (the raw analysis, not the gate): rc 0 = no findings, rc 1 = there are findings (even if all "
    "of them are a_mirar), rc 2 = not evaluable.")
EXPLICA_CAMPOS = (
    "veredicto_crudo (table in --json): verdict of the check in the raw analysis, before applying levels: `falla` = "
    "there is some finding, even if all of them are a_mirar; `pasa` = none; `no_evaluado`. It does not decide the "
    "gate.",
    "hallazgos / aceptados / cuentan / caducados (table; in the text: findings / accepted / count / expired): in "
    "findings; cuentan = findings − accepted ones still valid; the sum of `cuentan` in the falla rows is the number "
    "of findings in the header. grupos_aceptados and grupos_caducados (--json): the same in groups.",
    f"nivel, regla_nivel: falla | a_mirar and the rule that decided it ({ORDEN} explicar reglas).",
    "paredes — perimetros: full perimeters measured; umbral_falla: it fails with fewer full perimeters than this "
    "(rule nivel_pared_perimetros_min); umbral_aviso: finding (a_mirar or falla) with fewer beads than this (rule "
    "pared_min_lineas). The rule of each threshold appears once per output in `umbrales_paredes`.",
    "huecos — ancho_mm: width of the gap in the CAD; hueco_min_mm: hueco_min (below it, it is a fine gap); "
    "hueco_min_imprimible_mm: below it, it fails even if the G-code leaves it open; soldado_mm: mm of centerline "
    "covered by plastic; largo_mm: length of the centerline; ancho_min_mm: the minimum width along the centerline "
    "(in the raw receipt ancho_hueco_min_mm, not rounded, and largo_bajo_imprimible_mm: length of centerline "
    "narrower than hueco_min_imprimible), the one that decides whether it does not print. In the raw receipt "
    "(gcode_fino.json) the finding still has umbral = hueco_min and medido = soldado_mm.",
    "cad_encogido_mm (detalle): mm by which the CAD contour is shrunk before looking for patches without plastic, "
    "as the slicer does: elephant foot in its layers + xy compensation that shrinks; the patch is measured against "
    "that shrunk CAD.",
    "xy: position in the CAD frame of the piece (that of the STL given with --stl; if the piece is checked against "
    "its 3MF mesh, that frame is the bed and xy = xy_cama). xy_cama: the same position on the bed, in G-code "
    "coordinates.",
    "piece “A@B” (pieza): the STL A matches several identical pieces of the 3MF and this one is the copy B; xy is "
    "given in the frame of A, so the same feature of two copies comes out at the same xy and at a different xy_cama.",
    "paths (receipt, summary, accepted findings): relative to the base folder (--base, by default the current "
    "folder) if they fall inside it; if not, only the file name. No path of the computer. A receipt of another "
    "version is not read: check again.",
    "huella (geometria, proceso, ajustes): sha256 of the meshes on the bed without their minimum corner (rotating "
    "changes it, moving does not), of the effective rules and of the slicing settings. An accepted finding stores "
    "the three of them and the values of the rules; " + CADUCA_SI + ".",
    "cobertura, falta_mm2, falta_grosor_mm (finding of paredes or detalle): fraction of the CAD in the window "
    "(cobertura_ventana) covered by the beads; area and thickness of what is left uncovered next to the finding. "
    "cobertura_min, cobertura_mediana, falta_grosor_max_mm: the same in a group or a family. null + "
    "cobertura_motivo if it was not measured: it is never filled in. cobertura_rasgo (finding of paredes “rasgo”) "
    "and cobertura_rasgo_min (group): fraction of the fine feature itself (CAD of the window minus its opening of "
    "radius tolerancia_detalle/2) under part beads of the same piece; null if there is no thinner CAD next to the "
    "point.",
    "zona (group, finding) and the zone: caja_cama and caja_cad (min and max x, y, z in mm, on the bed and in the "
    "CAD frame of the piece; z = from the lower face of the first layer to the upper face of the last one), "
    "tamano_mm (length × width of the smallest rotated rectangle that contains the findings in plan, height), "
    "capas, partes, comprobaciones, familias, grupos, findings by level, cobertura_min, falla_sin_aceptar and "
    "repeticion (islands: findings < zona_isla_distancia apart in plan; rows; pitch if it is regular, ±10%).",
    "firma.dura_capas: in how many layers the group appears (`1`, `2–5`, `más de 5` = more than 5); it is not the "
    "layer number.",
    "z_corte, z_cad (finding): height of the cutting plane (middle of the layer) on the bed and in the CAD frame.",
    "id: G-xx-… group (a feature in its place and its layers), F-xx-… family, Z-… zone, regla:NOMBRE relaxed rule.")


def _explicar_reglas(res: dict | None) -> str:
    """Una línea por regla, generada de PR.generar() y PR.EXIGENCIA (con un recibo, el valor de ese recibo)."""
    defecto = PR.generar({})
    ahora = {r["regla"]: r for r in (_completas(res, _cab(res)) if res is not None else [])}
    exig = {"mayor": "higher", "menor": "lower", "nivel": "falla > a_mirar", "si": "False (True relaxes)"}
    cab = ("Rules of proceso.json (generated from gcode_fino.proceso). Value = " + ("that of the receipt" if res is not None else
           "the default") + "; stricter: “higher” = a higher value is stricter, “lower” = a lower one, falla > "
                            "a_mirar; “—” = it is read from the 3MF and the 3MF wins (it cannot be changed); “does "
                            "not decide” = it can be changed in proceso.json but it only groups zones, it does not "
                            "change any level or the rc (it does change the proceso fingerprint). Relaxing a rule "
                            "gives rc 1 until `aceptar regla:NOMBRE`. Full origin in the proceso.json next to the "
                            "receipt.")
    for corte in (160, 120, 90, 60, 30):
        L = [cab]
        for r in defecto:
            n = r["regla"]
            e = ahora.get(n, r)
            v = e.get("sobrescrita_mm") if e.get("sobrescrita_mm") is not None else e["valor"]
            u = "mm" if e.get("sobrescrita_mm") is not None else RT.unit_text(r["unidad"])
            dv = "from the 3MF" if n in PR.DEL_3MF and r["valor"] is None else _fmt(r["valor"])
            vv, u = ("from the 3MF", "") if v is None else (_fmt(v), u)
            o = RT.origin_text(e["origen"]) if res is not None or n not in PR.DEL_3MF else \
                f"3MF: “{PR.DEL_3MF[n][0]}” in the G-code header ({RT.parameter_text(PR.DEL_3MF[n][1])})"
            o = o if len(o) <= corte else o[:corte] + "…"
            L.append(f"{n} = {vv}{' ' + u if u else ''} (default {dv}; stricter: "
                     f"{exig.get(PR.EXIGENCIA.get(n), '—') if n in PR.EXIGENCIA or n in PR.DEL_3MF else 'does not decide'}; "
                     f"{e.get('estado', r['estado'])}) — {o}")
        s = "\n".join(L) + "\n"
        if len(s) < TOPE - 200:
            return s
    return s[:TOPE - 200] + "\n… (cut short)\n"


def explicar(tema: str | None, res: dict | None = None) -> str:
    """El texto de un tema (TEMAS) o, sin tema, la lista de temas. Con `res`, las reglas con los valores de ese
    recibo."""
    if tema is None:
        return (f"{ORDEN} explicar TEMA, where TEMA is one of: comprobaciones (what each one looks at and with what "
                "method), reglas (name, value, unit, default, origin and which way is stricter, generated from "
                "gcode_fino.proceso), codigos (rc of each command), campos (what each field of the views is: "
                "veredicto_crudo, cuentan, umbral_falla, ancho_mm, cad_encogido_mm, xy and xy_cama, A@B, paths…).\n")
    if tema == "reglas":
        return _explicar_reglas(res)
    return "\n".join({"comprobaciones": EXPLICA_COMPROBACIONES, "codigos": EXPLICA_CODIGOS,
                      "campos": EXPLICA_CAMPOS}[tema]) + "\n"
