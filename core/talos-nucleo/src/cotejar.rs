//! Ningún recibo entra en una orden sin ser el que publicó el núcleo (D-140; hallazgo, D-065).
//!
//! Antes de lanzar el trabajador, cada entrada que la declaración marca con `x-recibo-de` se compara con el
//! `recibo.json` que publicó su trabajo (`id_trabajo`) en esta carpeta de estado. Se mira **la copia** que va a leer el
//! trabajador, ya pesada, no el fichero del proyecto: lo que se cambie allí después no cuenta. La comparación es
//! [`talos_contrato::cotejo`], la misma que usa la ventana.
//!
//! En cadena (D-121): un recibo hecho con otros vale si esos otros también son los publicados. Se miran en las copias que
//! guardó su trabajo: así tampoco pasa el que se hizo, antes de que hubiera cotejo, con uno retocado.
//!
//! De lo que no protege: quien pueda escribir en la carpeta de estado puede cambiar el recibo y su huella a la vez.

use std::collections::BTreeSet;
use std::io;
use std::path::Path;

use serde_json::Value;
use talos_contrato::cotejo::{mismo_contenido, Cotejo};
use talos_contrato::{es_id_valido, sha256_hex, Catalogo, Entrada};

use crate::consulta::visible_desde;
use crate::disco::leer_acotado;
use crate::lanzar::Raiz;
use crate::trabajo::Respuesta;
use crate::{leer_estado, Nucleo, PUBLICADO_MAX};

/// Recibos hechos con recibos, uno dentro de otro, que se siguen como mucho. La cadena de hoy tiene cuatro
/// (`aguanta` ← `simula` ← `medir` ← `se_imprime`).
const HONDURA_MAX: usize = 16;

/// El error de cada resultado que no es «publicado».
fn error(c: Cotejo, mensaje: String) -> Respuesta {
    match c {
        Cotejo::Distinto => Respuesta::error("recibo_retocado", mensaje),
        Cotejo::SinTrabajo => Respuesta::error("recibo_sin_trabajo", mensaje),
        Cotejo::NoCabe => Respuesta::error("recibo_no_cabe", mensaje),
        Cotejo::SinEstado | Cotejo::Publicado => Respuesta::error("recibo_sin_contrastar", mensaje),
    }
}

/// Por qué un recibo no vale: qué pasa con él (frase que sigue a su nombre) y qué órdenes hay que repetir, en orden.
struct Fallo {
    cotejo: Cotejo,
    que: String,
    repetir: Vec<String>,
}

struct Cotejador<'a> {
    n: &'a Nucleo,
    cat: &'a Catalogo,
    raices: Option<&'a [Raiz]>,
    /// Las huellas de los que ya se han dado por buenos: `aguanta` recibe el mismo por varios caminos.
    buenos: BTreeSet<String>,
}

/// Coteja los recibos de `entradas` (las de una petición de `orden`, ya copiadas en `copias`). `Err` es la respuesta que
/// hay que dar en vez de lanzar. Una orden sin declaración no dice qué es un recibo: no se coteja nada.
pub fn cotejar(
    n: &Nucleo,
    cat: &Catalogo,
    raices: Option<&[Raiz]>,
    orden: &str,
    entradas: &[Entrada],
    copias: &Path,
) -> Result<(), Respuesta> {
    let mut c = Cotejador {
        n,
        cat,
        raices,
        buenos: BTreeSet::new(),
    };
    c.todos(orden, entradas, copias, 0).map_err(|f| {
        let repetir: Vec<String> = f.repetir.iter().map(|o| format!("`{o}`")).collect();
        let despues = match f.repetir.len() {
            0 | 1 => "",
            _ => ", cada una con el recibo nuevo de la anterior",
        };
        error(
            f.cotejo,
            format!(
                "{} No se ha lanzado `{orden}`. Repite {}{despues}, y da el recibo tal como sale.",
                f.que,
                repetir.join(" y después ")
            ),
        )
    })
}

