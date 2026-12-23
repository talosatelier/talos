# Test specimens

Synthetic parts for the tests. No STL, 3MF or G-code goes into the repo (D-003, D-004): each test specimen is a script
that generates the part on the spot, and so is the slicer's 3MF project (`proyecto_neutro.py`).

## Common contract of a test specimen

One module `probetas/<nombre>.py` per test specimen, with:

- `generar(carpeta: Path) -> list[Path]`: writes the specimen's STLs (one or several parts) in `carpeta`, which must
  already exist, and returns their paths in order. Same bytes on every run. If the folder does not exist or cannot be
  written, it raises `_malla.ErrorProbeta` with a plain message and leaves no file halfway (it is written as `.parcial`
  and renamed). A parametric specimen accepts its options by name with a default value
  (`placa_muchos_rasgos.generar(carpeta, n=30, m=20)`).
- `FICHA`: a JSON dictionary with
  - `nombre`: the file's, without `.py`;
  - `que_prueba`: one sentence;
  - `cotas`: the measurements that matter, in mm and with the name of what they are (`hueco_min_mm`, `largo_tramo_mm`,
    `grosor_aleta_mm`, `alto_mm`…). The tests measure the critical dimension on the written STL and compare it with the
    datasheet;
  - `caso`: the `id` of the first case in `contratos/casos/se_imprime.json` (in `medir.json`, for those in `MEDIR`) that
    names this specimen, or `null` if none names it.

  The datasheet carries no expected verdicts: the verdict belongs to the case and the command checks it.
  A parametric specimen also has `ficha(**opciones)`, and `FICHA` is the one for the default values.
- Command: `python probetas/<nombre>.py --salida DIR [opciones]` (or `python -m probetas.<nombre>` from the root).
  It prints `{"probeta", "ficheros": [rutas], "sha256": {ruta: sha256}, "ficha"}` and exits with 0; on an error, a
  message on stderr (no traceback) and code 2.

To load a specimen from the path a case gives: `importlib.import_module("probetas." + Path(ruta).stem)` with the repo
root in `sys.path`.

## STL

`_malla.py`: extrusion of shapely polygons into watertight meshes (caps with `shapely.constrained_delaunay_triangles`,
without added vertices), binary STL with a zeroed header and unit normals computed on the float32 vertices (Bambu Studio
02.08 rejects zero normals), and `es_estanca` with trimesh.

The faces of each gap and fin sit next to the origin (x = 0, x = 0.20…) so that the STL's float32 keeps the dimension
with an error < 1e-7 mm. `cubo_20`, `pared_1_0` and `hueco_0_20` keep among themselves the placement of the earlier
G-code tests (shifted −100, −60 mm): they can be sliced together as parts of one object without overlapping.

| Specimen | Shape | Critical dimension | Case |
|---|---|---|---|
| `hueco_0_20` | Two blocks 10 × 5 × 3, straight gap of 0.20 over 5 mm | gap 0.20 | `hueco-0-20` |
| `hueco_0_38` | Two blocks 10 × 10 × 3, straight gap of 0.38 over 10 mm | gap 0.38 | `hueco-0-38-uniforme` |
| `hueco_0_38_tramo_0_20` | Like `hueco_0_38`, with a step: 0.38 over 7 mm and 0.20 over 3 mm | minimum 0.20 over 3 mm | `hueco-0-38-con-tramo-0-20` |
| `aleta_0_09` | Block 12 × 6 × 3 with a fin of 0.09 × 0.3 | thickness 0.09 | `aleta-0-09` |
| `bloque_sano` | Block 20 × 20 × 4 | nothing thin | `parcial-sin-fallas` |
| `bloque_mayor_que_la_cama` | Plate 400 × 400 × 2 | side 400 > 256 | `pieza-no-cabe` |
| `pared_1_0` | Wall 20 × 1.0 × 4 | thickness 1.0 | — |
| `cubo_20` | Block 20 × 20 × 4 | nothing thin | — |
| `placa_muchos_rasgos` | Plate of n × m cells (30 × 20): slot 0.20 × 1.5 and pocket with a 0.09 fin | n·m slots and n·m fins | — |
| `banco_rasgos` | 13 STLs: walls 0.6 / 1.0 / 2.0, gaps 0.1 / 0.2 / 0.6, pins Ø0.3 / Ø1.2 on a base, cone point down, bridge, overhang, wedge and noise notch | notch 0.01 × 0.1 | — |
| `banco_huecos` | 6 STLs: six notches, three shallow notches, split rings (slit 0.20 / 0.15), plate with Ø0.2–0.35 holes, 0.02 clearance, shaft in a bushing | clearance 0.02 | — |
| `banco_paredes` | 3 STLs: pins, ribs and tab on a base, walls 1.1 / 1.2 / 1.25, horizontal fins of 0.08 / 0.06 between layer mid-planes of 0.2 | fin 0.06 | — |
| `otra_version` | Disc Ø16 with 2048 sides in five versions with the same box (`--version`): slit 0.1 / 0.5, no slit, inner slot 0.1 / 0.5 | width of the slit | — |
| `copias_iguales` | Two identical blocks 10 × 10 × 3, each in its own STL | — | — |
| `lamina_0_05` | Sheet 20 × 20 × 0.05, thinner than the first layer (0.2): Bambu Studio produces no layer | height 0.05 | `lamina-mas-fina-que-una-capa` |
| `voladizo_10` | Column 5 × 10 × 5 with a roof of 15 × 10 × 1 that sticks out 10 mm with nothing below | overhang 10 | `planchado-de-soporte` |
| `voladizo_aleta` | The overhang of `voladizo_10` with a wall of 0.09 × 10 × 5 under the roof (x 10–10.09), a single body | wall 0.09 | `voladizo-con-aleta-y-soporte` |
| `parte_en_el_aire` | Block 10 × 10 × 5 and, 5 mm away, a plate 10 × 10 × 1 at z 3–4 that touches nothing (two STLs) | plate in the air | `parte-entera-sobre-soporte` |
| `bloque_hundido` | Block 20 × 20 × 4 with z from −2 to 2 (centred CAD box exported as it is) | minimum z −2 | `bloque-hundido` |
| `pasador_arriba` | Block 20 × 20 × 4 with a pin of 0.25 × 0.25 × 3 on top (z 4…7), a single body | pin 0.25 | `pasador-que-no-se-lamina` |

