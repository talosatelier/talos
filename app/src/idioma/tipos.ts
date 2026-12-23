// Los tipos de los diccionarios. Aparte de `idioma.ts` para que cada diccionario los use sin importarse en círculo.

/** Un texto que cambia con un número: `{n}` es el número (1 → `one`; 0, 2, 3… → `other`, por las reglas de cada idioma). */
export interface Plural {
  readonly one: string
  readonly other: string
}

export type Texto = string | Plural

/** Los huecos `{nombre}` de un texto, como tipo: «{n} de {total}» → 'n' | 'total'. */
export type Huecos<S extends string> = S extends `${string}{${infer H}}${infer R}` ? H | Huecos<R> : never

/** Los huecos de un texto del diccionario; un plural siempre lleva `n` (es el que elige la forma). */
export type HuecosDe<V> = V extends Plural ? Huecos<V['one']> | Huecos<V['other']> | 'n' : V extends string ? Huecos<V> : never

/** La misma forma que el diccionario de referencia (el español): cada clave, con texto o plural. Falta una → error de tipos. */
export type Traduccion<D> = { readonly [K in keyof D]: D[K] extends Plural ? Plural : string }
