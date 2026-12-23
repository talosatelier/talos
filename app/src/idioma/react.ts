// El idioma en React: un componente que llama a `useIdioma` se vuelve a pintar al cambiar el idioma. Basta en la raíz
// (main.tsx) y en los componentes con `memo`, que no se repintan solo porque se repinte su padre.
import { useSyncExternalStore } from 'react'
import { idioma, suscribirIdioma, type Idioma } from './idioma.ts'

export function useIdioma(): Idioma {
  return useSyncExternalStore(suscribirIdioma, idioma, idioma)
}