The benches are the shapes the G-code analysis was tested with, generated here. Besides `extruir`, `_malla.py` has
`perfil_xz` (XZ profile extruded in y: bridge, overhang, horizontal fin), `escalonar` (prism with prisms on top in a
single body: pin on its base) and `cono_invertido`.

## STEP

`probetas.SOLIDOS`: test specimens with the contract above that write a single-solid STEP (with CadQuery, the one in
`talos_trabajadores.comun.solido`) instead of STL. OCCT puts the export time and a per-process counter in the STEP: the
specimen fixes them, and the same bytes come out on every run. No STEP goes into the repo (`scripts/prohibidos.py`).

| Specimen | Shape | Critical dimension | Case |
|---|---|---|---|
| `bloque_sano_step` | The block of `bloque_sano` (20 × 20 × 4, corner at the origin), one solid | nothing thin | `bloque-sano-en-step` |

## `medir` test specimens

`probetas.MEDIR`: one per case in `contratos/casos/medir.json`, with the contract above except for two things: each one
leaves in the folder what its case's request names, with those paths (`pieza.step`, which is the table's base request,
and if the case asks for them `mallas/pieza.stl` and `recibos/pieza.se_imprime.json`), and the `caso` of its datasheet is
from that table. What is common is in `_solido.py`: the solids (`caja`, `cubo`, `ele`), the STEP with OCCT's time and
counters fixed (`texto_step`), the mesh `medir` extracts from a STEP (`malla_de_medir`, the same bytes `medir` leaves)
and the receipts. Everything is computed first and written at the end, each file without leaving it halfway.

The `se_imprime` receipts come from `trabajadores/pruebas/medir/_comun.py` (imported by putting `trabajadores/pruebas`
in `sys.path`), the same path the `medir` tests use:

- **Synthetic** (`recibo_sintetico`): the real `se_imprime` operation with a fake slicer and a minimal project, completed
  as the core publishes it; `medir`'s `test_bambu_real` checks that it carries the keys of the real one. With the
  `contexto` folders fixed and the measured times of `datos` at 0, it comes out the same on every run.
- **Real** (`recibo_real`, the three in `probetas.LAMINAN`): with Bambu Studio (`--appimage` or `BAMBU_APPIMAGE`), the
  neutral project and the real operation. Without it, the specimen leaves the rest, exits with 0 and its JSON lists the
  receipt in `no_generados` (`{ruta: motivo}`, like `ficheros_de_casos.py`): the runner leaves the case «NO CORRIDO» (not
  run). A `BAMBU_APPIMAGE` that is not an executable is an error (code 2, nothing written). This receipt does not come out
  the same on every run (slicing is not deterministic).

