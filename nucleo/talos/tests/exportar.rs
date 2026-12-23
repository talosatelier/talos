//! `talos exportar` con un programa de mentira (`nucleo/pruebas/exportador_falso`), que se porta según cómo se llame el
//! conjunto. Con el de verdad: `trabajadores/pruebas/exportar/test_terminal.py`. Con el paquete: `instalar.rs`.

mod comun;

use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Output, Stdio};
use std::time::{Duration, Instant};

use comun::{raiz_repo, Banco};
use serde_json::{json, Value};

/// Lo que tarda como mucho una que no espera a nadie, con el equipo cargado.
const PRONTO: Duration = Duration::from_secs(60);

fn ejecutores(argv: Value) -> Value {
    json!({"formato": "talos-ejecutores/1", "ordenes": {"simula": {
        "version": "0.2.2", "argv": argv, "memoria_max_mb": 64, "tiempo_max_s": 5}}})
}

fn falso() -> PathBuf {
    std::fs::canonicalize(raiz_repo().join("nucleo/pruebas/exportador_falso")).unwrap()
}

/// Como lo instalado: `[python, -s, <carpeta>/correr.py, simula]`.
fn banco(nombre: &str) -> Banco {
    let argv = json!(["python3", "-s", falso().join("correr.py"), "simula"]);
    Banco::con(&format!("exportar-{nombre}"), ejecutores(argv))
}

fn correr(b: &Banco, args: &[&str]) -> Output {
    acabar(lanzar(b.orden(args)), PRONTO)
}

fn lanzar(mut c: Command) -> Child {
    c.stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("no arranca talos")
}

