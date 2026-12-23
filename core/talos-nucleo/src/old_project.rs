//! A project made with TALOS 0.1.0-beta or earlier: its files, fields and formats have Spanish names, and this TALOS does not
//! read them. Here is the only place where it is recognised, for the terminal, the MCP server and the app's server, and what is
//! said of it. The criterion is the one of the app (`comprobarProyecto`, in `app/electron/proyectos.ts`).

use std::ffi::OsString;
use std::fs::File;
use std::io::Read;
use std::os::fd::AsRawFd;
use std::path::{Component, Path, PathBuf};

use serde_json::Value;

use crate::disco::{abrir_bajo, abrir_carpeta_bajo};
use crate::shell::quoted;
use crate::trabajo::Respuesta;

/// Its code for whoever does not answer as the core; the core's list is `contracts/core/codes.json`.
pub const CODE: &str = "old_project";
/// What is read of each file: the format goes at the beginning.
const HEAD: u64 = 256 * 1024;
const OLD_FIELD: &str = "formato"; // old names
const OLD_ASSEMBLY: &str = "talos-conjunto/1"; // old names
const RECEIPTS: [&str; 2] = ["talos-recibo/1", "talos-recibo-corto/1"]; // old names

/// What a file says in `field`, at its top level: the format it is of, if it is one of TALOS.
fn format_in(head: &[u8], field: &str) -> Option<String> {
    let text = String::from_utf8_lossy(head);
    let format = if (head.len() as u64) < HEAD {
        let whole: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).ok()?;
        whole.get(field)?.as_str()?.to_string()
    } else {
        // It is cut off: the first one there is.
        let name = format!("\"{field}\"");
        text.match_indices(&name).find_map(|(i, _)| {
            let value = text[i + name.len()..].trim_start().strip_prefix(':')?;
            let value = value.trim_start().strip_prefix('"')?;
            Some(value[..value.find('"')?].to_string())
        })?
    };
    format.starts_with("talos-").then_some(format)
}

/// Whether one of the files `names` of `folder` is of `format`, which it says in `field`.
fn has_assembly(folder: &File, names: &[String], field: &str, format: &str) -> bool {
    names.iter().any(|n| {
        abrir_bajo(folder, n)
            .and_then(head)
            .is_ok_and(|h| format_in(&h, field).as_deref() == Some(format))
    })
}

fn head(f: File) -> std::io::Result<Vec<u8>> {
    let mut b = Vec::new();
    f.take(HEAD).read_to_end(&mut b)?;
    Ok(b)
}

/// Whether the folder is a project of before, and not one of today that keeps something old. `folder` is an open one: nothing
/// outside of it is read.
fn is_old(folder: &File) -> bool {
    let sheet = |page: &str, stages: &str| {
        abrir_bajo(folder, page).is_ok() && abrir_carpeta_bajo(folder, stages).is_ok()
    };
    if sheet("PROJECT.md", "stages") {
        return false;
    }
    let Ok(all) = std::fs::read_dir(format!("/proc/self/fd/{}", folder.as_raw_fd())) else {
        return false;
    };
    let names: Vec<String> = all
        .filter_map(|e| e.ok()?.file_name().into_string().ok())
        .filter(|n| n.ends_with(".json"))
        .collect();
    !has_assembly(folder, &names, "format", "talos-assembly/1")
        && (sheet("PROYECTO.md", "etapas") // old names
            || has_assembly(folder, &names, OLD_FIELD, OLD_ASSEMBLY))
}

/// What is said, as an answer of the core.
pub fn answer(said: String) -> Respuesta {
    Respuesta::error("old_project", said) // CODE: a test looks for it written out in the source
}

fn order(project: &Path) -> String {
    let mut new = OsString::from(project.as_os_str());
    new.push("-converted");
    format!(
        "talos convert {} {}",
        quoted(project.as_os_str()),
        quoted(&new)
    )
}

/// What to say if `folder`, which is shown as `shown`, is a project of before; `None` if it is not.
pub fn in_folder(folder: &File, shown: &Path) -> Option<String> {
    is_old(folder).then(|| {
        format!(
            "{} is a project made with TALOS 0.1.0-beta or earlier, whose files had Spanish names: this TALOS does not read them. \
             It has not been touched. To get a copy with today's names, leaving yours as it is, run in a terminal: {}. Then use \
             the copy. Receipts and sign-offs do not go over: the checks are run again.",
            shown.display(),
            order(shown)
        )
    })
}

/// The same for `path`, a file of `base` that begins like this: with an old format it is not read either, wherever it is.
pub fn in_file(base: &File, shown: &Path, path: &str, head: &[u8]) -> Option<String> {
    let format = format_in(&head[..head.len().min(HEAD as usize)], OLD_FIELD)?;
    let what = format!("“{path}” has the names of TALOS 0.1.0-beta or earlier (`{format}`)");
    // The project it is in: the base folder or, below it, the first one on the way to the file.
    let clean: PathBuf = Path::new(path)
        .components()
        .filter(|c| *c != Component::CurDir)
        .collect();
    let mut folders: Vec<&Path> = clean.ancestors().skip(1).collect();
    folders.reverse();
    let project = folders.iter().find_map(|rel| {
        let folder = abrir_carpeta_bajo(base, rel.to_str()?).ok()?;
        let shown = match rel.as_os_str().is_empty() {
            true => shown.to_path_buf(),
            false => shown.join(rel),
        };
        in_folder(&folder, &shown)
    });
    Some(match project {
        Some(p) => format!("{what}. {p}"),
        None if RECEIPTS.contains(&format.as_str()) => format!(
            "{what}, and this TALOS does not read them. Receipts are not converted: run that check again."
        ),
        None => format!(
            "{what}, and this TALOS does not read them. It has not been touched. `talos convert` makes a copy of it with today's \
             names if it is in a folder of its own. Run in a terminal: mkdir old && cp {} old/ && talos convert old old-converted",
            quoted(shown.join(&clean).as_os_str())
        ),
    })
}

