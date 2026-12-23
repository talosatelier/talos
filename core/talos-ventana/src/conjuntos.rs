//! §4.2 (la lista de conjuntos) y §4.3 (un conjunto con sus piezas, la malla de cada una y sus fichas).

use std::collections::BTreeSet;
use std::sync::Arc;

use serde_json::{json, Map, Value};

use crate::cotejo::Cotejo;
use crate::proyecto::{registrar, Fallo, Lectura, Leido, NoSeLee, Proyecto, Respuesta, Ubicacion};
use crate::recibos::{self, Cadena, ReciboDelProyecto};

pub const FORMATO_CONJUNTO: &str = "talos-conjunto/1";
pub const FORMATO_PROYECTO: &str = "talos-ventana-proyecto/1";
pub const FORMATO_CONJUNTO_VENTANA: &str = "talos-ventana-conjunto/1";

fn aviso(codigo: &str, ruta: &str, texto: &str) -> Value {
    json!({ "codigo": codigo, "ruta": ruta, "texto": texto })
}

fn cuantos(v: &Value, campo: &str) -> usize {
    v.get(campo).and_then(Value::as_array).map_or(0, Vec::len)
}

fn texto_de_no_se_lee(e: &NoSeLee) -> String {
    match e {
        NoSeLee::RutaNoValida(d) => {
            format!(
                "Not read: it leaves the project through a link or is not a regular file ({d})."
            )
        }
        NoSeLee::NoExiste => "It does not exist.".into(),
        NoSeLee::Ilegible(d) => format!("It cannot be read as JSON ({d})."),
        NoSeLee::DemasiadoGrande => format!(
            "Not read: with it, this request would go over {} MiB read.",
            crate::proyecto::LECTURA_MAX >> 20
        ),
    }
}

/// El código de aviso de lo que no se lee: `demasiado_grande` o `json_ilegible`.
fn codigo_de_no_se_lee(e: &NoSeLee) -> &'static str {
    match e {
        NoSeLee::DemasiadoGrande => "demasiado_grande",
        _ => "json_ilegible",
    }
}

/// §4.2.
pub fn lista(p: &Proyecto) -> Result<Value, Fallo> {
    p.comprobar_viva()?;
    let mut entradas = p.carpeta.listar().map_err(|e| {
        registrar(&format!("the project folder cannot be listed: {e}"));
        Fallo::ProyectoIlegible
    })?;
    entradas.sort_by(|a, b| a.nombre.cmp(&b.nombre));
    let mut l = Lectura::default();
    let mut conjuntos = Vec::new();
    let mut avisos = Vec::new();
    for e in entradas {
        if e.tipo.is_dir() {
            continue;
        }
        let Some(nombre) = e.nombre.to_str() else {
            let visible = e.nombre.to_string_lossy();
            if visible.ends_with(".json") {
                avisos.push(aviso(
                    "nombre_no_valido",
                    &visible,
                    "The name of this file is not UTF-8 text: it is not read.",
                ));
            }
            continue;
        };
        let Some(id) = nombre.strip_suffix(".json") else {
            continue;
        };
        let leido = l.leer(&p.carpeta, nombre);
        let j = match leido.and_then(|j| Ok((j.valor()?, j.sha256.clone()))) {
            Ok((valor, sha256)) => JsonValor { valor, sha256 },
            Err(NoSeLee::NoExiste) => continue, // se borró entre listar y leer
            Err(e) => {
                avisos.push(aviso(
                    codigo_de_no_se_lee(&e),
                    nombre,
                    &texto_de_no_se_lee(&e),
                ));
                continue;
            }
        };
        if j.valor.get("formato").and_then(Value::as_str) != Some(FORMATO_CONJUNTO) {
            continue;
        }
        if !crate::es_id_de_conjunto(id) {
            avisos.push(aviso(
                "nombre_no_valido",
                nombre,
                "This assembly has a file name with characters that are not valid (only letters without accents, \
                 digits, “-” and “_”): it is not listed.",
            ));
            continue;
        }
        conjuntos.push(json!({
            "id": id,
            "ruta": nombre,
            "nombre": j.valor.get("nombre").cloned().unwrap_or(Value::Null),
            "sha256": j.sha256,
            "piezas": cuantos(&j.valor, "piezas"),
            "componentes": cuantos(&j.valor, "componentes"),
            "juntas": cuantos(&j.valor, "juntas"),
            "uniones": cuantos(&j.valor, "uniones"),
        }));
    }
    // Por id, byte a byte (§8.6): por nombre de fichero, `a-b.json` iría antes que `a.json`.
    conjuntos.sort_by(|a, b| a["id"].as_str().cmp(&b["id"].as_str()));
    Ok(json!({
        "formato": FORMATO_PROYECTO,
        "nombre": p.carpeta.ruta.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default(),
        "carpeta": p.carpeta.ruta.to_string_lossy(),
        "conjuntos": conjuntos,
        "avisos": avisos,
    }))
}

/// Un JSON de la lista de §4.2 con su valor.
struct JsonValor {
    valor: Value,
    sha256: String,
}

/// Un conjunto leído del proyecto.
pub struct ConjuntoLeido {
    pub id: String,
    pub ruta: String,
    pub sha256: String,
    pub valor: Value,
    /// El fichero, para servirlo tal cual (§4.3).
    pub leido: Arc<Leido>,
}

