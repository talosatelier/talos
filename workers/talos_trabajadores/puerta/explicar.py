"""«explicar»: la puerta contada sin mirar nada (qué mira cada comprobación, las reglas con su valor y origen, los
códigos de salida y qué es cada campo). Cada tema, menos de TOPE (8000) caracteres; las reglas salen de
gcode_fino.proceso, no de un texto fijo."""

from __future__ import annotations

from ..gcode_fino import proceso as PR
from .comun import CADUCA_SI, ORDEN, ORDEN_ANALISIS, TOPE, _fmt
from .niveles import _cab, _completas

TEMAS = ("checks", "rules", "codes", "fields")
EXPLICA_COMPROBACIONES = (
    f"What each check looks at (raw analysis, {ORDEN_ANALISIS}) and with what method; the level is set by the gate "
    f"({ORDEN} explain rules):",
    "walls   — areas of the CAD cross section thinner than wall_zone; medial axis by Voronoi and cross lines: it "
    "counts the full perimeters (width ≥ min_bead_width; gap infill does not count unless infill_counts) that "
    "cross each one. Finding if there are fewer than wall_min_lines. It fails with < wall_min_perimeters_level, "
    "except for a feature thinner than bead_resolution_feature_thickness in ≤ bead_resolution_feature_layers layers, or "
    "a covered sliver (covered_sliver: feature with CAD thickness < detail_tolerance in all its findings, "
    "coverage of the feature itself (feature_coverage) ≥ min_sliver_coverage and missing_thickness_mm < "
    "detail_tolerance in all of them; with no data, it fails; DISABLED in 2.5.0: it lowers nothing, a sliver is "
    "accepted by hand with a reason).",
    "gaps    — morphological closing of the cross section (radius min_gap/2) minus the cross section: fine gap "
    "= patch with two CAD walls facing each other. Width = median of the distance between the points of the two "
    "walls that face each other most directly (edge sampled every 0.003–0.03 mm; in the receipt, rounded to 0.001 "
    "mm). Fused = mm of centerline covered by beads (elongated) or part of the inscribed circle covered (compact). "
    "2.5.0: minimum width = 2 × distance to the CAD along the centerline (not rounded; compact: the median between "
    "walls) and length of the stretch narrower than min_printable_gap. It fails (open or fused) if the minimum "
    "width < min_printable_gap over a stretch ≥ noise_gap_length of the analysis (or the median is already < "
    "min_printable_gap), or if it is fused; open: to_review. Finding of an open gap without a minimum width: rc 2 "
    "(check again).",
    "detail   — band of the CAD contour, shrunk by what the slicer removes on purpose (shrunk_cad_mm), with no "
    "plastic of the part: patch wider than min_detail and more than detail_tolerance from the plastic. It fails, "
    "except for a sharp corner (area ≤ bead_resolution_corner) or a patch in one layer below "
    "bead_resolution_detail(_area).",
    "detail_z — CAD at 0.005 mm from the bottom or the top of the layer that does not fall on the mid plane of "
    "that layer or the next one and has no plastic (fin thinner than the layer). Same level as detail.",
    "excess     — plastic of the part outside the CAD (all the pieces; outside the fine gaps) wider than min_detail "
    "and more than excess_tolerance away: shifted layer, hole that closes or shrinks. It always fails.",
    "widths    — stretches with “; LINE_WIDTH:” less than min_line_width × nozzle, by layer and line type. Always "
    "to_review.",
    "coverage (walls and detail) — in the layer of the finding, square window with half side coverage_window: "
    "what fraction of the piece's CAD is covered by the part beads with their width, and what is left uncovered "
    "next to the point (area and thickness = diameter of the largest inscribed circle). It is information only. "
    "feature_coverage (walls “feature”): the same on the feature itself (the CAD in the window thinner than "
    "detail_tolerance, next to the point): the one that would decide in covered_sliver (disabled in 2.5.0).",
    "Findings of one same feature (same piece, ≤ 2 mm in plan, up to max_feature_layer_jump layers without a finding "
    "in between) form a group G-…; equal groups (check, level, shape, measurement, range of layers) a family F-…. A "
    "zone Z-… is a place on the part: groups of any check and level with findings ≤ zone_distance apart in plan "
    f"and ≤ 1 + max_feature_layer_jump layers apart ({ORDEN} query RECEIPT --what zones).")