| Specimen | What it leaves | Case |
|---|---|---|
| `solido_cubo_20` | Cube of 20 (centred in x and y, z from 0 to 20) | `cubo-sin-laminar` |
| `solido_cubo_20_laminado` | The cube and, with Bambu Studio, the receipt of slicing that STEP | `cubo-con-laminado` |
| `solido_cubo_20_laminado_de_stl` | The cube, its mesh and, with Bambu Studio, the receipt of slicing the mesh | `cubo-con-laminado-de-stl` |
| `solido_cubo_20_macizo` | Like the previous one, sliced at 100 % infill (zig-zag) | `cubo-macizo-masa-cuadra` |
| `solido_ele` | An L (30 × 30 × 10, arms of 10), centre of mass (11, 11, 5) | `pieza-en-ele-centro-fuera` |
| `solido_cubo_20_recibo_gordo` | The cube, its mesh and a synthetic receipt of the mesh with 2 × 8 × 1.26 g | `laminado-pesa-mas-que-macizo` |
| `solido_truncado` | The first half of the bytes of the cube's STEP | `step-truncado` |
| `solido_stl` | The cube's mesh (an STL) in `pieza.step` | `stl-como-solido` |
| `solido_sin_formato` | A text that is neither STEP nor STL in `pieza.step` | `ni-step-ni-stl` |
| `solido_cascara_abierta` | Five faces of the cube sewn together, without the sixth | `superficie-abierta` |
| `solido_dos_cuerpos` | The cube and a separate box of 10, in one STEP | `dos-solidos` |
| `solido_cubo_20_malla_ajena` | The cube and the mesh of the cube of 21 | `malla-de-otro-solido` |
| `solido_cubo_20_recibo_de_malla` | The cube, its mesh and a synthetic receipt of the mesh | `impresion-sin-malla` |
| `solido_cubo_20_recibo_ajeno` | The cube, its mesh and a synthetic receipt of the mesh of the cube of 21 | `impresion-de-otra-malla` |
| `solido_cubo_20_recibo_de_medir` | The cube, its mesh and the real `medir` receipt of that STEP | `recibo-de-otra-orden` |
| `solido_malla_caja` | The 30 × 20 × 10 box with a Ø6 hole (64 sides) in `pieza.stl` (medir 0.2.0) | `malla-stl-sin-laminar` |
| `solido_malla_laminado` | The same box in STL and, with Bambu Studio, the receipt of slicing that STL | `malla-stl-con-laminado` |
| `solido_malla_abierta` | The box in STL without its first triangle (three open edges) | `malla-stl-abierta` |
| `solido_malla_dos_cuerpos` | Two boxes in STL 10 mm apart, in a single `pieza.stl` | `malla-stl-dos-cuerpos` |

## Auxiliary files of the cases

The other files named by the cases in `contratos/casos/se_imprime.json`, with the same contract (script, `generar`,
`FICHA` with its `caso`, command `--salida DIR`; `_auxiliares.py` writes without leaving anything halfway). Each one
writes the file with the name of the last part of the case's path; `probetas.AUXILIARES` gives path → script. They are
not in `PROBETAS`: they are not STL.

| Path in the case | Script | What it is |
|---|---|---|
| `reglas/incoherentes.json` | `reglas_incoherentes` | Default rules with hueco_min_imprimible 0.5 > hueco_min 0.4 |
| `reglas/hueco_min_relajado.json` | `reglas_hueco_min_relajado` | Default rules with hueco_min 0.35 (default, 0.4) |
| `aceptados/uno.json` | `aceptados_uno` | Slices `hueco_0_38` with `--proyecto` (Bambu Studio) and accepts, with a reason, the group of its gap |
| `proyectos/truncado.3mf` | `proyecto_truncado` | The first half of `--origen` (or of a minimal 3MF made here) |
| `pieza.step` | `pieza_step` | ISO 10303-21 header without geometry: not a solid (`solido_no_valido`) |
| `pieza.obj` | `pieza_obj` | A tetrahedron in Wavefront OBJ: neither STL nor STEP (`formato_no_admitido`) |
| `proyectos/dos_objetos.3mf` | `proyecto_dos_objetos` | Minimal 3MF (always the same bytes) with two `<item>` and two objects: it opens, but is not accepted |
| `aceptados/a_medias.json` | `aceptados_a_medias` | The first half of a well-formed accepted file with one entry |
| `proyectos/dos_filamentos.3mf` | `proyecto_dos_filamentos` | The neutral one with the filament loaded twice (`proyecto_neutro --filamentos 2`, Bambu Studio) |

Those of the cases proposed to window A are in `probetas.PROPUESTOS`, with the same contract and `"caso": null` in the
datasheet until their cases enter the table (then they move to `AUXILIARES`). The cases and their test against the
operation: `Propuestos` in `trabajadores/pruebas/se_imprime/test_contrato.py`.

| Path in the case | Script | What it is |
|---|---|---|
| `proyectos/escalado.3mf` | `proyecto_escalado` | Minimal 3MF (always the same bytes) with an object made of one component and its `<item>` at scale 2: it opens, but is not accepted |

All at once (those in `AUXILIARES` and those in `PROPUESTOS`), with the paths of the table, and the neutral project in
`proyecto.3mf`:

```
python probetas/ficheros_de_casos.py --salida <base> [--appimage RUTA]
```

It is the only route: the case runner and the tests in `trabajadores/pruebas/se_imprime` use it (each case's base = this
+ `python probetas/<probeta>.py --salida <base>`). It prints `{"base", "ficheros": {ruta relativa: sha256},
"no_generados": {ruta relativa: motivo}, "bambu_studio", "perfiles"}`. Without Bambu Studio (neither `--appimage` nor
`BAMBU_APPIMAGE`) it does not make `proyecto.3mf`, `aceptados/uno.json` or `proyectos/dos_filamentos.3mf` (they come out
in `no_generados`; if they were already there, they are not touched) and exits with 0; a `BAMBU_APPIMAGE` that is not an
executable, or any other error, gives a message on stderr, code 2
and the base as it was (everything is done in a temporary folder inside the base and moved at the end). Each run redoes
everything: same bytes except `aceptados/uno.json`, which is sliced again with that run's `proyecto.3mf` (slicing is not
deterministic; the neutral one is, with the same Bambu Studio). `proyectos/truncado.3mf` always comes from the minimal
3MF, not from the neutral one: same bytes on every machine, so the case is the same job; cutting the neutral one also
gives `proyecto_invalido` (checked in `test_bambu_real`).