impl ConjuntoLeido {
    /// (id, sólido) de cada pieza, en su orden; `None` donde no es texto.
    pub fn piezas(&self) -> Vec<(Option<&str>, Option<&str>)> {
        self.valor
            .get("piezas")
            .and_then(Value::as_array)
            .map_or(&[][..], Vec::as_slice)
            .iter()
            .map(|p| {
                (
                    p.get("id").and_then(Value::as_str),
                    p.get("solido").and_then(Value::as_str),
                )
            })
            .collect()
    }

    pub fn cadena(&self) -> Cadena<'_> {
        Cadena {
            ruta: &self.ruta,
            piezas: self.piezas(),
        }
    }
}

/// El conjunto `id`: `<id>.json` de la raíz del proyecto con `formato` `talos-conjunto/1`. Si no, `NoExiste`.
pub fn leer(p: &Proyecto, l: &mut Lectura, id: &str) -> Result<ConjuntoLeido, Fallo> {
    if !crate::es_id_de_conjunto(id) {
        return Err(Fallo::NoExiste);
    }
    p.comprobar_viva()?;
    let ruta = format!("{id}.json");
    let leido = l.leer(&p.carpeta, &ruta);
    match leido.and_then(|j| Ok((j.valor()?, j))) {
        Ok((valor, j))
            if valor.get("formato").and_then(Value::as_str) == Some(FORMATO_CONJUNTO) =>
        {
            Ok(ConjuntoLeido {
                id: id.to_string(),
                ruta,
                sha256: j.sha256.clone(),
                valor,
                leido: j,
            })
        }
        Ok(_) => Err(Fallo::NoExiste),
        Err(e) => {
            if e != NoSeLee::NoExiste {
                registrar(&format!("{ruta}: cannot be read ({e:?})"));
            }
            Err(Fallo::NoExiste)
        }
    }
}

/// `step` | `stl` por la extensión, sin distinguir mayúsculas; otra, `desconocido`.
pub fn tipo_de_solido(ruta: Option<&str>) -> &'static str {
    let Some(r) = ruta else {
        return "desconocido";
    };
    let r = r.to_ascii_lowercase();
    if r.ends_with(".step") {
        "step"
    } else if r.ends_with(".stl") {
        "stl"
    } else {
        "desconocido"
    }
}

fn no_disponible(motivo: &str) -> Value {
    let texto = match motivo {
        "solido_no_existe" => {
            "The file with this part's solid is not in the project: without it there is no mesh to show."
        }
        "sin_estado" => {
            "No state folder was given (--estado): without it there is nowhere to look for the mesh that `medir` \
             made."
        }
        "sin_medir" => {
            "This part has no up-to-date `medir` result yet: without it there is no mesh to show."
        }
        "malla_borrada" => {
            "The mesh that `medir` made is no longer in the state folder: the part has to be measured again."
        }
        "malla_distinta" => {
            "The mesh in the state folder is not the one the `medir` receipt names (its fingerprint does not match): \
             it is not shown."
        }
        "stl_no_binario" => {
            "The STL is not binary or is cut short (its size does not match its number of triangles): it is not \
             shown."
        }
        "tipo_desconocido" => "The solid is neither .step nor .stl: there is no known way to get its mesh.",
        "demasiado_grande" => {
            "A `medir` receipt of this part could not be read: with it, this request would go over the read limit. \
             Without it there is no way to know which mesh to show."
        }
        _ => {
            "The path is not valid: it is absolute, goes up with `..`, leaves its folder through a link or is not a \
             regular file. It is not read."
        }
    };
    json!({ "disponible": false, "motivo": motivo, "texto": texto })
}

/// El recibo de `medir` del que sale la malla de una pieza STEP (§4.3): cotejo `publicado`, una entrada `solido` con
/// la ruta y la huella de hoy del sólido, y `datos.malla.generada == true`. Si hay varios, el más reciente. `Err` si
/// uno que podría serlo, igual de reciente o más, no cupo en el tope de la petición (§8.12).
fn recibo_de_medir<'a>(
    recibos: &'a [ReciboDelProyecto],
    solido: &str,
    huella: &str,
) -> Result<Option<&'a ReciboDelProyecto>, ()> {
    // De un recibo que no se leyó solo se guardaron sus entradas (sin `datos`): podría ser el bueno.
    let generada = |r: &ReciboDelProyecto| {
        r.valor.pointer("/datos/malla/generada") == Some(&Value::Bool(true))
    };
    let de_la_pieza = |r: &&ReciboDelProyecto| {
        r.orden() == Some("medir")
            && (!r.leido || generada(r))
            && r.entradas().iter().any(|e| {
                e.get("papel").and_then(Value::as_str) == Some("solido")
                    && e.get("ruta").and_then(Value::as_str) == Some(solido)
                    && match e.get("sha256").and_then(Value::as_str) {
                        Some(s) => s == huella,
                        None => !r.leido,
                    }
            })
    };
    let mejor = recibos
        .iter()
        .filter(de_la_pieza)
        .filter(|r| r.cotejo == Cotejo::Publicado)
        .max_by(|a, b| {
            (a.generado_ms(), std::cmp::Reverse(&a.ruta))
                .cmp(&(b.generado_ms(), std::cmp::Reverse(&b.ruta)))
        });
    let sin_leer = recibos
        .iter()
        .filter(de_la_pieza)
        .filter(|r| r.cotejo == Cotejo::NoCabe)
        .map(ReciboDelProyecto::generado_ms)
        .max();
    match (mejor, sin_leer) {
        (Some(m), Some(n)) if n >= m.generado_ms() => Err(()),
        (None, Some(_)) => Err(()),
        (m, _) => Ok(m),
    }
}

