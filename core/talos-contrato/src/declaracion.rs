//! Declaraciones de órdenes (`talos-command/1`, `contracts/command.schema.json`) y el paso de los argumentos de quien
//! llama a la petición del trabajo (`talos-request/1`), igual por la terminal y por el MCP (`contracts/README.md`,
//! «De la declaración a la petición del trabajo»).
//!
//! Las declaraciones de `contracts/commands/*.json` entran en el binario al compilar (`build.rs`). Con
//! `TALOS_EXTRA_COMMANDS=<carpeta>` se añaden las de esa carpeta, pensado para pruebas.

use std::collections::BTreeSet;
use std::io::Read;
use std::path::Path;
use std::sync::OnceLock;

use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};

use crate::corto::Recorte;
use crate::peticion::{es_ruta_de_entrada, FORMATO_PETICION};
use crate::recibo::Veredicto;

/// Lee un fichero de declaración: solo un fichero regular (sin seguir el enlace final), de hasta
/// [`DECLARACION_MAX`] bytes y en UTF-8.
fn leer_declaracion(ruta: &Path) -> Result<String, String> {
    let meta = std::fs::symlink_metadata(ruta).map_err(|e| e.to_string())?;
    if !meta.is_file() {
        return Err("it is not a regular file".into());
    }
    let mut texto = String::new();
    std::fs::File::open(ruta)
        .map_err(|e| e.to_string())?
        .take(DECLARACION_MAX + 1)
        .read_to_string(&mut texto)
        .map_err(|e| format!("it cannot be read as UTF-8 text: {e}"))?;
    if texto.len() as u64 > DECLARACION_MAX {
        return Err(format!("it is over {} KiB", DECLARACION_MAX >> 10));
    }
    Ok(texto)
}

pub const FORMATO_ORDEN: &str = "talos-command/1";
/// El esquema de una declaración, metido en el binario al compilar desde `contracts/`.
pub const ESQUEMA_ORDEN: &str = include_str!("../../../contracts/command.schema.json");
/// Las declaraciones de `contracts/commands/`: (nombre del fichero, contenido), metidas al compilar.
pub const DECLARACIONES_DE_SERIE: &[(&str, &str)] =
    include!(concat!(env!("OUT_DIR"), "/declaraciones.rs"));
/// Nombres que no puede llevar una orden: son subórdenes de `talos` o herramientas fijas del adaptador MCP.
pub const NOMBRES_RESERVADOS: [&str; 14] = [
    "submit",
    "status",
    "cancel",
    "explain",
    "stages",
    "supervise",
    "guard",
    "serve",
    "setup",
    "doctor",
    "uninstall",
    "example",
    "export",
    "convert",
];
/// Campos que el adaptador MCP añade a la entrada de cada orden: ninguna declaración puede usarlos.
pub const CAMPOS_DEL_ADAPTADOR: [&str; 3] = ["base_folder", "wait_s", "retry"];
/// Marca de un campo fichero que es un recibo de otra orden: su nombre (D-140).
pub const X_RECIBO_DE: &str = "x-receipt-of";
/// Tope de lectura de un fichero de declaración de `TALOS_EXTRA_COMMANDS`.
pub const DECLARACION_MAX: u64 = 1 << 20;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Marcas {
    #[serde(rename = "read_only")]
    pub solo_lectura: bool,
    #[serde(rename = "idempotent")]
    pub idempotente: bool,
    #[serde(rename = "long_running")]
    pub larga: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CodigoDeclarado {
    #[serde(rename = "code")]
    pub codigo: String,
    #[serde(rename = "verdict")]
    pub veredicto: Veredicto,
    #[serde(rename = "sentence")]
    pub frase: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "what_would_work")]
    pub que_si_funcionaria: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "retired")]
    pub retirado: Option<bool>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Declaracion {
    #[serde(rename = "format")]
    pub formato: String,
    #[serde(rename = "name")]
    pub nombre: String,
    pub version: String,
    #[serde(rename = "description")]
    pub descripcion: String,
    #[serde(rename = "flags")]
    pub marcas: Marcas,
    #[serde(rename = "input")]
    pub entrada: Value,
    #[serde(rename = "data")]
    pub datos: Value,
    #[serde(rename = "codes")]
    pub codigos: Vec<CodigoDeclarado>,
    /// Qué sale de `datos` cuando su recibo se enseña en corto (D-098).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "short")]
    pub corto: Option<Recorte>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    #[serde(rename = "replaces")]
    pub sustituye_a: Vec<String>,
}

