//! Lo que TALOS necesita fuera de su paquete (D-145, D-146): el entorno de Python de los trabajadores, la copia de los
//! programas que no depende de dónde esté montado el AppImage y el fichero de ejecutores que apunta a las dos cosas.
//!
//! ```text
//! <data>/                      $TALOS_DATA, o $XDG_DATA_HOME/talos, o ~/.local/share/talos
//!   FROM-TALOS.txt                marca: sin ella no se borra nada de esta carpeta
//!   program/<id>/              copia del paquete: talos, talos-mcp, workers/, skill/…  (id = la de talos-package.json)
//!   python/<id>/python/         Python 3.10 propio con las ruedas puestas (id = huella de install/environment.json)
//!   bin/talos, bin/talos-mcp    enlaces a lo de program/<id>: la ruta que no cambia
//!   habilidad                   enlace a la de program/<id>
//!   executors.json             generado
//!   installed.json              lo último que se escribe: si está y casa, está listo
//!   downloads/                  lo bajado, mientras se prepara
//! ```
//! A folder set up by the beta (v0.1.0-beta) has `DE-TALOS.txt`, `programa/`, `descargas/`, `ejecutores.json` and
//! `instalado.json`: `talos setup` sets up over it and then deletes those; `talos uninstall` deletes them too.
//!
//! Todo se hace con nombre `.parcial` y se renombra acabado: un corte no deja nada que parezca listo.

pub mod bajar;
pub mod datos;
pub mod entorno;
pub mod paquete;
pub mod preparar;
pub mod revisar;
pub mod serie;
pub mod sistema;

/// Por qué no se ha podido, en llano, y con qué código sale la orden.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Fallo {
    pub codigo: &'static str,
    pub texto: String,
}

impl Fallo {
    pub fn new(codigo: &'static str, texto: impl Into<String>) -> Fallo {
        Fallo {
            codigo,
            texto: texto.into(),
        }
    }

    /// 2 = no se ha hecho nada porque falta algo de quien llama; 3 = sin red; 4 = sin sitio; 1 = lo demás.
    pub fn salida(&self) -> i32 {
        match self.codigo {
            "incorrect_usage" | "needs_permission" => 2,
            "no_network" => 3,
            "no_space" => 4,
            _ => 1,
        }
    }
}

/// `Fallo` de un error del disco: el de «sin sitio» va aparte, porque se arregla de otra manera.
pub fn del_disco(que: &str, e: &std::io::Error) -> Fallo {
    if talos_nucleo::disco::es_sin_espacio(e) {
        Fallo::new(
            "no_space",
            format!("{que}: the disk is full. Make room and repeat the command: what was already downloaded is \
                     reused."),
        )
    } else {
        Fallo::new("disk", format!("{que}: {e}"))
    }
}