/// La malla que escribió `medir` para un sólido STEP de huella `huella`.
fn malla_de_medir(
    p: &Proyecto,
    recibos: &[ReciboDelProyecto],
    solido: &str,
    huella: &str,
) -> Value {
    let r = match recibo_de_medir(recibos, solido, huella) {
        Ok(Some(r)) => r,
        Ok(None) => return no_disponible("sin_medir"),
        Err(()) => return no_disponible("demasiado_grande"),
    };
    p.dar_recibo(&r.id, &r.ruta);
    // Es la única lectura de `datos`, y es para localizar un fichero (§4.3).
    let malla = r.valor.pointer("/datos/malla");
    let ruta = malla.and_then(|m| m.get("ruta")).and_then(Value::as_str);
    let Some(ruta) = ruta.filter(|r| crate::es_ruta_aceptable(r)) else {
        registrar(&format!(
            "{}: datos.malla.ruta is not a relative path without `..`: not opened",
            r.ruta
        ));
        return no_disponible("ruta_no_valida");
    };
    // El cotejo «publicado» ya ha comprobado que `id_trabajo` son 64 hexadecimales.
    let Some(id_trabajo) = r.valor.get("id_trabajo").and_then(Value::as_str) else {
        return no_disponible("sin_medir");
    };
    let abierto = p
        .carpeta_de_trabajo(id_trabajo)
        .and_then(|t| t.abrir_fichero(ruta));
    let mut f = match abierto {
        Ok(f) => f,
        Err(e) => {
            return match NoSeLee::de_apertura(&e) {
                NoSeLee::RutaNoValida(_) => {
                    registrar(&format!(
                        "{}: the job's mesh leaves its folder or is not a regular file ({e})",
                        r.ruta
                    ));
                    no_disponible("ruta_no_valida")
                }
                _ => no_disponible("malla_borrada"),
            }
        }
    };
    let Ok(h) = p.huellas.de(&mut f) else {
        return no_disponible("malla_borrada");
    };
    if malla.and_then(|m| m.get("sha256")).and_then(Value::as_str) != Some(h.sha256.as_str()) {
        return no_disponible("malla_distinta");
    }
    let Some(triangulos) = crate::stl::triangulos(&f, h.bytes) else {
        return no_disponible("stl_no_binario");
    };
    p.dar_malla(
        &h.sha256,
        Ubicacion::Trabajo {
            id: id_trabajo.to_string(),
            ruta: ruta.to_string(),
        },
    );
    let tolerancia = malla
        .and_then(|m| m.get("tolerancia_mm"))
        .filter(|t| t.is_number())
        .cloned()
        .unwrap_or(Value::Null);
    json!({
        "disponible": true, "id": h.sha256, "origen": "medir", "sistema": "pieza",
        "triangulos": triangulos, "bytes": h.bytes, "tolerancia_mm": tolerancia, "recibo": r.id,
    })
}

/// (`solido`, `malla`) de una pieza del conjunto de la cadena `c`. Sus recibos de `medir` se cargan la primera vez
/// que hacen falta (y sus avisos van a `avisos`).
fn pieza(
    p: &Proyecto,
    l: &mut Lectura,
    c: &Cadena<'_>,
    solido: Option<&str>,
    recibos: &mut Option<Vec<ReciboDelProyecto>>,
    avisos: &mut Vec<Value>,
) -> Result<(Value, Value), Fallo> {
    let tipo = tipo_de_solido(solido);
    let sin_solido = |motivo: &str| {
        (
            json!({ "ruta": solido, "tipo": tipo, "existe": false, "sha256": null, "bytes": null }),
            no_disponible(motivo),
        )
    };
    let Some(ruta) = solido.filter(|s| crate::es_ruta_aceptable(s)) else {
        registrar(&format!(
            "solid {solido:?}: the path is not relative without `..`: not opened"
        ));
        return Ok(sin_solido("ruta_no_valida"));
    };
    let mut f = match p.carpeta.abrir_fichero(ruta) {
        Ok(f) => f,
        Err(e) => {
            return Ok(match NoSeLee::de_apertura(&e) {
                NoSeLee::RutaNoValida(d) => {
                    registrar(&format!("solid {ruta}: not opened ({d})"));
                    sin_solido("ruta_no_valida")
                }
                _ => sin_solido("solido_no_existe"),
            })
        }
    };
    let h = match p.huellas.de(&mut f) {
        Ok(h) => h,
        Err(e) => {
            registrar(&format!("solid {ruta}: cannot be read ({e})"));
            return Ok(sin_solido("solido_no_existe"));
        }
    };
    let s =
        json!({ "ruta": ruta, "tipo": tipo, "existe": true, "sha256": h.sha256, "bytes": h.bytes });
    let malla = match tipo {
        "stl" => match crate::stl::triangulos(&f, h.bytes) {
            Some(n) => {
                p.dar_malla(&h.sha256, Ubicacion::Proyecto(ruta.to_string()));
                json!({
                    "disponible": true, "id": h.sha256, "origen": "solido_stl", "sistema": "pieza",
                    "triangulos": n, "bytes": h.bytes, "tolerancia_mm": null, "recibo": null,
                })
            }
            None => no_disponible("stl_no_binario"),
        },
        "step" if p.estado.is_none() => no_disponible("sin_estado"),
        "step" => {
            if recibos.is_none() {
                *recibos = Some(recibos::cargar(p, l, c, Some("medir"), avisos)?);
            }
            malla_de_medir(p, recibos.as_deref().unwrap_or(&[]), ruta, &h.sha256)
        }
        _ => no_disponible("tipo_desconocido"),
    };
    Ok((s, malla))
}

