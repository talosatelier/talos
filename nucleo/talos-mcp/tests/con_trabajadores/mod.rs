//! Una tabla de casos de `contratos/casos/` por las dos caras con el trabajador de verdad (D-007):
//! `talos <orden> … --hasta-acabar` y `talos-mcp`, con `trabajadores/ejecutores.ejemplo.json`. Lo usan
//! `casos_se_imprime.rs` y `casos_medir.rs`, cada uno con su tabla y cómo se monta la base de sus casos.
//!
//! - Los casos corren en carpetas temporales fuera del repo; la de las carpetas base es la raíz del servidor (D-029,
//!   D-037, D-039). El `.venv`, el PATH (con `<repo>/.venv/bin` delante, el `python` del `argv` del ejemplo), el fichero
//!   de ejecutores (una copia del ejemplo, junto a cada carpeta de estado) y `BAMBU_APPIMAGE` quedan fuera de ella.
//! - La base de cada caso: lo que deja `<python> <auxiliares> --salida …` (si la tabla tiene) y
//!   `<python> probetas/<probeta>.py --salida <base>`, con el Python de `TALOS_PYTHON_PROBETAS` (por defecto
//!   `<repo>/.venv/bin/python`).
//! - Sin el entorno de trabajadores falla diciendo cómo montarlo, salvo con `TALOS_PRUEBAS_SIN_TRABAJADORES=1`, que la
//!   salta diciéndolo.
//! - Sin Bambu Studio, un caso que nombra un fichero que no se pudo generar (el `no_generados` de los auxiliares o de su
//!   probeta) queda «NO CORRIDO», se dice y se cuenta aparte; con `BAMBU_APPIMAGE`, todos tienen que correr. Ninguno
//!   corrido = fallo.
//! - Con `turnos: 1` en el ejemplo, las dos caras van una detrás de otra: nunca hay dos laminados a la vez.
//!
//! El resumen va a stderr sin pasar por la captura de `cargo test`, para que se vea también cuando pasa.

use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, Instant};

use serde_json::Value;

use crate::comun::*;
use crate::corredor::*;

const COMO_MONTARLO: &str =
    "Móntalo desde la raíz del repo con «bash trabajadores/probar.sh --solo-montar» (crea .venv con \
     talos_trabajadores; sin la opción, además corre sus pruebas), o pon TALOS_PRUEBAS_SIN_TRABAJADORES=1 para \
     saltar esta prueba";

/// Una tabla y cómo se monta la base de sus casos.
pub struct Tabla<'a> {
    /// La orden: su tabla es `contratos/casos/<orden>.json`.
    pub orden: &'a str,
    /// Lo que tienen que poder importar el Python de las probetas y el del trabajador (`python -c`).
    pub importa: &'a str,
    /// El guion de los ficheros auxiliares de los casos, o ninguno.
    pub auxiliares: Option<&'a str>,
    /// Campo de la petición que recibe los ficheros de la probeta; `None` = los nombra la petición.
    pub campo_probeta: Option<&'a str>,
    /// Lo que se mezcla con la `peticion` de cada caso.
    pub peticion_base: Value,
    /// Lo más que se espera el recibo de un caso por cada cara.
    pub por_caso: Duration,
    /// Lo más que puede tardar la tabla entera, preparación incluida.
    pub tope_total: Duration,
}

fn repo() -> PathBuf {
    raiz_repo().canonicalize().unwrap()
}

fn python_probetas() -> PathBuf {
    std::env::var_os("TALOS_PYTHON_PROBETAS")
        .map(PathBuf::from)
        .unwrap_or_else(|| repo().join(".venv/bin/python"))
}

/// Lo que se ve aunque la prueba pase: a stderr sin la captura de `cargo test`.
fn decir(texto: &str) {
    let mut e = std::io::stderr().lock();
    let _ = writeln!(e, "{texto}");
}

/// Que `python` arranque e importe lo que usan las probetas y el trabajador.
fn importa(python: &Path, modulos: &str) -> Result<(), String> {
    match Command::new(python).args(["-c", modulos]).output() {
        Err(e) => Err(format!("{} no arranca: {e}", python.display())),
        Ok(o) if o.status.success() => Ok(()),
        Ok(o) => Err(format!(
            "{} no importa talos_trabajadores: {}",
            python.display(),
            String::from_utf8_lossy(&o.stderr)
                .lines()
                .last()
                .unwrap_or_default()
        )),
    }
}