EXPLICA_CODIGOS = (
    "inspect and summary:",
    "  rc 0 = everything was checked and no `fails` or relaxed rule is left without being accepted. With to_review "
    "findings the 1st line says “PASSES WITH n TO REVIEW [rc 0]” (without them: “PASSES [rc 0]”). to_review does not "
    f"block, but “ready to print” also requires that somebody has read them ({ORDEN} query RECEIPT --level "
    "to_review --what families).",
    "  rc 1 = there is some `fails` not accepted (in the header: families / groups / findings = sum of `counting` in "
    "the fails rows), a relaxed rule not accepted, a new group in an accepted family or an accepted group that has "
    "got worse.",
    "  rc 2 = it could not be evaluated: analysis not evaluable (damaged 3MF, STL that does not match…), layer or "
    "check not checked, damaged process.json or file of accepted findings, disk error.",
    "  Checked only in part (--only-stl or --layers; the 1st line says PARTIAL): rc 1 if there is already some "
    "failure in what was checked, rc 2 if there is none; never rc 0. The accepted findings are not evaluated (`not "
    "evaluable (partial analysis)`, they do not count) and the file of accepted findings is not touched.",
    "query, accept, accepted, explain: rc 0 = done; rc 2 = error (one line with the reason).",
    f"{ORDEN_ANALISIS} (the raw analysis, not the gate): rc 0 = no findings, rc 1 = there are findings (even if all "
    "of them are to_review), rc 2 = not evaluable.")
EXPLICA_CAMPOS = (
    "raw_verdict (table in --json): verdict of the check in the raw analysis, before applying levels: `fails` = "
    "there is some finding, even if all of them are to_review; `passes` = none; `not_evaluated`. It does not decide the "
    "gate.",
    "findings / accepted / counting / out_of_date (table; in the text: findings / accepted / count / expired): in "
    "findings; counting = findings − accepted ones still valid; the sum of `counting` in the fails rows is the number "
    "of findings in the header. accepted_groups and expired_groups (--json): the same in groups.",
    f"level, level_rule: fails | to_review and the rule that decided it ({ORDEN} explain rules).",
    "walls — perimeters: full perimeters measured; failure_threshold: it fails with fewer full perimeters than this "
    "(rule wall_min_perimeters_level); warning_threshold: finding (to_review or fails) with fewer beads than this (rule "
    "wall_min_lines). The rule of each threshold appears once per output in `wall_thresholds`.",
    "gaps — width_mm: width of the gap in the CAD; min_gap_mm: min_gap (below it, it is a fine gap); "
    "min_printable_gap_mm: below it, it fails even if the G-code leaves it open; fused_mm: mm of centerline "
    "covered by plastic; length_mm: length of the centerline; min_width_mm: the minimum width along the centerline "
    "(in the raw receipt min_gap_width_mm, not rounded, and length_below_printable_mm: length of centerline "
    "narrower than min_printable_gap), the one that decides whether it does not print. In the raw receipt "
    "(fine_gcode.json) the finding still has threshold = min_gap and measured = fused_mm.",
    "shrunk_cad_mm (detail): mm by which the CAD contour is shrunk before looking for patches without plastic, "
    "as the slicer does: elephant foot in its layers + xy compensation that shrinks; the patch is measured against "
    "that shrunk CAD.",
    "xy: position in the CAD frame of the piece (that of the STL given with --stl; if the piece is checked against "
    "its 3MF mesh, that frame is the bed and xy = bed_xy_point). bed_xy_point: the same position on the bed, in G-code "
    "coordinates.",
    "piece “A@B” (part): the STL A matches several identical pieces of the 3MF and this one is the copy B; xy is "
    "given in the frame of A, so the same feature of two copies comes out at the same xy and at a different bed_xy_point.",
    "paths (receipt, summary, accepted findings): relative to the base folder (--base, by default the current "
    "folder) if they fall inside it; if not, only the file name. No path of the computer. A receipt of another "
    "version is not read: check again.",
    "fingerprint (geometry, process, settings): sha256 of the meshes on the bed without their minimum corner (rotating "
    "changes it, moving does not), of the effective rules and of the slicing settings. An accepted finding stores "
    "the three of them and the values of the rules; " + CADUCA_SI + ".",
    "coverage, missing_mm2, missing_thickness_mm (finding of walls or detail): fraction of the CAD in the window "
    "(coverage_window) covered by the beads; area and thickness of what is left uncovered next to the finding. "
    "min_coverage, median_coverage, max_missing_thickness_mm: the same in a group or a family. null + "
    "coverage_reason if it was not measured: it is never filled in. feature_coverage (finding of walls “feature”) "
    "and min_feature_coverage (group): fraction of the fine feature itself (CAD of the window minus its opening of "
    "radius detail_tolerance/2) under part beads of the same piece; null if there is no thinner CAD next to the "
    "point.",
    "zone (group, finding) and the zone: bed_box and cad_box (min and max x, y, z in mm, on the bed and in the "
    "CAD frame of the piece; z = from the lower face of the first layer to the upper face of the last one), "
    "size_mm (length × width of the smallest rotated rectangle that contains the findings in plan, height), "
    "layers, parts, checks, families, groups, findings by level, min_coverage, fails_not_accepted and "
    "repetition (islands: findings < zone_island_distance apart in plan; rows; pitch if it is regular, ±10%).",
    "signature.lasts_layers: in how many layers the group appears (`1`, `2–5`, `more than 5`); it is not the "
    "layer number.",
    "z_section, z_cad (finding): height of the cutting plane (middle of the layer) on the bed and in the CAD frame.",
    "id: G-xx-… group (a feature in its place and its layers), F-xx-… family, Z-… zone, rule:NAME relaxed rule.")