/// Las fichas de los componentes, por su ruta tal como está escrita en el conjunto. Cada ficha leída sale tal cual: en
/// el mapa va `"ficha": null` y su fichero, en `crudos` (con el camino `["fichas", ruta, "ficha"]`).
fn fichas(
    p: &Proyecto,
    l: &mut Lectura,
    conjunto: &Value,
    crudos: &mut Vec<(Vec<String>, Arc<Leido>)>,
) -> Map<String, Value> {
    let rutas: BTreeSet<&str> = conjunto
        .get("componentes")
        .and_then(Value::as_array)
        .map_or(&[][..], Vec::as_slice)
        .iter()
        .filter_map(|c| c.get("ficha").and_then(Value::as_str))
        .collect();
    let mut fichas = Map::new();
    for ruta in rutas {
        let error =
            |codigo: &str, texto: String| json!({ "error": { "codigo": codigo, "texto": texto } });
        let v = if !crate::es_ruta_aceptable(ruta) {
            error(
                "ruta_no_valida",
                "The path of the datasheet is not valid: it is absolute or goes up with `..`. It is not read.".into(),
            )
        } else {
            match l
                .leer(&p.carpeta, ruta)
                .and_then(|j| j.comprobar().map(|()| j))
            {
                Ok(j) => {
                    let v = json!({ "sha256": j.sha256, "ficha": null });
                    crudos.push((vec!["fichas".into(), ruta.to_string(), "ficha".into()], j));
                    v
                }
                Err(NoSeLee::DemasiadoGrande) => error(
                    "demasiado_grande",
                    texto_de_no_se_lee(&NoSeLee::DemasiadoGrande),
                ),
                Err(NoSeLee::NoExiste) => {
                    error("no_existe", "The datasheet is not in the project.".into())
                }
                Err(e @ NoSeLee::RutaNoValida(_)) => {
                    error("ruta_no_valida", texto_de_no_se_lee(&e))
                }
                Err(e) => error("json_ilegible", texto_de_no_se_lee(&e)),
            }
        };
        fichas.insert(ruta.to_string(), v);
    }
    fichas
}

/// §4.3.
pub fn uno(p: &Proyecto, id: &str) -> Result<Respuesta, Fallo> {
    uno_con(p, &mut Lectura::default(), id)
}

/// §4.3 con lo leído en `l` (las pruebas le dan otro tope).
pub fn uno_con(p: &Proyecto, l: &mut Lectura, id: &str) -> Result<Respuesta, Fallo> {
    let c = leer(p, l, id)?;
    let cadena = c.cadena();
    let mut recibos = None;
    let mut piezas = Vec::new();
    let mut avisos = Vec::new();
    match c.valor.get("piezas") {
        Some(Value::Array(lista)) => {
            for pz in lista {
                let solido = pz.get("solido").and_then(Value::as_str);
                let (s, m) = pieza(p, l, &cadena, solido, &mut recibos, &mut avisos)?;
                piezas.push(json!({
                    "id": pz.get("id").and_then(Value::as_str),
                    "solido": s,
                    "malla": m,
                }));
            }
        }
        _ => avisos.push(aviso(
            "json_ilegible",
            &c.ruta,
            "The assembly's `piezas` field is not a list: there are no parts to show.",
        )),
    }
    let mut crudos = vec![(vec!["conjunto".to_string()], c.leido.clone())];
    let fichas = fichas(p, l, &c.valor, &mut crudos);
    Ok(Respuesta {
        valor: json!({
            "formato": FORMATO_CONJUNTO_VENTANA,
            "id": c.id,
            "ruta": c.ruta,
            "sha256": c.sha256,
            "fichas": fichas,
            "piezas": piezas,
            "avisos": avisos,
            "conjunto": null,
        }),
        crudos,
    })
}

/// §4.4 para el conjunto `id`.
pub fn recibos_de(p: &Proyecto, id: &str) -> Result<Value, Fallo> {
    recibos_de_con(p, &mut Lectura::default(), id)
}

/// §4.4 con lo leído en `l` (las pruebas le dan otro tope).
pub fn recibos_de_con(p: &Proyecto, l: &mut Lectura, id: &str) -> Result<Value, Fallo> {
    let c = leer(p, l, id)?;
    let cadena = c.cadena();
    let mut avisos = Vec::new();
    let suyos = recibos::cargar(p, l, &cadena, None, &mut avisos)?;
    Ok(recibos::lista(p, &c.id, &cadena, &suyos, avisos))
}

