//! La orden genérica (D-007): de los argumentos de quien llama, por la terminal o por el MCP, al trabajo en la
//! cola, con la declaración de la orden. Las dos caras pasan por aquí; ninguna tiene reglas propias.

use std::path::Path;
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use talos_contrato::{forma, Catalogo, Orden};

use crate::consulta::{self, ESPERA_MAX};
use crate::ejecutores::{Ejecutor, Ejecutores};
use crate::lanzar::{lanzar, CarpetaBase, Lanzamiento, Raiz};
use crate::trabajo::{codigos_nucleo, Respuesta};
use crate::Nucleo;

pub const FORMATO_EXPLICACION: &str = "talos-explicacion/2";
/// Herramientas MCP como mucho (D-007), contando las fijas.
pub const HERRAMIENTAS_MAX: usize = 10;

/// Las declaraciones de serie más las de `extra` (`TALOS_ORDENES_EXTRA`).
pub fn catalogo(extra: Option<&Path>) -> Result<Catalogo, Respuesta> {
    Catalogo::cargar(extra).map_err(|e| {
        Respuesta::error(
            "declaraciones_invalidas",
            format!("The command declarations are not valid: {e}."),
        )
    })
}

/// Lee el fichero de ejecutores (su contenido, o por qué no se pudo leer).
pub fn leer_ejecutores(bytes: &Result<Vec<u8>, String>) -> Result<Ejecutores, Respuesta> {
    bytes
        .as_ref()
        .map_err(String::clone)
        .and_then(|b| Ejecutores::leer(b))
        .map_err(|e| {
            Respuesta::error(
                "ejecutores_invalidos",
                format!("Invalid executors file: {e}"),
            )
        })
}

/// El ejecutor de una orden declarada: tiene que estar y ser de la versión de su declaración.
pub fn ejecutor_de(orden: &Orden, ejecutores: &Ejecutores) -> Result<Ejecutor, Respuesta> {
    let d = &orden.declaracion;
    match ejecutores.ordenes.get(&d.nombre) {
        Some(e) if e.version == d.version => Ok(e.clone()),
        Some(e) => Err(Respuesta::error(
            "orden_sin_ejecutor",
            format!(
                "The command `{}` is declared with version {} ({}) and the executors file has it with version {}.",
                d.nombre, d.version, orden.origen, e.version
            ),
        )),
        None => Err(Respuesta::error(
            "orden_sin_ejecutor",
            format!(
                "The command `{}` is declared ({}, version {}) but the executors file does not have it.",
                d.nombre, orden.origen, d.version
            ),
        )),
    }
}

/// Lo que se puede llamar con estos ejecutores. Una orden con ejecutor de otra versión que su declaración no deja
/// seguir (configuración inválida); una sin ejecutor solo queda fuera.
pub struct Disponibles<'a> {
    pub ordenes: Vec<&'a Orden>,
    pub sin_ejecutor: Vec<&'a Orden>,
}

pub fn disponibles<'a>(
    cat: &'a Catalogo,
    ejecutores: &Ejecutores,
) -> Result<Disponibles<'a>, Respuesta> {
    let mut d = Disponibles {
        ordenes: vec![],
        sin_ejecutor: vec![],
    };
    for orden in cat.ordenes() {
        if ejecutores.ordenes.contains_key(&orden.declaracion.nombre) {
            ejecutor_de(orden, ejecutores)?;
            d.ordenes.push(orden);
        } else {
            d.sin_ejecutor.push(orden);
        }
    }
    Ok(d)
}

/// Las órdenes que sirve el adaptador MCP, más `fijas` herramientas suyas: como mucho [`HERRAMIENTAS_MAX`].
pub fn para_mcp<'a>(
    cat: &'a Catalogo,
    ejecutores: &Ejecutores,
    fijas: usize,
) -> Result<Disponibles<'a>, Respuesta> {
    let d = disponibles(cat, ejecutores)?;
    if d.ordenes.len() + fijas > HERRAMIENTAS_MAX {
        let nombres: Vec<&str> = d
            .ordenes
            .iter()
            .map(|o| o.declaracion.nombre.as_str())
            .collect();
        return Err(Respuesta::error(
            "demasiadas_ordenes",
            format!(
                "There are {} commands with an executor ({}) and {fijas} fixed tools: more than {HERRAMIENTAS_MAX}.",
                nombres.len(),
                nombres.join(", ")
            ),
        ));
    }
    Ok(d)
}

