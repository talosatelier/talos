//! Los ficheros que cubre el vale de una etapa de la persona: cuáles son y cómo está hoy cada uno (D-121). Lo que falta
//! y lo que no se puede leer se dice, y sobre ello no se pide ni se acepta un vale: nadie puede dar por bueno lo que no
//! está, y de lo que no se lee no se sabría si cambia.

use std::collections::{BTreeMap, BTreeSet};
use std::io::ErrorKind;

use serde_json::Value;

use super::{acaba_en, motivo};
use crate::carpeta::Carpeta;
use crate::proyecto::Proyecto;

/// Lo que se lee como mucho de los ficheros del encargo cada vez (un vídeo de referencia de 3 GiB eran 56 s).
pub const BYTES_MAX: u64 = 256 << 20;
/// Los ficheros que se miran como mucho de una carpeta del encargo, y las subcarpetas que se bajan (de hondo).
const FICHEROS_MAX: usize = 1_000;
const HONDURA_MAX: usize = 16;
/// Los nombres que se dicen como mucho en un motivo.
const NOMBRES_MAX: usize = 10;

/// Un fichero tal como está hoy.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DeHoy {
    /// Su sha256.
    Huella(String),
    NoEsta,
    /// Está y no se puede leer: por qué.
    NoSeLee(String),
}

impl DeHoy {
    /// Lo que entra de él en la huella del vale.
    pub fn para_la_huella(&self) -> &str {
        match self {
            DeHoy::Huella(sha) => sha,
            DeHoy::NoEsta => "not_there",
            DeHoy::NoSeLee(_) => "unreadable",
        }
    }
}

pub type Ficheros = BTreeMap<String, DeHoy>;

/// Por qué no se abre algo que está, en llano.
pub fn porque(e: &std::io::Error) -> String {
    match e.kind() {
        ErrorKind::PermissionDenied => "there is no permission to read it".into(),
        _ => e.to_string(),
    }
}

fn mib(bytes: u64) -> u64 {
    bytes.div_ceil(1 << 20)
}

/// Cómo está hoy cada fichero. `tope`: lo que se lee como mucho entre todos, del primero al último por su ruta; el que no
/// cabe no se lee, y se dice.
pub fn de_hoy(
    p: &Proyecto,
    rutas: impl IntoIterator<Item = String>,
    tope: Option<u64>,
) -> Ficheros {
    let mut queda = tope.unwrap_or(u64::MAX);
    let mut uno = |ruta: &str| -> DeHoy {
        if !crate::es_ruta_aceptable(ruta) {
            return DeHoy::NoSeLee("the path is not relative to the project".into());
        }
        let mut f = match p.carpeta.abrir_fichero(ruta) {
            Ok(f) => f,
            Err(e) if matches!(e.kind(), ErrorKind::NotFound | ErrorKind::NotADirectory) => {
                return DeHoy::NoEsta
            }
            Err(e) => return DeHoy::NoSeLee(porque(&e)),
        };
        let bytes = f.metadata().map_or(0, |m| m.len());
        if bytes > queda {
            return DeHoy::NoSeLee(format!(
                "it takes up {} MiB, and at most {} MiB are read of what this sign-off covers: leave it in another \
                 folder and say in PROJECT.md where it is",
                mib(bytes),
                mib(tope.unwrap_or(u64::MAX))
            ));
        }
        queda -= bytes;
        match p.huellas.de(&mut f) {
            Ok(h) => DeHoy::Huella(h.sha256),
            Err(e) => DeHoy::NoSeLee(porque(&e)),
        }
    };
    let rutas: BTreeSet<String> = rutas.into_iter().collect();
    rutas
        .into_iter()
        .map(|r| {
            let d = uno(&r);
            (r, d)
        })
        .collect()
}

/// Lo que hay en una carpeta del encargo.
#[derive(Default)]
pub struct Recorrido {
    /// Sus ficheros, con su ruta relativa al proyecto.
    pub rutas: Vec<String>,
    /// Lo que está y no se puede mirar, con su porqué.
    pub sin_leer: Ficheros,
}