#[cfg(test)]
mod pruebas {
    use super::*;
    use crate::carpeta::Carpeta;
    use std::path::PathBuf;

    /// Un proyecto y su estado en una carpeta temporal (se borra al soltarse), con recibos de la forma de los reales
    /// (los de la pata D3, `proyecto/recibos/pata_colgando/*.json`, fuera del repo, validados contra `contracts/recibo.schema.json`).
    struct Banco {
        dir: PathBuf,
        proyecto: PathBuf,
        estado: PathBuf,
    }

    impl Drop for Banco {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }

    fn sha(b: &[u8]) -> String {
        talos_contrato::sha256_hex(b)
    }

    /// 64 hexadecimales distintos para cada `n`.
    fn trabajo(n: u8) -> String {
        format!("{n:02x}").repeat(32)
    }

    impl Banco {
        fn nuevo(nombre: &str) -> Banco {
            let dir = std::env::temp_dir().join(format!(
                "talos-ventana-tope-{nombre}-{}",
                std::process::id()
            ));
            let _ = std::fs::remove_dir_all(&dir);
            let b = Banco {
                proyecto: dir.join("proyecto"),
                estado: dir.join("estado"),
                dir,
            };
            std::fs::create_dir_all(b.estado.join("trabajos")).unwrap();
            std::fs::create_dir_all(&b.proyecto).unwrap();
            b
        }

        fn escribir(&self, rel: &str, bytes: &[u8]) -> u64 {
            let r = self.proyecto.join(rel);
            std::fs::create_dir_all(r.parent().unwrap()).unwrap();
            std::fs::write(&r, bytes).unwrap();
            bytes.len() as u64
        }

        /// El conjunto `c` con la pieza STEP `a` (o el que se diga, con su propia pieza).
        fn conjunto(&self, id: &str, pieza: &str) -> u64 {
            self.escribir(
                &format!("piezas/{pieza}.step"),
                format!("ISO-10303-21; {pieza}\n").as_bytes(),
            );
            let c = json!({
                "formato": "talos-conjunto/1", "nombre": format!("conjunto {id}"),
                "piezas": [{ "id": pieza, "solido": format!("piezas/{pieza}.step"),
                             "colocacion": { "posicion_mm": [0, 0, 0] } }],
                "componentes": [], "uniones": [], "juntas": [], "montaje": []
            });
            self.escribir(
                &format!("{id}.json"),
                serde_json::to_string_pretty(&c).unwrap().as_bytes(),
            )
        }

        #[allow(clippy::too_many_arguments)]
        fn recibo(
            &self,
            orden: &str,
            veredicto: &str,
            id_trabajo: &str,
            generado: &str,
            entradas: Vec<Value>,
            datos: Value,
        ) -> Value {
            let r = json!({
                "alcance": { "medido_sobre": "esta prueba", "no_cubre": ["nada de esto es real"] },
                "codigo": format!("{orden}_{veredicto}"),
                "completo": true,
                "contexto": {
                    "carpeta_base": self.proyecto.to_string_lossy(),
                    "generado": generado,
                    "ruta_detalle": self.estado.join("trabajos").join(id_trabajo).to_string_lossy(),
                    "segundos": 2.212,
                    "segundos_en_cola": 0.015
                },
                "datos": datos,
                "entradas": entradas,
                "formato": "talos-recibo/1",
                "herramientas": [{ "nombre": "talos_trabajadores", "version": "0.1.0" }],
                "id_trabajo": id_trabajo,
                "mensaje": format!("Recibo de prueba de {orden}."),
                "orden": orden,
                "umbrales": {},
                "version_orden": "0.1.0",
                "veredicto": veredicto
            });
            if let Err(e) = talos_contrato::validar_recibo(&r) {
                panic!("el recibo de prueba no cumple contracts/recibo.schema.json: {e:?}");
            }
            r
        }

        fn entrada(&self, papel: &str, rel: &str) -> Value {
            let b = std::fs::read(self.proyecto.join(rel)).unwrap();
            json!({ "papel": papel, "ruta": rel, "sha256": sha(&b), "bytes": b.len() })
        }

        /// Escribe el recibo en el proyecto y, si `publicado`, los mismos bytes en `trabajos/<id>/recibo.json` (como
        /// el núcleo). Devuelve el tamaño del fichero.
        fn poner(&self, rel: &str, recibo: &Value, publicado: bool) -> u64 {
            let b = serde_json::to_string_pretty(recibo).unwrap() + "\n";
            if publicado {
                let id = recibo["id_trabajo"].as_str().unwrap();
                let t = self.estado.join("trabajos").join(id);
                std::fs::create_dir_all(&t).unwrap();
                std::fs::write(t.join("recibo.json"), &b).unwrap();
            }
            self.escribir(rel, b.as_bytes())
        }

