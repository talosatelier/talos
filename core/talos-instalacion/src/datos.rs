//! La carpeta de datos de TALOS y lo que hay en ella.

use std::ffi::OsString;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use talos_nucleo::disco::{escribir_atomico, leer_acotado};
use talos_nucleo::rutas::carpeta_estado;
use talos_nucleo::shell::quoted;

use crate::{del_disco, Fallo};

pub const FORMATO_INSTALADO: &str = "talos-installed/1";
pub const MARCA: &str = "FROM-TALOS.txt";
/// The mark of the beta (v0.1.0-beta), with the names of before: such a folder is TALOS's too, or nobody could update.
const BETA_MARK: &str = "DE-TALOS.txt";
/// What the beta wrote with another name. `python/`, `bin/`, `habilidad` and `cerrojo` have the same one today.
const BETA_LEFTOVERS: [&str; 4] = ["instalado.json", "ejecutores.json", "programa", "descargas"];
const TEXTO_MARCA: &str =
    "This folder belongs to TALOS: `talos setup` fills it and `talos uninstall` deletes it.\n\
     Do not keep anything of yours here.\n";

/// `$TALOS_DATA` (absoluta), o `$XDG_DATA_HOME/talos`, o `~/.local/share/talos`. Mismas reglas que la carpeta de estado.
pub fn carpeta_datos(var: impl Fn(&str) -> Option<OsString>) -> Result<PathBuf, Fallo> {
    let no_vacia = |n: &str| var(n).filter(|v| !v.is_empty()).map(PathBuf::from);
    let ruta = if let Some(r) = no_vacia("TALOS_DATA") {
        if !r.is_absolute() {
            return Err(Fallo::new(
                "incorrect_usage",
                format!(
                    "TALOS_DATA=“{}” is a relative path: set an absolute one.",
                    r.display()
                ),
            ));
        }
        r
    } else if let Some(r) = no_vacia("XDG_DATA_HOME").filter(|r| r.is_absolute()) {
        r.join("talos")
    } else if let Some(r) = no_vacia("HOME").filter(|r| r.is_absolute()) {
        r.join(".local/share/talos")
    } else {
        return Err(Fallo::new(
            "incorrect_usage",
            "There is no data folder: TALOS_DATA, XDG_DATA_HOME and HOME are missing (or are not absolute).",
        ));
    };
    // Va escrita dentro de un JSON y en el argv de los trabajadores.
    if ruta.to_str().is_none() {
        return Err(Fallo::new(
            "incorrect_usage",
            format!(
                "The data folder {} is not UTF-8 text: choose another one with TALOS_DATA.",
                ruta.display()
            ),
        ));
    }
    Ok(ruta)
}

/// That a variable of the beta is set, and what to do about it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OldVariable {
    /// Its item in `talos doctor` and its step in `talos setup --json`.
    pub id: &'static str,
    pub name: &'static str,
    pub text: String,
    pub what_to_do: String,
}

impl std::fmt::Display for OldVariable {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}\n{}", self.text, self.what_to_do)
    }
}

