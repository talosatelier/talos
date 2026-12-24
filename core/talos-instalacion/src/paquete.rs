//! El paquete: la carpeta en la que está el binario que corre, si lleva al lado su `talos-package.json` (lo escribe
//! `install/montar_programa.py` al empaquetar). Un binario compilado en el repo no lo lleva y no es un paquete.

use std::collections::BTreeMap;
use std::io::{Read, Write};
use std::path::{Component, Path, PathBuf};

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use talos_nucleo::disco::leer_acotado;

use crate::{del_disco, Fallo};

pub const FORMATO_PAQUETE: &str = "talos-package/1";
pub const FICHERO: &str = "talos-package.json";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Ficha {
    #[serde(rename = "format")]
    pub formato: String,
    /// 16 cifras hexadecimales: la huella de la lista de ficheros. Cambia si cambia cualquiera.
    pub id: String,
    pub version: String,
    pub commit: String,
    /// Se empaquetó con cambios sin guardar en el repo.
    #[serde(rename = "with_changes")]
    pub con_cambios: bool,
    /// Ruta relativa → sha256.
    #[serde(rename = "files")]
    pub ficheros: BTreeMap<String, String>,
}

#[derive(Debug, Clone)]
pub struct Paquete {
    pub dir: PathBuf,
    pub ficha: Ficha,
}

impl Paquete {
    pub fn leer(dir: &Path) -> Result<Option<Paquete>, Fallo> {
        let ruta = dir.join(FICHERO);
        let mal = |por: String| {
            Fallo::new(
                "damaged_package",
                format!(
                    "{} is not valid ({por}): download TALOS again.",
                    ruta.display()
                ),
            )
        };
        let bytes = match leer_acotado(&ruta, 4 << 20, false) {
            Ok(b) => b,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
            Err(e) => return Err(mal(e.to_string())),
        };
        let ficha: Ficha = serde_json::from_slice(&bytes).map_err(|e| mal(e.to_string()))?;
        if ficha.formato != FORMATO_PAQUETE {
            return Err(mal(format!("format “{}”", ficha.formato)));
        }
        if ficha.id.len() != 16 || !ficha.id.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err(mal("its id is not 16 hexadecimal digits".into()));
        }
        let dentro = |r: &str| {
            !r.is_empty()
                && Path::new(r)
                    .components()
                    .all(|c| matches!(c, Component::Normal(_)))
        };
        if let Some(r) = ficha.ficheros.keys().find(|r| !dentro(r)) {
            return Err(mal(format!("it names “{r}”")));
        }
        Ok(Some(Paquete {
            dir: dir.to_path_buf(),
            ficha,
        }))
    }

    /// El del binario que corre (resuelto: por un enlace de `bin/` se llega a su `program/<id>`).
    pub fn propio() -> Result<Option<Paquete>, Fallo> {
        match std::env::current_exe()
            .ok()
            .and_then(|e| e.parent().map(Path::to_path_buf))
        {
            Some(dir) => Paquete::leer(&dir),
            None => Ok(None),
        }
    }

    /// Los ficheros que faltan o no son los del paquete.
    pub fn cambiados(&self) -> Vec<String> {
        self.ficha
            .ficheros
            .iter()
            .filter(|(r, h)| huella(&self.dir.join(r)).ok().as_ref() != Some(h))
            .map(|(r, _)| r.clone())
            .collect()
    }

    /// Copia el paquete a `destino` (que no existe) comprobando cada huella al vuelo.
    pub fn copiar_a(&self, destino: &Path) -> Result<(), Fallo> {
        for (ruta, esperada) in &self.ficha.ficheros {
            let (de, a) = (self.dir.join(ruta), destino.join(ruta));
            let hecha = copiar(&de, &a)
                .map_err(|e| del_disco(&format!("{ruta} could not be copied"), &e))?;
            if hecha != *esperada {
                return Err(Fallo::new(
                    "damaged_package",
                    format!(
                        "{} is not the package's file: download TALOS again.",
                        de.display()
                    ),
                ));
            }
        }
        copiar(&self.dir.join(FICHERO), &destino.join(FICHERO))
            .map_err(|e| del_disco("talos-package.json could not be copied", &e))?;
        Ok(())
    }
}

pub fn hexadecimal(h: impl AsRef<[u8]>) -> String {
    h.as_ref().iter().map(|b| format!("{b:02x}")).collect()
}

fn recorrer(de: &Path, mut a: impl Write) -> std::io::Result<String> {
    let mut f = std::fs::File::open(de)?;
    let mut h = Sha256::new();
    let mut trozo = vec![0u8; 1 << 17];
    loop {
        let n = f.read(&mut trozo)?;
        if n == 0 {
            return Ok(hexadecimal(h.finalize()));
        }
        h.update(&trozo[..n]);
        a.write_all(&trozo[..n])?;
    }
}

pub fn huella(ruta: &Path) -> std::io::Result<String> {
    recorrer(ruta, std::io::sink())
}

/// Copia con su permiso de ejecución y devuelve la huella de lo copiado.
fn copiar(de: &Path, a: &Path) -> std::io::Result<String> {
    use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
    if let Some(d) = a.parent() {
        std::fs::create_dir_all(d)?;
    }
    let ejecutable = std::fs::metadata(de)?.permissions().mode() & 0o111 != 0;
    let mut salida = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(if ejecutable { 0o755 } else { 0o644 })
        .open(a)?;
    let h = recorrer(de, &mut salida)?;
    salida.flush()?;
    Ok(h)
}