def _explicar_reglas(res: dict | None) -> str:
    """Una línea por regla, generada de PR.generar() y PR.EXIGENCIA (con un recibo, el valor de ese recibo)."""
    defecto = PR.generar({})
    ahora = {r["rule"]: r for r in (_completas(res, _cab(res)) if res is not None else [])}
    exig = {"largest": "higher", "smallest": "lower", "level": "fails > to_review", "si": "False (True relaxes)"}
    cab = ("Rules of process.json (generated from gcode_fino.proceso). Value = " + ("that of the receipt" if res is not None else
           "the default") + "; stricter: “higher” = a higher value is stricter, “lower” = a lower one, fails > "
                            "to_review; “—” = it is read from the 3MF and the 3MF wins (it cannot be changed); “does "
                            "not decide” = it can be changed in process.json but it only groups zones, it does not "
                            "change any level or the rc (it does change the process fingerprint). Relaxing a rule "
                            "gives rc 1 until `accept rule:NAME`. Full origin in the process.json next to the "
                            "receipt.")
    for corte in (160, 120, 90, 60, 30):
        L = [cab]
        for r in defecto:
            n = r["rule"]
            e = ahora.get(n, r)
            v = e.get("overwritten_mm") if e.get("overwritten_mm") is not None else e["value"]
            u = "mm" if e.get("overwritten_mm") is not None else r["unit"]
            dv = "from the 3MF" if n in PR.DEL_3MF and r["value"] is None else _fmt(r["value"])
            vv, u = ("from the 3MF", "") if v is None else (_fmt(v), u)
            o = e["origin"] if res is not None or n not in PR.DEL_3MF else \
                f"3MF: “{PR.DEL_3MF[n][0]}” in the G-code header ({PR.DEL_3MF[n][1]})"
            o = o if len(o) <= corte else o[:corte] + "…"
            L.append(f"{n} = {vv}{' ' + u if u else ''} (default {dv}; stricter: "
                     f"{exig.get(PR.EXIGENCIA.get(n), '—') if n in PR.EXIGENCIA or n in PR.DEL_3MF else 'does not decide'}; "
                     f"{e.get('status', r['status'])}) — {o}")
        s = "\n".join(L) + "\n"
        if len(s) < TOPE - 200:
            return s
    return s[:TOPE - 200] + "\n… (cut short)\n"


def explicar(tema: str | None, res: dict | None = None) -> str:
    """El texto de un tema (TEMAS) o, sin tema, la lista de temas. Con `res`, las reglas con los valores de ese
    recibo."""
    if tema is None:
        return (f"{ORDEN} explain TOPIC, where TOPIC is one of: checks (what each one looks at and with what "
                "method), rules (name, value, unit, default, origin and which way is stricter, generated from "
                "gcode_fino.proceso), codes (rc of each command), fields (what each field of the views is: "
                "raw_verdict, counting, failure_threshold, width_mm, shrunk_cad_mm, xy and bed_xy_point, A@B, paths…).\n")
    if tema == "rules":
        return _explicar_reglas(res)
    return "\n".join({"checks": EXPLICA_COMPROBACIONES, "codes": EXPLICA_CODIGOS,
                      "fields": EXPLICA_CAMPOS}[tema]) + "\n"
