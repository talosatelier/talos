// What the 3D does not draw as the data say it, or does not draw at all. The page says each one by its name: something that is missing from a
// drawing without a word is taken for how the robot is.

export interface Remark {
  /**
   * `failed`: it could not be drawn, and the rest is. `untraced`: the wire has no path yet, or all its points are the same. `untwisted`: the
   * cable asks for too many points for its turns, or its wires do not go from the same place to the same place. `thinned`: the wire has more points than are drawn. `unshaped`: nobody has said what shape
   * the connector is. `unkeyed`: the part does not say which pole of the connector is the ground, and it is drawn without the corners that tell it.
   * `unpaired`: it says it, but its ways are not two in a row, and only of those is it known here how they are told.
   */
  why: 'failed' | 'untraced' | 'untwisted' | 'thinned' | 'unshaped' | 'unkeyed' | 'unpaired'
  /** `connector`: its `id` is `component:connector`. */
  kind: 'component' | 'connector' | 'wire' | 'cable' | 'body'
  id: string
}
