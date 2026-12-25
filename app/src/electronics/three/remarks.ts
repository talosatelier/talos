// What the 3D does not draw as the data say it, or does not draw at all. The page says each one by its name: something that is missing from a
// drawing without a word is taken for how the robot is.

export interface Remark {
  /**
   * `failed`: it could not be drawn, and the rest is. `untraced`: the wire has no path yet, or all its points are the same. `untwisted`: the
   * cable is too long, or too thin, for its turns. `thinned`: the wire has more points than are drawn. `unshaped`: nobody has said what shape
   * the connector is. `unkeyed`: the part does not say which pole of the connector is the ground, and it is drawn without the corners that tell it.
   */
  why: 'failed' | 'untraced' | 'untwisted' | 'thinned' | 'unshaped' | 'unkeyed'
  /** `connector`: its `id` is `component:connector`. */
  kind: 'component' | 'connector' | 'wire' | 'cable' | 'body'
  id: string
}
