//! Ciclo de un trabajo con el binario ensamblado: lanzar, esperar, repetir, sobrevivir a quien lo lanzó.

mod comun;

use std::os::unix::process::CommandExt;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use comun::*;
use serde_json::json;

// Umbrales: ~5× lo medido el 28-11 con toda la batería corriendo a la vez (carga ~2):
// lanzar 24–46 ms, estado sin esperar 9–11 ms, estado con recibo 4–7 ms, sobrecoste de --wait 2 ≤ 9 ms.
const LANZAR_MAX: Duration = Duration::from_millis(250);
const ESTADO_MAX: Duration = Duration::from_millis(75);
const ESTADO_CON_RECIBO_MAX: Duration = Duration::from_millis(50);

#[test]
fn lanzar_vuelve_enseguida_con_id_y_estado_esperar_entrega_el_recibo_al_acabar() {
    let b = Banco::nuevo("ciclo");
    let (id, s) = b.lanzar(json!({ "mode": "tarda", "seconds": 1.5, "pasos": 3 }));
    assert_eq!(
        s.codigo, 0,
        "a `submit` that accepts the job exits with 0 (D-022): {}",
        s.json
    );
    assert_eq!(s.json["format"], "talos-status/1");
    assert!(
        matches!(s.json["status"].as_str(), Some("queued" | "running")),
        "{}",
        s.json
    );
    assert!(talos_contrato::es_id_valido(&id));
    eprintln!("medida: lanzar {:?}", s.duracion);
    assert!(
        s.duracion < umbral(LANZAR_MAX),
        "lanzar took {:?} (threshold {:?})",
        s.duracion,
        umbral(LANZAR_MAX)
    );

    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.codigo, 0);
    assert_eq!(r.json["verdict"], "passes");
    assert_eq!(r.json["code"], "done");
    let carpeta = b.carpeta_trabajo(&id);
    for f in [
        "request.json",
        "status.json",
        "progress.jsonl",
        "log.txt",
        "receipt.json",
    ] {
        assert!(carpeta.join(f).is_file(), "{f} is missing");
    }
    // Con recibo, `estado` vuelve enseguida aunque se le pida esperar.
    let otra = b.talos(&["status", &id, "--wait", "30"]);
    assert_eq!(otra.json, r.json);
    eprintln!("measured: status with a receipt {:?}", otra.duracion);
    assert!(
        otra.duracion < umbral(ESTADO_CON_RECIBO_MAX),
        "status with a receipt took {:?} (threshold {:?})",
        otra.duracion,
        umbral(ESTADO_CON_RECIBO_MAX)
    );
}

#[test]
fn la_misma_peticion_dos_veces_da_el_mismo_trabajo_y_el_trabajador_corre_una_vez() {
    let b = Banco::nuevo("repetir");
    let contador = b.dir.join("contador.txt");
    let parametros = json!({ "mode": "tarda", "seconds": 1.0, "contador": contador });
    let (id1, _) = b.lanzar(parametros.clone());
    // Mientras corre…
    let (id2, s2) = b.lanzar(parametros.clone());
    assert_eq!(id1, id2);
    assert_eq!(s2.codigo, 0);
    let r = b.esperar_recibo(&id1, ESPERA_LARGA);
    // …y cuando ya acabó: devuelve el recibo sin relanzar.
    let (id3, s3) = b.lanzar(parametros);
    assert_eq!(id1, id3);
    assert_eq!(s3.json, r.json);
    assert_eq!(s3.codigo, 0);
    std::thread::sleep(Duration::from_millis(500));
    let veces = std::fs::read_to_string(&contador).unwrap().lines().count();
    assert_eq!(veces, 1, "the worker ran {veces} times");
    let trabajos = std::fs::read_dir(b.estado.join("jobs")).unwrap().count();
    assert_eq!(trabajos, 1);
}