## `encaja` test specimens (`ENCAJA`): the knee

One per case in `contratos/casos/encaja.json`. Each one leaves in the folder the assembly (`conjunto.json`), its STEPs
(`piezas/`, in each part's print coordinate system) and the servo's datasheet (`fichas/xl330-m288-t.json`, the repo's
bytes): what its case's request names (the base is `_rodilla.PETICION`; `dos-piezas-sanas`, `cabeza-sobre-un-componente`,
`agujero-de-paso-declarado`, `salida-del-servo-contra-sus-tornillos`, `cabeza-contra-la-pieza-donde-rosca` and
`solido-sin-pasar` change `solidos`/`fichas`). They do not need Bambu Studio. The STEPs carry OCCT's time and counters
fixed (`_solido.texto_step`): same bytes on every run.

`_rodilla.py` is the parametric knee: each dimension is a named field of `Rodilla` (thigh, tibia, screws), with the
assembly that mounts it (`conjunto(r)`) and the files (`ficheros(r, c, sin=, ficha=, cambiar=)`). The broken variants
change a field (`replace(SERIE, puente_y=(8, 12))`) or a value of the assembly. The default geometry is checked in
`pruebas/test_encaja.py`: box of each placed part (thigh x ∈ [−10, 10], y ∈ [−27.5; 9.5], z ∈ [−19.5; 6.0]; tibia
x ∈ [−9, 9], y ∈ [−9, 46], z ∈ [−25.5; 9.5]) and volume against the formula calculation (2 387.31 and 5 149.41 mm³).

**Change to the design of brief C3b** (30-11-2026, pending review by Ale). The design as it was
(`DISENO_DEL_ENCARGO` with `montaje_del_encargo()`), run with `encaja`: `choque_montado`, the tibia with the heads of
frente_1 and frente_2 (0.017 mm³ each: the Ø18 front disc reaches r = 9 and the assumed Ø4 head starts at
r = 10.97 − 2 = 8.97, from z = 6.0 to 7.6, inside the arm, z ≥ 6.5); on rotating, a clash at ±5° (1.58 mm³: the 12 mm
bar is tangent to those heads at 0°) and free only at 0°; and the `tibia_al_servo` step clashes with them at 0.5 mm.
With the heads in place the tibia cannot go in along −Y: the disc passes through x = ±8.5 at least and the heads occupy
x = 6 to 10. Minimal change, in `SERIE`: Ø17 front disc (`disco_delantero_d`), annular recess under the front arm from
r = 8.5 to 13.5 up to z = 8.1 (`rebaje_r`, `rebaje_z1`: the heads rotate inside with 0.47 mm of radial clearance and 0.5
above) and the thigh screws after the tibia (`montaje()`). Checked that each part is needed: with the recess and the new
order but the Ø18 disc, the thigh screws clash with the tibia at 1.5 mm when taken out; with disc and recess but the
brief's order, `tibia_al_servo` clashes with frente_1 at 1 mm. With all three:
`encaja_con_a_mirar` (only the unmeasured datasheet), free from −90° to 90°, clearance 0.5 mm, five free steps. Since
`encaja` 0.2.0 (C3-A) it also gives two `paso_justo`: the tibia goes in at 0 mm from the plate and the thigh screws come
down at 0 mm from the front bar; the sweep goes 1.2° by 1.2° (151 angles: tip arc ≤ 1 mm) and
`rodilla-choca-al-girar` clashes at 58.8° (free up to 57.6°).

**Reviewed by the main session on 30-11-2026** [C]: the six combinations of disc, recess and order run again through
`encaja` give the above (and with the Ø17 disc without the recess, `choque_al_girar` at 5°). The three changes stand as
the specimen's geometry. **This knee is not a finished design**; what is left, for the block that designs it (C9):
- With the thigh screws after the tibia, the heads of frente_1 and frente_2 (x from 6 to 10) come down tangent to the
  x = ±6 edge of the front bar: 0 mm of clearance, and only at 0° (at any other angle the bar steps on one of the two).
  Up to `encaja` 0.1.0 the step came out free with nothing else; since 0.2.0 it is left to review (`paso_justo`, 0 mm).
  With `barra_ancho_delantera=11` the clearance of that step goes up to 0.466 mm (the recess) and the warning disappears.
- The recess leaves the front arm at 1.4 mm of its 3 right at the root, where the servo's torque passes. Not checked
  whether it withstands it (`aguanta`, C6).
