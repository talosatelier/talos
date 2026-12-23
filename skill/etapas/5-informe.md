# Stage 5 — Report

**In:** the receipts of stages 3 and 4, up to date, and `PROYECTO.md`. **Out:** `INFORME.md`. **Closed by:** the person,
with their sign-off. No command manual is needed.

1. `talos etapas .` before writing: if 3 or 4 are not done, go back to them. If you are not going to be able to close
   them, the report is written anyway, with the real state: a `falla` told well is worth more than a doubtful `pasa`. For
   each `no_se_puede_comprobar`, one line in this form (literal, in Spanish: TALOS looks for it), or the stage does not close:
   `- Sin comprobar: <command> sobre <assembly>.json: <why>`
2. **One row per receipt:** command, part or assembly, `veredicto`, `codigo`, `id_trabajo` and the receipt's path.
3. Below:
   - each thing to review with its reason (`datos.a_mirar` and the slicing findings), without merging or dropping any;
   - the slicing `cambios` asked for: the person will have to print with them;
   - what is not default, with its value, the default and who asked for it: each `no_de_serie` warning from `talos etapas`
     (`reglas`, `aceptados`, `materiales`, `coeficiente_min`, `margen_minimo`, `tension_v`, `paso_grados`,
     `paso_seccion_mm`, `tolerancia_malla_mm`);
   - the parts without worked-out sections (`datos.secciones_por_pieza`) and the zones not worked out (`datos.zonas_sin_calcular`);
   - what TALOS does not cover (`alcance.no_cubre`) and what you have not been able to check;
   - what has changed in the shape since the sign-off of stage 2.
4. If any command stays at `falla`, `no_evaluable` or `rechazado`, the design is **not** finished: say so in the first line.
5. Show it to the person. If they accept it, they write in «Vales» the `apunta` line from `talos etapas .` (stage 5). If
   the shape changed, stage 2 goes first.

If they want it in a simulator: `talos exportar . conjunto` (without a shell, «Export» in the app). A demo, never a row.