/// `TALOS_DATOS` and `TALOS_ESTADO`, the ones that are set: `setup`, `doctor` and `uninstall` say that they are no longer read
/// and, if what the beta left is there, what to do with that folder (D-385). Here it is only looked at.
pub fn old_variables(var: impl Fn(&str) -> Option<OsString>) -> Vec<OldVariable> {
    let told = |old: &str, today: &str, now: Option<PathBuf>, beta: fn(&Path) -> bool| {
        let value = var(old).filter(|v| !v.is_empty())?;
        let there = Path::new(&value);
        let real = |r: &Path| std::fs::canonicalize(r).unwrap_or_else(|_| r.into());
        let shown = quoted(&value);
        Some((
            format!("{old} is set ({shown}), and TALOS no longer reads it: that variable is now called {today}."),
            // The beta took no relative path, and one that is not UTF-8 text could not be copied from here.
            there.is_absolute() && value.to_str().is_some() && beta(there),
            now.is_some_and(|n| real(&n) == real(there)),
            shown,
        ))
    };
    let data = told("TALOS_DATOS", "TALOS_DATA", carpeta_datos(&var).ok(), |r| {
        r.join(BETA_MARK).is_file()
    })
    .map(|(mut text, beta, todays, folder)| {
        // If it is also the data folder of today, `setup` and `uninstall` already see to what the beta left in it.
        let what_to_do = if todays {
            "Unset TALOS_DATOS: the data folder is already that one.".into()
        } else if beta {
            text.push_str(
                " What TALOS 0.1.0-beta set up is still in that folder, taking up space: this TALOS does not use it, \
                 and nothing in it has been touched.",
            );
            format!(
                "To go on in that folder: export TALOS_DATA={folder} (leave it set for good) and then `talos setup`, \
                 which puts this TALOS there and removes the beta. To remove the beta, without setting up anything: \
                 TALOS_DATA={folder} talos uninstall"
            )
        } else {
            "If TALOS has to go in that folder, set TALOS_DATA to it. And unset TALOS_DATOS.".into()
        };
        OldVariable { id: "old_data_variable", name: "Data folder of the beta", text, what_to_do }
    });
    let state = told("TALOS_ESTADO", "TALOS_STATE", carpeta_estado(&var).ok(), |r| {
        r.join("trabajos").is_dir() && r.join("turnos").is_dir()
    })
    .map(|(mut text, beta, todays, folder)| {
        if beta {
            text.push_str(
                " The jobs of TALOS 0.1.0-beta are still in that folder, in `trabajos`: this TALOS does not read them, \
                 not even with TALOS_STATE, and nothing in it has been touched.",
            );
        }
        let what_to_do = if todays {
            "Unset TALOS_ESTADO: the new jobs already go in that folder.".into()
        } else if beta {
            format!(
                "To keep the new jobs in that folder too: export TALOS_STATE={folder} (leave it set for good). They go \
                 apart, in `jobs`. And unset TALOS_ESTADO."
            )
        } else {
            "If the jobs have to go in that folder, set TALOS_STATE to it. And unset TALOS_ESTADO.".into()
        };
        OldVariable { id: "old_state_variable", name: "Jobs folder of the beta", text, what_to_do }
    });
    data.into_iter().chain(state).collect()
}

/// Qué hay instalado. Es lo último que escribe `preparar`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Instalado {
    #[serde(rename = "format")]
    pub formato: String,
    /// `id` del paquete del que salió `program/<id>`.
    #[serde(rename = "package")]
    pub paquete: String,
    pub version: String,
    pub commit: String,
    /// `id` del entorno: `python/<id>`.
    #[serde(rename = "environment")]
    pub entorno: String,
    /// Bambu Studio, si se dio con `--bambu`.
    #[serde(default)]
    pub bambu: Option<String>,
}

#[derive(Debug, Clone)]
pub struct Datos {
    pub raiz: PathBuf,
}

impl Datos {
    pub fn del_entorno() -> Result<Datos, Fallo> {
        Ok(Datos {
            raiz: carpeta_datos(|k| std::env::var_os(k))?,
        })
    }

