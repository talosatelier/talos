//! El recibo de un trabajo como se contesta por MCP (D-098): en corto, con dónde está el entero y su huella, o por
//! partes. El recorte es uno (`talos_contrato::corto`) y lo guía la declaración de la orden.

use serde_json::{json, Value};
use talos_contrato::corto::{self, FORMATO_DETALLE, TODO};
use talos_contrato::{sha256_hex, Catalogo, Recibo};

use crate::disco;
use crate::trabajo::Respuesta;
use crate::{Nucleo, PUBLICADO_MAX};

/// Dónde está el recibo publicado, su huella y lo que ocupa; `None` si no se puede leer o no es ese.
fn guardado(n: &Nucleo, recibo: &Recibo) -> Option<Value> {
    let ruta = n.rutas.trabajo(&recibo.id_trabajo).recibo;
    let bytes = disco::leer_acotado(&ruta, PUBLICADO_MAX, false).ok()?;
    if serde_json::from_slice::<Recibo>(&bytes).ok()? != *recibo {
        return None;
    }
    Some(json!({ "ruta": ruta.to_str()?, "sha256": sha256_hex(&bytes), "bytes": bytes.len() }))
}

fn a_json(recibo: &Recibo) -> Value {
    serde_json::to_value(recibo).expect("un recibo siempre se pasa a JSON")
}

/// `talos-recibo-corto/1`. Si no se puede decir dónde está el entero, va el entero.
pub fn en_corto(n: &Nucleo, cat: &Catalogo, recibo: &Recibo) -> Value {
    let entero = a_json(recibo);
    match guardado(n, recibo) {
        Some(g) => corto::en_corto(&entero, cat.buscar(&recibo.orden), g),
        None => entero,
    }
}

/// Las partes pedidas (`talos-recibo-detalle/1`), o el recibo entero si entre ellas está «todo».
pub fn detalle(n: &Nucleo, recibo: &Recibo, pedidas: &[String]) -> Result<Value, Respuesta> {
    let entero = a_json(recibo);
    if pedidas.iter().any(|p| p == TODO) {
        return Ok(entero);
    }
    let partes = corto::partes(&entero, pedidas).map_err(|e| {
        Respuesta::error("argumentos_invalidos", format!("El campo «detalle»: {e}"))
    })?;
    let guardado = guardado(n, recibo).ok_or_else(|| {
        Respuesta::error(
            "fallo_interno",
            "No se puede leer el recibo guardado.".to_string(),
        )
    })?;
    Ok(
        json!({ "formato": FORMATO_DETALLE, "id_trabajo": recibo.id_trabajo, "recibo": guardado,
               "partes": partes }),
    )
}
