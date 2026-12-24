//! §4.2 (la lista de conjuntos) y §4.3 (un conjunto con sus piezas, la malla de cada una y sus fichas).

use std::collections::BTreeSet;
use std::sync::Arc;

use serde_json::{json, Map, Value};

use crate::cotejo::Cotejo;
use crate::proyecto::{registrar, Fallo, Lectura, Leido, NoSeLee, Proyecto, Respuesta, Ubicacion};
use crate::recibos::{self, Cadena, ReciboDelProyecto};

pub const FORMATO_CONJUNTO: &str = "talos-assembly/1";
pub const FORMATO_PROYECTO: &str = "talos-app-project/1";
pub const FORMATO_CONJUNTO_VENTANA: &str = "talos-app-assembly/1";

fn aviso(codigo: &str, ruta: &str, texto: &str) -> Value {
    json!({ "code": codigo, "path": ruta, "text": texto })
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

/// El código de aviso de lo que no se lee: `too_large` o `unreadable_json`.
fn codigo_de_no_se_lee(e: &NoSeLee) -> &'static str {
    match e {
        NoSeLee::DemasiadoGrande => "too_large",
        _ => "unreadable_json",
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
                    "invalid_name",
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
        if j.valor.get("format").and_then(Value::as_str) != Some(FORMATO_CONJUNTO) {
            continue;
        }
        if !crate::es_id_de_conjunto(id) {
            avisos.push(aviso(
                "invalid_name",
                nombre,
                "This assembly has a file name with characters that are not valid (only letters without accents, \
                 digits, “-” and “_”): it is not listed.",
            ));
            continue;
        }
        conjuntos.push(json!({
            "id": id,
            "path": nombre,
            "name": j.valor.get("name").cloned().unwrap_or(Value::Null),
            "sha256": j.sha256,
            "parts": cuantos(&j.valor, "parts"),
            "components": cuantos(&j.valor, "components"),
            "joints": cuantos(&j.valor, "joints"),
            "connections": cuantos(&j.valor, "connections"),
        }));
    }
    // Por id, byte a byte (§8.6): por nombre de fichero, `a-b.json` iría antes que `a.json`.
    conjuntos.sort_by(|a, b| a["id"].as_str().cmp(&b["id"].as_str()));
    Ok(json!({
        "format": FORMATO_PROYECTO,
        "name": p.carpeta.ruta.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default(),
        "folder": p.carpeta.ruta.to_string_lossy(),
        "assemblies": conjuntos,
        "warnings": avisos,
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
            .get("parts")
            .and_then(Value::as_array)
            .map_or(&[][..], Vec::as_slice)
            .iter()
            .map(|p| {
                (
                    p.get("id").and_then(Value::as_str),
                    p.get("solid").and_then(Value::as_str),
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

/// El conjunto `id`: `<id>.json` de la raíz del proyecto con `format` `talos-assembly/1`. Si no, `NoExiste`.
pub fn leer(p: &Proyecto, l: &mut Lectura, id: &str) -> Result<ConjuntoLeido, Fallo> {
    if !crate::es_id_de_conjunto(id) {
        return Err(Fallo::NoExiste);
    }
    p.comprobar_viva()?;
    let ruta = format!("{id}.json");
    let leido = l.leer(&p.carpeta, &ruta);
    match leido.and_then(|j| Ok((j.valor()?, j))) {
        Ok((valor, j)) if valor.get("format").and_then(Value::as_str) == Some(FORMATO_CONJUNTO) => {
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

/// `step` | `stl` por la extensión, sin distinguir mayúsculas; otra, `unknown`.
pub fn tipo_de_solido(ruta: Option<&str>) -> &'static str {
    let Some(r) = ruta else {
        return "unknown";
    };
    let r = r.to_ascii_lowercase();
    if r.ends_with(".step") {
        "step"
    } else if r.ends_with(".stl") {
        "stl"
    } else {
        "unknown"
    }
}

fn no_disponible(motivo: &str) -> Value {
    let texto = match motivo {
        "solid_not_found" => {
            "The file with this part's solid is not in the project: without it there is no mesh to show."
        }
        "no_state_folder" => {
            "No state folder was given (--state): without it there is nowhere to look for the mesh that `measure` \
             made."
        }
        "not_measured" => {
            "This part has no up-to-date `measure` result yet: without it there is no mesh to show."
        }
        "mesh_deleted" => {
            "The mesh that `measure` made is no longer in the state folder: the part has to be measured again."
        }
        "mesh_changed" => {
            "The mesh in the state folder is not the one the `measure` receipt names (its fingerprint does not match): \
             it is not shown."
        }
        "stl_not_binary" => {
            "The STL is not binary or is cut short (its size does not match its number of triangles): it is not \
             shown."
        }
        "unknown_type" => "The solid is neither .step nor .stl: there is no known way to get its mesh.",
        "too_large" => {
            "A `measure` receipt of this part could not be read: with it, this request would go over the read limit. \
             Without it there is no way to know which mesh to show."
        }
        _ => {
            "The path is not valid: it is absolute, goes up with `..`, leaves its folder through a link or is not a \
             regular file. It is not read."
        }
    };
    json!({ "available": false, "reason": motivo, "text": texto })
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
    let generada =
        |r: &ReciboDelProyecto| r.valor.pointer("/data/mesh/generated") == Some(&Value::Bool(true));
    let de_la_pieza = |r: &&ReciboDelProyecto| {
        r.orden() == Some("measure")
            && (!r.leido || generada(r))
            && r.entradas().iter().any(|e| {
                e.get("role").and_then(Value::as_str) == Some("solid")
                    && e.get("path").and_then(Value::as_str) == Some(solido)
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
        Ok(None) => return no_disponible("not_measured"),
        Err(()) => return no_disponible("too_large"),
    };
    p.dar_recibo(&r.id, &r.ruta);
    // Es la única lectura de `datos`, y es para localizar un fichero (§4.3).
    let malla = r.valor.pointer("/data/mesh");
    let ruta = malla.and_then(|m| m.get("path")).and_then(Value::as_str);
    let Some(ruta) = ruta.filter(|r| crate::es_ruta_aceptable(r)) else {
        registrar(&format!(
            "{}: data.mesh.path is not a relative path without `..`: not opened",
            r.ruta
        ));
        return no_disponible("invalid_path");
    };
    // El cotejo «publicado» ya ha comprobado que `id_trabajo` son 64 hexadecimales.
    let Some(id_trabajo) = r.valor.get("job_id").and_then(Value::as_str) else {
        return no_disponible("not_measured");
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
                    no_disponible("invalid_path")
                }
                _ => no_disponible("mesh_deleted"),
            }
        }
    };
    let Ok(h) = p.huellas.de(&mut f) else {
        return no_disponible("mesh_deleted");
    };
    if malla.and_then(|m| m.get("sha256")).and_then(Value::as_str) != Some(h.sha256.as_str()) {
        return no_disponible("mesh_changed");
    }
    let Some(triangulos) = crate::stl::triangulos(&f, h.bytes) else {
        return no_disponible("stl_not_binary");
    };
    p.dar_malla(
        &h.sha256,
        Ubicacion::Trabajo {
            id: id_trabajo.to_string(),
            ruta: ruta.to_string(),
        },
    );
    let tolerancia = malla
        .and_then(|m| m.get("tolerance_mm"))
        .filter(|t| t.is_number())
        .cloned()
        .unwrap_or(Value::Null);
    json!({
        "available": true, "id": h.sha256, "origin": "measure", "frame": "part",
        "triangles": triangulos, "bytes": h.bytes, "tolerance_mm": tolerancia, "receipt": r.id,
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
            json!({ "path": solido, "type": tipo, "exists": false, "sha256": null, "bytes": null }),
            no_disponible(motivo),
        )
    };
    let Some(ruta) = solido.filter(|s| crate::es_ruta_aceptable(s)) else {
        registrar(&format!(
            "solid {solido:?}: the path is not relative without `..`: not opened"
        ));
        return Ok(sin_solido("invalid_path"));
    };
    let mut f = match p.carpeta.abrir_fichero(ruta) {
        Ok(f) => f,
        Err(e) => {
            return Ok(match NoSeLee::de_apertura(&e) {
                NoSeLee::RutaNoValida(d) => {
                    registrar(&format!("solid {ruta}: not opened ({d})"));
                    sin_solido("invalid_path")
                }
                _ => sin_solido("solid_not_found"),
            })
        }
    };
    let h = match p.huellas.de(&mut f) {
        Ok(h) => h,
        Err(e) => {
            registrar(&format!("solid {ruta}: cannot be read ({e})"));
            return Ok(sin_solido("solid_not_found"));
        }
    };
    let s =
        json!({ "path": ruta, "type": tipo, "exists": true, "sha256": h.sha256, "bytes": h.bytes });
    let malla = match tipo {
        "stl" => match crate::stl::triangulos(&f, h.bytes) {
            Some(n) => {
                p.dar_malla(&h.sha256, Ubicacion::Proyecto(ruta.to_string()));
                json!({
                    "available": true, "id": h.sha256, "origin": "stl_solid", "frame": "part",
                    "triangles": n, "bytes": h.bytes, "tolerance_mm": null, "receipt": null,
                })
            }
            None => no_disponible("stl_not_binary"),
        },
        "step" if p.estado.is_none() => no_disponible("no_state_folder"),
        "step" => {
            if recibos.is_none() {
                *recibos = Some(recibos::cargar(p, l, c, Some("measure"), avisos)?);
            }
            malla_de_medir(p, recibos.as_deref().unwrap_or(&[]), ruta, &h.sha256)
        }
        _ => no_disponible("unknown_type"),
    };
    Ok((s, malla))
}

/// Las fichas de los componentes, por su ruta tal como está escrita en el conjunto. Cada ficha leída sale tal cual: en
/// el mapa va `"datasheet": null` y su fichero, en `crudos` (con el camino `["datasheets", ruta, "datasheet"]`).
fn fichas(
    p: &Proyecto,
    l: &mut Lectura,
    conjunto: &Value,
    crudos: &mut Vec<(Vec<String>, Arc<Leido>)>,
) -> Map<String, Value> {
    let rutas: BTreeSet<&str> = conjunto
        .get("components")
        .and_then(Value::as_array)
        .map_or(&[][..], Vec::as_slice)
        .iter()
        .filter_map(|c| c.get("datasheet").and_then(Value::as_str))
        .collect();
    let mut fichas = Map::new();
    for ruta in rutas {
        let error =
            |codigo: &str, texto: String| json!({ "error": { "code": codigo, "text": texto } });
        let v = if !crate::es_ruta_aceptable(ruta) {
            error(
                "invalid_path",
                "The path of the datasheet is not valid: it is absolute or goes up with `..`. It is not read.".into(),
            )
        } else {
            match l
                .leer(&p.carpeta, ruta)
                .and_then(|j| j.comprobar().map(|()| j))
            {
                Ok(j) => {
                    let v = json!({ "sha256": j.sha256, "datasheet": null });
                    crudos.push((
                        vec!["datasheets".into(), ruta.to_string(), "datasheet".into()],
                        j,
                    ));
                    v
                }
                Err(NoSeLee::DemasiadoGrande) => {
                    error("too_large", texto_de_no_se_lee(&NoSeLee::DemasiadoGrande))
                }
                Err(NoSeLee::NoExiste) => {
                    error("not_found", "The datasheet is not in the project.".into())
                }
                Err(e @ NoSeLee::RutaNoValida(_)) => error("invalid_path", texto_de_no_se_lee(&e)),
                Err(e) => error("unreadable_json", texto_de_no_se_lee(&e)),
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
    match c.valor.get("parts") {
        Some(Value::Array(lista)) => {
            for pz in lista {
                let solido = pz.get("solid").and_then(Value::as_str);
                let (s, m) = pieza(p, l, &cadena, solido, &mut recibos, &mut avisos)?;
                piezas.push(json!({
                    "id": pz.get("id").and_then(Value::as_str),
                    "solid": s,
                    "mesh": m,
                }));
            }
        }
        _ => avisos.push(aviso(
            "unreadable_json",
            &c.ruta,
            "The assembly's `parts` field is not a list: there are no parts to show.",
        )),
    }
    let mut crudos = vec![(vec!["assembly".to_string()], c.leido.clone())];
    let fichas = fichas(p, l, &c.valor, &mut crudos);
    Ok(Respuesta {
        valor: json!({
            "format": FORMATO_CONJUNTO_VENTANA,
            "id": c.id,
            "path": c.ruta,
            "sha256": c.sha256,
            "datasheets": fichas,
            "parts": piezas,
            "warnings": avisos,
            "assembly": null,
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
    /// (los de la pata D3, `proyecto/receipts/pata_colgando/*.json`, fuera del repo, validados contra `contracts/receipt.schema.json`).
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
                proyecto: dir.join("project"),
                estado: dir.join("state"),
                dir,
            };
            std::fs::create_dir_all(b.estado.join("jobs")).unwrap();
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
                &format!("parts/{pieza}.step"),
                format!("ISO-10303-21; {pieza}\n").as_bytes(),
            );
            let c = json!({
                "format": "talos-assembly/1", "name": format!("conjunto {id}"),
                "parts": [{ "id": pieza, "solid": format!("parts/{pieza}.step"),
                             "placement": { "position_mm": [0, 0, 0] } }],
                "components": [], "connections": [], "joints": [], "assembly_steps": []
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
                "scope": { "measured_on": "esta prueba", "does_not_cover": ["nada de esto es real"] },
                "code": format!("{orden}_{veredicto}"),
                "complete": true,
                "context": {
                    "base_folder": self.proyecto.to_string_lossy(),
                    "generated_at": generado,
                    "detail_path": self.estado.join("jobs").join(id_trabajo).to_string_lossy(),
                    "seconds": 2.212,
                    "seconds_queued": 0.015
                },
                "data": datos,
                "inputs": entradas,
                "format": "talos-receipt/1",
                "tools": [{ "name": "talos_trabajadores", "version": "0.1.0" }],
                "job_id": id_trabajo,
                "message": format!("Recibo de prueba de {orden}."),
                "command": orden,
                "thresholds": {},
                "command_version": "0.1.0",
                "verdict": veredicto
            });
            if let Err(e) = talos_contrato::validar_recibo(&r) {
                panic!("el recibo de prueba no cumple contracts/receipt.schema.json: {e:?}");
            }
            r
        }

        fn entrada(&self, papel: &str, rel: &str) -> Value {
            let b = std::fs::read(self.proyecto.join(rel)).unwrap();
            json!({ "role": papel, "path": rel, "sha256": sha(&b), "bytes": b.len() })
        }

        /// Escribe el recibo en el proyecto y, si `publicado`, los mismos bytes en `jobs/<id>/receipt.json` (como
        /// el núcleo). Devuelve el tamaño del fichero.
        fn poner(&self, rel: &str, recibo: &Value, publicado: bool) -> u64 {
            let b = serde_json::to_string_pretty(recibo).unwrap() + "\n";
            if publicado {
                let id = recibo["job_id"].as_str().unwrap();
                let t = self.estado.join("jobs").join(id);
                std::fs::create_dir_all(&t).unwrap();
                std::fs::write(t.join("receipt.json"), &b).unwrap();
            }
            self.escribir(rel, b.as_bytes())
        }

        /// Un `medir` de la pieza con su malla en el estado.
        fn medir(&self, rel: &str, pieza: &str, n: u8, generado: &str, publicado: bool) -> u64 {
            let mut malla = vec![b'm'; 80];
            malla.extend_from_slice(&0u32.to_le_bytes());
            let t = self.estado.join("jobs").join(trabajo(n));
            std::fs::create_dir_all(t.join("output/mesh")).unwrap();
            std::fs::write(t.join("output/mesh/a.stl"), &malla).unwrap();
            let r = self.recibo(
                "measure",
                "passes",
                &trabajo(n),
                generado,
                vec![self.entrada("solid", &format!("parts/{pieza}.step"))],
                json!({ "mesh": { "closed": true, "generated": true, "path": "output/mesh/a.stl",
                                   "sha256": sha(&malla), "tolerance_mm": 0.01, "triangles": 0 } }),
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

    /// Valida `v` contra `contracts/app/<name>.schema.json`.
    fn validar(nombre: &str, v: &Value) {
        let ruta = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join(format!("../../contracts/app/{nombre}.schema.json"));
        let esquema: Value =
            serde_json::from_str(&std::fs::read_to_string(&ruta).unwrap()).unwrap();
        let validador = jsonschema::validator_for(&esquema).unwrap();
        let fallos: Vec<String> = validador.iter_errors(v).map(|e| e.to_string()).collect();
        assert!(fallos.is_empty(), "no cumple {nombre}: {fallos:#?}\n{v:#}");
    }

    /// `datos` de relleno para que un recibo pese unos `n` bytes más.
    fn relleno(n: usize) -> Value {
        json!({ "padding": "x".repeat(n) })
    }

    fn faltan(v: &Value) -> Vec<String> {
        v["missing"]
            .as_array()
            .unwrap()
            .iter()
            .map(|f| match f["target"]["part"].as_str() {
                Some(p) => format!("{}/{p}", f["command"].as_str().unwrap()),
                None => f["command"].as_str().unwrap().to_string(),
            })
            .collect()
    }

    fn cotejo_de(v: &Value, ruta: &str) -> String {
        v["receipts"]
            .as_array()
            .unwrap()
            .iter()
            .find(|f| f["path"] == ruta)
            .unwrap_or_else(|| panic!("{ruta} no está en la lista: {v:#}"))["cross_check"]
            .as_str()
            .unwrap()
            .to_string()
    }

    fn avisados(v: &Value) -> Vec<String> {
        v["warnings"]
            .as_array()
            .map_or(&[][..], Vec::as_slice)
            .iter()
            .inspect(|a| assert_eq!(a["code"], "too_large", "{a}"))
            .map(|a| a["path"].as_str().unwrap().to_string())
            .collect()
    }

    #[test]
    fn un_encaja_que_no_cabe_no_deja_en_verde_uno_mas_viejo_ni_sale_distinto() {
        let b = Banco::nuevo("fits");
        let mut tope = b.conjunto("c", "a");
        b.medir(
            "receipts/c/a.measure.json",
            "a",
            1,
            "2026-12-01T21:09:19.141+01:00",
            true,
        );
        let c = b.entrada("assembly", "c.json");
        let viejo = b.recibo(
            "fits",
            "passes",
            &trabajo(2),
            "2026-12-01T10:00:00.000+01:00",
            vec![c.clone()],
            json!({}),
        );
        b.poner("receipts/a_viejo/fits.json", &viejo, true);
        let nuevo = b.recibo(
            "fits",
            "fails",
            &trabajo(3),
            "2026-12-04T10:00:00.000+01:00",
            vec![c.clone()],
            relleno(20_000),
        );
        b.poner("receipts/z_nuevo/fits.json", &nuevo, true);
        // Lo más nuevo del conjunto (un aguanta sin publicar) se come casi todo el tope: el encaja nuevo ya no cabe.
        let aguanta = b.recibo(
            "holds",
            "passes",
            &trabajo(4),
            "2026-12-05T10:00:00.000+01:00",
            vec![c],
            relleno(50_000),
        );
        tope += b.poner("receipts/m/holds.json", &aguanta, false) + 1000;
        let p = b.proyecto();
        let v = recibos_de_con(&p, &mut Lectura::con_tope(tope), "c").unwrap();
        validar("receipts", &v);
        for ruta in [
            "receipts/z_nuevo/fits.json",
            "receipts/a_viejo/fits.json",
            "receipts/c/a.measure.json",
        ] {
            assert_eq!(cotejo_de(&v, ruta), "too_large", "{ruta}");
            assert!(avisados(&v).contains(&ruta.to_string()), "{ruta}: {v:#}");
        }
        assert_eq!(cotejo_de(&v, "receipts/m/holds.json"), "no_job");
        let f = faltan(&v);
        assert!(
            f.contains(&"fits".into()) && f.contains(&"measure/a".into()),
            "{f:?}"
        );
        // De lo que no se leyó no se dice que esté al día.
        for fila in v["receipts"].as_array().unwrap() {
            if fila["cross_check"] == "too_large" {
                assert_eq!(fila["up_to_date"], false, "{fila}");
            }
        }
        // Con sitio para todo, el encaja que sale es el nuevo (falla) y nada falta por el tope.
        let v = recibos_de_con(&p, &mut Lectura::default(), "c").unwrap();
        assert!(v.get("warnings").is_none(), "{v:#}");
        assert_eq!(cotejo_de(&v, "receipts/z_nuevo/fits.json"), "published");
        assert!(!faltan(&v).contains(&"fits".into()));
    }

    #[test]
    fn una_copia_publicada_que_no_cabe_da_no_cabe_y_no_tapa_su_hueco() {
        let b = Banco::nuevo("copia");
        let mut tope = b.conjunto("c", "a");
        let encaja = b.recibo(
            "fits",
            "passes",
            &trabajo(2),
            "2026-12-01T10:00:00.000+01:00",
            vec![b.entrada("assembly", "c.json")],
            relleno(10_000),
        );
        // Cabe el recibo, no su copia publicada (los mismos bytes).
        tope += b.poner("receipts/c/fits.json", &encaja, true) + 500;
        // Más viejo y pequeño, cabría en lo que queda tras no caber la copia: desde el primero que no cabe, ninguno
        // más se lee (§8.12).
        let aguanta = b.recibo(
            "holds",
            "passes",
            &trabajo(3),
            "2026-11-30T10:00:00.000+01:00",
            vec![b.entrada("assembly", "c.json")],
            json!({}),
        );
        tope += b.poner("receipts/c/holds.json", &aguanta, true);
        let p = b.proyecto();
        let v = recibos_de_con(&p, &mut Lectura::con_tope(tope), "c").unwrap();
        validar("receipts", &v);
        assert_eq!(cotejo_de(&v, "receipts/c/fits.json"), "too_large");
        assert_eq!(cotejo_de(&v, "receipts/c/holds.json"), "too_large");
        let fila = |ruta: &str| {
            v["receipts"]
                .as_array()
                .unwrap()
                .iter()
                .find(|f| f["path"] == ruta)
                .unwrap()
                .clone()
        };
        // El encaja se leyó (está al día); el aguanta, no.
        assert_eq!(fila("receipts/c/fits.json")["up_to_date"], true);
        let aguanta = fila("receipts/c/holds.json");
        assert_eq!(aguanta["up_to_date"], false, "{aguanta}");
        assert_eq!(aguanta["inputs"], json!([]), "{aguanta}");
        assert_eq!(aguanta["verdict"], Value::Null, "{aguanta}");
        assert_eq!(
            avisados(&v),
            ["receipts/c/fits.json", "receipts/c/holds.json"]
        );
        let f = faltan(&v);
        assert!(
            f.contains(&"fits".into()) && f.contains(&"holds".into()),
            "{f:?}"
        );
    }

    #[test]
    fn una_pieza_cuyo_medir_no_cabe_dice_demasiado_grande_y_no_sin_medir() {
        let b = Banco::nuevo("measure");
        let mut tope = b.conjunto("c", "a");
        b.medir(
            "receipts/c/a.measure.json",
            "a",
            1,
            "2026-12-01T21:09:19.141+01:00",
            true,
        );
        // Un medir más nuevo de otra versión de la pieza (caducado) se come el tope.
        let mut caducado = b.recibo(
            "measure",
            "passes",
            &trabajo(5),
            "2026-12-03T10:00:00.000+01:00",
            vec![b.entrada("solid", "parts/a.step")],
            relleno(30_000),
        );
        caducado["inputs"][0]["sha256"] = json!(sha(b"la pieza de antes"));
        tope += b.poner("receipts/viejo/a.measure.json", &caducado, false) + 500;
        let p = b.proyecto();
        let r = uno_con(&p, &mut Lectura::con_tope(tope), "c").unwrap();
        let malla = &r.valor["parts"][0]["mesh"];
        assert_eq!(malla["available"], false, "{malla}");
        assert_eq!(malla["reason"], "too_large", "{malla}");
        let avisos: Vec<&str> = r.valor["warnings"]
            .as_array()
            .unwrap()
            .iter()
            .map(|a| a["path"].as_str().unwrap())
            .collect();
        assert_eq!(avisos, ["receipts/c/a.measure.json"]);
        // Con sitio, la malla sale.
        let r = uno_con(&p, &mut Lectura::default(), "c").unwrap();
        assert_eq!(r.valor["parts"][0]["mesh"]["available"], true);
    }

    #[test]
    fn llenar_el_tope_con_recibos_de_otro_conjunto_no_cambia_nada_de_la_respuesta() {
        let b = Banco::nuevo("otro");
        let mut tope = b.conjunto("c", "a");
        b.conjunto("otro", "o");
        tope += b.medir(
            "receipts/c/a.measure.json",
            "a",
            1,
            "2026-12-01T21:09:19.141+01:00",
            true,
        ) * 2;
        let c = b.entrada("assembly", "c.json");
        for (n, (ruta, veredicto, generado)) in [
            (
                "receipts/c/fits.json",
                "passes",
                "2026-12-01T10:00:00.000+01:00",
            ),
            (
                "receipts/c/holds.json",
                "fails",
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
        assert!(antes.0.get("warnings").is_none(), "{:#}", antes.0);
        // Recibos de otro conjunto, más nuevos que todo, antes y después por ruta, que juntos pasan del tope de sobra.
        let o = b.entrada("assembly", "otro.json");
        for (i, carpeta) in ["receipts/0_antes", "receipts/c", "receipts/zz_despues"]
            .iter()
            .enumerate()
        {
            for j in 0..3u8 {
                let r = b.recibo(
                    "fits",
                    "passes",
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
            "command": "measure",
            "context": { "generated_at": generado },
            "inputs": [{ "role": "solid", "path": "parts/a.step", "sha256": huella }],
        });
        if leido {
            valor["data"] = json!({ "mesh": { "generated": true } });
        }
        ReciboDelProyecto {
            ruta: format!("receipts/{generado}.json"),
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
        let ruta = "parts/a.step";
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
        assert_eq!(tipo_de_solido(Some("parts/a.STEP")), "step");
        assert_eq!(tipo_de_solido(Some("a.step")), "step");
        assert_eq!(tipo_de_solido(Some("a.Stl")), "stl");
        assert_eq!(tipo_de_solido(Some("a.stp")), "unknown");
        assert_eq!(tipo_de_solido(Some("a.obj")), "unknown");
        assert_eq!(tipo_de_solido(None), "unknown");
    }
}