- `se_imprime` gives «falla» on the tibia: a 0.443 mm wall in the wedge where the recess arc cuts the bar's edge
  (y ≈ 12, x ≈ ±5.5). On the thigh it gives a «sobra» (excess) of width 0 in layer 13, not investigated.
- `conjunto_rodilla_cabeza_en_el_aire.py` (case `rodilla-cabeza-en-el-aire`, C3-A): `plato_1` is an M2x8 with its head
  2 mm above the front arm; counted from there it goes in the 3 mm that fit, but does not hold:
  `tornillo_no_sujeta` («la cabeza queda a 2 mm de ella: no apoya», the head is 2 mm from it: it does not rest).
- `conjunto_cabeza_sobre_componente.py` (case `cabeza-sobre-un-componente`, since `encaja` 0.5.1) is not a knee: an
  invented 44 × 24 × 1.6 mm controller board with a synthetic datasheet, all «medido», screwed onto a printed base by two
  M2x6 whose heads rest on it. «a mirar» with two `agujero_sin_comprobar` and nothing else: the datasheet does not declare
  its holes. `conjunto_agujero_declarado.py` (case `agujero-de-paso-declarado`) is the same board with both holes declared
  (a fixing with a `paso` thread, Ø2.4, «medido»): «pasa», with nothing to review.
- `conjunto_servo_por_las_orejas.py` (case `salida-del-servo-contra-sus-tornillos`, since `encaja` 0.5.1): an invented servo
  screwed by its two ears, whose datasheet draws a bar on its output at the height of the screw heads. `choque_al_girar`
  between 69° and 71.3°; by hand, the bar's side (2 mm from the axis) reaches the Ø4 head at x = 12 when 12·cos θ = 4,
  θ = 70.5°.
- `conjunto_cabeza_contra_el_reborde.py` (case `cabeza-contra-la-pieza-donde-rosca`, since `encaja` 0.5.2): an invented tray
  with a lid screwed inside it by two M2x6 that thread into the plastic. The tray's rim is 1.8 mm from the axis of `t1`,
  0.2 mm inside its Ø4 head: `choque_montado`, 0.3758 mm³. By hand, the segment of the disc beyond 1.8 mm,
  4·acos(0.9) − 1.8·√(4 − 1.8²) = 0.2349 mm², times 1.6 of height. Until 0.5.1 it gave «encaja».
- `contratos/ejemplos/conjunto_rodilla.json` is the minimal knee of the operation's tests
  (`trabajadores/pruebas/encaja/_comun.py`), not this one.

**Since `encaja` 0.3.0 (brief D1)** the XL330 datasheet carries the cable zones `cable_1` and `cable_2` (x ±6.1…±9.9,
y −14…−4, z −23.5…−19.5; the depth behind the body, assumed) and the default knee also gives two
`zona_supuesta_invadida`: the tibia's rear disc (Ø18, z = −25.5 to −22.5) goes 1 mm into each one,
∫(√(81 − x²) − 4) dx from 6.1 to √65 × 1 mm = 2.895 mm³ (measured the same). Its twelve screws, `hueco_mm` 0 (all flush).
Same verdict and code («a mirar», `encaja_con_a_mirar`).