/// Un campo de primer nivel de `entrada`, en el orden de sus nombres.
#[derive(Debug, Clone, PartialEq)]
pub struct Campo<'a> {
    pub nombre: &'a str,
    pub esquema: &'a Value,
    pub obligatorio: bool,
    /// El papel de `x-role`: el campo es una ruta (o lista de rutas) de fichero.
    pub papel: Option<&'a str>,
    /// La orden de `x-receipt-of`: el fichero es un recibo de esa orden, y el núcleo lo coteja antes de lanzar (D-140).
    pub recibo_de: Option<&'a str>,
}

/// Unos argumentos que no cumplen la entrada de su orden. `campo` es el primero que falla (o `None` si fallan
/// los argumentos enteros); `motivo` los dice todos.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ArgumentosInvalidos {
    pub campo: Option<String>,
    pub motivo: String,
}

impl std::fmt::Display for ArgumentosInvalidos {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.motivo)
    }
}

/// Una declaración leída y comprobada, con su validador de `entrada` ya compilado.
pub struct Orden {
    pub declaracion: Declaracion,
    /// De dónde salió: `contracts/commands/<file>` o la ruta del fichero de `TALOS_EXTRA_COMMANDS`.
    pub origen: String,
    validador: jsonschema::Validator,
}

impl std::fmt::Debug for Orden {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Orden")
            .field("name", &self.declaracion.nombre)
            .field("origin", &self.origen)
            .finish()
    }
}

fn validador_orden() -> &'static jsonschema::Validator {
    static VALIDADOR: OnceLock<jsonschema::Validator> = OnceLock::new();
    VALIDADOR.get_or_init(|| {
        let esquema: Value =
            serde_json::from_str(ESQUEMA_ORDEN).expect("contracts/command.schema.json is not JSON");
        jsonschema::validator_for(&esquema).expect("contracts/command.schema.json does not compile")
    })
}

/// El tipo que pide un esquema de campo (`string`, `array` de `string`…), para ver si vale como ruta.
fn es_tipo(esquema: &Value, tipo: &str) -> bool {
    esquema.get("type").and_then(Value::as_str) == Some(tipo)
}

/// `true` si hay un `x-role` o un `x-receipt-of` en cualquier sitio de `v`.
fn tiene_x_papel(v: &Value) -> bool {
    match v {
        Value::Object(m) => {
            m.contains_key("x-role") || m.contains_key(X_RECIBO_DE) || m.values().any(tiene_x_papel)
        }
        Value::Array(l) => l.iter().any(tiene_x_papel),
        _ => false,
    }
}

impl Orden {
    /// Lee y comprueba una declaración. `Err` dice qué falla, con `origen` delante.
    pub fn leer(origen: &str, texto: &str) -> Result<Orden, String> {
        let mal = |m: String| format!("{origen}: {m}");
        let valor: Value =
            serde_json::from_str(texto).map_err(|e| mal(format!("not JSON: {e}")))?;
        let fallos: Vec<String> = validador_orden()
            .iter_errors(&valor)
            .map(|e| format!("{}: {e}", e.instance_path()))
            .collect();
        if !fallos.is_empty() {
            return Err(mal(format!(
                "does not follow contracts/command.schema.json: {}",
                fallos.join("; ")
            )));
        }
        let declaracion: Declaracion = serde_json::from_value(valor)
            .map_err(|e| mal(format!("does not fit the declaration type: {e}")))?;
        let nombre = declaracion.nombre.as_str();
        if NOMBRES_RESERVADOS.contains(&nombre) {
            return Err(mal(format!(
                "the name `{nombre}` is reserved ({})",
                NOMBRES_RESERVADOS.join(", ")
            )));
        }
        let entrada = &declaracion.entrada;
        comprobar_entrada(entrada).map_err(mal)?;
        let validador = jsonschema::validator_for(entrada)
            .map_err(|e| mal(format!("input is not a valid JSON schema: {e}")))?;
        jsonschema::validator_for(&declaracion.datos)
            .map_err(|e| mal(format!("data is not a valid JSON schema: {e}")))?;
        if let Some(c) = &declaracion.corto {
            c.comprobar(entrada, &declaracion.datos).map_err(mal)?;
        }
        let mut codigos = BTreeSet::new();
        if let Some(c) = declaracion
            .codigos
            .iter()
            .find(|c| !codigos.insert(c.codigo.as_str()))
        {
            return Err(mal(format!("the code `{}` is repeated", c.codigo)));
        }
        Ok(Orden {
            declaracion,
            origen: origen.to_string(),
            validador,
        })
    }

