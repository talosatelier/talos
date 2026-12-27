// The shapes of «Electronics» (contracts/electronics): what the program `python -m talos_trabajadores.electronics` leaves and the page
// draws. Millimetres, volts, amperes, ohms, degrees Celsius. Frames: that of the assembly for a design (Z up), that of its own board for a
// part (origin at the centre of the board, on its top face, X to the right and Z out of the component side).

export type Text = { en: string; es: string }
export type Vec2 = [number, number]
export type Vec3 = [number, number, number]

/** What a line does. It decides its colour, the same in the four views (`FUNCTION_COLOURS`). */
export type Function =
  | 'power' | 'ground' | 'gpio' | 'analog' | 'pwm' | 'i2c' | 'spi' | 'uart' | 'usb' | 'can' | 'rs485' | 'servo' | 'phase' | 'control'

/** Where a figure comes from, with the words of `contracts/datasheet.schema.json`. */
export type Origin = 'source' | 'measured' | 'assumed' | 'not_published' | 'not_read'
/** A document. `kind`: of the maker of the part, or of anybody else, such as a shop. */
export interface Source { id: string; title: string; url: string; read: string; revision?: string; kind?: 'maker' | 'other' }
/**
 * A figure and its origin. `value` is null if it is not known; `source` is the id of one of the `sources` of its part, and `at`, where in it.
 * `condition`: what has to be so for it to hold, or what it leaves out. It is always shown beside it.
 */
export interface Figure { value: number | null; origin: Origin; source?: string; at?: string; note?: string; condition?: Text }

/** What a part lets through without stopping with `temp_c` around it. Without a `source`, it is assumed. */
export interface AtTemperature { temp_c: number; value: number; source?: string; at?: string }

/** How a pin behaves, for the electrical rules. */
export type PinType = 'in' | 'out' | 'bidir' | 'open_drain' | 'passive' | 'power_in' | 'power_out' | 'not_connected'

export interface Pin {
  /** `J2.1` (connector and way), or `U1.PA15` for the pin of a chip on the board. */
  id: string
  /** As it is written on the board or in its datasheet. */
  name: string
  function: Function
  type: PinType
  /** What else it can be: `TIM1_CH1`, `ADC1_IN3`… */
  alternates: string[]
  /** Its high level if it gives a signal, or the voltage it gives if it is `power_out`. */
  level_v: number | null
  /** The most that may be put on it in use. Without `abs_max_v` it is not known whether it is that, or what it takes without harm. */
  max_v: number | null
  /** The most it takes without harm: over it, it breaks. */
  abs_max_v?: number | null
  /** The most current it gives or takes without stopping. */
  max_a: number | null
  /** The most it gives or takes for a moment: no rule takes it for a current that goes on. */
  peak_a?: number | null
  /** The part of a bus it is: `tx`, `rx`, `sda`, `scl`, `sck`, `mosi`, `miso`, `cs`, `canh`, `canl`, `dp`, `dm`, `data`. */
  role: string | null
  /** The board does not work without it. */
  needed: boolean
  /** Where the pin comes from: its name, its line, and each figure that is not in `figures_from`. */
  origin: Origin
  source?: string
  at?: string
  /** What has to be known to use it, and is not one of its figures. */
  condition?: Text
  figures_from?: Partial<Record<PinFigure, Omit<Figure, 'value'>>>
}
/** What of a pin may have a document of its own. */
export type PinFigure = 'level_v' | 'max_v' | 'abs_max_v' | 'max_a' | 'peak_a' | 'alternates'

/** A chip or a part soldered on a board: what is drawn on it, and where the heat comes out. */
export interface Placed {
  ref: string
  /** One of `PACKAGES` (three/packages.ts); an unknown one is drawn as a block of `size_mm`. */
  package: string
  value: string
  at: Vec2
  rotation: number
  side: 'top' | 'bottom'
  /** Length, width and height. */
  size_mm: Vec3
}

export interface Connector {
  id: string
  /** `JST-GH`, `JST-PH`, `JST-EH`, `JST-SH`, `XT30`, `XT60`, `header-2.54`, `pads`, `screw`, `usb-c`… */
  family: string
  ways: number
  /** With 2, the odd ways are in one row and the even ones in the other (contracts/electronics/README.md, «Frames and places»). */
  rows: 1 | 2
  at: Vec3
  /** Towards where the plug comes out, and where way 1 to the last go. */
  out: Vec3
  along: Vec3
  pitch_mm: number
  /** Only of `pads`: how wide the copper of each one is, on the two faces of the board, and the hole through it. Their shape is not said. */
  pad_mm?: number
  hole_mm?: number
}

/** A chip with its own pinout: what the schematic shows inside the board. */
export interface Device { id: string; name: string; kind: string; pins: Pin[] }
/**
 * A line inside the board, between its chips and its connectors. `one_way`: a diode, from the first pin to the others. `position`, of a switch or
 * an emergency stop: the one in which it is closed. Those that share it close together; `rest`, the one it has with nobody touching it and no voltage on its coil.
 */
export interface Link { id: string; function: Function; level_v: number | null; pins: string[]; one_way?: boolean; position?: string }

export type Shape =
  | { kind: 'box'; at: Vec3; size_mm: Vec3; radius_mm: number; colour: string; metal: boolean }
  | { kind: 'cylinder'; at: Vec3; axis: Vec3; d_mm: number; length_mm: number; colour: string; metal: boolean }