- `conjunto_rodilla_zona_invadida.py` (case `rodilla-zona-invadida`): the default one with a test datasheet in which the
  two zones go as «fuente» (source; the repo's does not change): `zona_invadida`, «tibia ocupa la zona cable_1 de
  servo_rodilla (…): 2,895 mm³ montado».
- `conjunto_rodilla_horquilla.py` (case `rodilla-con-hueco`) comes from **another knee**, `_rodilla_horquilla.py`: the one
  an outside agent designed with TALOS on 1-12-2026, rebuilt with its parameters (named fields of `Horquilla`). A U-shaped
  thigh that hugs the end of the servo (3.5 mm plates at `aire_muslo` from its faces, screws frente_3/4 and trasera_3/4)
  and a fork tibia over the plate and the idler wheel (3.5 mm arms at `aire_tibia`, chamfer |x| − y ≤ 14.6). With its
  0.25 mm clearance: twelve `union_con_hueco` of 0.25 mm and the two cable zones invaded by the idler wheel's arm
  (z = −26.25 to −22.75: 0.75 mm inside; ∫(10.6 − x) dx from 6.1 to 9.9 = 9.88 mm² × 0.75 = 7.41 mm³ each); the thigh
  does not touch them (it ends at y = −16). `A_TOPE` (clearance 0, only in the tests): gap 0, two `paso_justo` against
  the face a screw later tightens and 9.88 mm³ per zone.

**Since `encaja` 0.4.1 (brief D5b)** each connection's gap is measured with distances between what it joins, trimmed by
the head's cylinder, ordered by the geometry: in the default knee, in the fork and in the two-servo leg the gaps come out
the same as with 0.4.0 (0; twelve of 0.25 mm in `rodilla-con-hueco`) and of the receipt only the text of
`umbrales.hueco_union_max_mm` changes (compared receipt by receipt on 1-12-2026). `encaja` of the default knee: 4.70 s
with 0.4.0 and 4.78 s with 0.4.1, on two cores, in the process.

**Since `encaja` 0.5.0 (brief F2b)** a part can arrive in STL. Three test specimens, with the mesh `medir` extracts from
each STEP (`_rodilla.en_stl`: 0.01 mm chord, 0.1 rad):

- `conjunto_dos_piezas_stl.py` (case `dos-piezas-en-stl`): the two plates of `dos-piezas-sanas` in STL. «pasa», as in
  STEP; of `datos` only the Ø of the four holes changes, 2.399254 instead of 2.4 (the circle fitted to the vertices and
  to the midpoints of the polygon's edges: the chord shrinks it).
- `conjunto_rodilla_muslo_stl.py` (case `rodilla-muslo-en-stl`): the default knee with the thigh in STL and the tibia in
  STEP. «a mirar» with the same five «to review» items as in STEP; what changes is the Ø of the thigh's four holes
  (2.399254) and the first assembly step: clearance 0.499844 instead of 0.5 (0.16 µm less, within the tessellation's
  0.01 mm sag; at which point of the mesh, not checked) and the position of the minimum, 0.5 mm instead of 26.5 (the
  clearance is almost the same along the step and the minimum falls elsewhere).
- `conjunto_rodilla_stl_abierto.py` (case `stl-abierto`): the same with the thigh without its last triangle (header
  counter one less): `solido_ilegible` with the open edges and where.

Compared with `~/.config/talos/encargos/f2b-guiones/comparar_stl_step.py` on 2-12-2026 (outside the repo).

## `simula` test specimens (`SIMULA`): the knee with its measurements

One per case in `contratos/casos/simula.json` (`rodilla-justa` and `rodilla-a-menos-tension` share
`simula_rodilla_justa`), with what is common in `_simula.py`. Each one leaves what its case's request names (the base,
`_simula.PETICION`): the assembly, the STEPs of `_rodilla.py`, the datasheet and the measurements
`medidas/muslo.medir.json` and `medidas/tibia.medir.json`, which are receipts of the real `medir` operation on those same
STEPs, validated against its contract and completed as the core publishes them (with `entradas`: that way they match
their part by fingerprint).

- The mass comes from slicing (D-047). The four in `SIMULA_LAMINAN` (`simula_rodilla`, `simula_rodilla_todo_medido`,
  `simula_rodilla_brazo_largo`, `simula_rodilla_justa`) slice thigh and tibia with Bambu Studio and the neutral project
  (one for both) and then `medir(STEP, impresion)`; without Bambu Studio they leave the rest and list the two prints and
  the two measurements in `no_generados`. The tests in `trabajadores/pruebas/simula/` then complete them with the
  synthetic slicing
  (thigh 2.41 g, tibia 4.64 g; `_simula.sin_bambu`).
- The others carry `medir` measurements without slicing (`medido_sin_masa`): `pieza_sin_masa` tests it and the other
  rejections stop before looking at them. `simula_rodilla_medida_ajena` measures another tibia (ankle at 40 mm).
- Loads: the 100 g foot at 42 mm (default); `brazo_largo`, 500 g at 120 mm (g·0.5·0.12 = 0.59 N·m > 0.52); `justa`,
  1100 g at 42 mm (about 0.46 N·m: between the XL330's 0.42 and 0.52 N·m at 3.7 and 5 V).
- `simula_rodilla_todo_medido` uses `_simula.ficha_toda_medida()`: the XL330 datasheet with each value as «medido»
  (measured) and the note «SINTÉTICO de prueba… no se ha medido» (synthetic, for testing… not measured), plus a declared
  centre of mass, and the mass of each screw (0.3 g). It is not a real measurement: it checks that with everything
  measured simula can give «pasa».
- The C0 test specimens in the table (`conjunto_rodilla*.py`, `conjunto_dos_piezas.py`) were the `encaja` ones; the
  `simula` ones are called `simula_*.py`.
- `simula_pata_cadena` (case `pata-en-cadena`, C4-A): it is not the knee. Two joints in series (X axes, g −Z) with the
  knee bent to zero and loads of 20, 10, 20 and 50 g; the hip asks for more with the knee straight (≈ 0.0706 N·m) and
  its test servo gives 0.12 N·m → `sostiene_justo`. Its three bars carry the SYNTHETIC slicing (1 g/cm³) and its
  datasheet is synthetic (said in each note): the case tests the search for the worst posture, not a slicing, and runs
  without Bambu Studio. Its request names its own files (`piezas/pata_*.step`, `fichas/servo_prueba.json`).

- Those that take the mass from a slicing (real or synthetic) also leave the `se_imprime` receipt each measurement was
  made with (`recibos/*.se_imprime.json`): to publish the measurement through the core, its own is needed (D-143,
  D-144).

## `aguanta` test specimens (`AGUANTA`): the knee with prints, measurements and loads

One per case in `contratos/casos/aguanta.json` (except `rodilla-pieza-sin-impresion` and `solido-sin-pasar`, which use
`aguanta_rodilla_sintetica`); what is common in `_aguanta.py`. Each one leaves the assembly, its STEPs, the XL330
datasheet, the `se_imprime` (`recibos/`) and `medir` (`medidas/`) receipts of thigh and tibia, and the loads file and
the receipt (`recibos/simula.json`) of `simula`
(`cargas.json`) run in the process on those same files. The base request is `_aguanta.PETICION`.

- **The default knee does not withstand it** (`aguanta_rodilla_de_serie`, case `rodilla-de-serie`): with the locking
  torque (0.52 N·m) the tibia's front arm, standing (the layers across the bar: allowable 4.875 MPa) and with 1.4 mm in
  the annular recess, reaches ~15.5 MPa (0.52 N·m over 12 × 1.4 mm: coefficient 0.31 with the synthetic prints; with
  Bambu Studio's, not repeated since C6-A2). Also frente_1 and
  frente_2 are 2 mm from the edge of the thigh and 2.47 mm from the plate's step (< 1.5·d = 3 mm), and the plate's holes
  2.5 mm from the edge of the Ø17 disc.
- **The sound knee** (`_aguanta.SANA` and `conjunto_sano`): without frente_1 or frente_2 (because of the XL330's
  geometry, with the plate's step they cannot be 3 mm from any edge), a 22 mm wide thigh, without the recess, Ø18 discs;
  the tibia is printed lying down (`TUMBADA`: its layers parallel to the arms) and solid (100 % infill). The bridge
  between the two arms
  is 6 mm (4 in the default one): with 4, the locking torque breaks it between layers (0.80; it is
  `aguanta_rodilla_puente_fino`), and up to `aguanta` 0.4.0 nobody looked at it. It gives «a mirar» with
  coefficient 1.15 (synthetic; 1.33 up to `aguanta` 0.3.0, without counting the corner of the arm with the disc; the
  joint's torque goes whole through the output arm: C6-A2). It has not been run through `encaja` in the table (without
  the recess and without the two upper screws, the heads that required it are no longer there).
- Prints: `sintetico` (a `se_imprime` receipt with the fake slicer and the `impresion` block completed with the settings
  of the real Bambu Studio receipt, `AJUSTES`; its `origen` says so) or `laminado` (real Bambu Studio; the tibia with
  `sparse_infill_density` = 100 %). Only `aguanta_rodilla_sana` slices (`AGUANTA_LAMINAN`): without Bambu Studio it
  leaves assembly, STEPs and datasheet and lists the rest in `no_generados`; the tests in trabajadores/ complete the
  folder with `_aguanta.sin_bambu`.

- **Since `aguanta` 0.2.1 (brief D5b)**: the thigh of the default knee (and of the sound one) has a single load point and
  the locking torque passes through it on its way to the servo (the base): it no longer «only carries its weight», it is
  `pieza_sin_sujecion` with 0.478 N·m in `bloqueo_rodilla` (before, 0.000147 N·m of holding). The message also says
  «secciones calculadas en 1 de 2 piezas; sin calcular: muslo» (sections calculated in 1 of 2 parts; not calculated:
  thigh) and `datos.secciones_por_pieza` the reason. Verdict, code and coefficients of the connections and of the tibia,
  the same (compared receipt by receipt on 1-12-2026).

| Specimen | What changes | Case |
|---|---|---|
| `aguanta_rodilla_sana` | the sound one, really sliced | `rodilla-sana` |
| `aguanta_rodilla_sintetica` | the sound one, synthetic prints | `rodilla-sana-sintetica` |
| `aguanta_rodilla_de_serie` | the default one from `_rodilla.py`, synthetic | `rodilla-de-serie` |
| `aguanta_rodilla_pared_fina` | the sound one with the recess: 1.4 mm wall | `rodilla-pared-fina` |
| `aguanta_rodilla_capas_en_contra` | the sound one with the tibia standing (default placement) | `rodilla-capas-en-contra` |
| `aguanta_rodilla_tornillo_al_borde` | 19 mm thigh: frente_3 and frente_4 1.5 mm from the edge | `rodilla-tornillo-al-borde` |
| `aguanta_rodilla_material_raro` | the tibia in «ABS» (synthetic receipt) | `rodilla-material-desconocido` |
| `aguanta_rodilla_cargas_ajenas` | loads and `simula` receipt of the same knee with the 200 g foot | `rodilla-cargas-ajenas` |
| `aguanta_rodilla_cargas_rotas` | loads cut in half | `cargas-rotas` |
| `aguanta_rodilla_cargas_movidas` | a `punto_mm` moved 0.01 mm | `cargas-que-no-cuadran` |
| `aguanta_rodilla_cargas_retocadas` | the default one with forces, moments and locking torque × 0.2 (D-065) | `cargas-retocadas` |
| `aguanta_rodilla_materiales_rotos` | and `materiales/rotos.json`, with a value without a source | `materiales-sin-fuente` |
| `aguanta_rodilla_materiales_propios` | the layers-against one and `materiales/propios.json`, with ten times the datasheet's strength | `materiales-de-quien-pide` |
| `aguanta_brazos_estrechos` | the sound one with the tibia's arms at 10.6 mm: by finite elements, 0.97 | `brazos-estrechos` |
| `aguanta_lengueta` | the tibia is an 18 × 2 mm tongue with a hub and 1 kg: by finite elements, 0.20 | `lengueta-entre-tornillos` |
| `aguanta_placa_con_agujero` | a 20 × 3 mm plate with a Ø8 hole pulled with 9 kg (textbook case) | `placa-con-agujero` |
| `aguanta_hueco_torcido` | a gap between two 4 mm sides: by finite elements, 0.61 | `hueco-de-lados-torcidos` |
| `aguanta_rodilla_puente_fino` | the sound one with the default one's 4 mm bridge: the locking torque bends it across the layers | `rodilla-puente-fino` |
| `aguanta_brazo_de_lado` | a bar with an arm to one side and 1 kg on it: by finite elements, 0.30 | `brazo-de-lado` |
| `aguanta_ranura_atravesada` | a 26 mm plate with a 13 × 5 slot across it and 8.9 kg: by finite elements, 0.61 | `ranura-atravesada` |

The four in the middle are from brief C12 and the last three, from C13: parts where a hole, a corner, a gap or an arm
governs. Their shapes are in `_aguanta_formas.py`, with others only the tests in trabajadores/ use.

## The leg with two servos in the thigh (`_pata_dos_servos.py`, brief D2): `conjunto_`, `simula_` and `aguanta_pata_dos_servos`

It is not the knee. Hip (the base) —`cadera_cabeceo`, `servo_cadera` with **`actuador_cuerpo_en: hijo`** (the output
screwed to the hip, the body to the thigh)→ thigh (plate under the bodies of the two servos, parallel axes along +Y and
42 mm apart) —`rodilla`, `servo_rodilla` with the body in the parent→ tibia with the «pie» (foot) load of 100 g at 42 mm
from the knee. Gravity −Z; with the joints at zero the leg is straight and horizontal towards +X and every centre of
mass falls at z = 0: the hip asks for g·Σ m·x of what hangs and the knee g·Σ m·(x − 42) (the load alone at the hip,
0.1 × 9.80665 × 0.084 = 0.08238 N·m). CadQuery boxes with Ø2.4 holes and eight declared M2x6 of 0.3 g; the servo is
SYNTHETIC (`fichas/servo_pata.json`, all «medido» with the note that says so: body 20 × 10 × 10 asymmetric in x so that
it can be seen rotating, Ø8 disc, 10 g, 0.5 N·m); the prints, synthetic (`_aguanta.impresion_sintetica`) and the
measurements, real `medir` with them. Nothing slices: it runs without Bambu Studio. Case `pata-dos-servos` in the three
tables: `encaja` «pasa» (no clashes from −90° to 90° in both joints), `simula` «sostiene» (hip 0.0886 N·m, 5.64×)
and `aguanta` `seccion_no_aguanta` (the tibia between its two screws, which take the knee's locking torque with 83 N
each: 0.116, calculated since 0.4.0; the torque also reaches, by D-062, the hip's 2.5 mm plate: bearing 0.266).
`_rodilla.desde_la_tibia` describes the knee standing (base the tibia, servo body in the
child) for the invariance tests.
Since `aguanta` 0.2.1 (brief D5b), the hip (the base, a single load point) says it is the base and the torque that
passes through its section (0.547 N·m in `bloqueo_rodilla`; before it said 0.089 N·m, the holding one), and the message,
«secciones calculadas en 2 de 3 piezas; sin calcular: cadera». Same verdict, code and coefficient (0.266).

## Neutral project

`proyecto_neutro.py` makes a Bambu Studio 3MF project with the AppImage's default profiles (brought from the experiment
`experimentos/proyecto-neutro/`, same command and same JSON). Standard library only. The AppImage's path arrives through
`--appimage` or `BAMBU_APPIMAGE`; Bambu Studio is launched with HOME, XDG_*, TMPDIR and `--datadir` in the working folder
and without DISPLAY. From Python: `proyecto_neutro.generar(appimage, salida, **opciones) -> dict`.
`--filamentos N` (default 1) loads the filament N times: a project of N identical filaments.
When it finishes, the working folder is deleted: first the AppImage's process group is given up to 3 s to exit (its FUSE
process unmounts the image, mounted at `trabajo/tmp/.mount_*`), whatever remains under the folder is unmounted
(`/proc/self/mountinfo`, `fusermount -u -z`) and the deletion is retried for up to 5 s; if something still remains, it
says so on stderr. Before (30-11-2026) the whole group was killed as soon as the main process exited and the mount was
left hanging («Transport endpoint is not connected»): the test failed 7 out of 10 times on two cores; with this, 20 out
of 20.

## Tests

`trabajadores/probar.sh` (see `trabajadores/README.md`).