#[test]
fn veinte_lanzar_a_la_vez_de_la_misma_peticion_dan_el_mismo_trabajo_sin_ningun_error() {
    let b = Banco::nuevo("veinte");
    let contador = b.dir.join("contador.txt");
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 1.0, "contador": contador }));
    let hijos: Vec<_> = (0..20)
        .map(|_| {
            b.orden(&["submit", p.to_str().unwrap()])
                .stdout(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn()
                .unwrap()
        })
        .collect();
    let mut ids = std::collections::BTreeSet::new();
    for h in hijos {
        let out = h.wait_with_output().unwrap();
        let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
        assert_eq!(out.status.code(), Some(0), "a `submit` failed: {v}");
        assert_ne!(v["status"], "error", "{v}");
        ids.insert(v["job_id"].as_str().unwrap().to_string());
    }
    assert_eq!(ids.len(), 1, "ids distintos: {ids:?}");
    let id = ids.into_iter().next().unwrap();
    assert_eq!(
        b.esperar_recibo(&id, ESPERA_LARGA).json["verdict"],
        "passes"
    );
    let veces = std::fs::read_to_string(&contador).unwrap().lines().count();
    assert_eq!(veces, 1, "the worker ran {veces} times");
    let restos: Vec<_> = std::fs::read_dir(b.estado.join("jobs"))
        .unwrap()
        .flatten()
        .map(|f| f.file_name())
        .collect();
    assert_eq!(
        restos.len(),
        1,
        "folders that should not be there: {restos:?}"
    );
}

#[test]
fn el_trabajo_sobrevive_a_sigkill_de_quien_lo_lanzo_y_de_su_grupo() {
    let b = Banco::nuevo("sobrevive");
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 2.0 }));
    let salida = b.dir.join("lanzador.out");
    let grupo_lanzador = b.dir.join("lanzador.cgroup");
    // Quien lanza: una shell en su propio grupo de procesos, dentro de su propio ámbito de systemd (como la
    // herramienta de terminal de un agente), que se queda viva tras lanzar.
    let guion = format!(
        "cat /proc/self/cgroup > '{}'; '{}' submit '{}' > '{}'; sleep 60",
        grupo_lanzador.display(),
        env!("CARGO_BIN_EXE_talos"),
        p.display(),
        salida.display()
    );
    let mut lanzador = Command::new("systemd-run");
    lanzador
        .args(["--user", "--scope", "--quiet", "--collect"])
        .arg(format!(
            "--unit=prueba-lanzador-{}-{}",
            std::process::id(),
            b.dir.file_name().unwrap().to_string_lossy()
        ))
        .args(["sh", "-c", &guion])
        .env("TALOS_STATE", &b.estado)
        .env("TALOS_EXECUTORS", &b.ejecutores)
        .stdin(Stdio::null())
        .process_group(0);
    let mut hijo = lanzador.spawn().unwrap();
    let texto = esperar_fichero(&salida, Duration::from_secs(10));
    let id = serde_json::from_str::<serde_json::Value>(&texto).unwrap()["job_id"]
        .as_str()
        .unwrap()
        .to_string();
    let cgroup = std::fs::read_to_string(&grupo_lanzador).unwrap();
    let cgroup = format!("/sys/fs/cgroup{}", cgroup.trim().trim_start_matches("0::"));

    // The whole control group of whoever launched it dies, and its process group. In this order: the control group is
    // there for sure while its shell is alive, and once empty systemd removes it at any moment; the process group is
    // there until `wait`.
    std::fs::write(format!("{cgroup}/cgroup.kill"), "1").unwrap();
    let pgid = hijo.id() as i32;
    matar(-pgid, libc::SIGKILL);
    let _ = hijo.wait();
    let antes = b.talos(&["status", &id]);
    assert_eq!(
        antes.codigo, 75,
        "the job should still have no receipt after killing the launcher: {}",
        antes.json
    );

    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.json["verdict"], "passes", "{}", r.json);
}

