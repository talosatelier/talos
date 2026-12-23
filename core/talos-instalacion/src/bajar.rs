//! Bajar un fichero con lo que haya en el equipo: `curl`, `wget` o `python3`. Da igual cuál: lo que vale es la huella,
//! que se mira aquí. (El núcleo no lleva cliente de red.)

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Duration;

use crate::entorno::Descarga;
use crate::paquete::huella;
use crate::sistema::{correr, en_el_path, final_de, libre, morir_conmigo};
use crate::{del_disco, Fallo};

/// Argumentos: dirección y destino; sin destino solo pregunta si está.
const PYTHON: &str = "import sys,shutil,urllib.request as u\n\
    q=u.Request(sys.argv[1],method='GET' if len(sys.argv)>2 else 'HEAD',headers={'User-Agent':'talos-setup'})\n\
    r=u.urlopen(q,timeout=30)\n\
    if len(sys.argv)>2:\n    with open(sys.argv[2],'wb') as f: shutil.copyfileobj(r,f)\n";

#[derive(Debug, Clone)]
pub enum Bajador {
    Curl(PathBuf),
    Wget(PathBuf),
    Python(PathBuf),
}

impl Bajador {
    pub fn buscar() -> Result<Bajador, Fallo> {
        en_el_path("curl")
            .map(Bajador::Curl)
            .or_else(|| en_el_path("wget").map(Bajador::Wget))
            .or_else(|| en_el_path("python3").map(Bajador::Python))
            .ok_or_else(|| {
                Fallo::new(
                    "no_downloader",
                    "Downloading what is missing needs curl, wget or python3, and this computer has none of them.",
                )
            })
    }

    fn orden(&self, url: &str, destino: Option<&Path>) -> Command {
        let mut c;
        match self {
            Bajador::Curl(p) => {
                c = Command::new(p);
                // `-q` lo primero: sin el ~/.curlrc de la persona.
                c.args([
                    "-q",
                    "-fsSL",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                ]);
                c.args(["--connect-timeout", "20"]);
                match destino {
                    Some(d) => c
                        .args([
                            "--speed-limit",
                            "1000",
                            "--speed-time",
                            "60",
                            "--retry",
                            "2",
                            "-o",
                        ])
                        .arg(d),
                    None => c.args(["--head", "--max-time", "30", "-o", "/dev/null"]),
                };
            }
            Bajador::Wget(p) => {
                c = Command::new(p);
                c.args([
                    "--no-config",
                    "-nv",
                    "--https-only",
                    "--timeout=30",
                    "--tries=3",
                ]);
                match destino {
                    Some(d) => c.arg("-O").arg(d),
                    None => c.args(["--spider", "--tries=1"]),
                };
            }
            Bajador::Python(p) => {
                c = Command::new(p);
                c.args(["-I", "-c", PYTHON, url]);
                if let Some(d) = destino {
                    c.arg(d);
                }
                return c;
            }
        }
        c.arg(url);
        c
    }

    /// ¿Contesta el sitio? Se mira antes de empezar.
    pub fn contesta(&self, url: &str) -> Result<(), Fallo> {
        let por = match correr(&mut self.orden(url, None), Duration::from_secs(60)) {
            Ok(d) if d.bien => return Ok(()),
            Ok(d) => final_de(&d.errores),
            Err(e) => e,
        };
        Err(Fallo::new(
            "no_network",
            format!(
                "No network, or {} does not answer ({por}). Nothing has started downloading.",
                sitio(url)
            ),
        ))
    }

    /// Baja `d` a `carpeta` con nombre `.parcial` y le da el suyo si sus bytes y su huella son los fijados. `avance`
    /// recibe los bytes que lleva.
    pub fn bajar(
        &self,
        d: &Descarga,
        carpeta: &Path,
        mut avance: impl FnMut(u64),
    ) -> Result<(), Fallo> {
        let parcial = carpeta.join(format!("{}.parcial", d.fichero));
        let _ = std::fs::remove_file(&parcial);
        let mut hijo = morir_conmigo(
            self.orden(&d.url, Some(&parcial))
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::piped()),
        )
        .spawn()
        .map_err(|e| {
            Fallo::new(
                "no_downloader",
                format!("The downloader does not start: {e}"),
            )
        })?;
        let estado = loop {
            match hijo.try_wait() {
                Ok(Some(s)) => break s,
                Ok(None) => {}
                Err(e) => return Err(del_disco("Downloading", &e)),
            }
            avance(
                std::fs::metadata(&parcial)
                    .map(|m| m.len())
                    .unwrap_or(0)
                    .min(d.bytes),
            );
            std::thread::sleep(Duration::from_millis(100));
        };
        if !estado.success() {
            let mut dicho = String::new();
            if let Some(mut e) = hijo.stderr.take() {
                let _ = std::io::Read::read_to_string(&mut e, &mut dicho);
            }
            let _ = std::fs::remove_file(&parcial);
            // El parcial ya está borrado: si ni así cabe lo que faltaba, es el disco y no la red.
            if libre(carpeta).is_ok_and(|l| l < d.bytes) {
                return Err(Fallo::new(
                    "no_space",
                    format!(
                        "The disk filled up while downloading {}. Make room and repeat the command: what was already \
                         downloaded is reused.",
                        d.fichero
                    ),
                ));
            }
            return Err(Fallo::new(
                "no_network",
                format!(
                    "The download of {} from {} was cut off ({}). Repeat the command: what was already downloaded is \
                     reused.",
                    d.fichero,
                    sitio(&d.url),
                    final_de(&dicho)
                ),
            ));
        }
        if !es_la_fijada(d, &parcial) {
            let _ = std::fs::remove_file(&parcial);
            return Err(Fallo::new(
                "different_fingerprint",
                format!(
                    "What arrived from {} is not {} (its fingerprint does not match): it has been deleted and is not \
                     used. It may be a wifi portal or a network filter; if it happens again, report it.",
                    sitio(&d.url),
                    d.fichero
                ),
            ));
        }
        std::fs::rename(&parcial, carpeta.join(&d.fichero))
            .map_err(|e| del_disco("What was downloaded could not be saved", &e))
    }
}

pub fn es_la_fijada(d: &Descarga, ruta: &Path) -> bool {
    std::fs::metadata(ruta).is_ok_and(|m| m.len() == d.bytes)
        && huella(ruta).is_ok_and(|h| h == d.sha256)
}

pub fn sitio(url: &str) -> &str {
    url.split('/').nth(2).unwrap_or(url)
}
