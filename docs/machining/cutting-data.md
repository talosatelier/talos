# Cutting data: where every figure comes from

Data file: `workers/talos_trabajadores/machining/data/cutting_data.json` (`talos-cutting-data/1`).
Check: `cd workers && python3 -m unittest pruebas.machining.test_cutting_data`.

**All of it is indicative.** These are the starting values that tool, material and machine makers publish for their own tools, mostly
on rigid machines with good fluid. They are to be adjusted on the machine of the person who cuts. A figure without a source is not in
the file: it is `null` with a note.

Every source was opened on 2026-12-23, and those of the spindles, the reamers and `harvey_20020` (again) on 2026-12-24. The full list,
with link and page, is in `sources` inside the JSON; below, the ids are in `code`.

## How to read a row

| Field | Meaning |
|---|---|
| `use` | `slot`, `rough`, `finish`, `face`, or `general` when the source does not separate them |
| `machine_class` | `router` (10 000-24 000 rpm), `mill` (100-8 000 rpm), `any` |
| `prefer` | order among rows with the same `use` and `machine_class`: the lowest first; 9 means nothing is published |
| `vc_m_min`, `range` | `[lo, hi]` as published; `lo = hi` when the source gives one figure. A row may carry its own `vc_m_min` |
| `d_mm` | cutting diameter; `null` when the source does not tie the feed to a diameter. Nothing is interpolated in the file |
| `ap_xd`, `ae_xd` | depth and width of cut in diameters; `ap_mm`, `ae_mm` when the source gives millimetres; `null` when not published |
| `derived` | we computed the figure from others of the same source; the note says how |
| `nominal` (drilling) | figure of the chart; `range` is the +-25 % that the same chart allows |
| `high_performance` (drilling) | the source gives it for its high-performance drill: the engine does not use it for an ordinary one |

## Unit conversions

Inch sources are kept exact and rounded only at the end: `m/min = SFM x 0.3048`, `mm = in x 25.4`. Examples:

| Source | Published | In the file |
|---|---|---|
| `harvey_50010`, aluminium, slot, 1/4 in | 1000 SFM, .00330 in/tooth | 304.8 m/min, 0.08382 mm |
| `amana_oflute`, 1/8 in | 600-1000 SFM, .002-.004 in | 182.9-304.8 m/min, 0.0508-0.1016 mm |
| `dormer_mill`, S109, steel P2.1, 6 mm | 253 SFM, letter K, .0021 in | 77.1 m/min, 0.05334 mm |
| `harvey_20020`, brass drill, 1/8 in | 375 SFM, .00300 in/rev | 114.3 m/min, 0.0762 mm/rev |

Three sources needed arithmetic (`derived: true`):

- `c3d_shapeoko` gives rpm, feed and depth for a 1/4 in cutter, and `c3d_201` says it has 3 flutes: `Vc = pi x D x n / 1000`,
  `fz = F / (n x z)`. For 6061: 17 500 rpm, 30 in/min, .03 in deep gives 349 m/min, 0.0145 mm per tooth and 0.12 x D.
- `onsrud_mdf` gives chip load and recommends 18 000 rpm, no cutting speed: Vc is that of 18 000 rpm at each diameter.
- `amana_cfrp`: feed per tooth from its own feed and rpm (contradiction 7).

## Material groups

Dormer, ISCAR and Haas publish by group, not by alloy. The mapping is ours, by hardness and by the names each catalogue lists:

| Material | Hardness read | Dormer | VDI 3323 (ISCAR, Haas) |
|---|---|---|---|
| 6061-T6 | 95 HB (`protolabs_6061`) | N1.2, 60-100 HB | 22 |
| 7075-T6 | 150 HB (`protolabs_7075`) | N1.3, 100-150 HB | 22, whose reference is 100 HB |
| CuZn39Pb3 / 360 | - | N3.1 (names CuZn39Pb3) | 26 |
| S235 / 1018 | 126 HB (`quickparts_1018`) | P2.1, < 0.25 % C, < 180 HB | 1 |
| POM | - | N4.1, thermoplastics (POM is not named) | none |
| CFRP | - | N4.3, GFK and CFK | none |

## Coverage by material

