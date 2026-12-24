//! Tipos del recibo `talos-receipt/1` (`contracts/receipt.schema.json`, v0.2).
//!
//! La fuente de verdad es el esquema JSON; estos tipos lo siguen campo a campo y una prueba comprueba que cada caso
//! válido de la tabla entra en ellos y vuelve igual.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

pub const FORMATO_RECIBO: &str = "talos-receipt/1";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Veredicto {
    #[serde(rename = "passes")]
    Pasa,
    #[serde(rename = "to_review")]
    AMirar,
    #[serde(rename = "fails")]
    Falla,
    #[serde(rename = "not_evaluable")]
    NoEvaluable,
    #[serde(rename = "rejected")]
    Rechazado,
}

impl Veredicto {
    /// Código de salida de la orden (`docs/arquitectura.md` §4).
    pub fn codigo_salida(self) -> i32 {
        match self {
            Veredicto::Pasa | Veredicto::AMirar => 0,
            Veredicto::Falla => 1,
            Veredicto::NoEvaluable | Veredicto::Rechazado => 2,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Origen {
    #[serde(rename = "project")]
    Proyecto,
    #[serde(rename = "gcode_header")]
    CabeceraGcode,
    #[serde(rename = "house_rule")]
    ReglaDeAle,
    #[serde(rename = "source")]
    Fuente,
    #[serde(rename = "measured")]
    Medido,
    #[serde(rename = "proposal")]
    Propuesta,
    #[serde(rename = "request")]
    Peticion,
    #[serde(rename = "derived")]
    Derivado,
    #[serde(rename = "tool_decision")]
    DecisionHerramienta,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Entrada {
    #[serde(rename = "role")]
    pub papel: String,
    /// Relativa a `contexto.carpeta_base`; nunca absoluta.
    #[serde(rename = "path")]
    pub ruta: String,
    pub sha256: String,
    pub bytes: u64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Herramienta {
    #[serde(rename = "name")]
    pub nombre: String,
    pub version: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Umbral {
    #[serde(rename = "value")]
    pub valor: Value,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "unit")]
    pub unidad: Option<String>,
    #[serde(rename = "origin")]
    pub origen: Origen,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "origin_detail")]
    pub detalle_origen: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "rule")]
    pub regla: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Alcance {
    #[serde(rename = "measured_on")]
    pub medido_sobre: String,
    #[serde(rename = "does_not_cover")]
    pub no_cubre: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Cambios {
    #[serde(rename = "created")]
    pub creado: Vec<String>,
    #[serde(rename = "updated")]
    pub actualizado: Vec<String>,
    #[serde(rename = "deleted")]
    pub borrado: Vec<String>,
    #[serde(rename = "unchanged")]
    pub sin_cambios: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Contexto {
    #[serde(rename = "generated_at")]
    pub generado: String,
    #[serde(rename = "seconds")]
    pub segundos: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "processes")]
    pub procesos: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "machine")]
    pub equipo: Option<String>,
    /// Carpeta absoluta respecto a la que se leen las rutas de `entradas`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "base_folder")]
    pub carpeta_base: Option<String>,
    /// Carpeta absoluta con el detalle completo (en el núcleo, la carpeta del trabajo).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "detail_path")]
    pub ruta_detalle: Option<String>,
    /// Lo que el trabajo esperó turno antes de correr.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "seconds_queued")]
    pub segundos_en_cola: Option<f64>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Recibo {
    #[serde(rename = "format")]
    pub formato: String,
    #[serde(rename = "command")]
    pub orden: String,
    #[serde(rename = "command_version")]
    pub version_orden: String,
    #[serde(rename = "job_id")]
    pub id_trabajo: String,
    #[serde(rename = "verdict")]
    pub veredicto: Veredicto,
    #[serde(rename = "code")]
    pub codigo: String,
    #[serde(rename = "message")]
    pub mensaje: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "what_would_work")]
    pub que_si_funcionaria: Option<String>,
    #[serde(rename = "complete")]
    pub completo: bool,
    #[serde(rename = "inputs")]
    pub entradas: Vec<Entrada>,
    #[serde(rename = "tools")]
    pub herramientas: Vec<Herramienta>,
    #[serde(rename = "thresholds")]
    pub umbrales: BTreeMap<String, Umbral>,
    #[serde(rename = "scope")]
    pub alcance: Alcance,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "changes")]
    pub cambios: Option<Cambios>,
    #[serde(rename = "context")]
    pub contexto: Contexto,
    #[serde(rename = "data")]
    pub datos: Map<String, Value>,
}