/// `uso_incorrecto` para un nombre que no es de ninguna orden declarada, con la lista de las que hay.
pub fn no_declarada(cat: &Catalogo, nombre: &str) -> Respuesta {
    let hay: Vec<&str> = cat
        .ordenes()
        .iter()
        .map(|o| o.declaracion.nombre.as_str())
        .collect();
    Respuesta::error(
        "uso_incorrecto",
        format!(
            "“{nombre}” is not a declared command (there are: {}). Usage: talos <command> <arguments.json | -> \
             [--esperar S] [--hasta-acabar] [--reintentar] · talos explicar [<command>] · talos lanzar | estado | \
             cancelar.",
            hay.join(", ")
        ),
    )
}

pub struct Llamada<'a> {
    /// Nombre de la orden (`se-imprime` o `se_imprime`).
    pub orden: &'a str,
    pub argumentos: &'a Value,
    /// Absoluta: las rutas de los campos con `x-papel` son relativas a ella.
    pub carpeta_base: &'a Path,
    /// Raíces permitidas del servidor MCP, abiertas al arrancar (D-029, D-038): `carpeta_base` se abre bajando desde
    /// una de ellas. `None` = sin raíces (la terminal: la base es la carpeta actual).
    pub raices: Option<&'a [Raiz]>,
    /// Contenido del fichero de ejecutores, o por qué no se pudo leer.
    pub ejecutores: Result<Vec<u8>, String>,
    pub reintentar: bool,
    /// Cuánto esperar al recibo, contado desde que empieza la llamada (como mucho [`ESPERA_MAX`]).
    pub esperar: Duration,
    /// Esperar al recibo sin límite (para personas y pruebas); con el disco lleno vuelve con `sin_espacio` (B4).
    pub hasta_acabar: bool,
}

/// La lista de raíces para los mensajes (las ya resueltas: son del servidor, no de fuera).
pub fn lista_de_raices(raices: &[Raiz]) -> String {
    raices
        .iter()
        .map(|r| r.ruta.display().to_string())
        .collect::<Vec<_>>()
        .join(", ")
}

/// Abre la carpeta base de una llamada. Sin raíces (la terminal), la carpeta tal cual. Con raíces (MCP, D-038):
/// primero el texto (absoluta, sin `..` y bajo el texto de una raíz, como se dio o resuelta), sin tocar el disco; y
/// después se abre bajando desde el descriptor de esa raíz, sin salir de ella. Desde el descriptor que se devuelve se
/// abren luego las entradas (D-030). Los mensajes no dicen a qué resuelve nada de fuera (R8).
fn abrir_base(carpeta: &Path, raices: Option<&[Raiz]>) -> Result<CarpetaBase, Respuesta> {
    let Some(raices) = raices else {
        talos_contrato::declaracion::comprobar_carpeta_base(carpeta)
            .map_err(|e| Respuesta::error("argumentos_invalidos", e.motivo))?;
        return CarpetaBase::abrir(carpeta).map_err(|e| {
            Respuesta::error(
                "argumentos_invalidos",
                format!(
                    "The field `carpeta_base` ({}) cannot be opened as a folder: {e}.",
                    carpeta.display()
                ),
            )
        });
    };
    let sin_subir = !carpeta
        .components()
        .any(|c| c == std::path::Component::ParentDir);
    // La raíz más concreta de las que casan por texto (raíces anidadas).
    let elegida = raices
        .iter()
        .flat_map(|r| [(r, &r.dada), (r, &r.ruta)])
        .filter(|(_, texto)| carpeta.is_absolute() && sin_subir && carpeta.starts_with(texto))
        .max_by_key(|(_, texto)| texto.components().count());
    let Some((raiz, texto)) = elegida else {
        return Err(Respuesta::error(
            "carpeta_base_no_permitida",
            format!(
                "The base folder {} is not an absolute path, without `..`, inside an allowed root of this server: \
                 {}.",
                carpeta.display(),
                lista_de_raices(raices)
            ),
        ));
    };
    let rel = carpeta
        .strip_prefix(texto)
        .expect("starts_with has just said yes");
    CarpetaBase::bajo_raiz(raiz, rel).map_err(|e| {
        if e.kind() == std::io::ErrorKind::InvalidInput {
            Respuesta::error(
                "carpeta_base_no_permitida",
                format!(
                    "The base folder {} leaves the root {} through a symbolic link: it has to be inside an allowed \
                     root of this server ({}).",
                    carpeta.display(),
                    raiz.ruta.display(),
                    lista_de_raices(raices)
                ),
            )
        } else {
            Respuesta::error(
                "argumentos_invalidos",
                format!(
                    "The field `carpeta_base` ({}) is not a folder that exists inside the root {}: {e}.",
                    carpeta.display(),
                    raiz.ruta.display()
                ),
            )
        }
    })
}