| Material | Carbide milling | HSS milling | Drilling | Tapping | Chamfer / spot | kc1.1 |
|---|---|---|---|---|---|---|
| 6061, 7075 | 0.4-12.7 mm, single flute, ball nose, face mill | 6-12.7 mm | HSS and carbide, 0.4-12.7 mm | yes | yes / yes | yes |
| POM | 0.4-12.7 mm, single flute | 3-12 mm | yes | yes | yes / yes | not found |
| Brass | 0.4-12.7 mm, ball nose, face mill | 3-12.7 mm | yes | yes | yes / yes | yes |
| Mild steel | 2-16 mm; finishing 0.4-12.7 mm | 3-12.7 mm | yes, 1-12 mm | yes | yes / yes | yes |
| MDF | 1.6-12.7 mm, router only | none | not found | not found | wood rows / none | not found |
| CFRP | 0.4-12.7 mm | none | yes | yes, one row each | composites / HSS only | not found |

## Contradictions and what we take

1. **Aluminium, speed.** Haas 2-flute 100-317 m/min (a 10 000 rpm spindle), HM42 130-180, Harvey 305, Dormer 343-480, Helical 488-732,
   DATRON 138-691 depending on the diameter. They describe different machines more than different metal. For a small mill we take the
   Haas rows (`prefer` 0 and 1); on a router the spindle speed decides.
2. **Aluminium, feed on a router.** At 1/8 in Amana gives 0.05-0.10 mm per tooth, Harvey 0.042, Haas 0.036, Helical 0.023-0.030, and
   DATRON 0.05-0.12 at 3 mm. The Shapeoko chart works out at 0.0145 mm with a 1/4 in cutter and 0.12 x D deep, because the machine flexes. For
   a hobby router we take the Shapeoko row first: it is the only one published for that kind of machine.
3. **7075 against 6061.** Harvey, Helical and Amana give one row for both. DATRON lowers depth and width 10-20 % above 400 N/mm2, and
   Dormer lowers the speed by a third. We keep both, the DATRON rule in the note.
4. **Dormer against Dormer (HSS drills).** The 2024 catalogue gives 25-31 m/min for 6061-T6 and 17-21 for 7075-T6; an older chart puts
   both together at 30-38 (`dormer_old`). We take the newer and lower.
5. **HSS milling.** Productivity gives about two to four times the speed of Dormer: brass 91-122 against 29 m/min, steel 46-61 against 26,
   aluminium 183-244 against 61-91. We take Dormer first.
6. **Steel on a router.** The Shapeoko chart runs it at 349 m/min; Dormer publishes 77 for uncoated carbide and Haas 84-168 for coated.
   The chart shows it can be done; the tool makers say the edge will not last. The row stays, with that warning.
7. **CFRP, Amana chart.** Its "chip load per tooth" (.002-.008 in) does not match its own feed and rpm for a 10-flute tool: 18 in/min at
   12 200 rpm is .0015 in per revolution, .00015 per tooth. We use feed / (rpm x 10). It is a diamond cut router: the engine does not
   give those figures to an end mill, whose two or three edges would only rub with a tenth of the chip of the other charts.
8. **POM drilling.** Harvey 152-244 m/min, the maker of the stock 50-100, Dormer 30 for HSS. Dormer's carbide feed (letter Z) is several
   times the 0.1-0.3 mm/rev of the stock maker: marked as not to be used first.
9. **Specific cutting force.** ISCAR / Sandvik: aluminium 800 / 650, brass 700 / 550, steel 1350 / 1500 N/mm2. We take the higher of
   each pair, which is on the safe side for power and force; the other is in `kc_alternatives`.
   Against a drill that was measured, ours is on the safe side: see the section on spindles.
10. **Aluminium and fluid.** One Sandvik page says fluid should always be used in aluminium; another says to rough dry and use fluid to
    finish aluminium. We put fluid or mist first and discourage dry.
11. **Bearing housing.** SKF and JTEKT: H7 for a stationary outer ring. NSK, for miniature bearings: H6. We take H7 and give H6 as the
    tighter option. For light alloy NSK warns that heat loosens the fit.
12. **RC-2251 surfacing bit.** Amana's chart runs it at 18 000 rpm; a shop page (burnstools.com) says at most 16 000. Obey the tool.

13. **Small carbide drills in steel.** Dormer's carbide chart begins at 3 mm. Under it the engine takes `harvey_20020`, which has a row for
    low carbon steel (240 SFM, .00039 to .00656 in per turn). Its feeds are printed for 29-37 HRC: for soft steel they are on the low side.