        /// Un `medir` de la pieza con su malla en el estado.
        fn medir(&self, rel: &str, pieza: &str, n: u8, generado: &str, publicado: bool) -> u64 {
            let mut malla = vec![b'm'; 80];
            malla.extend_from_slice(&0u32.to_le_bytes());
            let t = self.estado.join("trabajos").join(trabajo(n));
            std::fs::create_dir_all(t.join("salida/malla")).unwrap();
            std::fs::write(t.join("salida/malla/a.stl"), &malla).unwrap();
            let r = self.recibo(
                "medir",
                "pasa",
                &trabajo(n),
                generado,
                vec![self.entrada("solido", &format!("piezas/{pieza}.step"))],
                json!({ "malla": { "cerrada": true, "generada": true, "ruta": "salida/malla/a.stl",
                                   "sha256": sha(&malla), "tolerancia_mm": 0.01, "triangulos": 0 } }),
            );
            self.poner(rel, &r, publicado)
        }

        fn proyecto(&self) -> Proyecto {
            Proyecto::new(
                Carpeta::abrir(&self.proyecto).unwrap(),
                Some(Carpeta::abrir(&self.estado).unwrap()),
                Vec::new(),
            )
        }
    }

    /// Valida `v` contra `contracts/ventana/<nombre>.schema.json`.
    fn validar(nombre: &str, v: &Value) {
        let ruta = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join(format!("../../contracts/ventana/{nombre}.schema.json"));
        let esquema: Value =
            serde_json::from_str(&std::fs::read_to_string(&ruta).unwrap()).unwrap();
        let validador = jsonschema::validator_for(&esquema).unwrap();
        let fallos: Vec<String> = validador.iter_errors(v).map(|e| e.to_string()).collect();
        assert!(fallos.is_empty(), "no cumple {nombre}: {fallos:#?}\n{v:#}");
    }

    /// `datos` de relleno para que un recibo pese unos `n` bytes más.
    fn relleno(n: usize) -> Value {
        json!({ "relleno": "x".repeat(n) })
    }

    fn faltan(v: &Value) -> Vec<String> {
        v["faltan"]
            .as_array()
            .unwrap()
            .iter()
            .map(|f| match f["sobre"]["pieza"].as_str() {
                Some(p) => format!("{}/{p}", f["orden"].as_str().unwrap()),
                None => f["orden"].as_str().unwrap().to_string(),
            })
            .collect()
    }

    fn cotejo_de(v: &Value, ruta: &str) -> String {
        v["recibos"]
            .as_array()
            .unwrap()
            .iter()
            .find(|f| f["ruta"] == ruta)
            .unwrap_or_else(|| panic!("{ruta} no está en la lista: {v:#}"))["cotejo"]
            .as_str()
            .unwrap()
            .to_string()
    }

    fn avisados(v: &Value) -> Vec<String> {
        v["avisos"]
            .as_array()
            .map_or(&[][..], Vec::as_slice)
            .iter()
            .inspect(|a| assert_eq!(a["codigo"], "demasiado_grande", "{a}"))
            .map(|a| a["ruta"].as_str().unwrap().to_string())
            .collect()
    }

    #[test]
    fn un_encaja_que_no_cabe_no_deja_en_verde_uno_mas_viejo_ni_sale_distinto() {
        let b = Banco::nuevo("encaja");
        let mut tope = b.conjunto("c", "a");
        b.medir(
            "recibos/c/a.medir.json",
            "a",
            1,
            "2026-12-01T21:09:19.141+01:00",
            true,
        );
        let c = b.entrada("conjunto", "c.json");
        let viejo = b.recibo(
            "encaja",
            "pasa",
            &trabajo(2),
            "2026-12-01T10:00:00.000+01:00",
            vec![c.clone()],
            json!({}),
        );
        b.poner("recibos/a_viejo/encaja.json", &viejo, true);
        let nuevo = b.recibo(
            "encaja",
            "falla",
            &trabajo(3),
            "2026-12-04T10:00:00.000+01:00",
            vec![c.clone()],
            relleno(20_000),
        );
        b.poner("recibos/z_nuevo/encaja.json", &nuevo, true);
        // Lo más nuevo del conjunto (un aguanta sin publicar) se come casi todo el tope: el encaja nuevo ya no cabe.
        let aguanta = b.recibo(
            "aguanta",
            "pasa",
            &trabajo(4),
            "2026-12-05T10:00:00.000+01:00",
            vec![c],
            relleno(50_000),
        );
        tope += b.poner("recibos/m/aguanta.json", &aguanta, false) + 1000;
        let p = b.proyecto();
        let v = recibos_de_con(&p, &mut Lectura::con_tope(tope), "c").unwrap();
        validar("recibos", &v);
        for ruta in [
            "recibos/z_nuevo/encaja.json",
            "recibos/a_viejo/encaja.json",
            "recibos/c/a.medir.json",
        ] {
            assert_eq!(cotejo_de(&v, ruta), "no_cabe", "{ruta}");
            assert!(avisados(&v).contains(&ruta.to_string()), "{ruta}: {v:#}");
        }
        assert_eq!(cotejo_de(&v, "recibos/m/aguanta.json"), "sin_trabajo");
        let f = faltan(&v);
        assert!(
            f.contains(&"encaja".into()) && f.contains(&"medir/a".into()),
            "{f:?}"
        );
        // De lo que no se leyó no se dice que esté al día.
        for fila in v["recibos"].as_array().unwrap() {
            if fila["cotejo"] == "no_cabe" {
                assert_eq!(fila["al_dia"], false, "{fila}");
            }
        }
        // Con sitio para todo, el encaja que sale es el nuevo (falla) y nada falta por el tope.
        let v = recibos_de_con(&p, &mut Lectura::default(), "c").unwrap();
        assert!(v.get("avisos").is_none(), "{v:#}");
        assert_eq!(cotejo_de(&v, "recibos/z_nuevo/encaja.json"), "publicado");
        assert!(!faltan(&v).contains(&"encaja".into()));
    }

