//! Los recibos que las probetas hacen fuera del núcleo (sintéticos, o de la operación corrida en el proceso) pasan por él
//! antes de que un caso los use (D-144): el núcleo no deja entrar en una orden ninguno que no haya publicado (D-140), y
//! no hay ninguna opción que lo apague para las pruebas. Cada uno se lanza con `talos lanzar` en un estado de pruebas,
//! con `nucleo/pruebas/sintetico.py` de trabajador, que escribe ese mismo recibo; el núcleo le pone lo suyo
//! (`id_trabajo`, `entradas`, `contexto`), lo valida contra su declaración y lo publica, y el fichero de la base pasa a
//! ser el publicado. Su trabajo se copia a la carpeta de estado de cada cara.
//!
//! Un recibo hecho con otro (la medida, con su impresión) se publica después que ese otro, con el ya publicado de
//! entrada: la cadena es de verdad. Las demás entradas, con el contenido que tenga su huella en la base del caso; las que
//! la probeta no deja (el proyecto del laminado), con un relleno que lo dice.

use std::collections::{BTreeMap, BTreeSet};
use std::fs::TryLockError;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use serde_json::{json, Map, Value};

use super::copiar_carpeta;
use crate::comun::*;

/// Publica cada recibo de `rutas` (relativas a `base`) y lo deja en su sitio. `estados`: las carpetas de estado que
/// tienen que conocer sus trabajos. Las bases de los trabajos quedan en `aparte`,
/// que tiene que estar dentro de la raíz del servidor: por MCP, de un trabajo de fuera no se dice que esté retocado (D-038).
pub fn publicar(
    base: &Path,
    aparte: &Path,
    rutas: &[String],
    estados: &[&Path],
    catalogo: &talos_contrato::Catalogo,
) {
    let mut contenidos = BTreeMap::new();
    leer_todo(base, &mut contenidos);
    let mut p = Publicador {
        base,
        aparte,
        estados,
        catalogo,
        contenidos,
        hechos: BTreeMap::new(),
    };
    let pedidos: BTreeSet<PathBuf> = rutas.iter().map(|r| base.join(r)).collect();
    let huellas: Vec<String> = p
        .contenidos
        .iter()
        .filter(|(_, (donde, b))| donde.iter().any(|r| pedidos.contains(r)) && recibo(b).is_some())
        .map(|(h, _)| h.clone())
        .collect();
    for h in huellas {
        p.publicar(&h);
    }
}

fn recibo(bytes: &[u8]) -> Option<Value> {
    let v: Value = serde_json::from_slice(bytes).ok()?;
    (v["formato"] == "talos-recibo/1").then_some(v)
}

/// Huella → (rutas, contenido) de cada fichero de la base, como la dejó la probeta.
type Contenidos = BTreeMap<String, (Vec<PathBuf>, Vec<u8>)>;

fn leer_todo(dir: &Path, a: &mut Contenidos) {
    for e in std::fs::read_dir(dir).unwrap().flatten() {
        if e.file_type().unwrap().is_dir() {
            leer_todo(&e.path(), a);
        } else {
            let bytes = std::fs::read(e.path()).unwrap();
            let h = talos_contrato::sha256_hex(&bytes);
            a.entry(h).or_insert((vec![], bytes)).0.push(e.path());
        }
    }
}

struct Publicador<'a> {
    base: &'a Path,
    aparte: &'a Path,
    estados: &'a [&'a Path],
    catalogo: &'a talos_contrato::Catalogo,
    contenidos: Contenidos,
    /// Huella del recibo de la probeta → el recibo publicado.
    hechos: BTreeMap<String, Vec<u8>>,
}