14. **Ordinary and high-performance drills.** `harvey_ava0150` publishes 1.8 times the feed of `harvey_20020` in aluminium at the
    same diameter, for its high-performance drill. More feed is more torque. No tool of the catalogue is marked as such, so nobody gets it.

## What a spindle gives

A drill asks for torque; a power in watts says nothing until it is known at how many turns. `rules.spindles` keeps, for each spindle
with figures, what it gives without stopping and for a moment at several speeds. `cutting.gives(machine, rpm)` reads it.

| Spindle | Without stopping | For a moment | Whose figure |
|---|---|---|---|
| Tormach 1100MX | 1490 W from 2000 to 3900 rpm; **552 W at 10 000** | its chart above 1490 W | its maker, read by eye on the 208 V chart |
| Sherline 5410 | 0.154 N m: 45 W at 2800 rpm | **3 times**, for 5 minutes of every 20 | its maker, for the motor; the pulleys, our sum |
| LongMill, hand router | 360 W from 25 000 rpm; under it, 0.138 N m | not published: 2 times | **a sum of ours, not a figure of Makita** |
| 3018 | 60 W at 10 000 rpm, 0.057 N m | not published: 2 times | **supposed by us** |
| Any other | `spindle_w` at `rpm_max`, and the same torque under it | not published: 2 times | supposed, and said |

- **LongMill.** Makita publishes what its router takes from the wall (710 W) and "1-1/4 HP maximum", with no speed and no time; not what
  it gives. Kress publishes both for three routers of the same type (`kress_fm`): 530 W in and 270 out, 800 and 420, 1050 and 560, that
  is 51-53 %. Hence some 360 W. The rated speed is that of the Kress 800 FME, 25 000 rpm, which idles at the same 10 000-30 000. The
  maximum of Makita is not divided by those 360 W: they are not the same kind of figure.
- **Twice, where nobody publishes the moment, is a rule of ours** (`MOMENT`). What was read goes from 1.5 times (60 s, a frequency
  drive) to 3 (the Sherline); nobody says that a hand router holds 2.
- **Sherline.** The plan counts on the belt in the high-speed groove. Its maker says that the other one gives its full torque from 70 to
  1400 rpm, about twice as much: it is not counted, and the notice names it. The high-speed one gives it from 1200 to 2800
  rpm; under 1200 its maker gives no figure, and we count the same torque. Its page says 60 W for 10 oz in at 6100 rpm: they are 45.
- **A mill typed by hand** may have pulleys that give all its power at few turns: for a moment, up to its whole power is let
  through, and from 2 times what it
  gives there without stopping, the notice says that it takes a low gear.
- **Which power to write**: what the spindle gives at the tool. With the 932 W of the box of a hand router (1-1/4 HP) the sum would let
  through what it cannot turn, so every notice that asks for a power says which one it is.
- **A power that is not given** is 0, not 800 W: `spindle_unknown` says that nobody has checked it.

What is said (`over_power`): a **warning** above what the spindle gives without stopping, an **error** (a plan without files) above what
it gives for a moment. `SHAFT` (0.7) is not a level: it is what the engine aims at when it chooses a feed or a depth.

**What a drill does when there is not enough.** First it feeds less in each turn, down to the least that is published. It only turns
slower where the curve of its maker gives more torque there: the Tormach. With the same torque at any speed, turning slower lowers the
watts and what the spindle gives in the same ratio, and nothing is gained. A 6 mm drill in 6061 on the Tormach goes from 7960 to 6250
rpm, and from asking for 1.24 times what the spindle gives there to 0.68. It goes under the published speed from 4.6 mm in aluminium,
5.1 in brass and 6.3 in steel. If several rows are published, the one that asks for the smallest part of what the spindle gives there,
and not the one with fewest watts.

From this diameter on a carbide drill has a warning / an error (6 mm deep; between the published feeds):

| | 6061, 7075 | Brass | Mild steel |
|---|---|---|---|
| 3018 | 2.0 / 2.55 | 2.15 / 2.75 | 1.65 / 2.1 |
| LongMill | 2.75 / 3.5 | 2.95 / 3.9 | 2.25 / 2.9 |
| Sherline | 2.85 / 4.35 | 3.1 / 4.75 | 2.35 / 3.35 |
| AltMill (1500 W, supposed) | 4.8 / 6.25 | 5.35 / 6.95 | 3.85 / 4.95 |
| Tormach | 13 / 13 | none up to 13 | 10 / 10 |

