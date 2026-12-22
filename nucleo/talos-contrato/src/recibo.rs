//! Tipos del recibo `talos-recibo/1` (`contratos/recibo.schema.json`, v0.2).
//!
//! La fuente de verdad es el esquema JSON; estos tipos lo siguen campo a campo y una prueba comprueba que cada caso
//! válido de la tabla entra en ellos y vuelve igual.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

pub const FORMATO_RECIBO: &str = "talos-recibo/1";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Veredicto {
    Pasa,
    AMirar,
    Falla,
    NoEvaluable,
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
    Proyecto,
    CabeceraGcode,
    ReglaDeAle,
    Fuente,
    Medido,
    Propuesta,
    Peticion,
    Derivado,
    DecisionHerramienta,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Entrada {
    pub papel: String,
    /// Relativa a `contexto.carpeta_base`; nunca absoluta.
    pub ruta: String,
    pub sha256: String,
    pub bytes: u64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Herramienta {
    pub nombre: String,
    pub version: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Umbral {
    pub valor: Value,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unidad: Option<String>,
    pub origen: Origen,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub detalle_origen: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub regla: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Alcance {
    pub medido_sobre: String,
    pub no_cubre: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Cambios {
    pub creado: Vec<String>,
    pub actualizado: Vec<String>,
    pub borrado: Vec<String>,
    pub sin_cambios: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Contexto {
    pub generado: String,
    pub segundos: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub procesos: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub equipo: Option<String>,
    /// Carpeta absoluta respecto a la que se leen las rutas de `entradas`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub carpeta_base: Option<String>,
    /// Carpeta absoluta con el detalle completo (en el núcleo, la carpeta del trabajo).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ruta_detalle: Option<String>,
    /// Lo que el trabajo esperó turno antes de correr.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub segundos_en_cola: Option<f64>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Recibo {
    pub formato: String,
    pub orden: String,
    pub version_orden: String,
    pub id_trabajo: String,
    pub veredicto: Veredicto,
    pub codigo: String,
    pub mensaje: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub que_si_funcionaria: Option<String>,
    pub completo: bool,
    pub entradas: Vec<Entrada>,
    pub herramientas: Vec<Herramienta>,
    pub umbrales: BTreeMap<String, Umbral>,
    pub alcance: Alcance,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cambios: Option<Cambios>,
    pub contexto: Contexto,
    pub datos: Map<String, Value>,
}