    pub fn campos(&self) -> Vec<Campo<'_>> {
        let entrada = &self.declaracion.entrada;
        let obligatorios: Vec<&str> = entrada
            .get("required")
            .and_then(Value::as_array)
            .map(|l| l.iter().filter_map(Value::as_str).collect())
            .unwrap_or_default();
        let Some(propiedades) = entrada.get("properties").and_then(Value::as_object) else {
            return vec![];
        };
        let mut campos: Vec<Campo<'_>> = propiedades
            .iter()
            .map(|(nombre, esquema)| Campo {
                nombre,
                esquema,
                obligatorio: obligatorios.contains(&nombre.as_str()),
                papel: esquema.get("x-role").and_then(Value::as_str),
                recibo_de: esquema.get(X_RECIBO_DE).and_then(Value::as_str),
            })
            .collect();
        campos.sort_by(|a, b| a.nombre.cmp(b.nombre));
        campos
    }

    /// De qué orden es el recibo que llega con `papel`, o `None` si lo que llega con él no es un recibo.
    pub fn recibo_de(&self, papel: &str) -> Option<&str> {
        self.campos()
            .into_iter()
            .find(|c| c.papel == Some(papel))
            .and_then(|c| c.recibo_de)
    }

    /// Monta la petición `talos-request/1` con los argumentos de quien llama: valida contra `entrada`, los campos
    /// con `x-role` pasan a `entradas` (relativas a `carpeta_base`) y el resto a `parametros`. No lee ningún
    /// fichero: eso lo hace el núcleo al lanzar.
    pub fn armar_peticion(
        &self,
        argumentos: &Value,
        carpeta_base: &Path,
    ) -> Result<Value, ArgumentosInvalidos> {
        comprobar_carpeta_base(carpeta_base)?;
        let Value::Object(args) = argumentos else {
            return Err(ArgumentosInvalidos {
                campo: None,
                motivo: "the arguments have to be a JSON object (field → value)".into(),
            });
        };
        let fallos: Vec<(Option<String>, String)> = self
            .validador
            .iter_errors(argumentos)
            .map(|e| describir_fallo(&e))
            .collect();
        if let Some((campo, _)) = fallos.first() {
            return Err(ArgumentosInvalidos {
                campo: campo.clone(),
                motivo: format!(
                    "The arguments do not follow the input of `{}`: {}.",
                    self.declaracion.nombre,
                    fallos
                        .iter()
                        .map(|(_, m)| m.as_str())
                        .collect::<Vec<_>>()
                        .join("; ")
                ),
            });
        }
        let papeles: Vec<(&str, &str)> = self
            .campos()
            .into_iter()
            .filter_map(|c| c.papel.map(|p| (c.nombre, p)))
            .collect();
        let mut claves: Vec<&String> = args.keys().collect();
        claves.sort();
        let mut entradas = Vec::new();
        let mut parametros = Map::new();
        for clave in claves {
            let valor = &args[clave];
            let Some((_, papel)) = papeles.iter().find(|(c, _)| *c == clave) else {
                parametros.insert(clave.clone(), valor.clone());
                continue;
            };
            let rutas: Vec<(String, &str)> = match valor {
                Value::String(r) => vec![(clave.clone(), r.as_str())],
                Value::Array(l) => l
                    .iter()
                    .enumerate()
                    .filter_map(|(i, r)| r.as_str().map(|r| (format!("{clave}/{i}"), r)))
                    .collect(),
                _ => vec![],
            };
            for (donde, ruta) in rutas {
                if !es_ruta_de_entrada(ruta) {
                    return Err(ArgumentosInvalidos {
                        campo: Some(clave.clone()),
                        motivo: format!(
                            "Field `{donde}` is a file and the path “{ruta}” is not valid: it is relative to the base \
                             folder and cannot leave it (no leading slash, `~`, `C:`, `\\` or `..`)."
                        ),
                    });
                }
                entradas.push(json!({ "role": papel, "path": ruta }));
            }
        }
        Ok(json!({
            "format": FORMATO_PETICION,
            "command": self.declaracion.nombre,
            "inputs": entradas,
            "parameters": parametros,
        }))
    }
}