/// The first bytes of a file, as many as [`in_file`] looks at.
pub fn beginning(f: File) -> Vec<u8> {
    head(f).unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Folder(PathBuf);

    impl Folder {
        fn new(name: &str, files: &[(&str, &str)]) -> Folder {
            let dir = std::env::temp_dir().join(format!("talos-old-{}-{name}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            for (rel, text) in files {
                let f = dir.join(rel);
                std::fs::create_dir_all(f.parent().unwrap()).unwrap();
                std::fs::write(f, text).unwrap();
            }
            Folder(dir)
        }

        fn said(&self) -> Option<String> {
            in_folder(&File::open(&self.0).unwrap(), &self.0)
        }

        fn said_of(&self, path: &str) -> Option<String> {
            let head = beginning(File::open(self.0.join(path)).unwrap());
            in_file(&File::open(&self.0).unwrap(), &self.0, path, &head)
        }
    }

    impl Drop for Folder {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    const OLD: &str = r#"{"formato": "talos-conjunto/1"}"#;
    const NEW: &str = r#"{"format": "talos-assembly/1"}"#;
    const SHEET: &str = r#"{"formato": "talos-ficha/1"}"#;

    #[test]
    fn a_project_of_before_is_one_with_its_assembly_or_with_its_page_and_its_stages() {
        for (name, files, old) in [
            ("assembly", &[("mio.json", OLD)][..], true),
            (
                "begun",
                &[("PROYECTO.md", ""), ("etapas/1-encargo.md", "")],
                true,
            ),
            ("page", &[("PROYECTO.md", "")], false),
            ("today", &[("mio.json", NEW)], false),
            // One of today that keeps something old is of today, as in the app.
            ("both", &[("a.json", OLD), ("b.json", NEW)], false),
            (
                "begun-today",
                &[
                    ("a.json", OLD),
                    ("PROJECT.md", ""),
                    ("stages/1-brief.md", ""),
                ],
                false,
            ),
            ("loose", &[("servo.json", SHEET)], false),
            ("below", &[("sub/mio.json", OLD)], false),
            ("other", &[("package.json", r#"{"formato": 3}"#)], false),
            (
                "said",
                &[("a.json", r#"{"note": "\"formato\": \"talos-conjunto/1\""}"#)],
                false,
            ),
        ] {
            assert_eq!(Folder::new(name, files).said().is_some(), old, "{name}");
        }
    }

    #[test]
    fn a_long_assembly_is_recognised_by_its_beginning() {
        let long = format!(
            r#"{{"formato": "talos-conjunto/1", "nota": "{}"}}"#,
            "x".repeat(HEAD as usize)
        );
        assert!(Folder::new("long", &[("a.json", &long)]).said().is_some());
    }

    #[test]
    fn it_says_the_exact_order_also_with_spaces_and_accents() {
        let f = Folder::new("con espacio y ñ, d'Ana", &[("a.json", OLD)]);
        let said = f.said().unwrap();
        let path = f.0.to_string_lossy().replace('\'', r"'\''");
        let order = format!("talos convert '{path}' '{path}-converted'.");
        assert!(said.contains(&order), "{said}");
        assert!(said.contains("has not been touched"), "{said}");
    }

    #[test]
    fn a_loose_file_says_the_project_it_is_in_or_how_to_convert_it_alone() {
        let f = Folder::new(
            "files",
            &[
                ("robot/conjunto.json", OLD),
                ("robot/fichas/s.json", SHEET),
                ("mine/s.json", SHEET),
                ("mine/r.json", r#"{"formato": "talos-recibo/1"}"#),
                ("mine/new.json", NEW),
                ("mine/other.json", r#"{"formato": "A4"}"#),
                ("mine/a.step", "ISO-10303"),
            ],
        );
        let robot = f.0.join("robot");
        for path in ["robot/conjunto.json", "./robot/./fichas/s.json"] {
            let said = f.said_of(path).unwrap();
            let order = format!("talos convert {0} {0}-converted", robot.display());
            assert!(said.contains(path) && said.contains(&order), "{said}");
        }
        let said = f.said_of("mine/s.json").unwrap();
        assert!(
            said.contains("cp ") && said.contains("talos-ficha/1"),
            "{said}"
        );
        let said = f.said_of("mine/r.json").unwrap();
        assert!(said.contains("run that check again"), "{said}");
        assert!(!said.contains("talos convert"), "{said}");
        for path in ["mine/new.json", "mine/other.json", "mine/a.step"] {
            assert_eq!(f.said_of(path), None, "{path}");
        }
    }
}