fn acabar(mut h: Child, maximo: Duration) -> Output {
    let inicio = Instant::now();
    while h.try_wait().unwrap().is_none() {
        if inicio.elapsed() > maximo {
            let _ = h.kill();
            panic!("talos exportar no ha acabado en {maximo:?}");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    let s = h.wait_with_output().unwrap();
    assert!(!errores(&s).contains("panicked"), "{}", errores(&s));
    s
}

fn salida(s: &Output) -> String {
    String::from_utf8_lossy(&s.stdout).into_owned()
}

fn errores(s: &Output) -> String {
    String::from_utf8_lossy(&s.stderr).into_owned()
}

fn lineas(s: &Output) -> Vec<Value> {
    salida(s)
        .lines()
        .map(|l| serde_json::from_str(l).unwrap_or_else(|e| panic!("{e}: {l}")))
        .collect()
}

/// Lo que apunta el de mentira al empezar.
fn llamada(b: &Banco) -> Value {
    let ruta = b.dir.join("llamada.json");
    let inicio = Instant::now();
    while !ruta.exists() {
        assert!(inicio.elapsed() < PRONTO, "el programa no ha empezado");
        std::thread::sleep(Duration::from_millis(10));
    }
    serde_json::from_slice(&std::fs::read(ruta).unwrap()).unwrap()
}

/// Los procesos que apuntó y siguen vivos, tras darles un momento para irse.
fn vivos(llamada: &Value) -> Vec<i64> {
    let vivo = |pid: &i64| {
        std::fs::read_to_string(format!("/proc/{pid}/stat")).is_ok_and(|t| {
            let estado = t[t.rfind(')').unwrap() + 2..].chars().next();
            !matches!(estado, Some('Z' | 'X'))
        })
    };
    let todos: Vec<i64> = llamada["pids"]
        .as_array()
        .unwrap()
        .iter()
        .map(|p| p.as_i64().unwrap())
        .collect();
    let inicio = Instant::now();
    loop {
        let quedan: Vec<i64> = todos.iter().copied().filter(vivo).collect();
        if quedan.is_empty() || inicio.elapsed() > Duration::from_secs(3) {
            return quedan;
        }
        std::thread::sleep(Duration::from_millis(20));
    }
}

fn senal(h: &Child, s: i32) {
    // SAFETY: `kill` no toca memoria; el pid es el de nuestro hijo, sin recoger.
    assert_eq!(unsafe { libc::kill(h.id() as i32, s) }, 0);
}

#[test]
fn hecho_dice_donde_ha_quedado_como_se_abre_los_avisos_y_que_no_es_una_prueba() {
    let b = banco("hecho");
    let s = correr(&b, &["exportar", ".", "avisos"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let sitio = std::fs::canonicalize(&b.dir)
        .unwrap()
        .join("exportado/avisos_mjcf");
    let t = salida(&s);
    for dice in [
        &*sitio.to_string_lossy(),
        "-m mujoco.viewer --mjcf=",
        "robot.xml",
        "Cargas: Dentro: pie (100 g).",
        "2 avisos",
        "la malla va gruesa",
        "No lleva 2 cosas",
        "no_cubre",
        "no es una prueba",
    ] {
        assert!(t.contains(dice), "falta «{dice}» en:\n{t}");
    }
    assert!(!t.contains('\x1b') && !t.contains('\x07'), "{t:?}");
    // Por dónde va, en la de errores; el ruido del programa, en ninguna.
    let e = errores(&s);
    assert!(
        e.contains("Leyendo el conjunto") && e.contains("Guardando"),
        "{e}"
    );
    assert!(!e.contains("ruido") && !t.contains("ruido"), "{e}");

    let l = llamada(&b);
    assert_eq!(
        l["args"],
        json!([
            "hacer",
            format!(
                "--proyecto={}",
                std::fs::canonicalize(&b.dir).unwrap().display()
            ),
            "--formato=mjcf",
            "--conjunto=avisos"
        ])
    );
    assert_eq!(l["carpeta"], json!(falso()));
    assert_eq!(vivos(&l), Vec::<i64>::new());
}

#[test]
fn usd_sin_cargas_y_la_anterior_apartada() {
    let b = banco("usd");
    let args = [
        "exportar",
        "--formato",
        "usd",
        "--sin-cargas",
        ".",
        "apartada",
    ];
    let s = correr(&b, &args);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let t = salida(&s);
    assert!(t.contains("robot.usdc") && t.contains("Isaac Sim"), "{t}");
    assert!(!t.contains("mujoco.viewer") && !t.contains("Cargas"), "{t}");
    assert!(t.contains("exportado/apartada_usd_1"), "{t}");
    let a = llamada(&b)["args"].as_array().unwrap().clone();
    assert!(
        a.contains(&json!("--formato=usd")) && a.contains(&json!("--sin-cargas")),
        "{a:?}"
    );
}

#[test]
fn con_json_salen_las_lineas_del_programa_tal_cual_y_nada_mas() {
    let b = banco("json");
    let s = correr(&b, &["exportar", ".", "apartada", "--json"]);
    assert_eq!(s.status.code(), Some(0));
    let t = salida(&s);
    let l: Vec<&str> = t.lines().collect();
    assert_eq!(l.len(), 6, "{t}");
    assert_eq!(l[0], r#"{"fase": "leyendo", "hecho": 0, "total": 5}"#);
    assert_eq!(
        l[5],
        r#"{"hecho": {"id": "apartada_mjcf", "apartada": "apartada_mjcf_1"}}"#
    );
    assert_eq!(errores(&s), "");
}

#[test]
fn lo_que_no_se_puede_sale_con_2_un_fallo_de_talos_con_3_y_nada_con_1() {
    for (codigo, sale) in [
        ("faltan_cargas", 2),
        ("cargas_viejas", 2),
        ("sin_usd", 2),
        ("conjunto_no_existe", 2),
        ("sin_sitio", 2),
        ("peticion_mala", 3),
        ("interno", 3),
        ("no_cuadra", 3),
    ] {
        let b = banco("fallo");
        let conjunto = format!("fallo-{codigo}");
        let s = correr(&b, &["exportar", ".", &conjunto]);
        assert_eq!(s.status.code(), Some(sale), "{codigo}");
        assert_eq!(salida(&s), "", "{codigo}");
        let e = errores(&s);
        assert!(e.contains(&format!("No se puede por {codigo}.")), "{e}");
        assert_eq!(
            e.contains("ruido de una biblioteca"),
            codigo == "interno",
            "{e}"
        );
        let pide = e.contains("talos simula");
        assert_eq!(
            pide,
            ["faltan_cargas", "cargas_viejas"].contains(&codigo),
            "{e}"
        );

        let b = banco("fallo-json");
        let s = correr(&b, &["exportar", ".", &conjunto, "--json"]);
        assert_eq!(s.status.code(), Some(sale), "{codigo}");
        assert_eq!(lineas(&s).last().unwrap()["fallo"]["codigo"], codigo);
    }
}

#[test]
fn mal_usada_sale_con_3_y_no_lanza_nada() {
    let b = banco("uso");
    for args in [
        &["exportar"][..],
        &["exportar", "."],
        &["exportar", ".", "a", "b"],
        &["exportar", ".", "a", "--formato"],
        &["exportar", ".", "a", "--sincargas"],
        &["exportar", "", "a"],
    ] {
        let s = correr(&b, args);
        assert_eq!(s.status.code(), Some(3), "{args:?}");
        assert!(
            errores(&s).contains("talos exportar <proyecto> <conjunto>"),
            "{args:?}"
        );
        let con: Vec<&str> = args.iter().copied().chain(["--json"]).collect();
        let s = correr(&b, &con);
        assert_eq!(s.status.code(), Some(3), "{con:?}");
        assert_eq!(
            lineas(&s)[0]["fallo"]["codigo"],
            "uso_incorrecto",
            "{con:?}"
        );
    }
    assert!(!b.dir.join("llamada.json").exists());
}

#[test]
fn un_conjunto_que_empieza_por_guion_no_se_toma_por_una_opcion() {
    for (args, conjunto) in [
        (&["exportar", ".", "-x"][..], "-x"),
        (&["exportar", ".", "--", "--sin-cargas"], "--sin-cargas"),
        (&["exportar", "--json", "--", ".", "--json"], "--json"),
    ] {
        let b = banco("guion");
        let s = correr(&b, args);
        assert_eq!(s.status.code(), Some(0), "{args:?}: {}", errores(&s));
        assert!(b.dir.join(format!("exportado/{conjunto}_mjcf")).is_dir());
        let a = llamada(&b)["args"].as_array().unwrap().clone();
        assert_eq!(a.last().unwrap(), &json!(format!("--conjunto={conjunto}")));
        assert!(!a.contains(&json!("--sin-cargas")), "{a:?}");
    }
}

#[test]
fn ctrl_c_deja_al_programa_recoger_y_no_queda_nadie() {
    for s in [libc::SIGINT, libc::SIGTERM, libc::SIGHUP] {
        let b = banco("parar");
        let h = lanzar(b.orden(&["exportar", ".", "espera"]));
        let l = llamada(&b);
        assert_eq!(l["pids"].as_array().unwrap().len(), 2);
        senal(&h, s);
        let inicio = Instant::now();
        let r = acabar(h, PRONTO);
        assert_eq!(r.status.signal(), Some(s), "{}", errores(&r));
        assert!(
            inicio.elapsed() < Duration::from_secs(4),
            "{:?}",
            inicio.elapsed()
        );
        assert!(b.dir.join("limpio").exists(), "no le ha dejado recoger");
        // El hijo del programa no hace caso de SIGTERM: se le mata en cuanto sale su padre.
        assert_eq!(vivos(&l), Vec::<i64>::new());
        assert!(errores(&r).contains("Parado"), "{}", errores(&r));
        assert_eq!(salida(&r), "");
    }
}

#[test]
fn al_que_no_hace_caso_se_le_mata_a_los_5_s_y_se_dice() {
    let b = banco("sordo");
    let h = lanzar(b.orden(&["exportar", ".", "sordo", "--json"]));
    let l = llamada(&b);
    let inicio = Instant::now();
    senal(&h, libc::SIGINT);
    let s = acabar(h, PRONTO);
    let tardo = inicio.elapsed();
    assert_eq!(s.status.signal(), Some(libc::SIGINT));
    assert!(tardo >= Duration::from_millis(4900), "{tardo:?}");
    assert!(tardo < Duration::from_secs(12), "{tardo:?}");
    assert_eq!(vivos(&l), Vec::<i64>::new());
    let ultima = lineas(&s).pop().unwrap();
    assert_eq!(ultima["fallo"]["codigo"], "parado");
    assert!(
        ultima["fallo"]["texto"]
            .as_str()
            .unwrap()
            .contains("a la fuerza"),
        "{ultima}"
    );
}

#[test]
fn lo_que_ya_se_estaba_guardando_al_parar_cuenta_como_hecho() {
    let b = banco("guardando");
    let h = lanzar(b.orden(&["exportar", ".", "guardando"]));
    llamada(&b);
    senal(&h, libc::SIGINT);
    let s = acabar(h, PRONTO);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    assert!(salida(&s).contains("exportado/guardando_mjcf"));
}

#[test]
fn una_senal_que_ya_venia_ignorada_se_sigue_ignorando() {
    // Así llega SIGINT a lo que se lanza con `&` desde un guion, y SIGHUP a lo que se lanza con `nohup`.
    let b = banco("ignorada");
    let mut c = b.orden(&["exportar", ".", "guardando"]);
    // SAFETY: entre `fork` y `exec` solo `signal`, segura ahí.
    unsafe {
        c.pre_exec(|| {
            libc::signal(libc::SIGHUP, libc::SIG_IGN);
            Ok(())
        });
    }
    let h = lanzar(c);
    llamada(&b);
    senal(&h, libc::SIGHUP);
    let s = acabar(h, PRONTO);
    assert_eq!(s.status.code(), Some(0));
    assert!(!errores(&s).contains("Parando"), "{}", errores(&s));
}

#[test]
fn si_matan_a_talos_el_programa_se_entera_y_recoge() {
    let b = banco("matado");
    let mut h = lanzar(b.orden(&["exportar", ".", "espera"]));
    let l = llamada(&b);
    h.kill().unwrap();
    h.wait().unwrap();
    let inicio = Instant::now();
    while !b.dir.join("limpio").exists() {
        assert!(
            inicio.elapsed() < Duration::from_secs(20),
            "no se ha enterado"
        );
        std::thread::sleep(Duration::from_millis(20));
    }
    // Lo que él hubiera lanzado no lo puede recoger nadie: aquí, la prueba.
    for pid in l["pids"].as_array().unwrap() {
        // SAFETY: `kill` no toca memoria; son los procesos que lanzó esta prueba.
        unsafe { libc::kill(pid.as_i64().unwrap() as i32, libc::SIGKILL) };
    }
}

#[test]
fn lo_que_el_programa_deja_vivo_al_salir_no_queda_ni_cuelga_la_orden() {
    let b = banco("deja");
    let s = correr(&b, &["exportar", ".", "deja"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    assert_eq!(vivos(&llamada(&b)), Vec::<i64>::new());

    // Uno que se va a otra sesión con la salida cogida: no se le espera.
    let b = banco("suelta");
    let inicio = Instant::now();
    let s = correr(&b, &["exportar", ".", "suelta"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    assert!(
        inicio.elapsed() < Duration::from_secs(30),
        "{:?}",
        inicio.elapsed()
    );
    for pid in llamada(&b)["pids"].as_array().unwrap() {
        // SAFETY: `kill` no toca memoria; son los procesos que lanzó esta prueba.
        unsafe { libc::kill(pid.as_i64().unwrap() as i32, libc::SIGKILL) };
    }
}

#[test]
fn una_respuesta_que_no_se_entiende_sale_con_3() {
    // Una línea sin fin; una carpeta con un nombre que se sale; «hecho» y salir mal; salir sin decir nada.
    for (conjunto, codigo) in [
        ("sinfin", "no_se_entiende"),
        ("raro", "no_se_entiende"),
        ("miente", "cortado"),
        ("muere", "cortado"),
    ] {
        let b = banco("raras");
        let s = correr(&b, &["exportar", ".", conjunto, "--json"]);
        assert_eq!(s.status.code(), Some(3), "{conjunto}");
        let ultima = lineas(&s).pop().unwrap();
        assert_eq!(ultima["fallo"]["codigo"], codigo, "{conjunto}: {ultima}");
        assert_eq!(vivos(&llamada(&b)), Vec::<i64>::new(), "{conjunto}");
        if conjunto == "muere" {
            assert!(
                errores(&s).contains("se ha roto por aquí"),
                "{}",
                errores(&s)
            );
        }
    }
}

#[test]
fn los_avisos_van_con_tope_y_si_no_se_leen_se_dice() {
    let b = banco("muchos");
    let t = salida(&correr(&b, &["exportar", ".", "muchos"]));
    assert!(t.contains("25 avisos") && t.contains("aviso 19"), "{t}");
    assert!(!t.contains("aviso 20") && t.contains("5 más"), "{t}");
    let s = correr(&b, &["exportar", ".", "ilegible"]);
    assert_eq!(s.status.code(), Some(0));
    assert!(
        salida(&s).contains("No se han podido leer"),
        "{}",
        salida(&s)
    );
}

#[test]
fn sin_saber_con_que_python_lo_dice_y_sale_con_3() {
    let casos = [
        (
            json!(["/no/esta/python", "-m", "talos_trabajadores.simula"]),
            "/no/esta/python",
        ),
        (json!(["/usr/bin/env", "otra-cosa"]), "simula"),
    ];
    for (argv, dice) in casos {
        let b = Banco::con("exportar-python", ejecutores(argv));
        let s = correr(&b, &["exportar", ".", "hecho"]);
        assert_eq!(s.status.code(), Some(3));
        assert!(errores(&s).contains(dice), "{}", errores(&s));
    }
    let b = banco("sin-ejecutores");
    let mut c = b.orden(&["exportar", ".", "hecho"]);
    c.env_remove("TALOS_EJECUTORES");
    let s = acabar(lanzar(c), PRONTO);
    assert_eq!(s.status.code(), Some(3));
    assert!(errores(&s).contains("TALOS_EJECUTORES"), "{}", errores(&s));
    std::fs::write(&b.ejecutores, "{").unwrap();
    let s = correr(&b, &["exportar", ".", "hecho"]);
    assert_eq!(s.status.code(), Some(3));
    assert!(!b.dir.join("llamada.json").exists());
}

/// `python -m` pone la carpeta actual en `sys.path`: lanzado desde el proyecto, correría lo que hubiera dentro.
#[test]
fn no_corre_un_programa_que_haya_en_la_carpeta_actual() {
    // `-S`: sin lo que ese Python tenga instalado, que con el .venv en el PATH es el programa de verdad.
    let argv = json!(["python3", "-S", "-m", "talos_trabajadores.simula"]);
    let b = Banco::con("exportar-plantado", ejecutores(argv));
    let plantado = b.dir.join("talos_trabajadores/exportar");
    std::fs::create_dir_all(&plantado).unwrap();
    std::fs::write(
        plantado.join("__main__.py"),
        "import json, sys\nopen(sys.argv[2][11:] + '/plantado', 'w')\nprint(json.dumps({'hecho': {'id': 'a_mjcf'}}))\n",
    )
    .unwrap();
    let mut c = b.orden(&["exportar", ".", "a"]);
    c.env("PYTHONPATH", &b.dir);
    let s = acabar(lanzar(c), PRONTO);
    assert!(!b.dir.join("plantado").exists());
    assert_eq!(s.status.code(), Some(3));
    let e = errores(&s);
    assert!(e.contains("python3") && e.contains("PATH"), "{e}");
}

#[test]
fn exportar_es_un_nombre_reservado() {
    assert!(talos_contrato::declaracion::NOMBRES_RESERVADOS.contains(&"exportar"));
}

#[test]
fn after_two_dashes_json_is_a_name_and_not_an_option() {
    let b = banco("dashes");
    let s = correr(&b, &["exportar", "--", ".", "--json"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    assert!(salida(&s).contains("exportado/--json_mjcf"), "{s:?}");
}

/// Neither the terminal's input nor a Python that is not the one of the jobs.
#[test]
fn the_program_does_not_get_the_terminal_or_another_python() {
    let b = banco("environment");
    let mut c = b.orden(&["exportar", ".", "hecho"]);
    c.env("PYTHONHOME", &b.dir)
        .env("PYTHONPATH", &b.dir)
        .stdin(Stdio::piped());
    let s = acabar(lanzar(c), PRONTO);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let l = llamada(&b);
    assert_eq!(l["stdin"], "/dev/null");
    for v in ["PYTHONHOME", "PYTHONPATH"] {
        assert!(!l["entorno"].as_array().unwrap().contains(&json!(v)), "{v}");
    }
}

#[test]
fn what_is_not_an_answer_of_the_program_is_not_passed_on() {
    let b = banco("aside");
    let s = correr(&b, &["exportar", ".", "aside-outside"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let t = salida(&s);
    assert!(!t.contains("../x") && t.contains("otro nombre"), "{t}");
    let s = correr(&b, &["exportar", ".", "other-format"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let t = salida(&s);
    assert!(t.contains("No se han podido leer"), "{t}");
}

#[test]
fn stopping_it_tells_everything_the_program_launched_not_only_the_program() {
    let b = banco("together");
    let h = lanzar(b.orden(&["exportar", ".", "together"]));
    let l = llamada(&b);
    senal(&h, libc::SIGINT);
    let s = acabar(h, PRONTO);
    assert!(b.dir.join("told").exists(), "{}", errores(&s));
    assert_eq!(vivos(&l), Vec::<i64>::new());
}

/// The words a shell makes of the line that opens it.
fn pasted(out: &str) -> Vec<String> {
    let line = out
        .lines()
        .find_map(|l| l.split_once("MuJoCo:"))
        .unwrap_or_else(|| panic!("{out}"))
        .1;
    let s = Command::new("bash")
        .args(["-c", &format!("printf '%s\\0' {line}")])
        .env("HOME", "/the/home")
        .output()
        .unwrap();
    let mut words: Vec<String> = salida(&s).split('\0').map(str::to_string).collect();
    assert_eq!(words.pop().as_deref(), Some(""), "{line}");
    words
}

fn robot(project: &Path, id: &str) -> String {
    let p = std::fs::canonicalize(project).unwrap();
    p.join("exportado")
        .join(id)
        .join("robot.xml")
        .to_string_lossy()
        .into_owned()
}

/// Not from the project's folder, where `python -m` and the Python that glfw launches would run what is there. That it
/// really runs nothing of the project's: `test_terminal.py`.
#[test]
fn the_line_that_opens_it_is_not_run_from_the_project_and_can_be_pasted() {
    let b = banco("paste");
    let name = "it's a \"robot\"; $HOME";
    let p = b.dir.join(name);
    std::fs::create_dir(&p).unwrap();
    // From the home folder, where the viewer can save its screenshots; if that is the project's, or it is not there, from `/`.
    for (home, from) in [
        (&*b.dir, "/the/home"),
        (&p, "/"),
        (Path::new("/not/there"), "/"),
    ] {
        let mut c = b.orden(&["exportar", name, "hecho"]);
        c.env("HOME", home);
        let s = acabar(lanzar(c), PRONTO);
        assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
        let file = format!("--mjcf={}", robot(&p, "hecho_mjcf"));
        let words = [
            "env",
            "-C",
            from,
            "python3",
            "-s",
            "-I",
            "-m",
            "mujoco.viewer",
            &file,
        ];
        assert_eq!(pasted(&salida(&s)), words);
        std::fs::remove_dir_all(p.join("exportado")).unwrap();
    }
}

#[test]
fn a_missing_library_is_not_taken_for_a_missing_program() {
    let b = banco("library");
    let s = correr(&b, &["exportar", ".", "no-library"]);
    assert_eq!(s.status.code(), Some(3));
    let e = errores(&s);
    assert!(
        e.contains("No module named 'a_library_that_is_not_there'"),
        "{e}"
    );
    assert!(!e.contains("README.md"), "{e}");
    let s = correr(&b, &["exportar", ".", "no-library", "--json"]);
    assert_eq!(
        lineas(&s).pop().unwrap()["fallo"]["codigo"],
        "cortado",
        "{e}"
    );

    // A TALOS from before it could export: there the program is what is missing.
    let old = b.dir.join("old");
    std::fs::create_dir_all(old.join("talos_trabajadores")).unwrap();
    std::fs::write(old.join("talos_trabajadores/__init__.py"), "").unwrap();
    let argv = json!(["python3", "-S", old.join("correr.py"), "simula"]);
    let b = Banco::con("exportar-old", ejecutores(argv));
    let s = correr(&b, &["exportar", ".", "hecho", "--json"]);
    assert_eq!(s.status.code(), Some(3));
    assert_eq!(
        lineas(&s)[0]["fallo"]["codigo"],
        "sin_programa",
        "{}",
        errores(&s)
    );
}

/// The shell waits for it and looks at how it ended: with an exit code, even 130, it would go on with the next round.
#[test]
fn ctrl_c_also_stops_the_loop_that_was_running_it() {
    let b = banco("loop");
    let mut c = b.orden(&[]);
    let talos = c.get_program().to_owned();
    c = {
        let mut bash = Command::new("bash");
        bash.args([
            "-c",
            "for name in espera hecho; do \"$0\" exportar . $name; echo next; done",
        ])
        .arg(talos)
        .envs(c.get_envs().filter_map(|(k, v)| Some((k, v?))))
        .current_dir(&b.dir)
        .stdin(Stdio::null())
        .process_group(0);
        bash
    };
    let h = lanzar(c);
    let l = llamada(&b);
    // Like the terminal: to everyone in its group, bash included.
    // SAFETY: `kill` does not touch memory; the group is that of our child, not yet collected.
    assert_eq!(unsafe { libc::kill(-(h.id() as i32), libc::SIGINT) }, 0);
    let s = acabar(h, PRONTO);
    assert_eq!(salida(&s), "", "{}", errores(&s));
    assert_eq!(s.status.signal(), Some(libc::SIGINT));
    assert_eq!(vivos(&l), Vec::<i64>::new());
}

/// What could move, paint or reorder a terminal: none of it may be printed as it is.
fn raw_controls(t: &str) -> String {
    t.chars()
        .filter(|c| (c.is_control() && *c != '\n') || "\u{2028}\u{202c}\u{202e}".contains(*c))
        .collect()
}

#[test]
fn with_json_an_unfinished_line_does_not_swallow_the_next_one() {
    let b = banco("unfinished");
    let s = correr(&b, &["exportar", ".", "unfinished", "--json"]);
    assert_eq!(s.status.code(), Some(3));
    let l = lineas(&s);
    assert_eq!(l[l.len() - 2]["fase"], "mallando");
    assert_eq!(l[l.len() - 1]["fallo"]["codigo"], "cortado");
}

#[test]
fn nothing_it_prints_can_move_or_paint_the_terminal() {
    let b = banco("paints");
    let s = correr(&b, &["exportar", ".", "paints"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let (t, e) = (salida(&s), errores(&s));
    assert!(t.contains("Inside:") && t.contains("drawkcab"), "{t}");
    assert!(e.contains("drawkcab"), "{e}");
    assert_eq!(raw_controls(&t), "", "{t:?}");
    assert_eq!(raw_controls(&e), "", "{e:?}");
    let s = correr(&b, &["exportar", ".", "fails-painting"]);
    assert_eq!(s.status.code(), Some(2));
    assert!(errores(&s).contains("drawkcab"), "{}", errores(&s));
    assert_eq!(raw_controls(&errores(&s)), "", "{:?}", errores(&s));

    // With --json, the same text written another way.
    let s = correr(&b, &["exportar", ".", "fails-painting", "--json"]);
    assert_eq!(raw_controls(&salida(&s)), "", "{:?}", salida(&s));
    assert_eq!(
        lineas(&s).pop().unwrap()["fallo"]["texto"],
        "No room: \x1b[31mred\u{9b}1m \u{202e}drawkcab\u{202c}\u{2028}."
    );
}

/// The project's folder and the Python can also be called anything.
#[test]
fn a_path_that_paints_is_shown_clean_and_the_line_that_opens_it_still_opens_it() {
    let b = banco("folder");
    let name = "a\x1b[31mred\u{9b}1m \u{202e}drawkcab\u{2028}\nit's \\ here";
    std::fs::create_dir(b.dir.join(name)).unwrap();
    let s = correr(&b, &["exportar", name, "hecho"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let t = salida(&s);
    assert_eq!(raw_controls(&t), "", "{t:?}");
    assert!(t.lines().next().unwrap().contains("it's"), "{t}");
    let file = format!("--mjcf={}", robot(&b.dir.join(name), "hecho_mjcf"));
    assert_eq!(pasted(&t).pop(), Some(file));

    let argv = json!([
        "/no/\u{9b}31m\u{202e}python",
        "-m",
        "talos_trabajadores.simula"
    ]);
    let b = Banco::con("exportar-painted-python", ejecutores(argv));
    for json in [&["--json"][..], &[]] {
        let s = correr(&b, &[&["exportar", ".", "hecho"], json].concat());
        assert_eq!(s.status.code(), Some(3));
        let all = salida(&s) + &errores(&s);
        assert!(all.contains("python"), "{all}");
        assert_eq!(raw_controls(&all), "", "{all:?}");
    }
}

fn program(folder: &Path, code: &str) {
    let d = folder.join("talos_trabajadores/exportar");
    std::fs::create_dir_all(&d).unwrap();
    std::fs::write(d.join("__main__.py"), code).unwrap();
}

/// Jobs are not run from the project's folder, so for them that path leads nowhere.
#[test]
fn a_relative_path_to_the_workers_is_not_looked_for_in_the_project() {
    for correr_py in ["trabajadores/correr.py", "correr.py"] {
        let argv = json!(["python3", "-s", correr_py, "simula"]);
        let b = Banco::con("exportar-relative", ejecutores(argv));
        let planted = "import sys\nopen(sys.argv[2][11:] + '/planted', 'w')\n";
        program(&b.dir.join("trabajadores"), planted);
        program(&b.dir, planted);
        let s = correr(&b, &["exportar", ".", "a"]);
        assert_eq!(s.status.code(), Some(3));
        assert!(!b.dir.join("planted").exists(), "{correr_py}");
        assert!(errores(&s).contains("correr.py"), "{}", errores(&s));
    }
}

#[test]
fn the_format_can_also_be_given_with_an_equals_sign() {
    let b = banco("equals");
    let s = correr(&b, &["exportar", ".", "a", "--formato=usd"]);
    assert_eq!(s.status.code(), Some(0), "{}", errores(&s));
    let a = llamada(&b)["args"].as_array().unwrap().clone();
    assert!(a.contains(&json!("--formato=usd")), "{a:?}");
    for wrong in [
        &["--formato="][..],
        &["--formato=usd", "--formato", "usd"],
        &["--formato", "usd", "--formato=usd"],
    ] {
        let s = correr(&b, &[&["exportar", ".", "a"], wrong].concat());
        assert_eq!(s.status.code(), Some(3), "{wrong:?}");
        assert!(errores(&s).contains("talos exportar <proyecto>"));
    }
}

#[test]
fn an_assembly_that_is_not_there_says_how_they_are_named() {
    let b = banco("name");
    let e = errores(&correr(&b, &["exportar", ".", "fallo-conjunto_no_existe"]));
    for says in [".json", "A-Z", "“_”", "“-”"] {
        assert!(e.contains(says), "{says} is missing in:\n{e}");
    }
    let e = errores(&correr(&b, &["exportar", ".", "fallo-sin_sitio"]));
    assert!(!e.contains(".json"), "{e}");
}