#[test]
fn estado_esperar_2_sobre_un_trabajo_de_10_s_vuelve_a_los_2_s_con_corriendo_y_el_ultimo_progreso() {
    let b = Banco::nuevo("esperar");
    let (id, _) = b.lanzar(json!({ "mode": "tarda", "seconds": 10.0, "pasos": 10 }));
    let inicio = Instant::now();
    let s = b.talos(&["status", &id, "--wait", "2"]);
    let tardo = inicio.elapsed();
    eprintln!("medida: estado --wait 2 {tardo:?}");
    assert_eq!(s.codigo, 75);
    assert_eq!(s.json["status"], "running", "{}", s.json);
    assert!(
        tardo >= Duration::from_secs(2),
        "it came back too early: {tardo:?}"
    );
    // Vuelve a los 2 s: solo la holgura sobre los 2 s es de rendimiento.
    let tope = Duration::from_secs(2) + umbral(Duration::from_millis(100));
    assert!(tardo < tope, "it came back late: {tardo:?} (cap {tope:?})");
    let progreso = &s.json["progress"];
    assert!(progreso["stage"].as_u64().unwrap() >= 1, "{progreso}");
    assert_eq!(progreso["total"], 10);
    assert!(progreso["time"].is_string());
    // Sin esperar, vuelve enseguida.
    let rapido = b.talos(&["status", &id]);
    eprintln!("measured: status without waiting {:?}", rapido.duracion);
    assert!(
        rapido.duracion < umbral(ESTADO_MAX),
        "status without waiting took {:?} (threshold {:?})",
        rapido.duracion,
        umbral(ESTADO_MAX)
    );
    let c = b.talos(&["cancel", &id]);
    assert_eq!(c.json["code"], "canceled");
    validar_recibo(&c.json);
}

#[test]
fn reordenar_las_claves_de_la_peticion_no_cambia_el_id_y_cambiar_un_umbral_si() {
    let b = Banco::nuevo("id");
    let a = b.peticion_texto(
        r#"{"format":"talos-request/1","command":"operacion_falsa",
            "thresholds":{"min_gap":{"value":0.4,"unit":"mm","origin":"house_rule"}},
            "parameters":{"mode":"fails","x":{"b":1,"a":2}}}"#,
    );
    let reordenada = b.peticion_texto(
        r#"{"parameters":{"x":{"a":2,"b":1},"mode":"fails"},
            "thresholds":{"min_gap":{"origin":"house_rule","unit":"mm","value":0.4}},
            "command":"operacion_falsa","format":"talos-request/1"}"#,
    );
    let otro_umbral = b.peticion_texto(
        r#"{"format":"talos-request/1","command":"operacion_falsa",
            "thresholds":{"min_gap":{"value":0.5,"unit":"mm","origin":"house_rule"}},
            "parameters":{"mode":"fails","x":{"b":1,"a":2}}}"#,
    );
    let id = |p: &std::path::Path| {
        b.talos(&["submit", p.to_str().unwrap()]).json["job_id"]
            .as_str()
            .unwrap()
            .to_string()
    };
    let (ia, ir, iu) = (id(&a), id(&reordenada), id(&otro_umbral));
    assert_eq!(ia, ir);
    assert_ne!(ia, iu);
    let r = b.esperar_recibo(&ia, ESPERA_LARGA);
    assert_eq!(r.codigo, 1, "the verdict fails exits with 1");
    assert_eq!(r.json["thresholds"]["min_gap"]["value"], 0.4);
    b.esperar_recibo(&iu, ESPERA_LARGA);
}

