//! `talos convert <project> <new folder> [--check] [--json]`: a copy of a project made with TALOS 0.1.0-beta or earlier, with the
//! names this one reads. It is not a command of the core: no job, no receipt. It becomes `python -m talos_trabajadores.convert`,
//! with the same Python as `talos export` (D-352): what is said, the JSON (`talos-convert/1`), the exit code and what is done
//! when it is stopped are the ones of that program. Here, only what stops it from starting, said in the same way.
//!
//! Exit codes: 0 done (or it can be done, with `--check`) · 2 it cannot, and why · 3 badly called or a failure · the signal
//! itself if it is stopped. Never 1, which is the «fails» of a check.

use std::ffi::OsString;
use std::io::Write;
use std::os::unix::process::CommandExt;
use std::path::PathBuf;
use std::process::{Command, Stdio};

use serde_json::json;
use talos_instalacion::paquete::Paquete;

use crate::exportar::{clean, executors_given, trabajadores, Trabajadores};

const USAGE: &str = "talos convert <project> <new folder> [--check] [--json]";
const MODULE: &str = "talos_trabajadores.convert";

struct Request {
    project: PathBuf,
    new_folder: PathBuf,
    check: bool,
}

pub fn order(args: &[OsString]) -> i32 {
    let options = args.iter().take_while(|a| *a != "--");
    let as_json = options.clone().any(|a| a == "--json");
    let request = request(args);
    // Only comes back if the program has not started.
    let (code, text) = match &request {
        None => ("incorrect_usage", format!("usage: {USAGE}")),
        Some(r) => become_program(r, as_json),
    };
    let text = clean(&text);
    // If whoever was reading has gone, it ends with its code all the same.
    let _ = if as_json {
        let path = |p: fn(&Request) -> &PathBuf| request.as_ref().map(|r| p(r).to_string_lossy());
        let x = json!({
            "format": "talos-convert/1", "done": false, "code": code, "text": text,
            "project": path(|r| &r.project), "new_folder": path(|r| &r.new_folder),
            "converted": 0, "copied": 0, "receipts": 0, "sign_offs": 0, "left_out": [], "warnings": [], "problems": [],
        });
        writeln!(std::io::stdout(), "{x}")
    } else {
        writeln!(std::io::stderr(), "Not converted. {text}")
    };
    3
}

fn request(args: &[OsString]) -> Option<Request> {
    let (mut loose, mut check) = (vec![], false);
    let mut rest = args.iter();
    while let Some(a) = rest.next() {
        match a.to_str() {
            Some("--") => loose.extend(rest.by_ref()),
            Some("--json") => {}
            Some("--check") => check = true,
            Some(t) if t.starts_with('-') => return None,
            _ => loose.push(a),
        }
    }
    let [project, new_folder] = loose[..] else {
        return None;
    };
    Some(Request {
        project: std::path::absolute(project).ok()?,
        new_folder: std::path::absolute(new_folder).ok()?,
        check,
    })
}

/// From here on, this process is the program. If it comes back, why it could not: the code and what is said.
fn become_program(r: &Request, as_json: bool) -> (&'static str, String) {
    let t = match trabajadores() {
        Ok(t) => t,
        Err(e) => {
            let set_up = executors_given() || !matches!(Paquete::propio(), Ok(Some(_)));
            let code = if set_up { "no_program" } else { "not_set_up" };
            return (code, format!("The converter cannot be started: {e}."));
        }
    };
    let python = t.python[0].to_string_lossy();
    // Python ends with 1 when it does not find a program, and by then there is nobody here to say it.
    let there = python_of(&t)
        .args(["-c", &format!("import {MODULE}")])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .status();
    match there {
        Ok(s) if s.success() => {}
        Ok(_) => {
            return (
                "no_program",
                format!(
                    "With “{python}” the converter is not found. From source, the .venv of TALOS goes first in the PATH: \
                     README.md, “From source”."
                ),
            )
        }
        Err(e) => return ("no_program", format!("“{python}” does not start: {e}.")),
    }
    let e = python_of(&t)
        .args(["-m", MODULE])
        .args(r.check.then_some("--check"))
        .args(as_json.then_some("--json"))
        .arg("--")
        .args([&r.project, &r.new_folder])
        .stdin(Stdio::null())
        .exec();
    ("no_program", format!("“{python}” does not start: {e}."))
}

fn python_of(t: &Trabajadores) -> Command {
    let mut c = Command::new(&t.python[0]);
    c.args(&t.python[1..])
        .current_dir(&t.carpeta)
        // With them, its Python would not be the one of the jobs, which do not get them.
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME");
    c
}