impl Publicador<'_> {
    fn publicar(&mut self, huella: &str) -> Vec<u8> {
        if let Some(b) = self.hechos.get(huella) {
            return b.clone();
        }
        let (rutas, bytes) = self.contenidos[huella].clone();
        let mut cuerpo = recibo(&bytes).unwrap();
        let orden = cuerpo["orden"].as_str().unwrap().to_string();
        let declarada = self.catalogo.buscar(&orden).unwrap();
        let dir = self.aparte.join(&huella[..16]);
        let mut entradas = vec![];
        for e in cuerpo["entradas"].as_array().unwrap().clone() {
            let (papel, ruta) = (e["papel"].as_str().unwrap(), e["ruta"].as_str().unwrap());
            let h = e["sha256"].as_str().unwrap();
            let contenido = match self.contenidos.get(h).map(|(_, b)| b.clone()) {
                Some(b) if recibo(&b).is_some() => {
                    let publicado = self.publicar(h);
                    // Lo que el recibo dice de ese otro por su huella (`datos.masa` de `medir`), con la de ahora.
                    let texto = cuerpo.to_string();
                    let texto = texto.replace(h, &talos_contrato::sha256_hex(&publicado));
                    cuerpo = serde_json::from_str(&texto).unwrap();
                    publicado
                }
                Some(b) => b,
                None => {
                    assert!(
                        declarada.recibo_de(papel).is_none(),
                        "{}: el recibo de {orden} se hizo con otro ({ruta}, {h}) que la probeta no deja en la base",
                        rutas[0].display()
                    );
                    format!("Relleno de las pruebas: {ruta}, que la probeta no deja.\n")
                        .into_bytes()
                }
            };
            let f = dir.join(ruta);
            std::fs::create_dir_all(f.parent().unwrap()).unwrap();
            std::fs::write(f, contenido).unwrap();
            entradas.push(json!({ "papel": papel, "ruta": ruta }));
        }
        std::fs::create_dir_all(&dir).unwrap();
        for suyo in ["id_trabajo", "entradas", "contexto"] {
            cuerpo.as_object_mut().unwrap().remove(suyo);
        }
        let publicado = self.lanzar(&orden, &dir, entradas, cuerpo);
        for r in rutas {
            std::fs::write(r, &publicado).unwrap();
        }
        self.hechos.insert(huella.into(), publicado.clone());
        publicado
    }

    /// `talos lanzar` y `talos estado` hasta el recibo, en un estado propio; el trabajo se copia a los de las caras.
    fn lanzar(&self, orden: &str, dir: &Path, entradas: Vec<Value>, cuerpo: Value) -> Vec<u8> {
        let trabajador = raiz_repo().canonicalize().unwrap();
        let trabajador = trabajador.join("nucleo/pruebas/sintetico.py");
        let mut ordenes = Map::new();
        // Como en los ejecutores de verdad, todas: el núcleo solo mira la de la petición.
        for o in self.catalogo.ordenes() {
            let version = &o.declaracion.version;
            ordenes.insert(
                o.declaracion.nombre.clone(),
                json!({ "version": version, "memoria_max_mb": 200, "tiempo_max_s": 60, "argv": ["python3", trabajador] }),
            );
        }
        // El estado del publicador va fuera de la base del trabajo, en el primero de las caras.
        let mut b = Banco::con(
            "talos-publicador",
            json!({ "formato": "talos-ejecutores/1", "turnos": 1, "ordenes": ordenes }),
        );
        b.estado = self.estados[0].to_path_buf();
        let peticion = dir.join("peticion-de-prueba.json");
        let p = json!({ "formato": "talos-peticion/1", "orden": orden, "entradas": entradas,
                        "parametros": { "cuerpo": cuerpo } });
        std::fs::write(&peticion, p.to_string()).unwrap();
        let (salida, s) = b.talos(&["lanzar", peticion.to_str().unwrap()], dir);
        // Un caso que repite la probeta de otro repite también sus recibos: ya están, y `lanzar` da el que hay.
        let hay = s["formato"] == "talos-recibo/1";
        assert!(hay || salida == 0, "{}: {s}", self.base.display());
        let id = s["id_trabajo"].as_str().unwrap().to_string();
        let inicio = Instant::now();
        let r = loop {
            let (_, s) = b.talos(&["estado", &id, "--esperar", "5"], dir);
            if s["formato"] == "talos-recibo/1" {
                break s;
            }
            assert!(inicio.elapsed() < Duration::from_secs(60), "{s}");
        };
        assert_eq!(
            (&r["codigo"], &r["veredicto"]),
            (&cuerpo["codigo"], &cuerpo["veredicto"]),
            "el núcleo no publicó el recibo de la probeta tal cual: {r}"
        );
        let trabajo = |e: &Path| e.join("trabajos").join(&id);
        for otro in &self.estados[1..] {
            if !trabajo(otro).exists() {
                copiar_trabajo(&trabajo(self.estados[0]), &trabajo(otro));
            }
        }
        std::fs::read(trabajo(self.estados[0]).join("recibo.json")).unwrap()
    }
}

/// Copia la carpeta de un trabajo que ya dio su recibo, cuando el núcleo ha acabado con ella. El recibo se publica antes de
/// cerrar del todo (`Nucleo::cerrar`): después el supervisor aún borra `tmp/` y escribe en `registro.log`. Tiene
/// `cierre.lock` cogido hasta que sale, y eso es lo que se espera: desde ahí nadie toca la carpeta.
pub fn copiar_trabajo(de: &Path, a: &Path) {
    let cierre = std::fs::File::open(de.join("cierre.lock")).unwrap();
    let inicio = Instant::now();
    while let Err(e) = cierre.try_lock() {
        assert!(
            matches!(e, TryLockError::WouldBlock) && inicio.elapsed() < ESPERA_LARGA,
            "{} sigue sin cerrar: {e}",
            de.display()
        );
        std::thread::sleep(Duration::from_millis(5));
    }
    std::fs::create_dir_all(a).unwrap();
    copiar_carpeta(de, a);
}

/// Lo que un caso cambia a mano en un recibo ya publicado (`retoca` en la tabla): {ruta: {"clave.de.dentro": valor}}.
pub fn retocar(base: &Path, retoca: &Value) {
    for (ruta, cambios) in retoca.as_object().into_iter().flatten() {
        let mut v = leer_json(&base.join(ruta));
        for (clave, valor) in cambios.as_object().unwrap() {
            let x = clave
                .split('.')
                .try_fold(&mut v, |v, k| v.get_mut(k))
                .unwrap_or_else(|| panic!("{ruta} no tiene «{clave}»"));
            assert_ne!(x, valor, "{ruta}: «{clave}» ya vale eso: no retoca nada");
            *x = valor.clone();
        }
        std::fs::write(base.join(ruta), v.to_string()).unwrap();
    }
}