/// Corre la tabla por las dos caras, dice cada caso y el resumen, y falla si algún caso corrido no da lo que espera,
/// si no corrió ninguno o si, con `BAMBU_APPIMAGE`, quedó alguno sin correr.
pub fn correr(de: Tabla) {
    let saltar = match std::env::var_os("TALOS_PRUEBAS_SIN_TRABAJADORES") {
        None => false,
        Some(v) if v == "1" => true,
        Some(v) => panic!("TALOS_PRUEBAS_SIN_TRABAJADORES={v:?} no vale: 1 o sin la variable"),
    };
    let repo = repo();
    let python = python_probetas();
    // El de las probetas y el del trabajador (`python` del PATH, `<repo>/.venv/bin` delante).
    let entorno = importa(&python, de.importa)
        .and_then(|_| importa(&repo.join(".venv/bin/python"), de.importa));
    if let Err(e) = entorno {
        if saltar {
            decir(&format!(
                "SALTADA la tabla de {} por TALOS_PRUEBAS_SIN_TRABAJADORES=1: falta el entorno de \
                 trabajadores ({e})",
                de.orden
            ));
            return;
        }
        panic!("falta el entorno de trabajadores: {e}. {COMO_MONTARLO}");
    }
    let bambu = std::env::var_os("BAMBU_APPIMAGE").is_some_and(|v| !v.is_empty());
    let tabla_ruta = repo.join(format!("contratos/casos/{}.json", de.orden));
    let tabla = leer_json(&tabla_ruta);
    let path = format!(
        "{}:{}",
        repo.join(".venv/bin").display(),
        std::env::var("PATH").unwrap_or_default()
    );
    let corredor = Corredor {
        tabla: tabla_ruta,
        declaraciones: None,
        ejecutores: leer_json(&repo.join("trabajadores/ejecutores.ejemplo.json")),
        preparar: Some(Preparador {
            python,
            raiz: repo.clone(),
            auxiliares: de.auxiliares.map(PathBuf::from),
            campo_probeta: de.campo_probeta.map(String::from),
        }),
        plantilla: None,
        peticion_base: Some(de.peticion_base),
        maximo: de.por_caso,
        carpeta: Some(std::env::temp_dir()),
        entorno: vec![("PATH".into(), path)],
        tope_total: Some(de.tope_total),
    };
    let inicio = Instant::now();
    let informe = corredor.correr();
    let tiempo = inicio.elapsed();

    let casos = tabla["casos"].as_array().unwrap();
    for c in casos {
        let id = c["id"].as_str().unwrap();
        if let Some((_, motivo)) = informe.no_corridos.iter().find(|(i, _)| i == id) {
            decir(&format!("caso {id}: NO CORRIDO: {motivo}"));
        } else if let Some((_, t, m)) = informe.casos.iter().find(|(i, _, _)| i == id) {
            decir(&format!(
                "caso {id}: corrido · terminal {} {} salida {:?} {} s · MCP {} {} {} s",
                t.json["veredicto"],
                t.json["codigo"],
                t.salida,
                t.json["contexto"]["segundos"],
                m.json["veredicto"],
                m.json["codigo"],
                m.json["contexto"]["segundos"]
            ));
        }
    }
    decir(&format!(
        "tabla de {}: {} casos, {} corridos por las dos caras, {} NO CORRIDOS; {} fallos; {:.0} s{}",
        de.orden,
        casos.len(),
        informe.casos.len(),
        informe.no_corridos.len(),
        informe.fallos.len(),
        tiempo.as_secs_f64(),
        if bambu { "" } else { " (sin BAMBU_APPIMAGE)" }
    ));
    let (mut entero, mut corto) = (0, 0);
    for (_, _, m) in informe.casos.iter().filter(|(_, _, m)| m.corto.is_some()) {
        entero += m.json.to_string().chars().count();
        corto += m.corto.as_ref().unwrap().to_string().chars().count();
    }
    decir(&format!(
        "recibos de {} por MCP: {entero} caracteres enteros, {corto} en corto",
        de.orden
    ));
    assert_eq!(informe.casos.len() + informe.no_corridos.len(), casos.len());
    assert!(informe.fallos.is_empty(), "{:#?}", informe.fallos);
    assert!(
        !informe.casos.is_empty(),
        "no corrió ningún caso de la tabla: {:?}",
        informe.no_corridos
    );
    if bambu {
        assert!(
            informe.no_corridos.is_empty(),
            "con BAMBU_APPIMAGE tienen que correr todos: {:?}",
            informe.no_corridos
        );
    }
    if informe.no_corridos.is_empty() {
        rutas_del_corto(de.orden, &informe);
    }
}

/// Con la tabla entera corrida: cada ruta del `corto` de la declaración está en algún recibo (una mal escrita no
/// sacaría nada y nadie lo vería).
fn rutas_del_corto(orden: &str, informe: &Informe) {
    let decl = leer_json(&repo().join(format!("contratos/ordenes/{orden}.json")));
    let sueltas = decl["corto"]["al_detalle"].as_array();
    let sueltas = sueltas.into_iter().flatten().filter_map(Value::as_str);
    let listas = decl["corto"]["filas"].as_object();
    let listas = listas.into_iter().flatten().map(|(k, _)| k.as_str());
    let no_estan: Vec<&str> = sueltas
        .chain(listas)
        .filter(|ruta| {
            !informe.casos.iter().any(|(_, t, _)| {
                ruta.split('.')
                    .try_fold(&t.json["datos"], |v, k| v.get(k))
                    .is_some()
            })
        })
        .collect();
    assert!(
        no_estan.is_empty(),
        "el corto de {orden} nombra rutas que no salen en ningún recibo de su tabla: {no_estan:?}"
    );
}
