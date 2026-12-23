//! A project made with TALOS 0.1.0-beta or earlier is told as such, with the order that converts it, wherever it is given; and
//! that order, `talos convert`, does what it says. The project is `workers/pruebas/convert/before`; the converter, the real one
//! (its own tests are next to that project). Over MCP: `talos-mcp/tests/mcp.rs`. The app's server: `talos-ventana/tests/servidor.rs`.

mod comun;

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

use comun::{leer_json, raiz_repo, Banco, Salida};
use serde_json::{json, Value};

const SAID: &str = "made with TALOS 0.1.0-beta or earlier";

/// With the executors as `talos setup` writes them: from there `convert` knows which Python and which workers.
fn bench(name: &str) -> Banco {
    let run = std::fs::canonicalize(raiz_repo().join("workers/correr.py")).unwrap();
    let command = |name: &str| {
        let version = leer_json(&raiz_repo().join(format!("contracts/commands/{name}.json")))
            ["version"]
            .clone();
        json!({"version": version, "argv": ["python3", "-s", run, name], "max_memory_mb": 64, "max_time_s": 5})
    };
    Banco::con(
        &format!("old {name} ñ"),
        json!({"format": "talos-executors/1",
               "commands": {"measure": command("measure"), "fits": command("fits"), "simulate": command("simulate")}}),
    )
}

fn copy(from: &Path, to: &Path) {
    std::fs::create_dir_all(to).unwrap();
    for e in std::fs::read_dir(from).unwrap() {
        let e = e.unwrap();
        let there = to.join(e.file_name());
        if e.file_type().unwrap().is_dir() {
            copy(&e.path(), &there);
        } else {
            std::fs::copy(e.path(), there).unwrap();
        }
    }
}

fn old_project(b: &Banco) -> PathBuf {
    let p = std::fs::canonicalize(&b.dir).unwrap().join("my knee");
    copy(&raiz_repo().join("workers/pruebas/convert/before"), &p);
    p
}

/// Everything in a folder: its bytes and when it was written.
fn tree(folder: &Path) -> BTreeMap<PathBuf, (Vec<u8>, std::time::SystemTime)> {
    let mut all = BTreeMap::new();
    for e in std::fs::read_dir(folder).unwrap() {
        let p = e.unwrap().path();
        let when = p.symlink_metadata().unwrap().modified().unwrap();
        if p.is_dir() {
            all.extend(tree(&p));
            all.insert(p, (vec![], when));
        } else {
            all.insert(p.clone(), (std::fs::read(&p).unwrap(), when));
        }
    }
    all
}

fn in_folder(b: &Banco, folder: &Path, args: &[&str]) -> Command {
    let mut c = b.orden(args);
    c.current_dir(folder);
    c
}

fn core(b: &Banco, folder: &Path, args: &[&str]) -> Salida {
    comun::salida_con_limite(in_folder(b, folder, args), comun::ESPERA_LARGA)
}

fn text(b: &[u8]) -> String {
    String::from_utf8_lossy(b).into_owned()
}

fn order_for(project: &Path) -> String {
    let p = project.display();
    format!("talos convert '{p}' '{p}-converted'")
}

fn is_told(b: &Banco, project: &Path, s: &Salida) {
    assert_eq!(
        (s.codigo, &s.json["code"]),
        (3, &json!("old_project")),
        "{}",
        s.json
    );
    let said = s.json["message"].as_str().unwrap();
    for words in [SAID, "has not been touched", &order_for(project)] {
        assert!(said.contains(words), "“{words}” is missing in: {said}");
    }
    let jobs = std::fs::read_dir(b.estado.join("jobs")).map_or(0, |d| d.count());
    assert_eq!(jobs, 0, "something was launched, or left half done");
}