/// D-032 y D-028 sobre la `entrada` de una declaración, aparte del esquema (así se prueba sola): objeto cerrado, sin
/// `patternProperties`, ningún campo del adaptador, y `x-role` solo en un campo de primer nivel de tipo ruta o lista de
/// rutas, sin `$ref` y sin repetir papel. `Err` dice por qué.
pub(crate) fn comprobar_entrada(entrada: &Value) -> Result<(), String> {
    let Some(propiedades) = entrada.get("properties").and_then(Value::as_object) else {
        return Err("input has to be an object with `properties` (type object)".into());
    };
    if !es_tipo(entrada, "object") {
        return Err("input has to be an object with `properties` (type object)".into());
    }
    // D-032: un objeto cerrado, para que lo no declarado no llegue al trabajador por una cara y no por la otra.
    if entrada.get("additionalProperties") != Some(&Value::Bool(false)) {
        return Err("input has to carry `additionalProperties`: false (D-032)".into());
    }
    // Ni patrones de nombres: abrirían la entrada a campos no declarados (R4 de la revisión de A18).
    if entrada.get("patternProperties").is_some() {
        return Err(
            "input cannot carry `patternProperties`: it lets in names that are not declared (D-032)".into(),
        );
    }
    let mut fuera_de_campos = entrada.clone();
    if let Some(m) = fuera_de_campos.as_object_mut() {
        m.remove("properties");
    }
    if tiene_x_papel(&fuera_de_campos) {
        return Err(
            "x-role outside `properties.<field>` of input ($defs, additionalProperties, patternProperties, \
             combinators…): it is only valid in a top-level field (D-032)"
                .into(),
        );
    }
    let mut papeles = BTreeSet::new();
    for (campo, esquema) in propiedades {
        if CAMPOS_DEL_ADAPTADOR.contains(&campo.as_str()) {
            return Err(format!(
                "the MCP adapter adds the field `{campo}` of input itself ({})",
                CAMPOS_DEL_ADAPTADOR.join(", ")
            ));
        }
        let mut dentro = esquema.clone();
        if let Some(m) = dentro.as_object_mut() {
            m.remove("x-role");
            m.remove(X_RECIBO_DE);
        }
        if tiene_x_papel(&dentro) {
            return Err(format!(
                "x-role inside `{campo}`: it is only valid in the top-level fields of input"
            ));
        }
        let Some(papel) = esquema.get("x-role") else {
            if esquema.get(X_RECIBO_DE).is_some() {
                return Err(format!(
                    "`{campo}` has {X_RECIBO_DE} and no x-role: a receipt is a file (D-140)"
                ));
            }
            continue;
        };
        if esquema.get("$ref").is_some() {
            return Err(format!(
                "`{campo}` has x-role and $ref: a file field cannot take its schema from elsewhere (D-032)"
            ));
        }
        let papel = papel
            .as_str()
            .filter(|p| !p.is_empty())
            .ok_or_else(|| format!("x-role of `{campo}` has to be a non-empty text"))?;
        let ruta = es_tipo(esquema, "string")
            || (es_tipo(esquema, "array")
                && esquema.get("items").is_some_and(|i| es_tipo(i, "string")));
        if !ruta {
            return Err(format!(
                "x-role of `{campo}`: the field has to be a path (type string) or a list of paths \
                 (type array with string items)"
            ));
        }
        if !papeles.insert(papel) {
            return Err(format!(
                "the role `{papel}` of `{campo}` is repeated in another field"
            ));
        }
    }
    Ok(())
}

/// La carpeta base de una llamada: absoluta y una carpeta que existe. Las rutas de los ficheros van relativas a
/// ella (D-023).
pub fn comprobar_carpeta_base(carpeta_base: &Path) -> Result<(), ArgumentosInvalidos> {
    let mal = |m: String| ArgumentosInvalidos {
        campo: Some("base_folder".into()),
        motivo: m,
    };
    if !carpeta_base.is_absolute() {
        return Err(mal(format!(
            "Field `base_folder` has to be an absolute path and is “{}”.",
            carpeta_base.display()
        )));
    }
    if !carpeta_base.is_dir() {
        return Err(mal(format!(
            "Field `base_folder` ({}) is not a folder that exists.",
            carpeta_base.display()
        )));
    }
    Ok(())
}

/// Un fallo del validador en castellano: (campo de primer nivel, «campo «x»: por qué»).
fn describir_fallo(e: &jsonschema::ValidationError<'_>) -> (Option<String>, String) {
    use jsonschema::error::{TypeKind, ValidationErrorKind as K};
    let mut ruta: Vec<String> = e.instance_path().iter().map(|s| s.to_string()).collect();
    let que = match e.kind() {
        K::AdditionalProperties { unexpected } => {
            ruta.push(unexpected.join(", "));
            "is not in the declaration: it should not be there".to_string()
        }
        K::Required { property } => {
            ruta.push(property.as_str().unwrap_or_default().to_string());
            "is required and missing".to_string()
        }
        K::Type { kind } => {
            let tipos: Vec<String> = match kind {
                TypeKind::Single(t) => vec![t.to_string()],
                TypeKind::Multiple(s) => s.iter().map(|t| t.to_string()).collect(),
            };
            format!(
                "is {} and has to be of type {}",
                e.instance(),
                tipos.join(" or ")
            )
        }
        K::Enum { options } => format!("is {} and has to be one of {options}", e.instance()),
        K::Constant { expected_value } => {
            format!("is {} and has to be {expected_value}", e.instance())
        }
        K::Minimum { limit } | K::ExclusiveMinimum { limit } => {
            format!("is {} and the minimum is {limit}", e.instance())
        }
        K::Maximum { limit } | K::ExclusiveMaximum { limit } => {
            format!("is {} and the maximum is {limit}", e.instance())
        }
        K::MinItems { limit } => format!("has to have at least {limit} items"),
        K::MaxItems { limit } => format!("can have at most {limit} items"),
        K::MinLength { limit } => format!("has to have at least {limit} characters"),
        K::MaxLength { limit } => format!("can have at most {limit} characters"),
        K::Pattern { pattern } => format!(
            "is {} and does not match the pattern {pattern}",
            e.instance()
        ),
        _ => e.to_string(),
    };
    let campo = ruta.first().cloned();
    let texto = match ruta.is_empty() {
        true => format!("the arguments: {que}"),
        false => format!("field `{}` {que}", ruta.join("/")),
    };
    (campo, texto)
}

