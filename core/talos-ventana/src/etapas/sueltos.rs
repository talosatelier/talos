//! Los conjuntos que hay en el proyecto y no cuentan, por su sitio, su extensión o su formato (D-121): solo se avisa,
//! porque puede ser uno viejo guardado a propósito. Los de la raíz que no se leen o tienen un nombre que no vale no van
//! aquí: frenan la etapa 4.

use serde_json::Value;
use talos_nucleo::disco::leer_hasta;

use super::ficheros::juntos;
use super::{lista, motivo};
use crate::carpeta::Carpeta;
use crate::conjuntos::FORMATO_CONJUNTO;
use crate::proyecto::Proyecto;

/// Lo que se mira como mucho fuera de la lista de conjuntos: entradas, subcarpetas de hondo y bytes de cada JSON.
const ENTRADAS_MAX: usize = 5_000;
const HONDURA_MAX: usize = 4;
const JSON_MAX: u64 = 1 << 20;

fn leer(c: &Carpeta, nombre: &str) -> Option<Value> {
    let f = c.abrir_fichero(nombre).ok()?;
    serde_json::from_slice(&leer_hasta(f, JSON_MAX).ok()?).ok()
}

fn formato(v: &Value) -> Option<&str> {
    v.get("format").and_then(Value::as_str)
}

/// Por qué un JSON que parece un conjunto no lo es para TALOS; `None` si no lo parece (o si lo es).
fn formato_malo(v: &Value) -> Option<String> {
    match formato(v) {
        Some(FORMATO_CONJUNTO) => None,
        Some(f) if f.starts_with("talos-assembly/") => Some(format!(
            "its format is “{f}” and the one read is {FORMATO_CONJUNTO}"
        )),
        // Otro formato de TALOS (una ficha, unas cargas) dice lo que es.
        Some(f) if f.starts_with("talos-") => None,
        _ => {
            let otros = ["joints", "connections", "components", "assembly_steps"];
            let lo_parece = !lista(v, "parts").is_empty()
                && otros.iter().any(|k| v.get(k).is_some_and(Value::is_array));
            lo_parece.then(|| format!("it does not have `format`: \"{FORMATO_CONJUNTO}\""))
        }
    }
}

/// Los de las subcarpetas de `c`, sin `receipts/` ni las ocultas.
fn bajar(c: &Carpeta, rel: &str, hondura: usize, quedan: &mut usize, vistos: &mut Vec<String>) {
    let Ok(mut entradas) = c.listar() else {
        return;
    };
    entradas.sort_by(|a, b| a.nombre.cmp(&b.nombre));
    for e in entradas {
        let Some(nombre) = e.nombre.to_str().filter(|n| !n.starts_with('.')) else {
            continue;
        };
        if *quedan == 0 {
            return;
        }
        *quedan -= 1;
        let ruta = match rel {
            "" => nombre.to_string(),
            _ => format!("{rel}/{nombre}"),
        };
        if e.tipo.is_dir() {
            if hondura < HONDURA_MAX && ruta != "receipts" {
                if let Ok(sub) = c.abrir_subcarpeta(nombre) {
                    bajar(&sub, &ruta, hondura + 1, quedan, vistos);
                }
            }
        } else if !rel.is_empty()
            && super::acaba_en(nombre, &[".json"])
            && leer(c, nombre).is_some_and(|v| formato(&v) == Some(FORMATO_CONJUNTO))
        {
            vistos.push(ruta);
        }
    }
}

pub fn avisos(p: &Proyecto) -> Vec<Value> {
    let mut avisos = Vec::new();
    for nombre in super::ficheros_de(p, "", |n| super::acaba_en(n, &[".json"])) {
        let Some(v) = leer(&p.carpeta, &nombre) else {
            continue;
        };
        let porque = match formato_malo(&v) {
            None if formato(&v) == Some(FORMATO_CONJUNTO) && !nombre.ends_with(".json") => {
                "its extension has to be `.json`, in lower case".to_string()
            }
            None => continue,
            Some(porque) => porque,
        };
        avisos.push(motivo(
            "assembly_that_does_not_count",
            format!("{nombre} looks like an assembly and does not count: {porque}."),
        ));
    }
    let (mut vistos, mut quedan) = (Vec::new(), ENTRADAS_MAX);
    bajar(&p.carpeta, "", 0, &mut quedan, &mut vistos);
    if !vistos.is_empty() {
        avisos.push(motivo(
            "assembly_that_does_not_count",
            format!(
                "Only the assemblies at the project root count, and there are others in subfolders: {}.",
                juntos(&vistos)
            ),
        ));
    }
    avisos
}