impl Cotejador<'_> {
    fn todos(
        &mut self,
        orden: &str,
        entradas: &[Entrada],
        copias: &Path,
        hondura: usize,
    ) -> Result<(), Fallo> {
        let Some(declarada) = self.cat.buscar(orden) else {
            return Ok(());
        };
        for e in entradas {
            if let Some(de) = declarada.recibo_de(&e.papel) {
                self.uno(de, e, copias, hondura)?;
            }
        }
        Ok(())
    }

    /// El recibo `e`, que tiene que ser uno de la orden `de` (que lo sea lo mira quien lo lee: es regla suya).
    fn uno(&mut self, de: &str, e: &Entrada, copias: &Path, hondura: usize) -> Result<(), Fallo> {
        if self.buenos.contains(&e.sha256) {
            return Ok(());
        }
        let ruta = &e.ruta;
        let falla = |cotejo, que: String| Fallo {
            cotejo,
            que,
            repetir: vec![de.to_string()],
        };
        let sin_contrastar = |porque: String| {
            falla(
                Cotejo::SinEstado,
                format!(
                    "El recibo «{ruta}» no se ha podido comparar con el publicado: {porque}. No se sabe si está bien o \
                     mal, así que no se usa."
                ),
            )
        };
        let no_cabe = || {
            falla(
                Cotejo::NoCabe,
                format!(
                    "El recibo «{ruta}» o el que publicó su trabajo pasa de {} MiB y no se lee: ningún recibo de TALOS \
                     ocupa tanto.",
                    PUBLICADO_MAX >> 20
                ),
            )
        };
        let no_esta = || {
            falla(
                Cotejo::SinTrabajo,
                format!(
                    "El trabajo del recibo «{ruta}» no está en la carpeta de estado de aquí ({}): se hizo en otro equipo \
                     o con otra carpeta de estado, o se borró. No quiere decir que esté retocado: aquí no se puede saber.",
                    self.n.rutas.raiz.display()
                ),
            )
        };
        if hondura >= HONDURA_MAX {
            return Err(sin_contrastar(format!(
                "hay más de {HONDURA_MAX} recibos hechos uno con otro"
            )));
        }
        let bytes = match leer_acotado(&copias.join(ruta), PUBLICADO_MAX, false) {
            Ok(b) => b,
            Err(err) if err.kind() == io::ErrorKind::FileTooLarge => return Err(no_cabe()),
            Err(err) => {
                return Err(sin_contrastar(format!(
                    "su copia en la carpeta del trabajo no se lee ({err})"
                )))
            }
        };
        // Lo que se mira es lo que leerá el trabajador: los mismos bytes que se pesaron al copiar.
        if sha256_hex(&bytes) != e.sha256 {
            return Err(sin_contrastar(
                "su copia en la carpeta del trabajo ha cambiado".into(),
            ));
        }
        let valor: Option<Value> = serde_json::from_slice(&bytes).ok();
        let id = valor
            .as_ref()
            .and_then(|v| v.get("id_trabajo")?.as_str())
            .filter(|id| es_id_valido(id));
        let Some(id) = id else {
            return Err(falla(
                Cotejo::SinTrabajo,
                format!(
                    "El fichero «{ruta}» no es un recibo publicado por TALOS: no trae un `id_trabajo` con el que buscarlo."
                ),
            ));
        };
        let rt = self.n.rutas.trabajo(id);
        match std::fs::symlink_metadata(&rt.dir) {
            Ok(_) => {}
            Err(err) if err.kind() == io::ErrorKind::NotFound => return Err(no_esta()),
            Err(err) => {
                return Err(sin_contrastar(format!(
                    "la carpeta de su trabajo no se lee ({err})"
                )))
            }
        }
        // D-038: de un trabajo de fuera de sus raíces, un servidor MCP no dice ni que existe.
        let oculto = || {
            self.raices
                .is_some_and(|r| visible_desde(self.n, id, r).is_err())
        };
        let sin_contrastar = |porque: String| match oculto() {
            true => no_esta(),
            false => sin_contrastar(porque),
        };
        let estado = leer_estado(&rt)
            .map_err(|err| sin_contrastar(format!("el estado de su trabajo no se lee ({err})")))?;
        let Some(anotada) = estado.recibo_sha256 else {
            return Err(sin_contrastar(
                "su trabajo no ha publicado todavía ningún recibo".into(),
            ));
        };
        let publicado = match leer_acotado(&rt.recibo, PUBLICADO_MAX, false) {
            Ok(b) => b,
            Err(err) if err.kind() == io::ErrorKind::FileTooLarge && !oculto() => {
                return Err(no_cabe())
            }
            Err(err) => {
                return Err(sin_contrastar(format!(
                    "el que publicó su trabajo no se lee ({err})"
                )))
            }
        };
        if sha256_hex(&publicado) != anotada {
            return Err(sin_contrastar(
                "el que guarda su trabajo no es el que publicó el núcleo".into(),
            ));
        }
        if !mismo_contenido(&publicado, &bytes) {
            let en_corto =
                valor.as_ref().and_then(|v| v["formato"].as_str()) == Some("talos-recibo-corto/1");
            return Err(match (oculto(), en_corto) {
                (true, _) => no_esta(),
                (false, true) => falla(
                    Cotejo::Distinto,
                    format!(
                        "El recibo «{ruta}» es el recibo en corto, y como entrada hace falta el entero: cópialo de su \
                         trabajo (`recibo.ruta`) o pídelo con `estado` ({id})."
                    ),
                ),
                (false, false) => falla(
                    Cotejo::Distinto,
                    format!(
                        "El recibo «{ruta}» está retocado: no es igual que el que publicó TALOS. El bueno lo da `estado` \
                         ({id})."
                    ),
                ),
            });
        }
        // En cadena, con lo que dice el publicado y las copias que guardó su trabajo.
        let de_el: Value = serde_json::from_slice(&publicado)
            .map_err(|err| sin_contrastar(format!("el publicado no es JSON ({err})")))?;
        let hecho_con: Vec<Entrada> =
            serde_json::from_value(de_el["entradas"].clone()).map_err(|err| {
                sin_contrastar(format!("las entradas del publicado no se leen ({err})"))
            })?;
        let su_orden = de_el["orden"].as_str().unwrap_or_default();
        self.todos(su_orden, &hecho_con, &rt.entradas, hondura + 1)
            .map_err(|mut f| {
                f.que = format!("El recibo «{ruta}» se hizo con otro que no vale. {}", f.que);
                f.repetir.push(de.to_string());
                f
            })?;
        self.buenos.insert(e.sha256.clone());
        Ok(())
    }
}
