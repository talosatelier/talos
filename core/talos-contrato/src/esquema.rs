//! Validación de un recibo contra `contracts/receipt.schema.json`, el mismo fichero del repo (no una copia).

use std::sync::OnceLock;

use serde_json::Value;

/// El esquema del recibo, metido en el binario al compilar desde `contracts/`.
pub const ESQUEMA_RECIBO: &str = include_str!("../../../contracts/receipt.schema.json");

fn validador() -> &'static jsonschema::Validator {
    static VALIDADOR: OnceLock<jsonschema::Validator> = OnceLock::new();
    VALIDADOR.get_or_init(|| {
        let esquema: Value = serde_json::from_str(ESQUEMA_RECIBO)
            .expect("contracts/receipt.schema.json is not JSON");
        jsonschema::validator_for(&esquema).expect("contracts/receipt.schema.json does not compile")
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