    pub fn programas(&self) -> PathBuf {
        self.raiz.join("program")
    }
    pub fn programa(&self, id: &str) -> PathBuf {
        self.programas().join(id)
    }
    pub fn pythones(&self) -> PathBuf {
        self.raiz.join("python")
    }
    pub fn python(&self, id: &str) -> PathBuf {
        self.pythones().join(id)
    }
    /// El intérprete de un entorno. Dentro de `python/<id>/` va la carpeta `python/` del fichero bajado, tal cual.
    pub fn interprete(&self, id: &str) -> PathBuf {
        interprete_en(&self.python(id))
    }
    pub fn descargas(&self) -> PathBuf {
        self.raiz.join("downloads")
    }
    pub fn bin(&self) -> PathBuf {
        self.raiz.join("bin")
    }
    /// Los enlaces que no cambian de ruta y a qué apuntan dentro de `program/<id>`.
    pub fn enlaces(&self) -> [(PathBuf, &'static str); 3] {
        [
            (self.bin().join("talos"), "talos"),
            (self.bin().join("talos-mcp"), "talos-mcp"),
            (self.raiz.join("habilidad"), "skill"),
        ]
    }
    pub fn ejecutores(&self) -> PathBuf {
        self.raiz.join("executors.json")
    }
    pub fn instalado(&self) -> PathBuf {
        self.raiz.join("installed.json")
    }
    pub fn cerrojo(&self) -> PathBuf {
        self.raiz.join("cerrojo")
    }
    pub fn marca(&self) -> PathBuf {
        self.raiz.join(MARCA)
    }

    /// What the beta left here and has another name today, `instalado.json` first and its mark last. Nothing without its
    /// mark: then those names are not from TALOS.
    pub fn beta_leftovers(&self) -> Vec<PathBuf> {
        let mark = self.raiz.join(BETA_MARK);
        if !mark.is_file() {
            return vec![];
        }
        let names = BETA_LEFTOVERS.iter().map(|n| self.raiz.join(n));
        names.chain([mark]).collect()
    }
    /// Is this folder TALOS's? With today's mark or with the beta's.
    pub fn is_ours(&self) -> bool {
        self.marca().is_file() || self.raiz.join(BETA_MARK).is_file()
    }

    /// Lo instalado, o `None` si no hay nada (o no se puede leer: es lo mismo, hay que preparar).
    pub fn leer_instalado(&self) -> Option<Instalado> {
        let bytes = leer_acotado(&self.instalado(), 1 << 20, false).ok()?;
        let i: Instalado = serde_json::from_slice(&bytes).ok()?;
        let simple = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_alphanumeric());
        // Los id se usan como nombre de carpeta: nada que pueda salir de ella.
        (i.formato == FORMATO_INSTALADO && simple(&i.paquete) && simple(&i.entorno)).then_some(i)
    }

    /// Crea la carpeta con su marca. Una que ya existe, con algo dentro y sin la marca, no es de TALOS: no se toca
    /// (si no, `talos uninstall` borraría lo de otro).
    pub fn crear(&self) -> Result<(), Fallo> {
        let mal = |e: std::io::Error| {
            del_disco(
                &format!("The data folder {} cannot be used", self.raiz.display()),
                &e,
            )
        };
        std::fs::create_dir_all(&self.raiz).map_err(mal)?;
        if self.marca().is_file() {
            return Ok(());
        }
        // Over a beta's folder, today's mark goes in next to the old one.
        if !self.is_ours() && std::fs::read_dir(&self.raiz).map_err(mal)?.next().is_some() {
            return Err(self.no_es_de_talos());
        }
        escribir_atomico(&self.marca(), TEXTO_MARCA.as_bytes()).map_err(mal)
    }

    pub fn no_es_de_talos(&self) -> Fallo {
        Fallo::new(
            "folder_not_ours",
            format!(
                "The folder {} has things in it and TALOS did not make it ({MARCA} is missing): it is left alone. \
                 Empty it or choose another one with TALOS_DATA.",
                self.raiz.display()
            ),
        )
    }
}

pub fn interprete_en(entorno: &Path) -> PathBuf {
    entorno.join("python/bin/python3.10")
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn con(v: &'static [(&str, &str)]) -> impl Fn(&str) -> Option<OsString> {
        move |k| {
            v.iter()
                .find(|(n, _)| *n == k)
                .map(|(_, x)| OsString::from(x))
        }
    }

    #[test]
    fn la_carpeta_sale_de_talos_datos_de_xdg_o_de_home() {
        let todas = con(&[
            ("TALOS_DATA", "/d"),
            ("XDG_DATA_HOME", "/x"),
            ("HOME", "/h"),
        ]);
        assert_eq!(carpeta_datos(todas).unwrap(), PathBuf::from("/d"));
        let xdg = con(&[("XDG_DATA_HOME", "/x"), ("HOME", "/h")]);
        assert_eq!(carpeta_datos(xdg).unwrap(), PathBuf::from("/x/talos"));
        let home = con(&[("XDG_DATA_HOME", "relativa"), ("HOME", "/h")]);
        assert_eq!(
            carpeta_datos(home).unwrap(),
            PathBuf::from("/h/.local/share/talos")
        );
        assert!(carpeta_datos(con(&[("TALOS_DATA", "relativa"), ("HOME", "/h")])).is_err());
        assert!(carpeta_datos(con(&[])).is_err());
    }
}