#[test]
fn uno_uno_coma_cero_y_uno_e_cero_son_el_mismo_trabajo_y_el_trabajador_recibe_un_entero() {
    let b = Banco::nuevo("numbers");
    let peticion = |n: &str| {
        b.peticion_texto(&format!(
            r#"{{"format":"talos-request/1","command":"operacion_falsa",
                "parameters":{{"mode":"fails","n":{n},"x":{{"m":[{n}]}}}}}}"#
        ))
    };
    let mut ids = std::collections::BTreeSet::new();
    for n in ["1", "1.0", "1e0"] {
        let s = b.talos(&["submit", peticion(n).to_str().unwrap()]);
        ids.insert(s.json["job_id"].as_str().unwrap().to_string());
    }
    assert_eq!(ids.len(), 1, "{ids:?}");
    let id = ids.into_iter().next().unwrap();
    b.esperar_recibo(&id, ESPERA_LARGA);
    // Lo que lee el trabajador: `1` entero en los tres casos.
    let leido = leer_json(&b.carpeta_trabajo(&id).join("request.json"));
    assert!(
        leido["parameters"]["n"].is_u64() && leido["parameters"]["x"]["m"][0].is_u64(),
        "{leido}"
    );
    // Claves repetidas en cualquier nivel y números que no caben sin pérdida en un f64: invalid_request.
    for malo in [
        r#"{"format":"talos-request/1","command":"operacion_falsa","parameters":{"mode":"fails","mode":"tarda"}}"#,
        r#"{"format":"talos-request/1","command":"operacion_falsa","parameters":{"x":{"a":1,"a":2}}}"#,
        r#"{"format":"talos-request/1","command":"operacion_falsa","parameters":{"n":18446744073709551616}}"#,
        r#"{"format":"talos-request/1","command":"operacion_falsa","parameters":{"n":9007199254740993}}"#,
        r#"{"format":"talos-request/1","command":"operacion_falsa","parameters":{"n":0.30000000000000000001}}"#,
        r#"{"format":"talos-request/1","command":"operacion_falsa",
            "thresholds":{"h":{"value":0.4,"origin":"house_rule"},"h":{"value":0.5,"origin":"house_rule"}}}"#,
    ] {
        let s = b.talos(&["submit", b.peticion_texto(malo).to_str().unwrap()]);
        assert_eq!(
            (s.codigo, s.json["code"].as_str()),
            (3, Some("invalid_request")),
            "{malo}: {}",
            s.json
        );
    }
}

#[test]
fn las_entradas_van_con_ruta_relativa_y_su_huella_y_las_carpetas_absolutas_en_el_contexto() {
    let b = Banco::nuevo("inputs");
    std::fs::create_dir_all(b.dir.join("probetas")).unwrap();
    std::fs::write(b.dir.join("probetas/pieza ñ.txt"), b"hola").unwrap();
    let peticion = |ruta: &str| {
        b.peticion_texto(
            &json!({
                "format": "talos-request/1", "command": "operacion_falsa",
                "inputs": [{ "role": "part", "path": ruta }],
                "parameters": { "mode": "tarda", "seconds": 0.1 }
            })
            .to_string(),
        )
    };
    let s = b.talos(&["submit", peticion("probetas/pieza ñ.txt").to_str().unwrap()]);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    let r = b.esperar_recibo(&id, ESPERA_LARGA).json;
    assert_eq!(
        r["inputs"],
        json!([{ "role": "part", "path": "probetas/pieza ñ.txt",
                 "sha256": talos_contrato::sha256_hex(b"hola"), "bytes": 4 }])
    );
    let base = std::fs::canonicalize(&b.dir).unwrap();
    assert_eq!(r["context"]["base_folder"], base.to_str().unwrap());
    assert_eq!(
        r["context"]["detail_path"],
        b.carpeta_trabajo(&id).to_str().unwrap()
    );

    // El mismo contenido en otra ruta es el mismo trabajo: la ruta no entra en la huella.
    std::fs::write(b.dir.join("copia.txt"), b"hola").unwrap();
    let s = b.talos(&["submit", peticion("copia.txt").to_str().unwrap()]);
    assert_eq!(s.json["job_id"], id.as_str());

    let s = b.talos(&[
        "submit",
        peticion(base.join("copia.txt").to_str().unwrap())
            .to_str()
            .unwrap(),
    ]);
    assert_eq!(
        (s.codigo, s.json["code"].as_str()),
        (3, Some("invalid_request")),
        "{}",
        s.json
    );
    let s = b.talos(&["submit", peticion("no/existe.txt").to_str().unwrap()]);
    assert_eq!(
        (s.codigo, s.json["code"].as_str()),
        (3, Some("unreadable_input")),
        "{}",
        s.json
    );
}