/// Las órdenes declaradas: las de serie y, si se pide, las de una carpeta extra.
#[derive(Debug)]
pub struct Catalogo {
    ordenes: Vec<Orden>,
}

impl Catalogo {
    /// Las de serie más las de `extra` (todos sus `*.json`). Una que no se lee, no cumple, se repite o cuyo fichero
    /// no se llama como ella: `Err` con el motivo, y no se carga ninguna.
    pub fn cargar(extra: Option<&Path>) -> Result<Catalogo, String> {
        let mut ficheros: Vec<(String, String, String)> = DECLARACIONES_DE_SERIE
            .iter()
            .map(|(f, t)| {
                (
                    f.to_string(),
                    format!("contracts/commands/{f}"),
                    t.to_string(),
                )
            })
            .collect();
        if let Some(dir) = extra {
            let mut rutas: Vec<std::path::PathBuf> = std::fs::read_dir(dir)
                .map_err(|e| {
                    format!(
                        "the TALOS_EXTRA_COMMANDS folder {} cannot be read: {e}",
                        dir.display()
                    )
                })?
                .filter_map(|f| f.ok().map(|f| f.path()))
                .filter(|p| p.extension().is_some_and(|x| x == "json"))
                .collect();
            rutas.sort();
            for ruta in rutas {
                let origen = ruta.display().to_string();
                let texto = leer_declaracion(&ruta).map_err(|e| format!("{origen}: {e}"))?;
                let fichero = ruta
                    .file_name()
                    .map(|n| n.to_string_lossy().into_owned())
                    .unwrap_or_default();
                ficheros.push((fichero, origen, texto));
            }
        }
        let mut ordenes: Vec<Orden> = Vec::new();
        for (fichero, origen, texto) in ficheros {
            let orden = Orden::leer(&origen, &texto)?;
            let nombre = orden.declaracion.nombre.clone();
            if fichero != format!("{nombre}.json") {
                return Err(format!(
                    "{origen}: the file has to be named after the command ({nombre}.json)"
                ));
            }
            if let Some(otra) = ordenes.iter().find(|o| o.declaracion.nombre == nombre) {
                return Err(format!(
                    "{origen}: the command `{nombre}` is repeated (it is already in {})",
                    otra.origen
                ));
            }
            ordenes.push(orden);
        }
        ordenes.sort_by(|a, b| a.declaracion.nombre.cmp(&b.declaracion.nombre));
        // D-140: un nombre mal escrito en `x-receipt-of` diría que hay que repetir una orden que no existe.
        for o in &ordenes {
            for c in o.campos() {
                let Some(de) = c.recibo_de else { continue };
                if !ordenes.iter().any(|x| x.declaracion.nombre == de) {
                    return Err(format!(
                        "{}: field `{}` says it is a receipt of `{de}` ({X_RECIBO_DE}), which is not a declared \
                         command",
                        o.origen, c.nombre
                    ));
                }
            }
        }
        Ok(Catalogo { ordenes })
    }

    /// Por nombre; admite `-` por `_` (`operacion-falsa` es `operacion_falsa`).
    pub fn buscar(&self, nombre: &str) -> Option<&Orden> {
        let nombre = nombre.replace('-', "_");
        self.ordenes.iter().find(|o| o.declaracion.nombre == nombre)
    }

