//! Validación de un recibo contra `contratos/recibo.schema.json`, el mismo fichero del repo (no una copia).

use std::sync::OnceLock;

use serde_json::Value;

/// El esquema del recibo, metido en el binario al compilar desde `contratos/`.
pub const ESQUEMA_RECIBO: &str = include_str!("../../../contratos/recibo.schema.json");

fn validador() -> &'static jsonschema::Validator {
    static VALIDADOR: OnceLock<jsonschema::Validator> = OnceLock::new();
    VALIDADOR.get_or_init(|| {
        let esquema: Value =
            serde_json::from_str(ESQUEMA_RECIBO).expect("contratos/recibo.schema.json is not JSON");
        jsonschema::validator_for(&esquema).expect("contratos/recibo.schema.json does not compile")
    })
}

/// `Ok` si el recibo cumple el esquema; si no, la lista de fallos con su ruta dentro del recibo.
pub fn validar_recibo(recibo: &Value) -> Result<(), Vec<String>> {
    let fallos: Vec<String> = validador()
        .iter_errors(recibo)
        .map(|e| format!("{}: {}", e.instance_path(), e))
        .collect();
    if fallos.is_empty() {
        Ok(())
    } else {
        Err(fallos)
    }
}