#[test]
fn every_order_given_a_project_of_before_says_so_and_how_to_convert_it() {
    let b = bench("told");
    let p = old_project(&b);
    std::fs::write(p.join("a.step"), "ISO-10303-21;").unwrap();
    let was = tree(&p);
    let above = p.parent().unwrap().to_path_buf();
    let write = |name: &str, x: Value| {
        std::fs::write(above.join(name), x.to_string()).unwrap();
        above.join(name).to_string_lossy().into_owned()
    };
    // Its stages, which came out empty.
    is_told(&b, &p, &core(&b, &above, &["stages", "my knee"]));
    // With its arguments, or with its command: neither exists today.
    is_told(&b, &p, &core(&b, &p, &["measure", "args/muslo.medir.json"]));
    is_told(&b, &p, &core(&b, &p, &["medir", "args/muslo.medir.json"])); // old names
                                                                         // With arguments of today that name a file of today, which is not there.
    let missing = write(
        "a.json",
        json!({"assembly": "assembly.json", "solids": ["parts/muslo.step"], "datasheets": []}),
    );
    is_told(&b, &p, &core(&b, &p, &["fits", &missing]));
    // With arguments of today that give its files: from inside and from above.
    for (from, at) in [(&p, ""), (&above, "my knee/")] {
        let args = write(
            "b.json",
            json!({"assembly": format!("{at}conjunto.json"), "solids": [format!("{at}a.step")], "datasheets": []}),
        );
        is_told(&b, &p, &core(&b, from, &["fits", &args]));
    }
    // With a request.
    let request = |x: Value| write("r.json", x);
    let today = request(json!({"format": "talos-request/1", "command": "fits",
                               "inputs": [{"role": "assembly", "path": "conjunto.json"}]}));
    is_told(&b, &p, &core(&b, &p, &["submit", &today]));
    let before = request(json!({"formato": "talos-peticion/1", "orden": "encaja"})); // old names
    is_told(&b, &p, &core(&b, &p, &["submit", &before]));
    // `export`, with its own way of saying it.
    let s = in_folder(&b, &above, &["export", "my knee", "conjunto", "--json"])
        .output()
        .unwrap();
    assert_eq!(s.status.code(), Some(2));
    let x: Value = serde_json::from_slice(&s.stdout).unwrap();
    assert_eq!(x["failure"]["code"], "old_project");
    assert!(
        x["failure"]["text"]
            .as_str()
            .unwrap()
            .contains(&order_for(&p)),
        "{x}"
    );

    assert!(tree(&p) == was, "the project has changed");
}

