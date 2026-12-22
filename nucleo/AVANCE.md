# Progress of A17: `se_imprime` end to end through the terminal and MCP (branch `a/enchufar-se-imprime`, 29-11-2026)

Brief: the `contratos/casos/se_imprime.json` table through both faces with the real worker, the `proyecto-escalado`
case, the `.venv` in the CI and a smoke script. Base `555858c`. One commit per point.

| Point | Commit | Tests | Red before → green |
|---|---|---|---|
| 1. Runner and `se_imprime` table | `535bed1` | `casos_se_imprime.rs` (new); `casos.rs` with the new hook | did not compile (provisional hook) → 31/31 with Bambu Studio in 46 s, 3 without it; mutant «no case runs» is caught |
| 2. `proyecto-escalado` case | `60c5b10` | `test_contrato.py` (`Propuestos`, `TablaSinBambu`) | 2 FAIL («already in the table», list of 10) → OK; 32/32 through both faces |
| 3. CI | `1560eb6` | — (`probar.sh --solo-montar` in a dummy repo, by hand) | it ran the tests and exited with 5 → 0 without tests |
| 4. Smoke test | `08fb5fc` | — (`scripts/humo_se_imprime.sh` by hand) | with Bambu Studio 0 (`pasa / listo`, 1.5 s); without it 64 |
| README and AVANCE | the last one | — | — |

Checked on 29-11-2026 (`scripts/check.sh`, 203 tests): with `BAMBU_APPIMAGE` 0 (32 run, 0 NO CORRIDOS, table 48 s,
everything 137 s), also with `TALOS_PRUEBAS_FACTOR_TIEMPO=5`; without it 0 (4 run, 28 NO CORRIDOS, 95 s); with
`TALOS_PYTHON_PROBETAS=/no/existe` 101 with the message, and with `TALOS_PRUEBAS_SIN_TRABAJADORES=1` as well, 0 with
«SALTADA» (skipped). No case gave through the core anything other than what the table expects.
`trabajadores/probar.sh` with Bambu Studio: 0 (585 tests, 583 run, 2 skipped; `proyecto-escalado` against the operation
also gives what is expected). In the CI: unverified.

---

# Progress of A20, second batch: D-041 (branch `a/parada-y-bajos`, 29-11-2026)

Brief: H1–H8 and mutants M1–M5 of `docs/revisiones/2026-11-29-parada-en-dos-tiempos.md`, with D-041 and D-040
refined. Base `32244ed`, 184 tests in `check.sh`. The reviewer's probes repeated with the binaries of each commit.