    /// En el orden de sus nombres.
    pub fn ordenes(&self) -> &[Orden] {
        &self.ordenes
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;
    use serde_json::json;

    fn falsa_texto() -> String {
        std::fs::read_to_string(
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../pruebas/commands/operacion_falsa.json"),
        )
        .unwrap()
    }

    fn falsa() -> Orden {
        Orden::leer("operacion_falsa.json", &falsa_texto()).unwrap()
    }

    fn base() -> std::path::PathBuf {
        std::env::temp_dir()
    }

    #[test]
    fn las_declaraciones_de_serie_se_cargan_y_se_imprime_esta() {
        let c = Catalogo::cargar(None).unwrap();
        let nombres: Vec<&str> = c
            .ordenes()
            .iter()
            .map(|o| o.declaracion.nombre.as_str())
            .collect();
        assert!(nombres.contains(&"prints"), "{nombres:?}");
        assert_eq!(DECLARACIONES_DE_SERIE.len(), nombres.len());
        assert!(c.buscar("prints").is_some());
        let extra = Path::new(env!("CARGO_MANIFEST_DIR")).join("../pruebas/commands");
        let c = Catalogo::cargar(Some(&extra)).unwrap();
        assert!(c.buscar("operacion-falsa").is_some() && c.buscar("operacion_falsa").is_some());
        assert!(c.buscar("not_found").is_none());
    }

    #[test]
    fn los_campos_con_x_papel_van_a_entradas_y_el_resto_a_parametros() {
        let p = falsa()
            .armar_peticion(
                &json!({ "mode": "tarda", "seconds": 1.5, "test_part": "p/a.stl",
                         "extras": ["b.txt", "c/d.txt"] }),
                &base(),
            )
            .unwrap();
        assert_eq!(
            p,
            json!({ "format": "talos-request/1", "command": "operacion_falsa",
                "inputs": [ { "role": "extra", "path": "b.txt" }, { "role": "extra", "path": "c/d.txt" },
                              { "role": "test_part", "path": "p/a.stl" } ],
                "parameters": { "mode": "tarda", "seconds": 1.5 } })
        );
        // La petición montada la acepta el núcleo tal cual.
        crate::Peticion::leer(p.to_string().as_bytes()).unwrap();
    }

    #[test]
    fn la_peticion_no_depende_del_orden_de_los_argumentos() {
        let o = falsa();
        let a = o
            .armar_peticion(
                &json!({ "test_part": "a", "mode": "tarda", "extras": ["x"] }),
                &base(),
            )
            .unwrap();
        let b = o
            .armar_peticion(
                &json!({ "extras": ["x"], "mode": "tarda", "test_part": "a" }),
                &base(),
            )
            .unwrap();
        assert_eq!(a.to_string(), b.to_string());
    }

    #[test]
    fn argumentos_que_no_cumplen_dicen_que_campo_y_por_que() {
        let o = falsa();
        let casos = [
            (json!({ "mode": "tarda", "excess": 1 }), "excess"),
            (json!({ "mode": "tarda", "seconds": "uno" }), "seconds"),
            (json!({ "mode": "inventado" }), "mode"),
            (json!({ "seconds": 1 }), "mode"),
            (json!({ "mode": "tarda", "seconds": 601 }), "seconds"),
            (
                json!({ "mode": "tarda", "test_part": "../fuera.stl" }),
                "test_part",
            ),
            (
                json!({ "mode": "tarda", "test_part": "/etc/passwd" }),
                "test_part",
            ),
            (
                json!({ "mode": "tarda", "extras": ["a", "b/../../c"] }),
                "extras",
            ),
            (json!({ "mode": "tarda", "extras": ["a", 3] }), "extras"),
        ];
        for (args, campo) in casos {
            let e = o.armar_peticion(&args, &base()).unwrap_err();
            assert_eq!(e.campo.as_deref(), Some(campo), "{args} → {e:?}");
            assert!(e.motivo.contains(campo), "{args} → {}", e.motivo);
        }
        let e = o.armar_peticion(&json!([1]), &base()).unwrap_err();
        assert_eq!(e.campo, None);
    }

    #[test]
    fn la_carpeta_base_tiene_que_ser_absoluta_y_existir() {
        let o = falsa();
        let args = json!({ "mode": "tarda" });
        for mala in ["relativa", "/no/existe/de/verdad"] {
            let e = o.armar_peticion(&args, Path::new(mala)).unwrap_err();
            assert_eq!(e.campo.as_deref(), Some("base_folder"), "{mala}");
        }
        let fichero = Path::new(env!("CARGO_MANIFEST_DIR")).join("Cargo.toml");
        let e = o.armar_peticion(&args, &fichero).unwrap_err();
        assert_eq!(e.campo.as_deref(), Some("base_folder"));
    }

    #[test]
    fn los_campos_salen_de_la_declaracion() {
        let o = falsa();
        let campos = o.campos();
        let nombres: Vec<&str> = campos.iter().map(|c| c.nombre).collect();
        assert_eq!(
            nombres,
            [
                "etiqueta",
                "extras",
                "mode",
                "pasos",
                "seconds",
                "test_part"
            ]
        );
        let modo = campos.iter().find(|c| c.nombre == "mode").unwrap();
        assert!(modo.obligatorio && modo.papel.is_none());
        let extras = campos.iter().find(|c| c.nombre == "extras").unwrap();
        assert_eq!(extras.papel, Some("extra"));
        assert!(!extras.obligatorio);
    }

    #[test]
    fn declaraciones_malas_se_rechazan_con_su_motivo() {
        let buena: Value = serde_json::from_str(&falsa_texto()).unwrap();
        let mut malas: Vec<(Value, &str)> = vec![];
        let mut con = |f: &dyn Fn(&mut Value), motivo: &'static str| {
            let mut v = buena.clone();
            f(&mut v);
            malas.push((v, motivo));
        };
        con(&|v| v["excess"] = json!(1), "command.schema.json");
        con(&|v| v["name"] = json!("status"), "is reserved");
        con(&|v| v["name"] = json!("convert"), "is reserved");
        con(&|v| v["name"] = json!("Mal"), "command.schema.json");
        // Desde command.schema.json v0.4 (D-032), entrada.type es const «object»: lo rechaza el esquema.
        con(&|v| v["input"]["type"] = json!("array"), "/input/type");
        // D-032 (M3, M4 de docs/revisiones/2026-11-29-orden-y-mcp.md): entrada cerrada y x-role solo en
        // properties.<campo>, de tipo ruta, sin $ref.
        con(
            &|v| v["input"]["additionalProperties"] = json!(true),
            "additionalProperties",
        );
        con(
            &|v| {
                v["input"]
                    .as_object_mut()
                    .unwrap()
                    .remove("additionalProperties");
            },
            "additionalProperties",
        );
        con(
            &|v| v["input"]["additionalProperties"] = json!({ "type": "string", "x-role": "otra" }),
            "additionalProperties",
        );
        con(
            &|v| {
                v["input"]["$defs"] = json!({ "f": { "type": "string", "x-role": "test_part" } });
                v["input"]["properties"]["test_part"] = json!({ "$ref": "#/$defs/f" });
            },
            "x-role outside",
        );
        // Desde command.schema.json de 733817a (R4), patternProperties ya no vale en entrada: lo dice el esquema.
        con(
            &|v| {
                v["input"]["patternProperties"] =
                    json!({ "^f_": { "type": "string", "x-role": "pf" } })
            },
            "patternProperties",
        );
        con(
            &|v| {
                v["input"]["oneOf"] = json!([{ "properties": {
                    "otra": { "type": "string", "x-role": "otra" } } }])
            },
            "x-role outside",
        );
        con(
            &|v| {
                v["input"]["if"] = json!({ "properties": { "mode": { "const": "tarda" } } });
                v["input"]["then"] =
                    json!({ "properties": { "otra": { "type": "string", "x-role": "otra" } } });
            },
            "x-role outside",
        );
        con(
            &|v| {
                v["input"]["properties"]["lista"] =
                    json!({ "type": "array", "items": { "type": "string", "x-role": "lista" } })
            },
            "x-role inside",
        );
        con(
            &|v| v["input"]["properties"]["test_part"]["allOf"] = json!([{ "x-role": "otra" }]),
            "x-role inside",
        );
        con(
            &|v| {
                v["input"]["$defs"] = json!({ "f": { "type": "string" } });
                v["input"]["properties"]["test_part"]["$ref"] = json!("#/$defs/f");
            },
            "$ref",
        );
        con(
            &|v| v["input"]["properties"]["pasos"]["x-role"] = json!("pasos"),
            "has to be a path",
        );
        con(
            &|v| {
                v["input"]["properties"]["test_part"] =
                    json!({ "oneOf": [{ "type": "string" }], "x-role": "test_part" })
            },
            "has to be a path",
        );
        con(
            &|v| v["input"]["properties"]["base_folder"] = json!({ "type": "string" }),
            "base_folder",
        );
        con(
            &|v| v["input"]["properties"]["mode"]["x-role"] = json!("mode"),
            "x-role",
        );
        con(
            &|v| v["input"]["properties"]["etiqueta"]["x-role"] = json!("test_part"),
            "is repeated in another field",
        );
        con(
            &|v| v["input"]["properties"]["test_part"]["x-role"] = json!(""),
            "x-role",
        );
        con(
            &|v| {
                v["input"]["properties"]["anidado"] = json!({ "type": "object",
                    "properties": { "r": { "type": "string", "x-role": "r" } } })
            },
            "x-role",
        );
        con(
            &|v| v["input"]["properties"]["seconds"]["minimum"] = json!("cero"),
            "input",
        );
        con(
            &|v| {
                let c = v["codes"][0].clone();
                v["codes"].as_array_mut().unwrap().push(c)
            },
            "is repeated",
        );
        for (v, motivo) in malas {
            let e = Orden::leer("x.json", &v.to_string()).unwrap_err();
            assert!(e.contains(motivo), "esperaba «{motivo}» en: {e}");
            assert!(e.contains("x.json"), "{e}");
        }
        for basura in ["", "{", "\u{0}", "[]"] {
            assert!(Orden::leer("x.json", basura).is_err());
        }
    }