/// Monta la petición con la declaración, la lanza y espera lo pedido. Devuelve el recibo, el estado «en curso» o el
/// error sin trabajo.
pub fn llamar(n: &Nucleo, cat: &Catalogo, l: Llamada<'_>) -> Respuesta {
    let fin = Instant::now() + l.esperar.min(ESPERA_MAX);
    let Some(orden) = cat.buscar(l.orden) else {
        return no_declarada(cat, l.orden);
    };
    let ejecutores = match leer_ejecutores(&l.ejecutores) {
        Ok(e) => e,
        Err(r) => return r,
    };
    if let Err(r) = ejecutor_de(orden, &ejecutores) {
        return r;
    }
    let base = match abrir_base(l.carpeta_base, l.raices) {
        Ok(b) => b,
        Err(r) => return r,
    };
    let peticion = match orden.armar_peticion(l.argumentos, l.carpeta_base) {
        Ok(p) => p,
        Err(e) => return Respuesta::error("argumentos_invalidos", e.motivo),
    };
    let bytes = serde_json::to_vec(&peticion).expect("a request always converts to JSON");
    let r = lanzar(
        n,
        Lanzamiento {
            peticion: &bytes,
            ejecutores: l.ejecutores,
            cwd: l.carpeta_base,
            base: Some(&base),
            catalogo: cat,
            raices: l.raices,
            reintentar: l.reintentar,
        },
    );
    let id = match &r {
        Respuesta::Estado(v) => match v["id_trabajo"].as_str() {
            Some(id) => id.to_string(),
            None => return r,
        },
        _ => return r,
    };
    if l.hasta_acabar {
        loop {
            // De segundo en segundo: `estado` espera su plazo entero aunque vea el disco lleno.
            match consulta::estado(n, &id, Duration::from_secs(1)) {
                // B4: con el disco lleno no se espera para siempre sin decir nada: se devuelve el estado
                // `sin_espacio`, que dice qué hacer (y la terminal sale con 75, «vuelve a preguntar»).
                Respuesta::Estado(v) if v["estado"] == "sin_espacio" => {
                    return Respuesta::Estado(v)
                }
                Respuesta::Estado(_) => {}
                otra => return otra,
            }
        }
    }
    let ahora = Instant::now();
    if ahora >= fin {
        return r;
    }
    consulta::estado(n, &id, fin - ahora)
}

/// Lo que se puede pedir entero con `detalle` en `explicar`.
pub const DETALLES: [&str; 4] = ["codigos", "datos", "conjunto", "codigos_nucleo"];
const MAS_LISTA: &str = "The manual of one command, with `orden`: only the one you are going to call is needed. The \
                         codes common to all of them (memoria, caida, cancelado…), with detalle `codigos_nucleo`.";
const MAS_ORDEN: &str =
    "The receipt gives, in `mensaje`, the sentence for its code and, if it could not be checked, \
     `que_si_funcionaria`. With detalle: `codigos` (all of them, with their sentence and what would make it work), \
     `datos` (what each field of the receipt's `datos` is) and `codigos_nucleo` (those common to all commands: \
     memoria, caida, cancelado…).";
const MAS_CONJUNTO: &str = " And `conjunto`: the fields of that file.";

/// Que la orden lee un conjunto: sus campos se le piden a ella (D-123).
fn lee_un_conjunto(o: &Orden) -> bool {
    o.campos().iter().any(|c| c.papel == Some("conjunto"))
}