| Point | Commit | Tests | Probe before → after |
|---|---|---|---|
| H1 | `fa08e64` | `fallos.rs`: `cancelar_a_uno_que_escribe_su_recibo_al_recibir_sigterm…`, `el_tiempo_agotado_no_publica…`, `cancelar_un_trabajo_que_ya_publico…`; `mcp.rs`: `por_mcp_cancelar_a_uno_que_vuelca…` | s4 a: `pasa` and `reintentar_no_permitido` → `cancelado` and retry in the queue |
| H2 + H6 | `f88b8a1` | `fallos.rs`: `una_gracia_enorme…`, `cancelar_con_el_supervisor_colgado_no_pasa_de_sus_10_s…`; `lib.rs`: table of `gracia_de` | s1 stopped 20/60: 22.8/32.8 s «running» → 9.6 s `cancelado`; s2: panic → 8 s, JSON |
| H3 | `4bfdc50` | `fallos.rs`: `sin_tope_tras_la_gracia_se_mata_el_grupo_de_procesos…` (cancelar and estado) | s3: child alive in parado_* and muerto_* → dead in all six cases |
| H4 | `ae88d78` | `fallos.rs`: `si_muere_el_supervisor_la_guardia_avisa…`, `…mata_tras_la_gracia_al_que_ignora_sigterm` | s5: dead in 10 ms without the mark → with the mark |
| H5 + H7 + H8 | `ccc6015` | `reintentar.rs`: `reintentar_un_formato_anterior_para_antes…`, `intentos_que_no_es_una_carpeta…`, `solo_un_numero_de_formato_bien_escrito…` | s9b: old child alive at 17 s → dead on retrying; s8 b: `fuera/1` deleted → intact; s8 c: /0, /01, /+1 relaunched → `estado_de_otra_version` |
| Mutants | `81a0600` | `fallos.rs`: subgroup (M1), grandchild that takes a while to clean up (M3), `cancelar` finishing it off (M4), SIGTERM without a cap (M5 a), state through a link (M5 b) | M2 was already caught (H2's test); M1, M3, M4, M5 a and b survived and are now caught. M3's test found a bug in the H1 fix (no grace for the grandchildren if the exit coincided with the mark), fixed in the same commit |
| README and AVANCE | the last one | — | — |

---

# Progress of A20 + A19: stopping in two steps and the minor findings of the reviews (branch `a/parada-y-bajos`, 29-11-2026)

Brief: D-036 (stopping in two steps, unmounting on closing) and D-040 (earlier format, cap on attempts), plus T1, T2,
S6, B3, B4, P1 and B1 of `docs/revisiones/2026-11-29-orden-y-mcp.md` and `docs/revisiones/2026-11-29-arreglos-a18.md`.
One commit per point, each test seen red first. Base `cdd0563`, 166 tests.

| Point | Commit | Tests | Red before → green |
|---|---|---|---|
| 1. D-036, two steps | `8b8c026` | `fallos.rs`: `cancelar_avisa_con_sigterm…`, `cancelar_a_un_trabajador_que_ignora_sigterm…` (grandchild), `el_tiempo_agotado_tambien_para_en_dos_tiempos`, `el_cierre_sin_supervisor_tambien_para_en_dos_tiempos` | 4 FAILED (55 ms without grace; mark missing ×3) → green; caught 50 ms, ignored 1.05 s with a 1 s grace |
| 2. D-036, mounts | `091a748` | `fallos.rs`: `un_montaje_fuse_que_deja_el_trabajador…`, `sin_fusermount_el_cierre_no_falla…`; `mcp.rs`: `el_supervisor_desmonta_con_el_fusermount_que_resolvio…`; `disco::pruebas` (sample mountinfo) | dead mount stays / no line → green; real FUSE without privileges (`monta_fuse`); mutant «without --fusermount» is caught |
| 3. D-040 (R6, R11) | `4700b91` | `reintentar.rs`: earlier format, supervisor alive or later format, five attempts; `mcp.rs`: `por_mcp_un_trabajo_de_un_formato_anterior…` | `estado_de_otra_version`; `intentos/1…6` → green. The D-031 test leaves out «/1 + reintentar» (D-040 changes it) |
| 4. T1 | `a934f91` | `mcp.rs`: `un_enlace_intermedio_dentro_de_una_raiz_no_deja_arrancar` (A1, A2, A3 of the third pass) | it started → it does not start; a chain entirely outside starts |
| 5. T2 + S6 | `be10ad9` | `mcp.rs`: `ld_audit_y_un_alias_de_la_raiz…`; `fallos.rs`: `un_estado_de_otra_familia_de_formato…` | it started; receipt served → it does not start; `estado_ilegible` |
| 6. B3 | `5c2e03d` | `fallos.rs`: `segundos_de_un_trabajo_caido…`; `disco.rs` (supervisor gave up) | 4.5 s and 5.6 s → up to the last heartbeat / what was recorded |
| 7. B4 | `ce3a05f` | `disco.rs`: `hasta_acabar_con_el_disco_lleno…` | hung at 20 s → `sin_espacio`, exit 75 |
| 8. P1 | `cc95f05` | `mcp.rs`: `el_plazo_de_la_orden_cuenta_desde_que_empieza…` (5 s copy); threshold in mcp.rs and turnos.rs | mutant «end after launching» is caught (the two earlier ones did not catch it) |
| 9. B1 | — | — | no fix: `rmcp` 3.12.0 ignores on purpose what is not JSON; documented in the README |
| 10. README and AVANCE | this one | — | — |

Unverified: window B's `expectedFailure` test with real slicing (it belongs to window B); the Bambu Studio AppImage
stopped with SIGTERM.

---

# Progress of A18: fixes from the review of the command + MCP stretch (branch `a/orden-y-mcp`, 29-11-2026)

Brief: findings A1–A3, M1–M5 and B2 (code) of `docs/revisiones/2026-11-29-orden-y-mcp.md`, with D-029 to D-035 as the
specification. One commit per point; each one with its test and the reviewer's probe repeated before and after
(probes outside the repo).

| Point | Commit | Tests | Probe before → after |
|---|---|---|---|
| 0. Code and contracts v0.4 | `377a2b3`, `2c748d4` | `contratos/pruebas` (`espera.error`, withdrawn, D-032 with 11 mutants); runner with `espera.error`; 4 new cases in `pruebas/casos/`; table of `orden.schema.json` | — |
| 1. A1 / D-030 | `ee379ce` | `disco::pruebas` (race ×4 paths, direct fallback); `entradas.rs` (race through the binary) | s10b: 560/1 500 from outside → 0 |
| 2. A2 / D-029 | `4e70900` | `mcp.rs` `carpeta_base_solo_vale_dentro_de_las_raices_del_servidor` | s15: 3 copies from outside → 3 `carpeta_base_no_permitida` |
| 3. A3 / D-031 | `dec6966` | `fallos.rs` `un_estado_de_otra_version_o_danado_con_recibo…`; `trabajo::pruebas` | s17: `caida` + receipt set aside → `estado_de_otra_version`, nothing touched |
| 4. M3 + M4 / D-032 | `3e21204` | `declaracion::pruebas` (12 mutants) | s09: `$ref` → `pasa` without inputs → `declaraciones_invalidas` |
| 5. M5 / D-033 | `5277a68` | `mcp.rs` (live change without effect; relative paths or paths inside a root do not start) | s19: changed `argv` is run → the server does not start |
| 6. M1 / D-034 | `d6be2bf` | `entradas.rs` (caps); `mcp.rs` (s04 recipe, cap 4 s) | s04: 40.3 s → 0.8 s |
| 7. M2 / D-035 | `e357fa5` | `mcp.rs` (s08 walk-through on both faces); `reintentar.rs` | s08: `reintentar_no_permitido` → `hecho` |
| 8. B2 (code) | `933bc9b` | `mcp.rs`, `orden.rs` (`explicar` of a command that does not exist) | — |

The missing enum of `contratos/nucleo/estado.schema.json` was completed by the main session in `05e1680`.

**Second batch** (review `docs/revisiones/2026-11-29-arreglos-a18.md`, D-037 and D-038), on top of `733817a`:

| Point | Commit | Tests | Probe before → after |
|---|---|---|---|
| 1. R1 + R2 / D-037, start-up | `7c7318e` | `mcp.rs` `lo_que_ejecuta_o_en_lo_que_confia_el_servidor_dentro_de_una_raiz_no_le_deja_arrancar`; `rutas.rs` (advice without `$PWD`) | r01: forged receipt, `argv` run, victim dead → it does not start (`carpeta_estado_invalida`); r02, r08 (b): it starts with `HOME` inside → `uso_incorrecto`; r07, r08 (a): the agent's file run → it does not start |
| 2. R2 / D-037, running binary | `2c8c5e0` | `mcp.rs` `el_supervisor_sale_del_binario_que_corre_aunque_cambie_el_fichero_de_su_ruta` | r13: saved `tope_no_disponible` → `pasa` |
| 3. R3 + R7 + R8 / D-038 | `ac108e1` | `mcp.rs` `la_carrera_de_la_carpeta_base_cambiada_por_un_enlace…` (catches the `base: None` mutant: 33 copies from outside), `carpeta_base_solo_vale_…` | r06: copy from outside → `carpeta_base_no_permitida`; r05: messages without «resuelve a» (resolves to); r11: 0 → 0 |
| 4. R9 / D-038 | `cd8ea13` | `mcp.rs` `estado_y_cancelar_por_mcp_no_ven_trabajos_de_otras_raices` | r05: A reads and cancels B's → `trabajo_desconocido` |
| 5. R4 / D-032 | `ccc46b8` | `declaracion::pruebas::la_comprobacion_propia_de_la_entrada_rechaza_sin_el_esquema`; `contratos/pruebas` | r10: the same (now the core says so too) |
| 6. R5 + R12 / D-031 | `6b121d7` | `trabajo::pruebas::la_plantilla_del_estado_…`; `fallos.rs` (nested and `cancelar`) | r03: nested → `estado_de_otra_version`; r09: without the `cancelar` mark |
| 7. R10 and README | `fd04261` | — | — |
| Intermittent ETXTBSY | `8a97980` | hard links and `escribir_ejecutable` in the tests | 20 × `mcp` and 10 × `talos` at 0 |

**Third batch** (second pass of the review, D-039), on top of `682c191`:

| Point | Commit | Tests | Probe before → after |
|---|---|---|---|
| 1. S1 / D-039 (1), PATH | `9e09c40` | `mcp.rs` `una_carpeta_del_path_dentro_de_una_raiz_o_una_entrada_vacia_o_relativa_no_dejan_arrancar` | s20 f, s21: the agent's code run → it does not start; s20 h → it does not start |
| 2. S4 / D-039 (2) | `49ceb4b` | `mcp.rs` `una_raiz_dentro_de_la_carpeta_de_estado_no_deja_arrancar` | s25 (1): forged receipt → it does not start |
| 3. S5 + S2 / D-039 (3) | `8555684` | `mcp.rs` `lo_que_nombran_el_argv_o_el_entorno_dentro_de_una_raiz_no_deja_arrancar` | s20 a, b, c, e, g and s26: they started → they do not start; s20 d (the `#!`) still does: limit of D-039 |
| 4. README and AVANCE | — | — | s22 (false positive): still starts, `pasa` |

---

# Progress of the generic command and the MCP adapter (branch `a/orden-y-mcp`)

Brief: from the declarations of `contratos/ordenes/` to the request (common library), the generic terminal command and
`explicar`, the MCP adapter (`talos-mcp`) and the `operacion_falsa` case table run through both faces.
Priority 1 → 2 → 3 → 4. One commit per block; each block starts with failing tests.

| Block | State | Tests |
|---|---|---|
| 1. Declaration → request (`talos-contrato/src/declaracion.rs`, `build.rs`) | done | `declaracion.rs` (8) |
| 2. Generic command, `explicar`, `que_si_funcionaria` in the errors, `trabajo_danado`, `segundos` | done | `talos/tests/orden.rs` (10), `turnos.rs`: `segundos_cuenta…`, `reintentar.rs`: `trabajo_danado…` |
| 3. `talos-mcp` (stdio adapter, `rmcp` 3.12.0) | done | `talos-mcp/tests/mcp.rs` (9) |
| 4. `operacion_falsa` case table and runner | done: 10 cases, the 5 verdicts and `memoria` | `talos-mcp/tests/casos.rs` (4), runner in `talos-mcp/tests/corredor/` |

`scripts/check.sh` EXIT=0 with 134 tests after block 2, 143 after block 3 and 147 after block 4 (and again after the
mutants, with the `.rs` files touched so that artefacts from the copy are not reused).

**Mutants** (copy outside the repo, `CARGO_TARGET_DIR=nucleo/target`, `cargo test --no-fail-fast`): 12 of 12
caught. With the test that fails (in brackets, how many fail in total):

| Mutant | Caught by |
|---|---|
| M1 the fields with `x-papel` go to `parametros` | `los_campos_con_x_papel_van_a_entradas…`, `la_tabla_de_casos…` and others (8) |
| M2 the path of a file field is not checked | `argumentos_malos_se_rechazan_igual_por_las_dos_caras…` and others (3) |
| M3 `esperar_s` without the cap of 30 over MCP | `cancelar_reintentar_y_herramientas_fijas…`, `argumentos_malos…dos_caras` (2) |
| M4 a receipt that is not `pasa` comes out with `isError` | `la_tabla_de_casos…`, `el_texto_del_resultado_sale_del_json` and others (4) |
| M5 `lanzar` does not reap the supervisor | `cancelar_reintentar_y_herramientas_fijas…` (zombies) (1) |
| M6 the command does not wait | `una_orden_de_40_s…`, `sin_esperar_s…25_s` and others (4) |
| M7 an executor of another version is accepted | `una_orden_declarada_sin_ejecutor_o_con_otra_version…` and others (3) |
| M8 `carpeta_base` is not required in `inputSchema` | `la_lista_de_herramientas_es_la_esperada…` (1) |
| M9 errors without `que_si_funcionaria` | 27 (everything that validates error states) |
| M10 `segundos` with the queue included | `segundos_cuenta_desde_que_corre…` (1) |
| M11 `explicar` with a hand-written description | `explicar_dice_lo_que_dice_la_declaracion…` (1) |
| M12 `tools/list` changes between two calls | `la_lista_de_herramientas_es_la_esperada_y_no_cambia…` (1) |

**Real Claude Code** (2.1.332, 28-11 23:37): `claude -p` with `--strict-mcp-config --mcp-config` pointing to
`target/debug/talos-mcp`, `--allowedTools "mcp__talos__*" --model opus`, asking for a call to `operacion_falsa`
with `modo: a_mirar`. It returned the right `veredicto`, `codigo`, `id_trabajo` and `mensaje` (3 turns, 9.6 s). In the
transcript, the result the model saw is the JSON of `structuredContent` (the whole receipt), not the text block. Not
tested: a command that goes past 30 s, `estado`, the client's SIGINT with a job in progress.

---

# Progress of part 2 of the fixes (branch `a/nucleo-parte-2`)

Brief: close review 1 (phase 1, seven points in order) and, if there is context left, D-024 (phase 2). One commit per
point. Each point starts with a failing test with the assembled binary.

| Point | State | Test |
|---|---|---|
| 1. M7: the tests catch the mutants | done: 5 from the reviewer + 7 of our own, all caught (table in `docs/revisiones/2026-11-28-nucleo-1.md`) | `ciclo.rs`: `veinte_lanzar…`; `fallos.rs`: `un_nieto_de_un_trabajo_que_acaba_bien…`, `un_recibo_valido_con_salida_distinta…`, `cancelar_mata_el_grupo_aunque…`, maximum time with a 2 s cap and < 3 s; `reintentar.rs`: `un_recibo_de_la_operacion_con_un_codigo_del_nucleo…` |
| 2. State folder (B8, B9) | done (`4ed2b03`) | `carpeta_estado.rs` (2); `rutas.rs`: `talos_estado_relativa_es_un_error…` |
| 3. Identifier (B6) | done (`51aadd8`) | `ciclo.rs`: `uno_uno_coma_cero_y_uno_e_cero…`; `estricto.rs` (3), `id.rs` (2) |
| 4. The worker's `TMPDIR` | done (`b91f92a`) | `fallos.rs`: `el_trabajador_escribe_sus_temporales…`, minimal environment with `TMPDIR` |
| 5. Waiting for space with a limit | done (`476c9d3`): cap + `cierre.reserva` + turn released on finishing | `disco.rs`: `el_supervisor_no_espera_sitio_para_siempre…` |
| 6. Minor findings | B1 and B2 done (`3ae5fba`); B10, B11, B12 not done (in the README's «What it does NOT cover») | `fallos.rs`: `estado_json_danado_sin_supervisor…`, `la_peticion_y_los_ejecutores_se_leen_con_tope…`, `ficheros_del_trabajo_danados…` |
| 7. `contratos/nucleo/` | done (`0fbbdf5`) | `contratos.rs` (5) and validation of all output in `comun/mod.rs` |
| Phase 2 (D-024) | **not started**: the context went past ~200k at the end of phase 1 | |

Red before the fix: the new tests of points 2–6 were run against the code of `1b8bcb4` in a copy and all nine failed.
`scripts/check.sh` EXIT=0 with 115 tests at `0fbbdf5`.

Careful when running copies of the code with `CARGO_TARGET_DIR=nucleo/target`: cargo names the artefacts of path
packages by their path relative to the workspace, so a copy that still exists makes the repo reuse its artefacts (it
happened: `CODIGOS_ERROR` «no existía», did not exist). When done, remove the copy and touch the repo's `.rs` files.

Mutants: script outside the repo (copy of the code in a temporary folder, `CARGO_TARGET_DIR=nucleo/target`, one text
substitution per mutant, `cargo test --no-fail-fast`). After running them, `cargo build` in the repo gets the good
binary back.

---

# Progress of the fixes from review 1 (branch `a/nucleo-arreglos`)

Brief: fix the findings of `docs/revisiones/2026-11-28-nucleo-1.md` with TDD (each fix starts with a failing test).
Order: C1 → A1 → A2 → A3 → M1/M2 → D-023 → M4/M6 → D-021/D-022/M3 → M7 → the rest.

| Finding | State | Test |
|---|---|---|
| C1 + D-023 + the core sets the receipt's inputs | done | `talos/tests/entradas.rs` (3) |
| A1 | done | `fallos.rs`: `un_recibo_json_que_no_publico_el_nucleo…`, `un_recibo_publicado_que_alguien_cambia…` |
| A2 (+ code `sin_espacio`) | done | `talos/tests/disco.rs` (tmpfs with `unshare`) |
| A3 + M5 + B5 | done (the cap on the worker's receipt already came in with A2) | `fallos.rs`: `un_recibo_del_trabajador_que_es_enlace…`, `un_progreso_que_es_un_fifo…`, `la_ultima_linea_de_progreso…`, `registro_log_tiene_tope…` |
| M1 / M2 | done (PDEATHSIG + the turn's guard; scope validated) | `fallos.rs`: `si_muere_el_supervisor…`, `estado_no_mata_un_grupo…`; `grupo.rs`: `solo_se_toca_el_ambito…` |
| M4 (thresholds) / M6 / B7 | done | `fallos.rs`: `todo_umbral_pedido…`, `el_trabajador_recibe_un_entorno_minimo…` |
| D-021 / D-022 / M3 | done | `talos/tests/reintentar.rs` (12: one per core code + exits + rejection) |
| M7 (mutants) | **missing** | tests already written that should catch them (see below); still to run them and tighten the maximum time |
| Decision 12 (identifier: duplicates, numbers with loss) | **missing** | |
| Decision 11 / B8 / B9 (relative state folder, first-use messages) | **missing** (there is only `carpeta_estado_invalida` when creating `trabajos/`) | |
| Core contracts (`contratos/nucleo/`) | **missing** | |
| B1, B2 (request and executors without a cap), B10, B11, B12 | **missing** | |
| B3 (D-023), B4, B5, B7 | done (with C1, A1, A3 and M4) | |

Stopped on 28-11 ~22:00 because of context (~300k), at a clean point: `scripts/check.sh` EXIT=0 (93 tests) at
`aaaa8a7`, with no `talos-*` processes or scopes alive.

To resume M7: the report's mutants (the reviewer's `revision-nucleo/mutantes.py`) are text substitutions on the old
code and no longer apply; they have to be rewritten on today's code: (M1) remove `g.vaciar(…)` on finishing in
`supervisor.rs` (a grandchild test with exit 0 should catch it — **not written yet**: the `nieto` mode with
`"recibo": true` already exists); (M2) `Err(_) if rt.dir.exists()` → `if false` in `crear_trabajo` (the test of 20
simultaneous `lanzar` is missing); (M3) accept the receipt with exit ≠ 0 (the test with the `recibo_y_sale` mode is
missing); (M5) in `cancelar`, remove `matar_grupo(&g.join("trabajo"))` (the test with the supervisor stopped with
SIGSTOP is missing); (M6) `inicio.elapsed() > limite * 4` (the maximum-time test still accepts 5.5 s with a cap of
1 s: lower it to a 2 s cap and < 3 s). Run them in a copy outside the repo with `CARGO_TARGET_DIR=nucleo/target`
(do not create another `target`) and, when done, `touch nucleo/talos/src/main.rs && cargo build` to get the binary
back.

Fragile test found at the start: `ficheros_del_trabajo_danados_dan_error_controlado_sin_panico` (it failed 1 out of 2
times on `main`: it overwrites `estado.json` while the supervisor is still writing it).

---

# Progress of the minimal core (branch `a/nucleo-minimo`)

Brief: minimal core in Rust with TDD (D-005, D-008, D-012, D-013). This file says what is done and what is missing,
so that work can be resumed if it is cut short.

## Done

- [x] Workspace `nucleo/` with `talos-contrato`, `talos-nucleo`, `talos`
- [x] `talos-contrato`: receipt types, request, canonical `id_trabajo`, validation with the repo's schema
- [x] Tests of the two schemas of `contratos/` with good and bad cases
- [x] `pruebas/operacion_falsa.py`
- [x] `talos-nucleo`: paths, clock, executors, launch, supervisor, turns, control group, state, cancel
- [x] `talos` (binary) and tests 1–12 with the assembled binary (65 tests, `scripts/check.sh` EXIT=0, 28-11 ~20:50)
- [x] `scripts/check.sh`
- [x] Adapted to the v0.2 receipt schema from `main` (6e6bda9): copied into the working copy WITHOUT a commit
- [x] Mutations: without its own scope («sobrevive» and «memoria» fail: survives, memory), without validating the
      receipt («recibo inválido», invalid receipt, fails, after adding variants that only the schema catches), without
      `cgroup.kill` («nieto», grandchild, fails), without closing orphans («SIGKILL al supervisor», SIGKILL to the
      supervisor, fails)
- [x] Time thresholds of the tests at ~5× what was measured with the whole battery
- [x] Monotonic heartbeat (`CLOCK_MONOTONIC`) and a hung `systemd-run` (lanzar kills it after 10 s)
- [x] `README.md`

## Missing

Nothing from the brief. Pending a decision: see «What it does NOT cover» in `README.md`.

## Notes for resuming

- Experiment 28-11 20:17: `systemd-run --user --scope -p Delegate=yes` gives a scope with `memory pids`; inside, `sup/`
  and `trabajo/` can be created, `memory.max` set, and `memory.events` counts `oom_kill`. An open descriptor is
  inherited through `systemd-run --scope`. On exit, systemd deletes the scope and its subgroups.
