//! Contrato de TALOS en Rust: recibo, petición, progreso e identificador de trabajo.
//!
//! La fuente de verdad sigue siendo `contratos/*.schema.json` (D-012, `docs/arquitectura.md` §4).

pub mod corto;
pub mod cotejo;
pub mod declaracion;
mod esquema;
pub mod estricto;
pub mod forma;
mod id;
mod peticion;
mod recibo;

pub use declaracion::{ArgumentosInvalidos, Catalogo, Declaracion, Orden};
pub use esquema::{validar_recibo, ESQUEMA_RECIBO};
pub use id::{es_id_valido, forma_canonica, hex, id_trabajo, sha256_hex, Componentes};
pub use peticion::{
    es_nombre_valido, es_ruta_de_entrada, es_ruta_relativa, es_version_valida, EntradaPedida,
    Peticion, PeticionInvalida, Progreso, Trabajo, FORMATO_PETICION, FORMATO_PROGRESO,
    FORMATO_TRABAJO,
};
pub use recibo::{
    Alcance, Cambios, Contexto, Entrada, Herramienta, Origen, Recibo, Umbral, Veredicto,
    FORMATO_RECIBO,
};
