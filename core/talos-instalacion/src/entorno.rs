//! `install/environment.json` (`talos-environment/1`): el Python y las ruedas que se bajan, cada uno con su dirección, sus
//! bytes y su sha256. Lo escribe `install/fijar_entorno.py` a partir de `workers/requirements.lock`.

use std::path::Path;

use serde::Deserialize;
use sha2::{Digest, Sha256};
use talos_nucleo::disco::leer_acotado;

use crate::paquete::hexadecimal;
use crate::Fallo;

pub const RUTA: &str = "install/environment.json";

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Descarga {
    #[serde(rename = "name")]
    pub nombre: String,
    pub version: String,
    #[serde(rename = "file")]
    pub fichero: String,
    pub url: String,
    pub bytes: u64,
    pub sha256: String,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Forma {
    #[serde(rename = "format")]
    formato: String,
    #[serde(rename = "min_glibc")]
    glibc_min: [u32; 2],
    #[serde(rename = "takes_bytes")]
    ocupa_bytes: u64,
    python: Descarga,
    #[serde(rename = "wheels")]
    ruedas: Vec<Descarga>,
}

#[derive(Debug, Clone)]
pub struct Entorno {
    /// 16 cifras de la huella del fichero: otro Python u otra rueda es otro entorno.
    pub id: String,
    pub glibc_min: [u32; 2],
    /// Lo que ocupa montado (medido al fijarlo).
    pub ocupa_bytes: u64,
    pub python: Descarga,
    pub ruedas: Vec<Descarga>,
}

impl Entorno {
    pub fn leer(programa: &Path) -> Result<Entorno, Fallo> {
        let ruta = programa.join(RUTA);
        let mal = |por: String| {
            Fallo::new(
                "damaged_package",
                format!(
                    "{} is not valid ({por}): download TALOS again.",
                    ruta.display()
                ),
            )
        };
        let bytes = leer_acotado(&ruta, 4 << 20, false).map_err(|e| mal(e.to_string()))?;
        let f: Forma = serde_json::from_slice(&bytes).map_err(|e| mal(e.to_string()))?;
        if f.formato != "talos-environment/1" {
            return Err(mal(format!("format “{}”", f.formato)));
        }
        let e = Entorno {
            id: hexadecimal(Sha256::digest(&bytes))[..16].to_string(),
            glibc_min: f.glibc_min,
            ocupa_bytes: f.ocupa_bytes,
            python: f.python,
            ruedas: f.ruedas,
        };
        for d in e.descargas() {
            let huella_ok = d.sha256.len() == 64 && d.sha256.bytes().all(|b| b.is_ascii_hexdigit());
            if !huella_ok || d.fichero.contains('/') || d.fichero.starts_with('.') {
                return Err(mal(format!(
                    "“{}” has no fingerprint or a bad name",
                    d.fichero
                )));
            }
        }
        Ok(e)
    }

    pub fn descargas(&self) -> impl Iterator<Item = &Descarga> {
        std::iter::once(&self.python).chain(&self.ruedas)
    }

    pub fn bytes(&self) -> u64 {
        self.descargas().map(|d| d.bytes).sum()
    }

    /// Lo que lee `pip --require-hashes`: cada rueda con su versión y su única huella.
    pub fn requisitos(&self) -> String {
        self.ruedas
            .iter()
            .map(|r| format!("{}=={} --hash=sha256:{}\n", r.nombre, r.version, r.sha256))
            .collect()
    }
}