    #[test]
    fn una_copia_publicada_que_no_cabe_da_no_cabe_y_no_tapa_su_hueco() {
        let b = Banco::nuevo("copia");
        let mut tope = b.conjunto("c", "a");
        let encaja = b.recibo(
            "encaja",
            "pasa",
            &trabajo(2),
            "2026-12-01T10:00:00.000+01:00",
            vec![b.entrada("conjunto", "c.json")],
            relleno(10_000),
        );
        // Cabe el recibo, no su copia publicada (los mismos bytes).
        tope += b.poner("recibos/c/encaja.json", &encaja, true) + 500;
        // Más viejo y pequeño, cabría en lo que queda tras no caber la copia: desde el primero que no cabe, ninguno
        // más se lee (§8.12).
        let aguanta = b.recibo(
            "aguanta",
            "pasa",
            &trabajo(3),
            "2026-11-30T10:00:00.000+01:00",
            vec![b.entrada("conjunto", "c.json")],
            json!({}),
        );
        tope += b.poner("recibos/c/aguanta.json", &aguanta, true);
        let p = b.proyecto();
        let v = recibos_de_con(&p, &mut Lectura::con_tope(tope), "c").unwrap();
        validar("recibos", &v);
        assert_eq!(cotejo_de(&v, "recibos/c/encaja.json"), "no_cabe");
        assert_eq!(cotejo_de(&v, "recibos/c/aguanta.json"), "no_cabe");
        let fila = |ruta: &str| {
            v["recibos"]
                .as_array()
                .unwrap()
                .iter()
                .find(|f| f["ruta"] == ruta)
                .unwrap()
                .clone()
        };
        // El encaja se leyó (está al día); el aguanta, no.
        assert_eq!(fila("recibos/c/encaja.json")["al_dia"], true);
        let aguanta = fila("recibos/c/aguanta.json");
        assert_eq!(aguanta["al_dia"], false, "{aguanta}");
        assert_eq!(aguanta["entradas"], json!([]), "{aguanta}");
        assert_eq!(aguanta["veredicto"], Value::Null, "{aguanta}");
        assert_eq!(
            avisados(&v),
            ["recibos/c/encaja.json", "recibos/c/aguanta.json"]
        );
        let f = faltan(&v);
        assert!(
            f.contains(&"encaja".into()) && f.contains(&"aguanta".into()),
            "{f:?}"
        );
    }

    #[test]
    fn una_pieza_cuyo_medir_no_cabe_dice_demasiado_grande_y_no_sin_medir() {
        let b = Banco::nuevo("medir");
        let mut tope = b.conjunto("c", "a");
        b.medir(
            "recibos/c/a.medir.json",
            "a",
            1,
            "2026-12-01T21:09:19.141+01:00",
            true,
        );
        // Un medir más nuevo de otra versión de la pieza (caducado) se come el tope.
        let mut caducado = b.recibo(
            "medir",
            "pasa",
            &trabajo(5),
            "2026-12-03T10:00:00.000+01:00",
            vec![b.entrada("solido", "piezas/a.step")],
            relleno(30_000),
        );
        caducado["entradas"][0]["sha256"] = json!(sha(b"la pieza de antes"));
        tope += b.poner("recibos/viejo/a.medir.json", &caducado, false) + 500;
        let p = b.proyecto();
        let r = uno_con(&p, &mut Lectura::con_tope(tope), "c").unwrap();
        let malla = &r.valor["piezas"][0]["malla"];
        assert_eq!(malla["disponible"], false, "{malla}");
        assert_eq!(malla["motivo"], "demasiado_grande", "{malla}");
        let avisos: Vec<&str> = r.valor["avisos"]
            .as_array()
            .unwrap()
            .iter()
            .map(|a| a["ruta"].as_str().unwrap())
            .collect();
        assert_eq!(avisos, ["recibos/c/a.medir.json"]);
        // Con sitio, la malla sale.
        let r = uno_con(&p, &mut Lectura::default(), "c").unwrap();
        assert_eq!(r.valor["piezas"][0]["malla"]["disponible"], true);
    }