/// Recorre una carpeta del encargo con sus subcarpetas, sin los ocultos. Si no está, nada.
pub fn recorrer(p: &Proyecto, carpeta: &str) -> Recorrido {
    let mut r = Recorrido::default();
    match p.carpeta.abrir_subcarpeta(carpeta) {
        Ok(c) => bajar(&c, carpeta, 0, &mut r),
        Err(e) if e.kind() == ErrorKind::NotFound => {}
        Err(e) => {
            r.sin_leer
                .insert(carpeta.into(), DeHoy::NoSeLee(porque(&e)));
        }
    }
    if r.rutas.len() > FICHEROS_MAX {
        r.rutas.truncate(FICHEROS_MAX);
        r.sin_leer.insert(
            format!("{carpeta}/"),
            DeHoy::NoSeLee(format!(
                "it has more than {FICHEROS_MAX} files, the most that are looked at: leave only the ones that serve \
                 as reference"
            )),
        );
    }
    r
}

fn bajar(c: &Carpeta, rel: &str, hondura: usize, r: &mut Recorrido) {
    let mut no_se_lee = |ruta: String, porque: String| {
        r.sin_leer.insert(ruta, DeHoy::NoSeLee(porque));
    };
    if hondura > HONDURA_MAX {
        no_se_lee(
            rel.into(),
            format!("it is more than {HONDURA_MAX} folders deep"),
        );
        return;
    }
    let mut entradas = match c.listar() {
        Ok(e) => e,
        Err(e) => return no_se_lee(rel.into(), porque(&e)),
    };
    entradas.sort_by(|a, b| a.nombre.cmp(&b.nombre));
    for e in entradas {
        if r.rutas.len() > FICHEROS_MAX {
            return;
        }
        let visible = e.nombre.to_string_lossy();
        if visible.starts_with('.') {
            continue;
        }
        let ruta = format!("{rel}/{visible}");
        let Some(nombre) = e.nombre.to_str() else {
            r.sin_leer
                .insert(ruta, DeHoy::NoSeLee("its name is not UTF-8 text".into()));
            continue;
        };
        if !e.tipo.is_dir() {
            r.rutas.push(ruta);
            continue;
        }
        match c.abrir_subcarpeta(nombre) {
            Ok(sub) => bajar(&sub, &ruta, hondura + 1, r),
            Err(e) => {
                r.sin_leer.insert(ruta, DeHoy::NoSeLee(porque(&e)));
            }
        }
    }
}

/// Los ficheros del encargo que nombra la página entre acentos graves: los de `datasheets/` y `brief/` y los `.3mf`.
pub fn nombrados(p: &Proyecto, encargo: &str) -> BTreeSet<String> {
    let es_del_encargo =
        |r: &str| r.starts_with("datasheets/") || r.starts_with("brief/") || acaba_en(r, &[".3mf"]);
    let es_fichero = |r: &str| {
        crate::es_ruta_aceptable(r)
            && !r.contains(['<', '*', '?'])
            && r.rsplit('/').next().is_some_and(|n| n.contains('.'))
            && !p.carpeta.metadatos(r).is_ok_and(|m| m.is_dir())
    };
    encargo
        .lines()
        .flat_map(|l| l.split('`').skip(1).step_by(2))
        .map(|r| r.strip_prefix("./").unwrap_or(r))
        .filter(|r| es_del_encargo(r) && es_fichero(r))
        .map(str::to_string)
        .collect()
}

/// «a, b, c y 4 más».
pub fn juntos(nombres: &[String]) -> String {
    let dichos = nombres[..nombres.len().min(NOMBRES_MAX)].join(", ");
    match nombres.len().saturating_sub(NOMBRES_MAX) {
        0 => dichos,
        n => format!("{dichos} and {n} more"),
    }
}

/// Los motivos de los que faltan y de los que no se leen.
pub fn motivos(ficheros: &Ficheros) -> Vec<Value> {
    let faltan: Vec<String> = ficheros
        .iter()
        .filter(|(_, d)| **d == DeHoy::NoEsta)
        .map(|(r, _)| r.clone())
        .collect();
    let sin_leer: Vec<String> = ficheros
        .iter()
        .filter_map(|(r, d)| match d {
            DeHoy::NoSeLee(porque) => Some(format!("{r} ({porque})")),
            _ => None,
        })
        .collect();
    let mut m = Vec::new();
    if !faltan.is_empty() {
        m.push(motivo(
            "missing_file",
            format!("Not in the project: {}.", juntos(&faltan)),
        ));
    }
    if !sin_leer.is_empty() {
        m.push(motivo(
            "unreadable",
            format!("There, but cannot be read: {}.", juntos(&sin_leer)),
        ));
    }
    m
}