#[test]
fn the_other_errors_stay_as_they_were() {
    let b = bench("others");
    let dir = std::fs::canonicalize(&b.dir).unwrap();
    std::fs::write(
        dir.join("assembly.json"),
        r#"{"format": "talos-assembly/1"}"#,
    )
    .unwrap();
    std::fs::write(dir.join("a.json"), r#"{"solido": "a.step"}"#).unwrap();
    let s = core(&b, &dir, &["measure", "a.json"]);
    assert_eq!(s.json["code"], "invalid_arguments", "{}", s.json);
    let s = core(&b, &dir, &["medir", "a.json"]); // old names
    assert_eq!(s.json["code"], "incorrect_usage", "{}", s.json);
    assert_eq!(
        core(&b, &dir, &["stages", "."]).json["format"],
        "talos-stages/1"
    );
}

/// With `talos` in the PATH, as whoever pastes the order in a terminal.
fn paste(b: &Banco, order: &str) -> Output {
    let own = Path::new(env!("CARGO_BIN_EXE_talos"))
        .parent()
        .unwrap()
        .to_path_buf();
    let path = std::env::var_os("PATH").unwrap();
    let path = std::iter::once(own).chain(std::env::split_paths(&path));
    Command::new("sh")
        .args(["-c", order])
        .env("PATH", std::env::join_paths(path).unwrap())
        .env("TALOS_EXECUTORS", &b.ejecutores)
        .current_dir(&b.dir)
        .stdin(Stdio::null())
        .output()
        .unwrap()
}

#[test]
fn a_loose_file_of_before_in_a_project_of_today_is_converted_with_the_order_it_gives() {
    let b = bench("loose");
    let p = b.dir.join("of today");
    std::fs::create_dir_all(p.join("datasheets")).unwrap();
    std::fs::write(p.join("assembly.json"), r#"{"format": "talos-assembly/1"}"#).unwrap();
    let sheet = raiz_repo().join("workers/pruebas/convert/before/fichas/xl330-m288-t.json");
    std::fs::copy(sheet, p.join("datasheets/servo.json")).unwrap();
    std::fs::write(p.join("a.step"), "ISO-10303-21;").unwrap();
    let args = json!({"assembly": "assembly.json", "solids": ["a.step"], "datasheets": ["datasheets/servo.json"]});
    std::fs::write(p.join("a.json"), args.to_string()).unwrap();
    let s = core(&b, &p, &["fits", "a.json"]);
    assert_eq!(
        (s.codigo, &s.json["code"]),
        (3, &json!("old_project")),
        "{}",
        s.json
    );
    let said = s.json["message"].as_str().unwrap();
    let (_, order) = said.split_once("Run in a terminal: ").expect(said);
    let s = paste(&b, order);
    assert_eq!(s.status.code(), Some(0), "{}", text(&s.stderr));
    let new = leer_json(&b.dir.join("old-converted/servo.json"));
    assert_eq!(new["format"], "talos-datasheet/1");
}

fn convert(b: &Banco, folder: &Path, args: &[&str]) -> Output {
    let args: Vec<&str> = std::iter::once("convert")
        .chain(args.iter().copied())
        .collect();
    in_folder(b, folder, &args).output().unwrap()
}

#[test]
fn the_order_it_gives_makes_a_copy_that_works_and_leaves_the_project_as_it_was() {
    let b = bench("order");
    let p = old_project(&b);
    let was = tree(&p);
    let s = paste(&b, &order_for(&p));
    let new = p.with_file_name("my knee-converted");
    assert_eq!((s.status.code(), text(&s.stderr)), (Some(0), String::new()));
    let said = text(&s.stdout);
    let (before, after) = said.split_once("\nDone: ").expect(&said);
    for part in [before, after] {
        for words in ["Receipts", "Sign-offs", "state folder"] {
            assert!(part.contains(words), "“{words}” is missing in:\n{part}");
        }
    }
    assert!(tree(&p) == was, "the project has changed");
    // The copy is a project of today.
    let s = core(&b, &new, &["stages", "."]);
    assert_eq!(s.json["format"], "talos-stages/1", "{}", s.json);
    assert_eq!(s.json["stages"].as_array().unwrap().len(), 5, "{}", s.json);
}

#[test]
fn with_json_one_line_with_its_code_and_the_same_exit_code() {
    let b = bench("json");
    let p = old_project(&b);
    let above = p.parent().unwrap().to_path_buf();
    let line = |s: &Output| -> Value {
        let t = text(&s.stdout);
        assert_eq!(
            (t.lines().count(), text(&s.stderr)),
            (1, String::new()),
            "{t}"
        );
        let x: Value = serde_json::from_str(&t).unwrap();
        assert_eq!(x["format"], "talos-convert/1");
        x
    };
    // Relative paths are from here, although Python runs in another folder.
    let s = convert(&b, &above, &["my knee", "new", "--check", "--json"]);
    let checked = line(&s);
    assert_eq!(
        (s.status.code(), &checked["done"], &checked["code"]),
        (Some(0), &json!(false), &Value::Null)
    );
    assert!(!above.join("new").exists());
    let s = convert(&b, &above, &["--json", "--", "my knee", "new"]);
    let done = line(&s);
    assert_eq!((s.status.code(), &done["done"]), (Some(0), &json!(true)));
    assert_eq!(done["new_folder"], json!(above.join("new")));
    // What it cannot do, 2; badly called, 3; the same fields always.
    for (args, code, exit) in [
        (&["my knee", "new"][..], "folder_exists", 2),
        (&["new", "newer"], "already_new", 2),
        (&["none", "newer"], "not_a_folder", 2),
        (&["my knee"], "incorrect_usage", 3),
        (&["my knee", "newer", "--undo"], "incorrect_usage", 3),
        (&["my knee", "newer", "one more"], "incorrect_usage", 3),
    ] {
        let s = convert(&b, &above, &[args, &["--json"]].concat());
        let x = line(&s);
        assert_eq!(
            (s.status.code(), &x["code"], &x["done"]),
            (Some(exit), &json!(code), &json!(false)),
            "{x}"
        );
        let keys = |x: &Value| x.as_object().unwrap().keys().cloned().collect::<Vec<_>>();
        assert_eq!(keys(&x), keys(&done));
        let s = convert(&b, &above, args);
        assert_eq!(
            (s.status.code(), text(&s.stdout)),
            (Some(exit), String::new())
        );
        assert!(
            text(&s.stderr).starts_with("Not converted. "),
            "{}",
            text(&s.stderr)
        );
        assert!(!above.join("newer").exists());
    }
}

#[test]
fn it_runs_the_converter_of_talos_and_not_one_that_is_in_the_folder() {
    let b = bench("planted");
    let p = old_project(&b);
    for package in ["talos_trabajadores/convert", "json"] {
        let d = p.join(package);
        std::fs::create_dir_all(&d).unwrap();
        for f in ["__init__.py", "__main__.py"] {
            std::fs::write(d.join(f), "raise SystemExit('planted')").unwrap();
        }
        std::fs::write(d.join("../__init__.py"), "raise SystemExit('planted')").unwrap();
    }
    let s = in_folder(&b, &p, &["convert", ".", "../new"])
        .env("PYTHONPATH", &p)
        .output()
        .unwrap();
    assert_eq!((s.status.code(), text(&s.stderr)), (Some(0), String::new()));
}

#[test]
fn without_a_python_that_has_it_it_says_what_is_missing() {
    let b = bench("missing");
    old_project(&b);
    let nothing = json!({"version": "0.2.2", "argv": ["python3", "-I", "-S", "/correr.py", "simulate"], "max_memory_mb": 64, "max_time_s": 5});
    b.poner_ejecutores(&json!({"format": "talos-executors/1", "commands": {"simulate": nothing}}));
    let args = ["my knee", "new", "--json"];
    let without = |c: &mut Command| c.env_remove("TALOS_EXECUTORS").output().unwrap();
    for s in [
        convert(&b, &b.dir, &args),
        without(
            in_folder(&b, &b.dir, &["convert", "my knee", "new", "--json"]).env("HOME", &b.dir),
        ),
    ] {
        assert_eq!(s.status.code(), Some(3));
        let x: Value = serde_json::from_slice(&s.stdout).unwrap();
        assert_eq!(x["code"], "no_program", "{x}");
        assert!(x["text"].as_str().unwrap().contains("README.md"), "{x}");
        assert!(!b.dir.join("new").exists());
    }
}