    #[test]
    fn llenar_el_tope_con_recibos_de_otro_conjunto_no_cambia_nada_de_la_respuesta() {
        let b = Banco::nuevo("otro");
        let mut tope = b.conjunto("c", "a");
        b.conjunto("otro", "o");
        tope += b.medir(
            "recibos/c/a.medir.json",
            "a",
            1,
            "2026-12-01T21:09:19.141+01:00",
            true,
        ) * 2;
        let c = b.entrada("conjunto", "c.json");
        for (n, (ruta, veredicto, generado)) in [
            (
                "recibos/c/encaja.json",
                "pasa",
                "2026-12-01T10:00:00.000+01:00",
            ),
            (
                "recibos/c/aguanta.json",
                "falla",
                "2026-12-02T10:00:00.000+01:00",
            ),
        ]
        .into_iter()
        .enumerate()
        {
            let orden = ruta.rsplit('/').next().unwrap().trim_end_matches(".json");
            let r = b.recibo(
                orden,
                veredicto,
                &trabajo(10 + n as u8),
                generado,
                vec![c.clone()],
                json!({}),
            );
            tope += b.poner(ruta, &r, true) * 2;
        }
        let p = b.proyecto();
        let pedir = || {
            let lista = recibos_de_con(&p, &mut Lectura::con_tope(tope), "c").unwrap();
            let conjunto = uno_con(&p, &mut Lectura::con_tope(tope), "c").unwrap();
            (lista, crate::http::cuerpo_de(&conjunto).unwrap())
        };
        let antes = pedir();
        assert!(antes.0.get("avisos").is_none(), "{:#}", antes.0);
        // Recibos de otro conjunto, más nuevos que todo, antes y después por ruta, que juntos pasan del tope de sobra.
        let o = b.entrada("conjunto", "otro.json");
        for (i, carpeta) in ["recibos/0_antes", "recibos/c", "recibos/zz_despues"]
            .iter()
            .enumerate()
        {
            for j in 0..3u8 {
                let r = b.recibo(
                    "encaja",
                    "pasa",
                    &trabajo(100 + i as u8 * 3 + j),
                    "2026-12-09T10:00:00.000+01:00",
                    vec![o.clone()],
                    relleno(tope as usize / 4),
                );
                b.poner(&format!("{carpeta}/otro_{j}.json"), &r, true);
            }
        }
        let despues = pedir();
        assert_eq!(antes.0, despues.0);
        assert_eq!(
            String::from_utf8_lossy(&antes.1),
            String::from_utf8_lossy(&despues.1)
        );
    }

    /// Un recibo de `medir` ya cargado, sin pasar por el disco.
    fn medir_cargado(generado: &str, cotejo: Cotejo, leido: bool) -> ReciboDelProyecto {
        let huella = sha(b"la pieza");
        let mut valor = json!({
            "orden": "medir",
            "contexto": { "generado": generado },
            "entradas": [{ "papel": "solido", "ruta": "piezas/a.step", "sha256": huella }],
        });
        if leido {
            valor["datos"] = json!({ "malla": { "generada": true } });
        }
        ReciboDelProyecto {
            ruta: format!("recibos/{generado}.json"),
            id: sha(generado.as_bytes()),
            valor,
            sobres: vec![crate::recibos::Sobre::Pieza(0)],
            cotejo,
            leido,
        }
    }

    #[test]
    fn la_malla_no_sale_de_un_medir_si_uno_igual_de_reciente_o_mas_no_cupo_y_los_mas_viejos_no_importan(
    ) {
        let huella = sha(b"la pieza");
        let publicado = medir_cargado("2026-12-02T10:00:00+01:00", Cotejo::Publicado, true);
        let mas_nuevo = medir_cargado("2026-12-03T10:00:00+01:00", Cotejo::NoCabe, false);
        let igual = medir_cargado("2026-12-02T10:00:00+01:00", Cotejo::NoCabe, true);
        let mas_viejo = medir_cargado("2026-12-01T10:00:00+01:00", Cotejo::NoCabe, false);
        let ruta = "piezas/a.step";
        let elegido = |rs: Vec<ReciboDelProyecto>| {
            recibo_de_medir(&rs, ruta, &huella).map(|r| r.map(|r| r.ruta.clone()))
        };
        assert_eq!(
            elegido(vec![medir_cargado(
                "2026-12-02T10:00:00+01:00",
                Cotejo::Publicado,
                true
            )]),
            Ok(Some(publicado.ruta.clone()))
        );
        for tapa in [mas_nuevo, igual] {
            let r = vec![
                medir_cargado("2026-12-02T10:00:00+01:00", Cotejo::Publicado, true),
                tapa,
            ];
            assert_eq!(elegido(r), Err(()));
        }
        let r = vec![
            medir_cargado("2026-12-02T10:00:00+01:00", Cotejo::Publicado, true),
            mas_viejo,
        ];
        assert_eq!(elegido(r), Ok(Some(publicado.ruta.clone())));
        // Sin ninguno publicado, uno que no cupo tampoco deja decir «sin_medir».
        let r = vec![medir_cargado(
            "2026-12-01T10:00:00+01:00",
            Cotejo::NoCabe,
            false,
        )];
        assert_eq!(elegido(r), Err(()));
    }

    #[test]
    fn el_tipo_del_solido_sale_de_la_extension_sin_distinguir_mayusculas() {
        assert_eq!(tipo_de_solido(Some("piezas/a.STEP")), "step");
        assert_eq!(tipo_de_solido(Some("a.step")), "step");
        assert_eq!(tipo_de_solido(Some("a.Stl")), "stl");
        assert_eq!(tipo_de_solido(Some("a.stp")), "desconocido");
        assert_eq!(tipo_de_solido(Some("a.obj")), "desconocido");
        assert_eq!(tipo_de_solido(None), "desconocido");
    }
}
