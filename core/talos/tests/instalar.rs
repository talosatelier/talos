//! `talos setup`, `doctor`, `uninstall` y el fichero de ejecutores por defecto (D-145 a D-147), con un paquete de
//! mentira: los binarios de verdad, un Python que es un guion de shell y un `curl` que copia de una carpeta. Lo de
//! verdad (red, ruedas, las cinco pruebas) se comprueba en la máquina limpia: install/README.md.

mod comun;

use std::collections::BTreeMap;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::time::{Duration, Instant};

use comun::{copy_executable, escribir_ejecutable};
use serde_json::{json, Value};
use talos_instalacion::paquete::huella;

const PYTHON: &str = r#"#!/bin/sh
case "$*" in
  *--doctor*) echo '{"commands":{"prints":null,"measure":null,"fits":null,"simulate":null,"holds":null},"bambu":{"version":"9.9"}}' ;;
  *talos_trabajadores.exportar*) echo "$PWD|$*" >> "$HOME/exported"; echo '{"done": {"id": "c_mjcf"}}' ;;
esac
"#;
const CURL: &str = r#"#!/bin/sh
d=$(dirname "$0")/..
echo "$*" >> "$d/llamadas"
[ -f "$d/sin_red" ] && { echo 'curl: (6) Could not resolve host' >&2; exit 6; }
while [ $# -gt 0 ]; do case "$1" in -o) out=$2; shift ;; --head) exit 0 ;; https*) url=$1 ;; esac; shift; done
[ -f "$d/lento" ] && [ "$(basename "$url")" = b.whl ] && { echo a > "$out"; sleep 60; }
cp "$d/sitio/$(basename "$url")" "$out"
"#;

struct Banco {
    dir: PathBuf,
}

impl Drop for Banco {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}

fn escribir(ruta: &Path, texto: &str, modo: u32) {
    std::fs::create_dir_all(ruta.parent().unwrap()).unwrap();
    if modo & 0o111 != 0 {
        escribir_ejecutable(ruta, texto);
    } else {
        std::fs::write(ruta, texto).unwrap();
    }
    std::fs::set_permissions(ruta, std::fs::Permissions::from_mode(modo)).unwrap();
}

impl Banco {
    fn nuevo(nombre: &str) -> Banco {
        let dir =
            std::env::temp_dir().join(format!("talos ñ instalar-{}-{nombre}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let b = Banco { dir };
        escribir(&b.dir.join("bin/curl"), CURL, 0o755);
        escribir(&b.dir.join("sitio/a.whl"), "rueda a", 0o644);
        escribir(&b.dir.join("sitio/b.whl"), "rueda b", 0o644);
        escribir(&b.dir.join("py/python/bin/python3.10"), PYTHON, 0o755);
        let tar = Command::new("tar")
            .arg("-czf")
            .arg(b.dir.join("sitio/python.tar.gz"))
            .arg("-C")
            .arg(b.dir.join("py"))
            .arg("python")
            .status();
        assert!(tar.unwrap().success());
        escribir(&b.dir.join("x.json"), r#"{"solid": "a.step"}"#, 0o644);
        b.empaquetar("1.0");
        b
    }

    fn paquete(&self) -> PathBuf {
        self.dir.join("assembled")
    }

    fn datos(&self) -> PathBuf {
        self.dir.join("casa/.local/share/talos")
    }

    /// Como install/montar_programa.py: la carpeta del paquete con su `talos-package.json`.
    fn empaquetar(&self, version: &str) {
        let p = self.paquete();
        let _ = std::fs::remove_dir_all(&p);
        std::fs::create_dir_all(&p).unwrap();
        copy_executable(Path::new(env!("CARGO_BIN_EXE_talos")), &p.join("talos"));
        escribir(&p.join("talos-mcp"), "#!/bin/sh\n", 0o755);
        let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let plantilla =
            std::fs::read_to_string(repo.join("workers/ejecutores.ejemplo.json")).unwrap();
        escribir(
            &p.join("workers/ejecutores.ejemplo.json"),
            &plantilla,
            0o644,
        );
        escribir(&p.join("workers/correr.py"), "", 0o644);
        escribir(&p.join("skill/SKILL.md"), "", 0o644);
        let descarga = |nombre: &str, fichero: &str| {
            let r = self.dir.join("sitio").join(fichero);
            json!({"name": nombre, "version": "1", "file": fichero, "url": format!("https://sitio.invalid/x/{fichero}"),
                   "bytes": r.metadata().unwrap().len(), "sha256": huella(&r).unwrap()})
        };
        let entorno = json!({"format": "talos-environment/1", "min_glibc": [2, 17], "takes_bytes": 1000,
            "python": descarga("cpython", "python.tar.gz"),
            "wheels": [descarga("a", "a.whl"), descarga("b", "b.whl")]});
        escribir(
            &p.join("install/environment.json"),
            &entorno.to_string(),
            0o644,
        );
        let ficheros: BTreeMap<&str, String> = [
            "talos",
            "talos-mcp",
            "workers/ejecutores.ejemplo.json",
            "workers/correr.py",
            "skill/SKILL.md",
            "install/environment.json",
        ]
        .into_iter()
        .map(|f| (f, huella(&p.join(f)).unwrap()))
        .collect();
        let id = format!("{:0>16}", version.replace('.', "a"));
        let ficha = json!({"format": "talos-package/1", "id": id, "version": version, "commit": "0123456789abcdef",
                           "with_changes": false, "files": ficheros});
        escribir(&p.join("talos-package.json"), &ficha.to_string(), 0o644);
    }

    fn orden(&self, programa: &Path, args: &[&str]) -> Command {
        let mut c = Command::new(programa);
        c.args(args)
            .current_dir(&self.dir)
            .env_clear()
            .env("HOME", self.dir.join("casa"))
            .env(
                "PATH",
                format!("{}:/usr/bin:/bin", self.dir.join("bin").display()),
            );
        c
    }

    fn talos(&self, args: &[&str]) -> Output {
        self.orden(&self.paquete().join("talos"), args)
            .output()
            .unwrap()
    }

    fn preparar(&self) {
        let s = self.talos(&["setup", "--yes"]);
        assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    }

    /// The data folder as `talos preparar` of v0.1.0-beta leaves it (its nucleo/talos-instalacion/src/datos.rs).
    fn beta(&self) -> PathBuf {
        self.beta_in(self.datos())
    }

    fn beta_in(&self, d: PathBuf) -> PathBuf {
        let (paquete, entorno) = ("00000000000000be", "00000000000000ee");
        let programa = d.join("programa").join(paquete);
        let suelto = Path::new("/bin/sleep");
        std::fs::create_dir_all(&programa).unwrap();
        copy_executable(suelto, &programa.join("talos-mcp"));
        escribir(&programa.join("talos"), "#!/bin/sh\n", 0o755);
        escribir(&programa.join("habilidad/SKILL.md"), "", 0o644);
        let python = d.join("python").join(entorno);
        escribir(&python.join("python/bin/python3.10"), PYTHON, 0o755);
        std::fs::create_dir(d.join("bin")).unwrap();
        for (enlace, dentro) in [
            ("bin/talos", "talos"),
            ("bin/talos-mcp", "talos-mcp"),
            ("habilidad", "habilidad"),
        ] {
            std::os::unix::fs::symlink(programa.join(dentro), d.join(enlace)).unwrap();
        }
        let instalado = json!({"formato": "talos-instalado/1", "paquete": paquete, "version": "0.1.0-beta",
                               "commit": "f81ce1ac0d4ffc11", "entorno": entorno, "bambu": null});
        escribir(&d.join("ejecutores.json"), "{}", 0o644);
        escribir(&d.join("instalado.json"), &instalado.to_string(), 0o644);
        escribir(&d.join("cerrojo"), "", 0o644);
        escribir(&d.join("DE-TALOS.txt"), "Esta carpeta es de TALOS\n", 0o644);
        d
    }

    fn llamadas(&self) -> usize {
        std::fs::read_to_string(self.dir.join("llamadas"))
            .map(|t| t.lines().count())
            .unwrap_or(0)
    }

    fn cosa(&self, id: &str) -> Value {
        let r: Value = serde_json::from_slice(&self.talos(&["doctor", "--json"]).stdout).unwrap();
        r["items"]
            .as_array()
            .unwrap()
            .iter()
            .find(|c| c["id"] == id)
            .cloned()
            .unwrap_or(Value::Null)
    }
}

fn errores(s: &Output) -> String {
    String::from_utf8_lossy(&s.stderr).into_owned()
}

fn ultima(s: &Output) -> Value {
    let t = String::from_utf8_lossy(&s.stdout).into_owned();
    serde_json::from_str(t.lines().last().unwrap_or("")).unwrap_or_else(|e| panic!("{e}: {t}"))
}

fn cumple_el_esquema(b: &Banco) {
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let esquema: Value = serde_json::from_slice(
        &std::fs::read(repo.join("contracts/core/doctor.schema.json")).unwrap(),
    )
    .unwrap();
    let s = b.talos(&["doctor", "--json"]);
    let r: Value = serde_json::from_slice(&s.stdout).unwrap();
    let mal: Vec<String> = jsonschema::validator_for(&esquema)
        .unwrap()
        .iter_errors(&r)
        .map(|e| format!("{}: {e}", e.instance_path()))
        .collect();
    assert_eq!(mal, Vec::<String>::new(), "{r}");
    assert_eq!(s.status.code(), Some(i32::from(r["all_possible"] != true)));
}

#[test]
fn sin_permiso_dice_cuanto_es_y_no_hace_nada() {
    let b = Banco::nuevo("permiso");
    let s = b.talos(&["setup"]);
    assert_eq!(s.status.code(), Some(2));
    let t = errores(&s);
    assert!(
        t.contains("Download:") && t.contains("On disk:") && t.contains("--yes"),
        "{t}"
    );
    assert!(!b.datos().exists());
    cumple_el_esquema(&b);
}

#[test]
fn preparar_deja_todo_listo_y_la_segunda_vez_no_toca_la_red() {
    let b = Banco::nuevo("ready");
    let s = b.talos(&["setup", "--yes", "--json"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let mut steps: Vec<String> = String::from_utf8_lossy(&s.stdout)
        .lines()
        .map(|l| serde_json::from_str::<Value>(l).unwrap())
        .map(|v| v["step"].as_str().unwrap().to_string())
        .collect();
    steps.dedup();
    steps.retain(|p| p != "downloading");
    assert_eq!(
        steps,
        [
            "plan",
            "download",
            "downloaded",
            "build",
            "program",
            "ready"
        ]
    );
    assert_eq!(ultima(&s)["step"], "ready");
    let datos = b.datos();
    assert!(!datos.join("downloads").exists());
    let ej: Value =
        serde_json::from_slice(&std::fs::read(datos.join("executors.json")).unwrap()).unwrap();
    let argv = ej["commands"]["measure"]["argv"].as_array().unwrap();
    for a in [&argv[0], &argv[2]] {
        let r = Path::new(a.as_str().unwrap());
        assert!(r.starts_with(&datos) && r.is_file(), "{a}");
    }
    assert!(datos.join("habilidad/SKILL.md").is_file());
    let enlace = b
        .orden(&datos.join("bin/talos"), &["explain"])
        .output()
        .unwrap();
    assert_eq!(enlace.status.code(), Some(0));
    assert_eq!(b.cosa("setup")["condition"], "ok");
    assert_eq!(b.cosa("programs")["condition"], "ok");
    cumple_el_esquema(&b);

    let antes = b.llamadas();
    let s = b.talos(&["setup", "--yes", "--json"]);
    assert_eq!(s.status.code(), Some(0));
    assert_eq!(b.llamadas(), antes);
}

#[test]
fn sin_red_lo_dice_antes_de_empezar() {
    let b = Banco::nuevo("sin-red");
    escribir(&b.dir.join("sin_red"), "", 0o644);
    let s = b.talos(&["setup", "--yes", "--json"]);
    assert_eq!(s.status.code(), Some(3));
    assert_eq!(ultima(&s)["error"], "no_network");
    assert!(!b.datos().exists());
}

#[test]
fn lo_que_llega_con_otra_huella_no_se_usa() {
    let b = Banco::nuevo("fingerprint");
    escribir(&b.dir.join("sitio/b.whl"), "rueda X", 0o644);
    let s = b.talos(&["setup", "--yes", "--json"]);
    assert_eq!(s.status.code(), Some(1));
    assert_eq!(ultima(&s)["error"], "different_fingerprint");
    assert!(!b.datos().join("downloads/b.whl").exists());
    assert_eq!(b.cosa("setup")["condition"], "missing");
}

#[test]
fn cortado_a_medias_no_parece_listo_y_se_retoma() {
    let b = Banco::nuevo("cut_short");
    escribir(&b.dir.join("lento"), "", 0o644);
    let mut h = b
        .orden(&b.paquete().join("talos"), &["setup", "--yes"])
        .spawn()
        .unwrap();
    let parcial = b.datos().join("downloads/b.whl.parcial");
    let t0 = Instant::now();
    while !parcial.exists() {
        assert!(t0.elapsed() < Duration::from_secs(60));
        std::thread::sleep(Duration::from_millis(20));
    }
    // Mientras, otro se entera.
    let otro = b.talos(&["setup", "--yes", "--json"]);
    assert_eq!(ultima(&otro)["error"], "already_running");
    h.kill().unwrap();
    h.wait().unwrap();
    assert_eq!(b.cosa("setup")["condition"], "missing");
    let s = b.talos(&["measure", "x.json"]);
    assert_eq!(s.status.code(), Some(3));
    assert!(String::from_utf8_lossy(&s.stdout).contains("talos setup"));

    std::fs::remove_file(b.dir.join("lento")).unwrap();
    std::fs::remove_file(b.dir.join("llamadas")).unwrap();
    b.preparar();
    let pedido = std::fs::read_to_string(b.dir.join("llamadas")).unwrap();
    let bajadas: Vec<&str> = pedido.lines().filter(|l| !l.contains("--head")).collect();
    assert_eq!(bajadas.len(), 1, "only what was missing: {pedido}");
    assert_eq!(b.cosa("setup")["condition"], "ok");
}

#[test]
fn un_paquete_nuevo_con_lo_viejo_preparado_se_nota_y_se_pone_al_dia_sin_red() {
    let b = Banco::nuevo("new");
    b.preparar();
    b.empaquetar("2.0");
    let c = b.cosa("setup");
    assert_eq!(c["condition"], "broken");
    assert!(c["text"].as_str().unwrap().contains("1.0"), "{c}");
    let s = b.talos(&["measure", "x.json"]);
    assert_eq!(s.status.code(), Some(3));
    assert!(String::from_utf8_lossy(&s.stdout).contains("is not the one that was set up"));

    escribir(&b.dir.join("sin_red"), "", 0o644);
    b.preparar();
    assert_eq!(b.cosa("setup")["condition"], "ok");
    let programas = std::fs::read_dir(b.datos().join("program"))
        .unwrap()
        .count();
    assert_eq!(programas, 1, "the old one is deleted");
}

#[test]
fn el_paquete_sigue_con_la_copia_instalada_y_bambu_se_apunta_sin_bajar_nada() {
    let b = Banco::nuevo("relevo");
    b.preparar();
    let instalado = std::fs::canonicalize(b.datos().join("bin/talos")).unwrap();
    std::fs::remove_file(&instalado).unwrap();
    escribir(&instalado, "#!/bin/sh\necho INSTALADO \"$@\"\n", 0o755);
    let s = b.talos(&["explain", "measure"]);
    assert_eq!(
        String::from_utf8_lossy(&s.stdout),
        "INSTALADO explain measure\n"
    );

    let s = b.talos(&["setup", "--yes", "--bambu", "no-esta"]);
    assert_eq!(s.status.code(), Some(1));
    escribir(&b.dir.join("mi bambú.AppImage"), "#!/bin/sh\n", 0o755);
    let antes = b.llamadas();
    let s = b.talos(&["setup", "--bambu", "mi bambú.AppImage"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    assert_eq!(b.llamadas(), antes);
    let ej = std::fs::read_to_string(b.datos().join("executors.json")).unwrap();
    assert!(ej.contains("mi bambú.AppImage"));
    // Alterado: revisar lo dice.
    assert_eq!(b.cosa("programs")["condition"], "broken");
}

/// `talos export` con el Python y los trabajadores del paquete: los de la carpeta de datos o, donde no se ve (el encierro
/// del agente), el Python que está en el PATH y los que van al lado del programa.
#[test]
fn exportar_usa_lo_del_paquete_tambien_donde_no_se_ve_la_carpeta_de_datos() {
    let b = Banco::nuevo("export");
    let talos = b.paquete().join("talos");
    let apuntado = |casa: &Path| {
        let t = std::fs::read_to_string(casa.join("exported")).unwrap_or_default();
        t.split_once('|')
            .map(|(donde, args)| (PathBuf::from(donde), args.to_string()))
    };
    let s = b.talos(&["export", ".", "c"]);
    assert_eq!(s.status.code(), Some(3));
    assert!(errores(&s).contains("talos setup"), "{}", errores(&s));
    // `convert` asks for the same Python in the same way.
    let s = b.talos(&["convert", "p", "new", "--json"]);
    assert_eq!(s.status.code(), Some(3));
    assert_eq!(ultima(&s)["code"], "not_set_up");
    assert!(ultima(&s)["text"].as_str().unwrap().contains("talos setup"));

    b.preparar();
    let s = b.talos(&["export", ".", "c"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let (donde, args) = apuntado(&b.dir.join("casa")).unwrap();
    assert!(donde.starts_with(b.datos().join("program")), "{donde:?}");
    assert!(donde.ends_with("workers"), "{donde:?}");
    assert!(
        args.starts_with("-s -m talos_trabajadores.exportar make "),
        "{args}"
    );

    // Dentro: otra casa, y en el PATH la carpeta del Python de este paquete. Con el de otro, no.
    let casa = b.dir.join("otra casa");
    std::fs::create_dir(&casa).unwrap();
    let python = std::fs::read_dir(b.datos().join("python"))
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .path();
    let ajeno = b.dir.join("python/0123456789abcdef");
    escribir(&ajeno.join("python/bin/python3.10"), PYTHON, 0o755);
    for (entorno, sale) in [(&ajeno, 3), (&python, 0)] {
        let s = b
            .orden(&talos, &["export", ".", "c"])
            .env("HOME", &casa)
            .env(
                "PATH",
                format!("{}:/usr/bin:/bin", entorno.join("python/bin").display()),
            )
            .output()
            .unwrap();
        assert_eq!(s.status.code(), Some(sale), "{}", errores(&s));
        assert_eq!(apuntado(&casa).is_some(), sale == 0);
    }
    let (donde, _) = apuntado(&casa).unwrap();
    assert_eq!(
        donde,
        std::fs::canonicalize(b.paquete().join("workers")).unwrap()
    );
}

#[test]
fn quitar_borra_lo_suyo_y_no_toca_una_carpeta_ajena() {
    let b = Banco::nuevo("uninstall");
    b.preparar();
    assert_eq!(b.talos(&["uninstall"]).status.code(), Some(0));
    assert!(!b.datos().exists());
    assert_eq!(b.talos(&["uninstall"]).status.code(), Some(0));

    let mio = b.datos().join("mío.txt");
    escribir(&mio, "mío", 0o644);
    for orden in [
        &["uninstall", "--json"][..],
        &["setup", "--yes", "--json"][..],
    ] {
        let s = b.talos(orden);
        assert_eq!(s.status.code(), Some(1));
        assert_eq!(ultima(&s)["error"], "folder_not_ours");
    }
    assert!(mio.is_file());
}

fn names(dir: &Path) -> Vec<String> {
    let mut v: Vec<String> = std::fs::read_dir(dir)
        .unwrap()
        .map(|e| e.unwrap().file_name().into_string().unwrap())
        .collect();
    v.sort();
    v
}

#[test]
fn what_the_beta_set_up_is_brought_up_to_date_without_emptying_anything_by_hand() {
    let b = Banco::nuevo("beta");
    let d = b.beta();
    assert_eq!(b.cosa("setup")["condition"], "missing");
    b.preparar();
    assert_eq!(b.cosa("setup")["condition"], "ok");
    // Only what a setup from scratch leaves: nothing of the beta's.
    let clean = Banco::nuevo("beta-clean");
    clean.preparar();
    assert_eq!(names(&d), names(&clean.datos()));
    for dir in ["bin", "program"] {
        assert_eq!(
            names(&d.join(dir)),
            names(&clean.datos().join(dir)),
            "{dir}"
        );
    }
    // The Python of each package has its own id: here, only that the beta's is gone.
    assert_eq!(names(&d.join("python")).len(), 1);
    assert!(!d.join("python/00000000000000ee").exists());
    assert!(std::fs::canonicalize(d.join("habilidad"))
        .unwrap()
        .starts_with(d.join("program")));
}

#[test]
fn a_beta_program_that_is_running_stays_and_goes_with_the_next_uninstall() {
    let b = Banco::nuevo("beta-in-use");
    let d = b.beta();
    let mut old = Command::new(d.join("bin/talos-mcp"))
        .arg("120")
        .spawn()
        .unwrap();
    let s = b.talos(&["setup", "--yes"]);
    let left = names(&d);
    let pythons = names(&d.join("python")).len();
    let refused = b.talos(&["uninstall", "--json"]);
    old.kill().unwrap();
    old.wait().unwrap();
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    // It will launch more jobs with its Python; and its mark still says whose that is.
    assert!(left.contains(&"programa".into()) && left.contains(&"DE-TALOS.txt".into()));
    assert_eq!(pythons, 2);
    assert_eq!(ultima(&refused)["error"], "in_use");
    assert_eq!(b.talos(&["uninstall"]).status.code(), Some(0));
    assert!(!d.exists());
}

#[test]
fn uninstall_removes_what_the_beta_set_up_and_nothing_else() {
    let b = Banco::nuevo("beta-uninstall");
    let d = b.beta();
    let s = b.talos(&["uninstall"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    assert!(!d.exists());

    let mine = b.beta().join("mine.txt");
    escribir(&mine, "mine", 0o644);
    assert_eq!(b.talos(&["uninstall"]).status.code(), Some(0));
    assert_eq!(names(&d), ["mine.txt"]);

    // The beta's names without its mark are somebody else's.
    let theirs = d.join("programa/x.txt");
    escribir(&theirs, "x", 0o644);
    for orden in [
        &["uninstall", "--json"][..],
        &["setup", "--yes", "--json"][..],
    ] {
        let s = b.talos(orden);
        assert_eq!(ultima(&s)["error"], "folder_not_ours");
    }
    assert!(theirs.is_file() && mine.is_file());
}

/// Everything in a folder, with what would show that somebody has written there.
fn as_it_is(dir: &Path) -> String {
    let s = Command::new("find")
        .arg(dir)
        .args(["-printf", "%P %y %m %s %T@ %C@ %l\\n"])
        .output()
        .unwrap();
    assert!(s.status.success());
    let mut lines: Vec<&str> = std::str::from_utf8(&s.stdout).unwrap().lines().collect();
    lines.sort();
    lines.join("\n")
}

/// D-385: whoever had the beta in another folder, by the variable of then, is told; and that folder is only looked at.
#[test]
fn the_data_variable_of_the_beta_is_told_and_its_folder_is_left_alone() {
    let b = Banco::nuevo("old-variable");
    let old = b.beta_in(b.dir.join("other disk/it's TALOS"));
    let was = as_it_is(&old);
    let talos = |args: &[&str]| {
        b.orden(&b.paquete().join("talos"), args)
            .env("TALOS_DATOS", &old)
            .output()
            .unwrap()
    };
    let shown = format!("'{}'", old.to_str().unwrap().replace('\'', r"'\''"));
    let remove = format!("TALOS_DATA={shown} talos uninstall");
    let told = |t: &str| {
        for w in ["TALOS_DATOS", "TALOS_DATA", "0.1.0-beta", &shown, &remove] {
            assert!(t.contains(w), "«{w}» is missing: {t}");
        }
    };

    let s = talos(&["doctor", "--json"]);
    let r: Value = serde_json::from_slice(&s.stdout).unwrap();
    let schema =
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../contracts/core/doctor.schema.json");
    let schema: Value = serde_json::from_slice(&std::fs::read(schema).unwrap()).unwrap();
    assert!(jsonschema::is_valid(&schema, &r), "{r}");
    let items = r["items"].as_array().unwrap();
    let item = items
        .iter()
        .find(|c| c["id"] == "old_data_variable")
        .unwrap();
    assert_eq!(item["needed_for_checks"], false);
    told(&format!("{} {}", item["text"], item["what_to_do"]).replace("\\\\", "\\"));
    told(&String::from_utf8_lossy(&talos(&["doctor"]).stdout));

    // Before asking for permission: whoever wanted the other folder is still in time.
    let s = talos(&["setup"]);
    assert_eq!(s.status.code(), Some(2));
    let t = errores(&s);
    told(&t);
    assert!(t.find("TALOS_DATOS") < t.find("Download:"), "{t}");
    told(&String::from_utf8_lossy(&talos(&["uninstall"]).stdout));
    let s = talos(&["setup", "--yes", "--json"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let first = String::from_utf8_lossy(&s.stdout).into_owned();
    let first: Value = serde_json::from_str(first.lines().next().unwrap()).unwrap();
    assert_eq!(first["step"], "old_data_variable");
    told(first["text"].as_str().unwrap());
    assert_eq!(ultima(&s)["step"], "ready");
    told(
        ultima(&talos(&["uninstall", "--json"]))["text"]
            .as_str()
            .unwrap(),
    );
    assert!(!b.datos().exists());
    // Also when it cannot remove anything.
    escribir(&b.datos().join("mine.txt"), "mine", 0o644);
    let refused = ultima(&talos(&["uninstall", "--json"]));
    assert_eq!(refused["error"], "folder_not_ours");
    told(refused["text"].as_str().unwrap());
    assert_eq!(as_it_is(&old), was, "the folder of the beta has changed");

    // What it says to do works as it is written: going on there, and removing it.
    let go_on = format!("export TALOS_DATA={shown}");
    assert!(t.contains(&go_on), "{t}");
    let run = |order: &str| {
        let path = [b.paquete(), b.dir.join("bin")].map(|p| p.display().to_string());
        let s = Command::new("sh")
            .args(["-c", order])
            .env_clear()
            .env("HOME", b.dir.join("casa"))
            .env("PATH", format!("{}:/usr/bin:/bin", path.join(":")))
            .output()
            .unwrap();
        assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    };
    run(&format!("{go_on}; talos setup --yes"));
    assert!(old.join("installed.json").is_file() && !old.join("DE-TALOS.txt").exists());
    run(&remove);
    assert!(!old.exists());
    b.beta_in(old.clone());
    run(&remove);
    assert!(!old.exists());
}

#[test]
fn the_data_variable_of_the_beta_without_a_beta_there_only_gives_its_new_name() {
    let b = Banco::nuevo("old-variable-empty");
    let text = |vars: &[(&str, &Path)]| {
        let s = b
            .orden(&b.paquete().join("talos"), &["uninstall"])
            .envs(vars.iter().copied())
            .output()
            .unwrap();
        assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
        String::from_utf8(s.stdout).unwrap()
    };
    let there = b.dir.join("photos");
    escribir(&there.join("programa/mine.txt"), "mine", 0o644);
    for old in [&there, &b.dir.join("not there"), Path::new("relative")] {
        let t = text(&[("TALOS_DATOS", old)]);
        assert!(t.contains("TALOS_DATOS") && t.contains("TALOS_DATA"), "{t}");
        assert!(!t.contains("0.1.0-beta set up"), "{t}");
    }
    assert!(there.join("programa/mine.txt").is_file());
    // Not set, or empty: not a word.
    assert!(!text(&[]).contains("TALOS_DATOS"));
    assert!(!text(&[("TALOS_DATOS", Path::new(""))]).contains("TALOS_DATOS"));
    assert_eq!(b.cosa("old_data_variable"), Value::Null);

    // The same folder with both names: today's TALOS already takes care of what is in it.
    let beta = b.beta_in(b.dir.join("both"));
    let both: [(&str, &Path); 2] = [("TALOS_DATOS", &beta), ("TALOS_DATA", &beta)];
    let t = text(&both);
    assert!(t.contains("Removed") && t.contains("TALOS_DATOS"), "{t}");
    assert!(!t.contains("0.1.0-beta set up"), "{t}");
    assert!(!beta.exists());
}

/// D-385, the same with the folder of the jobs. What it says of the jobs of then was seen with the beta itself: they are in
/// `trabajos/<id>/estado.json`, next to `turnos/`, and today's TALOS does not read them.
#[test]
fn the_state_variable_of_the_beta_is_told_and_its_jobs_are_left_alone() {
    let b = Banco::nuevo("old-state");
    let old = b.dir.join("other disk/it's jobs");
    let id = "e0298ef33d41a0ac9707d17f7c235bc83698e5f653e0e37786fc0bf75446e197";
    let job = old.join("trabajos").join(id);
    escribir(
        &job.join("estado.json"),
        r#"{"formato": "talos-estado-interno/2"}"#,
        0o644,
    );
    escribir(
        &job.join("recibo.json"),
        r#"{"formato": "talos-recibo/1"}"#,
        0o644,
    );
    escribir(&old.join("turnos/turno-0.lock"), "", 0o644);
    let was = as_it_is(&old);
    let talos = |vars: &[(&str, &Path)], args: &[&str]| {
        b.orden(&b.paquete().join("talos"), args)
            .envs(vars.iter().copied())
            .output()
            .unwrap()
    };
    let shown = format!("'{}'", old.to_str().unwrap().replace('\'', r"'\''"));
    let set = format!("export TALOS_STATE={shown}");
    let with_old: [(&str, &Path); 1] = [("TALOS_ESTADO", &old)];
    let said = |vars: &[(&str, &Path)]| {
        // `doctor --json`: its own item, and the contract; the others, in plain words.
        let r: Value = serde_json::from_slice(&talos(vars, &["doctor", "--json"]).stdout).unwrap();
        let schema =
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../contracts/core/doctor.schema.json");
        let schema: Value = serde_json::from_slice(&std::fs::read(schema).unwrap()).unwrap();
        assert!(jsonschema::is_valid(&schema, &r), "{r}");
        let items = r["items"].as_array().unwrap();
        let item = items
            .iter()
            .find(|c| c["id"] == "old_state_variable")
            .unwrap();
        assert_eq!(item["needed_for_checks"], false);
        let of = |k: &str| item[k].as_str().unwrap().to_string();
        let setup = errores(&talos(vars, &["setup"]));
        assert!(
            setup.find("TALOS_ESTADO") < setup.find("Download:"),
            "{setup}"
        );
        let uninstall = String::from_utf8(talos(vars, &["uninstall"]).stdout).unwrap();
        [
            format!("{} {}", of("text"), of("what_to_do")),
            setup,
            uninstall,
        ]
    };
    for t in said(&with_old) {
        for w in [
            "TALOS_ESTADO",
            "now called TALOS_STATE",
            "0.1.0-beta",
            "does not read them",
            &shown,
            &set,
        ] {
            assert!(t.contains(w), "«{w}» is missing: {t}");
        }
        assert!(!t.contains("TALOS_DATOS"), "{t}");
    }
    // Set to that folder, the new jobs go there; those of the beta are still not read, and it says so.
    let both: [(&str, &Path); 2] = [("TALOS_ESTADO", &old), ("TALOS_STATE", &old)];
    let r = String::from_utf8(talos(&both, &["status", id]).stdout).unwrap();
    assert!(r.contains("unknown_job"), "{r}");
    for t in said(&both) {
        assert!(
            t.contains("does not read them") && t.contains("Unset TALOS_ESTADO"),
            "{t}"
        );
        assert!(!t.contains(&set), "{t}");
    }
    // A folder without jobs of the beta: only the name. And the two variables, each one with its own.
    let empty = b.dir.join("photos");
    escribir(&empty.join("trabajos/mine.txt"), "mine", 0o644);
    for t in said(&[("TALOS_ESTADO", &empty), ("TALOS_DATOS", &empty)]) {
        assert!(
            t.contains("now called TALOS_STATE") && !t.contains("0.1.0-beta"),
            "{t}"
        );
    }
    let t = String::from_utf8(
        talos(
            &[("TALOS_ESTADO", &empty), ("TALOS_DATOS", &empty)],
            &["uninstall"],
        )
        .stdout,
    )
    .unwrap();
    assert!(
        t.contains("now called TALOS_STATE") && t.contains("now called TALOS_DATA"),
        "{t}"
    );
    assert_eq!(b.cosa("old_state_variable"), Value::Null);
    assert_eq!(
        as_it_is(&old),
        was,
        "the folder of the jobs of the beta has changed"
    );
}

/// contracts/examples/installed.json is what the app reads in its own test (app/pruebas/unidad/programas.test.ts): here,
/// that `talos setup` really writes that, and that the folders it names are where the app looks for them.
#[test]
fn installed_json_is_the_one_of_the_contracts() {
    let b = Banco::nuevo("installed");
    b.preparar();
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let read = |r: PathBuf| serde_json::from_slice::<Value>(&std::fs::read(r).unwrap()).unwrap();
    let example = read(repo.join("contracts/examples/installed.json"));
    let real = read(b.datos().join("installed.json"));
    let keys = |v: &Value| -> Vec<String> { v.as_object().unwrap().keys().cloned().collect() };
    assert_eq!(keys(&real), keys(&example));
    assert_eq!(real["format"], example["format"]);
    let of = |k: &str| real[k].as_str().unwrap().to_string();
    let d = b.datos();
    let python = d.join("python").join(of("environment"));
    assert!(python.join("python/bin/python3.10").is_file());
    let program = d.join("program").join(of("package"));
    assert!(program.join("workers/correr.py").is_file());
}

#[test]
fn un_binario_suelto_no_prepara_nada() {
    let b = Banco::nuevo("suelto");
    let s = b
        .orden(
            Path::new(env!("CARGO_BIN_EXE_talos")),
            &["setup", "--yes", "--json"],
        )
        .output()
        .unwrap();
    assert_eq!(s.status.code(), Some(1));
    assert_eq!(ultima(&s)["error"], "no_package");
}