    /// D-032 en la carga del núcleo, sin el esquema delante (que ya rechaza parte de esto): cada mutante de la entrada
    /// se rechaza también por la comprobación propia, con su motivo. R4: `patternProperties`, aunque no lleve `x-role`.
    #[test]
    fn la_comprobacion_propia_de_la_entrada_rechaza_sin_el_esquema() {
        let buena: Value = serde_json::from_str(&falsa_texto()).unwrap();
        let entrada = buena["input"].clone();
        assert_eq!(comprobar_entrada(&entrada), Ok(()));
        let mutantes: Vec<(Value, &str)> = vec![
            (
                json!({ "additionalProperties": true }),
                "additionalProperties",
            ),
            (
                json!({ "patternProperties": { "^wait_s$": { "type": "number" } } }),
                "patternProperties",
            ),
            (
                json!({ "patternProperties": { ".*": {} } }),
                "patternProperties",
            ),
            (json!({ "patternProperties": {} }), "patternProperties"),
            (
                json!({ "$defs": { "f": { "type": "string", "x-role": "f" } } }),
                "x-role outside",
            ),
            (
                json!({ "allOf": [{ "properties": { "o": { "type": "string", "x-role": "o" } } }] }),
                "x-role outside",
            ),
            (
                json!({ "properties": { "base_folder": { "type": "string" } } }),
                "MCP adapter",
            ),
            (
                json!({ "properties": { "l": { "type": "array", "items": { "type": "string", "x-role": "l" } } } }),
                "x-role inside",
            ),
            (
                json!({ "properties": { "r": { "type": "string", "$ref": "#/$defs/f", "x-role": "r" } } }),
                "$ref",
            ),
            (
                json!({ "properties": { "n": { "type": "integer", "x-role": "n" } } }),
                "has to be a path",
            ),
            (
                json!({ "properties": { "p": { "type": "string", "x-role": "test_part" } } }),
                "is repeated",
            ),
        ];
        for (cambio, motivo) in mutantes {
            let mut e = entrada.clone();
            for (k, v) in cambio.as_object().unwrap() {
                if k == "properties" {
                    for (campo, esquema) in v.as_object().unwrap() {
                        e["properties"][campo] = esquema.clone();
                    }
                } else {
                    e[k] = v.clone();
                }
            }
            let error = comprobar_entrada(&e).unwrap_err();
            assert!(
                error.contains(motivo),
                "{cambio}: esperaba «{motivo}» en: {error}"
            );
        }
    }

