# What TALOS does

TALOS is a tool for **an AI agent (and a person) to design parts for manufacturing and _prove_ that they print, fit
and hold**. The agent writes the part; TALOS checks it. Every check returns a **receipt** (a verdict, a code, what was
measured and what was *not* covered) instead of a sentence. The job is done when the receipts say so, on the same
files.

> TALOS does not design. It **checks**. The design comes from the agent or the person; the proof comes from TALOS.

Where we are going is from a sketch to a robot that walks, with a receipt for every step. Today TALOS checks parts and
assemblies, exports the robot for simulators and plans how to machine its parts; the rest is not built yet (see the
[roadmap](../ROADMAP.md) and [what is not built or tested yet](status.md)).

## The checks

Five checks, each one a command you can call from the terminal or over MCP. Each returns a `talos-receipt/1` receipt
with one of five verdicts: **pass**, **to check**, **fail**, **couldn't evaluate** or **rejected**.

| Check | Question it answers | How |
|---|---|---|
| `prints` | *Does it print as it is?* | Slices the part with your slicer project (Bambu Studio) and inspects the G-code in detail: walls, gaps, fine features, line widths |
| `measure` | *How heavy is it, and where is its centre of mass?* | Volume, bounding box, centre of mass and inertia from a STEP or a closed STL; printed mass from the `prints` receipt |
| `fits` | *Does the assembly fit together?* | Collisions when assembled and while joints rotate, named clearances, every screw through its holes with a length that fits, and the assembly sequence walked step by step |
| `simulate` | *Can the motors hold it up?* | Builds the MJCF model with the measured masses, loads it in MuJoCo and finds each joint's worst pose with `mj_inverse` to check that its actuator holds it |
| `holds` | *Is it strong enough?* | With the loads from `simulate`: each joint by formula (shear, tension, bearing, edge, pull-out) and each printed part as a beam, with stress concentration near holes and corners and the material derated for print layers |

Around those checks:

- **Receipts you can trust.** Receipts are JSON, validated against the schemas in [`contracts/`](../contracts/). Before a
  receipt is used as input to another check, the core verifies it is the one that was actually produced.
- **Desktop app.** Opens a project and shows the assembly in 3D (printed parts in place, bought components with the
  shape from their datasheet, screws, exploded view and section), every receipt together with what it does **not**
  cover, and simulations (stress fields painted on the part, always marked *demo* and never counted as proof; making
  them needs [gmsh](https://gmsh.info), which the packages do not include).
  Packaged as **AppImage** and **`.deb`**.
- **Electronics.** *Electronics*, in the left column: the boards, motors, battery and wires of a robot, seen through its parts
  in 3D, and the same design as a schematic with the pins of each board and chip. Choose a board, a pin or a wire in one view
  and it lights up in the others, with where each of its figures comes from: a document of its maker, or *assumed*. It opens
  an example, a biped with ten FOC motors, and the designs that an agent leaves in the `electronics` folder of your project
  ([format](../contracts/electronics/README.md)),
  with a library of 17 parts or your own. **TALOS only draws the design: it does not say whether it is right or dangerous, and
  the page says so on top.** Before you connect a battery, test the wiring with a multimeter and have someone who knows
  electronics look at it.
- **CNC machining plans.** *Machining*, in the left column: choose a part of your robot, one of a library of 14, or your own
  STEP or DXF; say the material, your machine and your tools, and TALOS works out the whole job: how to hold the part, each
  step with its tool, speeds and the source of every figure, where to set the zero, the tool changes, the G-code (grbl,
  grblHAL, FluidNC or LinuxCNC), a simulation of the material and a process sheet in PDF. It is a **help to start from, not a
  proof**: if the simulation finds a fault, or the plan warns of a danger, there is no G-code. Nothing it writes has been cut
  on a real machine yet.
- **Export for simulators.** *Export*, in the title bar, or `talos export`: the assembly as a robot, with the shapes of its
  parts, joints, masses and motors, as USD with physics for NVIDIA Isaac Sim and Isaac Lab and for Newton, or as MJCF for
  MuJoCo. To train it, [the exporter by hand](../workers/README.md#export-talos_trabajadoresexportar) also leaves its base free and
  writes `trainable.json` with what **you** declare (trunk, feet, pose…): TALOS never guesses it. It is a demo, not a
  check, and TALOS does not open the simulator or train anything. USD needs `usd-core`, which the packages do not include.
- **Agents in the app.** Add an account in *Settings → Accounts* (a provider key, or a model on this computer through
  Ollama or LM Studio), type a task, attach photos with a note on each, and an agent works on the project. The app runs
  **its own agent engine** (no Claude Code needed): terminal commands run in a sandbox (bubblewrap: no network and, from
  your home folder, only a copy of the project and TALOS's own files), every write and every command is asked for on a
  card with the full command visible (you can choose to remember your yes for that tool until the session ends), and the
  app shows what the agent has spent when it knows the model's price. The sandbox lowers the risk, it does not remove
  it: see [what it covers and what it does not](../SECURITY.md#what-the-sandbox-covers-and-what-it-does-not). At most two
  agents per project at a time.
- **Bring your own agent (MCP).** Prefer Claude Code, Claude Desktop, Codex, Grok Build or Hermes? *Settings → Use TALOS
  from your agent* gives you the config block for each one; parts and receipts still show up in the app. Guide:
  [`docs/trae-tu-agente.md`](trae-tu-agente.md).
- **Agent skill.** [`skill/`](../skill/) teaches an agent the workflow in five stages (brief → shape → parts →
  assembly → report) and how to read a receipt.
- **Component datasheets.** [`datasheets/`](../datasheets/) holds bought components as data (today: the ROBOTIS XL330-M288-T
  servo).