/// `explicar`: sin orden, las que se pueden llamar con estos ejecutores; con orden, lo que hace falta para llamarla y
/// entender lo que contesta; con `detalle`, una de [`DETALLES`] entera. Todo sale de los ficheros de contrato.
pub fn explicar(
    cat: &Catalogo,
    ejecutores: &Result<Vec<u8>, String>,
    orden: Option<&str>,
    detalle: Option<&str>,
) -> Respuesta {
    let ejecutores = match leer_ejecutores(ejecutores) {
        Ok(e) => e,
        Err(r) => return r,
    };
    let d = match disponibles(cat, &ejecutores) {
        Ok(d) => d,
        Err(r) => return r,
    };
    let invalido = |m: String| Respuesta::error("argumentos_invalidos", m);
    if let Some(x) = detalle.filter(|x| !DETALLES.contains(x)) {
        return invalido(format!(
            "The field `detalle` is “{x}”, which is not one of {}.",
            DETALLES.join(", ")
        ));
    }
    let orden = match orden.map(|nombre| (nombre, cat.buscar(nombre))) {
        // Por las dos caras igual (B2): es un argumento de explicar, no un uso de la terminal.
        Some((nombre, None)) => {
            let hay: Vec<&str> = cat
                .ordenes()
                .iter()
                .map(|o| o.declaracion.nombre.as_str())
                .collect();
            return invalido(format!(
                "The field `orden` is “{nombre}”, which is not a declared command: there are {}.",
                hay.join(", ")
            ));
        }
        Some((_, o)) => o,
        None => None,
    };
    if detalle == Some("codigos_nucleo") {
        return Respuesta::Explicacion(json!({
            "formato": FORMATO_EXPLICACION, "codigos_nucleo": codigos_nucleo(),
        }));
    }
    let Some(o) = orden else {
        if let Some(x) = detalle {
            return invalido(format!(
                "The field `detalle` with “{x}” belongs to one command: `orden` is missing."
            ));
        }
        let ordenes: Vec<Value> = d
            .ordenes
            .iter()
            .map(|o| {
                let d = &o.declaracion;
                json!({ "nombre": d.nombre, "version": d.version, "descripcion": d.descripcion,
                        "marcas": d.marcas })
            })
            .collect();
        let sin: Vec<&str> = d
            .sin_ejecutor
            .iter()
            .map(|o| o.declaracion.nombre.as_str())
            .collect();
        return Respuesta::Explicacion(json!({
            "formato": FORMATO_EXPLICACION, "ordenes": ordenes, "sin_ejecutor": sin, "mas": MAS_LISTA,
        }));
    };
    let decl = &o.declaracion;
    if let Some(parte) = detalle {
        let entera = match parte {
            "codigos" => json!(decl.codigos),
            "conjunto" if lee_un_conjunto(o) => forma::conjunto(),
            "conjunto" => {
                let leen = cat.ordenes().iter().filter(|o| lee_un_conjunto(o));
                let leen: Vec<&str> = leen.map(|o| o.declaracion.nombre.as_str()).collect();
                return invalido(format!(
                    "The command `{}` does not read an assembly: the detalle `conjunto` belongs to {}.",
                    decl.nombre,
                    leen.join(", ")
                ));
            }
            _ => decl.datos.clone(),
        };
        return Respuesta::Explicacion(json!({
            "formato": FORMATO_EXPLICACION,
            "orden": { "nombre": decl.nombre, "version": decl.version },
            parte: entera,
        }));
    }
    let campos: Vec<Value> = o
        .campos()
        .iter()
        .map(|c| {
            let mut esquema = c.esquema.clone();
            if let Value::Object(m) = &mut esquema {
                m.remove("description");
                m.remove("x-papel");
                m.remove(talos_contrato::declaracion::X_RECIBO_DE);
            }
            json!({ "campo": c.nombre, "descripcion": c.esquema.get("description"), "obligatorio": c.obligatorio,
                    "fichero": c.papel.is_some(), "esquema": esquema })
        })
        .collect();
    let disponible = d
        .ordenes
        .iter()
        .any(|x| x.declaracion.nombre == decl.nombre);
    let mut codigos = json!({});
    for c in decl.codigos.iter().filter(|c| c.retirado != Some(true)) {
        let veredicto = json!(c.veredicto);
        let lista = &mut codigos[veredicto.as_str().expect("a verdict is a text")];
        match lista {
            Value::Array(l) => l.push(json!(c.codigo)),
            _ => *lista = json!([c.codigo]),
        }
    }
    Respuesta::Explicacion(json!({
        "formato": FORMATO_EXPLICACION,
        "orden": { "nombre": decl.nombre, "version": decl.version, "descripcion": decl.descripcion,
                   "marcas": decl.marcas, "disponible": disponible, "campos": campos, "codigos": codigos },
        "mas": format!("{MAS_ORDEN}{}", if lee_un_conjunto(o) { MAS_CONJUNTO } else { "" }),
    }))
}