    #[test]
    fn una_carpeta_extra_suma_ordenes_y_rechaza_choques_y_nombres_cambiados() {
        let dir = std::env::temp_dir().join(format!("talos-decl-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("operacion_falsa.json"), falsa_texto()).unwrap();
        std::fs::write(dir.join("README.txt"), "no es json").unwrap();
        let c = Catalogo::cargar(Some(&dir)).unwrap();
        assert!(c.buscar("operacion_falsa").is_some() && c.buscar("prints").is_some());
        assert!(c.buscar("operacion-falsa").is_some());
        let mut nombres: Vec<&str> = c
            .ordenes()
            .iter()
            .map(|o| o.declaracion.nombre.as_str())
            .collect();
        let antes = nombres.clone();
        nombres.sort();
        assert_eq!(nombres, antes, "en el orden de sus nombres");

        std::fs::write(dir.join("otro_nombre.json"), falsa_texto()).unwrap();
        let e = Catalogo::cargar(Some(&dir)).unwrap_err();
        assert!(e.contains("otro_nombre.json"), "{e}");
        std::fs::remove_file(dir.join("otro_nombre.json")).unwrap();

        let se: Value = serde_json::from_str(DECLARACIONES_DE_SERIE[0].1).unwrap();
        let nombre = se["name"].as_str().unwrap();
        std::fs::write(dir.join(format!("{nombre}.json")), se.to_string()).unwrap();
        let e = Catalogo::cargar(Some(&dir)).unwrap_err();
        assert!(e.contains("is repeated"), "{e}");
        std::fs::remove_file(dir.join(format!("{nombre}.json"))).unwrap();

        std::fs::write(dir.join("rota.json"), "{").unwrap();
        assert!(Catalogo::cargar(Some(&dir)).is_err());
        assert!(Catalogo::cargar(Some(&dir.join("no-existe"))).is_err());
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