export interface Part {
  format: 'talos-electronic-part/1'
  id: string
  name: string
  maker: string
  kind: 'foc_driver' | 'mcu_board' | 'sbc' | 'imu' | 'encoder' | 'servo_bus' | 'motor' | 'regulator' | 'battery' | 'connector' | 'distribution' | 'fuse' | 'switch' | 'estop' | 'can_transceiver' | 'charger'
  summary: Text
  /** Where what it says comes from. */
  summary_from?: { source: string; at?: string }[]
  /** What has to be known to use it, and is not of one of its figures or pins. */
  conditions?: { text: Text; source?: string; at?: string }[]
  /** Who drew it and from what: no model of a manufacturer goes in without permission. */
  drawn: { by: string; from: string | null; licence: string | null; note: Text | null }
  /**
   * The file of its solid (`models/<id>.glb` of the program, in the frame of the part, millimetres), with its colours, when there is one
   * that may be handed out. With it, `placed` and `shapes` are not drawn: they are only where the chips and their heat are.
   */
  model: string | null
  /** Null if it is not a board: then `shapes`, or its `model`, is all there is. */
  board: { outline: Vec2[]; thickness_mm: number; colour: string; holes: { at: Vec2; d_mm: number }[]; placed: Placed[] } | null
  shapes: Shape[]
  connectors: Connector[]
  pins: Pin[]
  /** How the pinout is drawn. `verified`: the order of the pins is that of the real connector; if not, the page says so. */
  banks: { name: Text; left: string[]; right: string[]; verified: boolean }[]
  devices: Device[]
  links: Link[]
  /** Switches of its own that join two of its pins: in the settings of a component, `false` is open. */
  own_switches?: { id: string; pins: string[] }[]
  /** What several pins give between them all; `raised`, with that setting. */
  shared_limits?: { id: string; name: Text; pins: string[]; max_a: Figure; raised?: { setting: string; max_a: Figure } }[]
  electrical: {
    supply_min_v: Figure; supply_max_v: Figure; supply_abs_max_v: Figure
    typical_a: Figure; max_a: Figure
    /** From the coldest to the hottest; `max_a` goes on being the rating. */
    max_a_at?: AtTemperature[]
    /** Of a regulator. */
    efficiency?: Figure
    linear?: boolean
    can_termination: 'fixed' | 'selectable' | 'none' | null
    /** Where that comes from, in the words of a figure. */
    can_termination_from?: Omit<Figure, 'value'>
    /** Of a battery: the most that may be put into it to charge it. */
    max_charge_a?: Figure
    /** Whether what gives this voltage cuts by itself when there is a short circuit in its wires. Without it, nobody knows. */
    cuts_itself?: boolean
    cuts_itself_from?: Omit<Figure, 'value'>
    i2c: { default_address: number; addresses: number[]; pullup_ohm: number | null } | null
  }
  sources: Source[]
}

export interface Component {
  id: string
  /** The id of its part. */
  part: string
  label: Text
  position_mm: Vec3
  /** Rows of the rotation: assembly = rotation · part + position. */
  rotation: [Vec3, Vec3, Vec3]
  /** The part of the assembly it goes with when a joint moves, or null. */
  body: string | null
  /** `can_id`, `servo_id`, `i2c_address`, `can_termination` (true if it is on), `baud`… Any other one is shown as it is. */
  settings: Record<string, number | boolean | string>
}

export interface Net {
  id: string
  name: string
  function: Function
  /** Between this line and ground; null if it is not known. */
  voltage_v: number | null
  /** `component:pin`. */
  pins: string[]
}

export interface Wire {
  id: string
  net: string
  /** `component:pin`. */
  from: string
  to: string
  /** The cable it goes in, or null if it goes alone. */
  cable: string | null
  awg: number | null
  /** Its insulation, `#rrggbb`: that of the function if null. */
  colour: string | null
  d_mm: number
  /** From one end to the other. */
  path_mm: Vec3[]
}

export interface Design {
  format: 'talos-electronics/1'
  id: string
  name: Text
  description: Text
  /** Nobody has built it: the page says so. */
  built: boolean
  /** The assembly of the project whose parts are seen through, or null. */
  assembly: string | null
  components: Component[]
  nets: Net[]
  cables: { id: string; name: Text; function: Function; twisted: boolean }[]
  wires: Wire[]
}

export type Level = 'error' | 'warning' | 'info'
export interface Finding {
  /** The rule, for example `no_common_ground` (contracts/electronics/README.md). */
  code: string
  level: Level
  text: Text
  /** What to light up. */
  at: Selection[]
}

export type Selection =
  | { kind: 'component'; id: string }
  /** `component:pin`, also of a chip: `knee_l:U1.PA15`. */
  | { kind: 'pin'; id: string }
  | { kind: 'net'; id: string }
  | { kind: 'wire'; id: string }

/** Something no rule looks at, the same of every design. `danger`: of what may burn, break or not stop, which harm, in one line. */
export interface Unseen extends Text {
  danger?: Text
}

/** What is worked out of a design. Nothing here is measured. */
export interface Check {
  format: 'talos-electronics-check/1'
  /** Goes up when what is found changes. 0: none has looked at the design. */
  rules: number
  findings: Finding[]
  /** The rules that ran, and what nobody has looked at. */
  checked: string[]
  not_checked: Unseen[]
  wires: Record<string, { length_mm: number; min_radius_mm: number | null; resistance_ohm: number | null }>
}

/** `design.json` of the preview folder: the design with everything it needs to be drawn. */
export interface Opened {
  format: 'talos-electronics-opened/1'
  design: Design
  parts: Record<string, Part>
  check: Check
  /** The mechanics of an example, one binary STL each, in the frame of the assembly. Of a design of the project, those of its assembly. */
  mechanics: { id: string; name: Text; file: string }[]
  /** The models of its parts that have one, as they are named in the preview folder: part id → file. */
  models: Record<string, string>
}

/** What the page keeps of it. `check`: null if what the rules say is not shown (rules.ts), so that nobody shows any of it by mistake. */
export type Shown = Omit<Opened, 'check'> & { check: Check | null }