**Is the sum right?** Against one paper that measured it (Al 7075-T6, 10 mm carbide drill, 140 degrees, 100 m/min,
https://zaguan.unizar.es/record/108428/files/texto_completo.pdf): 3.4 N m at 0.25 mm per turn; our sum gives 4.27, some 1.3 times as
much. From 0.15 to 0.25 mm per turn the measured torque grows 46.7 % and ours 46.8 %. One paper, one drill, one metal: thin drills,
brass and steel are not compared with anything.

## Values set by hand

Everything can be changed; what follows is what stops it. The levels are ours, the figures they start from are published.

| Value | Warning | Error |
|---|---|---|
| Depth, opening its way (`rough`, `cutout`, `bore`, `face`...) | over what is published for it | over **3 x D**: nobody publishes more, and that with half the feed |
| Depth, metals | what the spindle gives without stopping | what it gives for a moment |
| Feed, plunge, speed: the chip of each edge | over the most published, times 0.7-0.9 if the machine gives way | over **2 times** the most published (`BREAKS`) |
| The same, too thin | under the least published and under our own | never: it spoils the edge, it does not break anything |
| Speed | over or under what is published | never: the highest speed of each tool is not in any source we read |
| Width | over 70 % of the diameter | cannot pass 95 % |
| Peck | 0 in a hole that asks for one, or longer than 3 x D | never |

A finishing pass is let deeper: 3 x D is published for it. What is lowered (depth, width, plunge) only takes longer.

## Threads, clearance holes, fits, bearings

- Pitch, tap drill (cutting) and drill for forming taps: `dormer_thread`, pages of E000, E002 and E292. The cutting drill is nominal
  minus pitch, except M2.5, where the maker gives 2.05 mm.
- **Forming taps:** the same catalogue asks for an elongation of at least 10 %. 6061-T6 has 17 %, 7075-T6 has 3-9 %: forming is marked
  `recommended: false` for 7075.
- **Thread engagement:** a university chart (`ufl_tap`) uses 75 % for aluminium, brass and plastics and 50 % for steel. A tool maker's
  text on the subject (Kennametal, Regal) could not be opened.
- **Hand tapping:** grbl 1.1 lists no G33 or G84 (`grbl_commands`), so the spindle and Z are not synchronised: tap by hand or mill the
  thread. No source gives a size below which to tap by hand; the advice for M2 and M2.5 is our judgement and says so.
- **Reaming** (`materials.*.reaming`): `beck_reamers`, one speed and one feed for each range of diameters, for HSS-E and for carbide. The
  chart begins at "<5" and ">5": 5 mm takes the lower one. A plain HSS reamer takes the figures of HSS-E: not published apart. What is left
  for the reamer, in `rules.reaming_allowance_mm`; the chart does not say whether on the diameter or on each side, and we read it on the
  diameter. No row for MDF nor carbon: they are not reamed, nor is anything with a spindle that does not go down to that speed.
- Clearance holes: ISO 273 through its identical Indian Standard IS 1821, read on the scanned page.
- H7 up to 50 mm: ISO 286-2 through its identical IS 919-2, table 6, read on the scanned page; from 6 mm SKF table 18 agrees.
- Bearings: sizes from SKF and NSK. MR105 and MR128 are wider with shields (4 and 3.5 mm) than open (3 and 2.5 mm).

## Rules

| Rule | Source | Note |
|---|---|---|
| Pecking: first 3-5 x D, then 2-3 x D (non-ferrous, composites) | `harvey_20020`, `harvey_bsw0312` | Soft steel has no row: we use the one for 29-37 HRC |
| Overhang L/D 2 to 9: factors for speed, feed, width | `mitsubishi_overhang` | Table for steel and copper alloys, used for all as a caution |
| Chip thinning: `fz x D / (2 x sqrt(D x ae - ae^2))` for `ae < D/2` | `helical_guide` | Dormer's table agrees within 1 % |
| Depth: feed -25 % at 2 x D, -50 % at 3 x D | `onsrud_mdf`, `amana_oflute` | Router bits given at 1 x D |
| Stability: feed x 1 / 0.9 / 0.7 | `iscar_5088` | Calling a hobby router "poor" is our reading |
| Not enough rpm: scale the feed in the same ratio | `haas_hsam2`, `haas_htm` | |
| Ramp 3-5 degrees, helix 1.4 x D, stepover 60-70 %, 0.05-0.1 mm left to finish | `datron_hsc` | Aluminium |

## Fluid, dust and hazards

- **MDF:** no liquid, because its maker says to keep it away from moisture. Extraction always. HSE forbids cleaning with compressed air.
  Wood dust is a human carcinogen (NTP, IARC group 1, on the OSHA page) and combustible.
- **CFRP:** the dust conducts electricity (Zoltek, Fibre Glast): extraction and vacuum cleaning, no blowing. **No source we read forbids
  liquid**; one study found that dry drilling with extraction made about twice as many holes as with fluid. The file says
  `discouraged`, not `forbidden`.
- **POM:** fluid is seldom needed (DuPont). Above 230 degrees C it breaks down and gives off formaldehyde. Chips burn.
- **Brass, and fluid for drilling and tapping steel:** the only table found is a secondary copy that cites no source (`fluids_copy`,
  marked `quality: secondary`).

## Not found

- A power or a torque curve of a Makita router, of the spindle of an AltMill or of a 3018.
- The highest speed that each tool stands.
- A data sheet of the Sienci machines: their travel, speeds and feeds are the settings their maker ships in gSender. Nor one of a generic 3018.
- The starter tools are of no maker: their lengths, shank, holder and point angle are typical values, supposed. The app marks them.
- Sienci's own feeds and speeds: its site answers 403. In its place, the spindle speeds of the LongMill page in Easel. The OpenBuilds
  chart could not be opened either.
- Surfacing aluminium with a wide bit on a router.
- Drilling MDF; milling MDF below 8 000 rpm; tapping MDF.
- CFRP rows for the fibre content of a structural laminate (50 % or more): Harvey stops at 40 %.
- kc1.1 for POM, MDF and CFRP. The one CFRP paper opened contradicts itself, and the value depends on the fibre angle.
- Feed per tooth for thread milling, and a published finishing row for POM.
- An overhang table for aluminium or plastics.
- Hardness and density of S235 (1018 is used) and density of homopolymer POM (a copolymer is used).

## How it was checked

- **Downloads.** The 73 sources were requested again after writing the file. Six cannot be read by a program and were read again through a
  page reader: the Carbide 3D product page, OSHA and NIOSH (403) and the three Sandvik pages (they need a browser).
- **Milling, drilling and chamfer rows with one source and three diameters or more**, except those of the next point: compared by
  program with the text of the fresh copy, all the figures of the row in order. Seven did not match by program (four of the Haas
  chamfer sheet, three of the Amana CFRP chart, whose feed we compute) and were compared by eye: they agree.
- **Dormer** letters used for feeds: compared by program with the feed charts. **DATRON** full cut and partial cut ranges: recomputed
  from the two pages.
- **Images.** The Shapeoko chart, the Haas face mill sheet (`haas_hapn`), ISO 273 and the H7 table have no usable text: read by eye once,
  not compared by program.
- This found one wrong DATRON row (1.5 mm, partial cut), one missing DATRON row (10 mm) and one figure cut short (Harvey 921922,
  1/4 in). All three are corrected.
- **Random sample, 22 feed rows** drawn by program with a fixed seed and compared with the fresh original: `haas_htm` 12 mm; `haas_htpm`
  16 mm; `haas_2fl` 3/16 and 1/2 in; `harvey_50010` .015, .078 and .187 in for brass and .250 in three times for aluminium;
  `harvey_54415` .375 in; `harvey_58130` .031 and .187 in; `harvey_791593` .093 in; `harvey_baa1250` .093 in; `helical_param` 1/8 and
  3/8 in; `datron_hsc` 8 mm; `dormer_drill` 1, 8, 10 and 12 mm. All agree.
- **Spindles and reamers:** read by eye once on the page of the source, reamers also on its image. The Tormach curve is a chart: +-5 %.
- **Not checked:** nothing was cut. No figure has been tried on a machine. The choice of group for each material and the order in
  `prefer` are ours.
