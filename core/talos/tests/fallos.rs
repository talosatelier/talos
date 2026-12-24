//! Caminos de fallo con el binario ensamblado: códigos propios del núcleo y errores controlados.

mod comun;

use std::process::Stdio;
use std::time::{Duration, Instant};

use comun::*;
use serde_json::{json, Value};

fn python_absoluto() -> String {
    let path = std::env::var("PATH").unwrap_or_default();
    path.split(':')
        .map(|d| std::path::Path::new(d).join("python3"))
        .find(|p| p.is_file())
        .expect("there is no python3 in the PATH")
        .to_string_lossy()
        .into_owned()
}

fn recibo_de(b: &Banco, parametros: Value) -> Salida {
    let (id, _) = b.lanzar(parametros);
    b.esperar_recibo(&id, ESPERA_LARGA)
}

fn assert_codigo(s: &Salida, veredicto: &str, codigo: &str) {
    assert_eq!(s.json["veredicto"], veredicto, "{}", s.json);
    assert_eq!(s.json["codigo"], codigo, "{}", s.json);
    assert_eq!(s.codigo, 2);
    assert!(s.json["que_si_funcionaria"]
        .as_str()
        .is_some_and(|t| !t.is_empty()));
}

#[test]
fn trabajador_muerto_por_senal_o_sin_recibo_da_caida() {
    let b = Banco::nuevo("caida");
    for parametros in [
        json!({ "modo": "senal", "senal": "KILL" }),
        json!({ "modo": "senal", "senal": "SEGV" }),
        json!({ "modo": "excepcion" }),
        json!({ "modo": "sin_recibo" }),
    ] {
        let r = recibo_de(&b, parametros.clone());
        assert_codigo(&r, "no_evaluable", "caida");
        assert!(
            r.json["mensaje"].as_str().unwrap().len() > 10,
            "{parametros}: {}",
            r.json
        );
    }
}

#[test]
fn recibo_del_trabajador_que_no_cumple_el_esquema_da_recibo_invalido() {
    let b = Banco::nuevo("invalido");
    for variante in [
        "campo_de_mas",
        "veredicto_inventado",
        "no_json",
        "con_id",
        "orden_ajena",
        // `entradas` las pone el núcleo: el trabajador no puede escribirlas.
        "ruta_absoluta",
        // Estas dos solo las caza el esquema (patrones y reglas condicionales), no los tipos de Rust.
        "pasa_incompleto",
        "codigo_con_guiones",
    ] {
        let (id, _) = b.lanzar(json!({ "modo": "recibo_invalido", "variante": variante }));
        let r = b.esperar_recibo(&id, ESPERA_LARGA);
        assert_codigo(&r, "no_evaluable", "recibo_invalido");
        // El detalle técnico va al registro, no al recibo.
        assert!(
            b.registro(&id).contains("worker's receipt:"),
            "{variante}: no detail in the log"
        );
    }
}

#[test]
fn la_falla_de_una_orden_sale_con_codigo_1() {
    let b = Banco::nuevo("falla");
    let r = recibo_de(&b, json!({ "modo": "falla" }));
    assert_eq!(r.json["veredicto"], "falla");
    assert_eq!(r.codigo, 1);
}

#[test]
fn el_trabajo_que_pasa_de_su_tiempo_maximo_da_tiempo_agotado() {
    let b = Banco::con("tiempo", ejecutores(1, 200, 2));
    let inicio = Instant::now();
    let r = recibo_de(&b, json!({ "modo": "tarda", "segundos": 30.0 }));
    assert_codigo(&r, "no_evaluable", "tiempo_agotado");
    eprintln!(
        "measured: tiempo_agotado with a cap of 2 s {:?}",
        inicio.elapsed()
    );
    // Medido 28-11: ~1,1 s con tope de 1 s. La cota es relativa al tope: tope + 1 s.
    let tope = umbral(Duration::from_secs(3));
    assert!(
        inicio.elapsed() < tope,
        "it took {:?} (threshold {tope:?})",
        inicio.elapsed()
    );
}

#[test]
fn un_nieto_de_un_trabajo_que_acaba_bien_no_sobrevive_ni_deja_el_ambito_vivo() {
    let b = Banco::nuevo("nieto_bien");
    let (id, _) = b.lanzar(json!({ "modo": "nieto", "segundos": 0.5, "recibo": true }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa", "{}", r.json);
    let nieto: i32 = std::fs::read_to_string(b.carpeta_trabajo(&id).join("salida/nieto.pid"))
        .unwrap()
        .trim()
        .parse()
        .unwrap();
    esperar_cierre(&b, &id);
    assert!(
        esperar_muerte(nieto, Duration::from_secs(3)),
        "the grandchild is still alive after a pasa receipt"
    );
    let grupo = b.estado_interno(&id)["grupo"]
        .as_str()
        .expect("the job ran without a scope")
        .to_string();
    let inicio = Instant::now();
    while std::path::Path::new(&grupo).exists() && inicio.elapsed() < Duration::from_secs(5) {
        std::thread::sleep(Duration::from_millis(20));
    }
    assert!(
        !std::path::Path::new(&grupo).exists(),
        "scope {grupo} is still alive"
    );
}

#[test]
fn un_recibo_valido_con_salida_distinta_de_0_no_se_acepta() {
    let b = Banco::nuevo("recibo_rc");
    for rc in [1, 3] {
        let r = recibo_de(&b, json!({ "modo": "recibo_y_sale", "rc": rc }));
        assert_codigo(&r, "no_evaluable", "caida");
        assert!(
            r.json["mensaje"]
                .as_str()
                .unwrap()
                .contains(&format!("code {rc}")),
            "{}",
            r.json
        );
    }
}

#[test]
fn cancelar_mata_el_grupo_aunque_el_supervisor_este_parado() {
    let b = Banco::nuevo("cancelar_parado");
    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 30.0 }));
    let e = b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    let supervisor = e["pid_supervisor"].as_i64().unwrap() as i32;
    let trabajador = e["pid_trabajador"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGSTOP);
    let cancelar = b
        .orden(&["cancelar", &id])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let inicio = Instant::now();
    let a_tiempo = esperar_muerte(trabajador, Duration::from_secs(3));
    eprintln!(
        "measured: cancelar with the supervisor stopped killed the worker in {:?}",
        inicio.elapsed()
    );
    matar(supervisor, libc::SIGCONT);
    let out = cancelar.wait_with_output().unwrap();
    assert!(
        a_tiempo,
        "cancelar did not kill the worker with the supervisor stopped"
    );
    let v: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(v["codigo"], "cancelado", "{v}");
    assert_eq!(
        b.esperar_recibo(&id, ESPERA_LARGA).json["codigo"],
        "cancelado"
    );
}

#[test]
fn una_orden_que_no_esta_en_los_ejecutores_da_orden_desconocida_sin_correr_nada() {
    let b = Banco::nuevo("desconocida");
    let p = b.peticion_texto(r#"{"formato":"talos-peticion/1","orden":"no_existe"}"#);
    let s = b.talos(&["lanzar", p.to_str().unwrap()]);
    validar_recibo(&s.json);
    assert_codigo(&s, "rechazado", "orden_desconocida");
    assert_eq!(s.json["version_orden"], "0.0.0");
    let id = s.json["id_trabajo"].as_str().unwrap();
    assert!(!b.registro(id).contains(" started in slot "));
}

#[test]
fn sin_systemd_run_no_hay_tope_y_el_trabajo_se_rechaza_salvo_que_se_permita_correr_sin_tope() {
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["argv"][0] = json!(python_absoluto());
    let mut b = Banco::con("sin_tope", e.clone());
    b.env_extra.push(("PATH".into(), "/no/existe".into()));
    let r = recibo_de(&b, json!({ "modo": "tarda", "segundos": 0.2 }));
    assert_codigo(&r, "rechazado", "tope_no_disponible");

    e["permitir_sin_tope"] = json!(true);
    b.poner_ejecutores(&e);
    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 0.2, "otra": 1 }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa", "{}", r.json);
    assert_eq!(b.estado_interno(&id)["sin_tope"], true);
    assert!(b.registro(&id).contains("without a memory limit"));
}

#[test]
fn sigkill_al_supervisor_no_deja_recibo_a_medias_y_estado_lo_cierra_como_caida() {
    let b = Banco::nuevo("supervisor");
    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 30.0 }));
    let e = b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    let supervisor = e["pid_supervisor"].as_i64().unwrap() as i32;
    let trabajador = e["pid_trabajador"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGKILL);
    assert!(esperar_muerte(supervisor, Duration::from_secs(5)));
    let carpeta = b.carpeta_trabajo(&id);
    assert!(
        !carpeta.join("recibo.json").exists(),
        "a receipt was left after killing the supervisor"
    );
    let temporales: Vec<_> = std::fs::read_dir(&carpeta)
        .unwrap()
        .flatten()
        .filter(|f| f.file_name().to_string_lossy().contains("recibo"))
        .collect();
    assert!(
        temporales.is_empty(),
        "remains of a receipt: {temporales:?}"
    );

    let s = b.talos(&["estado", &id]);
    validar_recibo(&s.json);
    assert_codigo(&s, "no_evaluable", "caida");
    assert!(
        esperar_muerte(trabajador, Duration::from_secs(5)),
        "the orphan worker is still alive"
    );
    let otra = b.talos(&["estado", &id]);
    assert_eq!(otra.json, s.json);
}

/// B3: un trabajo cerrado sin supervisor tiene `segundos` hasta el último latido anotado, no hasta que alguien pregunta
/// (aquí, 3 s después de matar al supervisor).
#[test]
fn segundos_de_un_trabajo_caido_cuenta_hasta_el_ultimo_latido_y_no_hasta_que_se_pregunta() {
    let b = Banco::nuevo("segundos_caida");
    let inicio = Instant::now();
    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 30.0 }));
    let e = b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    std::thread::sleep(Duration::from_millis(1500));
    matar(e["pid_supervisor"].as_i64().unwrap() as i32, libc::SIGKILL);
    let hasta_matar = inicio.elapsed().as_secs_f64();
    std::thread::sleep(Duration::from_secs(3));
    let s = b.talos(&["estado", &id]);
    assert_codigo(&s, "no_evaluable", "caida");
    let segundos = s.json["contexto"]["segundos"].as_f64().unwrap();
    assert!(
        segundos <= hasta_matar,
        "segundos {segundos}: the supervisor died {hasta_matar:.2} s after launching"
    );
}

#[test]
fn dos_estados_a_la_vez_sobre_un_supervisor_muerto_cierran_el_trabajo_una_sola_vez() {
    let b = Banco::nuevo("carrera");
    for ronda in 0..5 {
        let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 30.0, "ronda": ronda }));
        let e = b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
        matar(e["pid_supervisor"].as_i64().unwrap() as i32, libc::SIGKILL);
        let hijos: Vec<_> = (0..4)
            .map(|_| {
                b.orden(&["estado", &id])
                    .stdout(Stdio::piped())
                    .stderr(Stdio::piped())
                    .spawn()
                    .unwrap()
            })
            .collect();
        let salidas: Vec<Value> = hijos
            .into_iter()
            .map(|h| serde_json::from_slice(&h.wait_with_output().unwrap().stdout).unwrap())
            .collect();
        // Cada uno ve el recibo o, si otro lo está cerrando en ese instante, «corriendo»; nunca dos recibos.
        let recibos: Vec<&Value> = salidas
            .iter()
            .filter(|s| s["formato"] == "talos-recibo/1")
            .collect();
        assert!(
            recibos.windows(2).all(|w| w[0] == w[1]),
            "recibos distintos: {recibos:?}"
        );
        let publicados = b.registro(&id).matches("receipt published").count();
        assert_eq!(
            publicados, 1,
            "round {ronda}: the job was closed {publicados} times"
        );
        let r = b.esperar_recibo(&id, ESPERA_LARGA);
        assert_eq!(r.json["codigo"], "caida");
    }
}

#[test]
fn un_supervisor_colgado_sin_latido_se_mata_y_el_trabajo_se_cierra() {
    let mut b = Banco::nuevo("colgado");
    b.env_extra.push(("TALOS_LATIDO_MAX_S".into(), "2".into()));
    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 30.0 }));
    let e = b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    let supervisor = e["pid_supervisor"].as_i64().unwrap() as i32;
    let trabajador = e["pid_trabajador"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGSTOP);
    let inicio = Instant::now();
    let r = b.esperar_recibo(&id, Duration::from_secs(20));
    assert_codigo(&r, "no_evaluable", "caida");
    eprintln!("measured: hung supervisor closed in {:?}", inicio.elapsed());
    // Medido 28-11: ~2,0 s con TALOS_LATIDO_MAX_S=2.
    let tope = umbral(Duration::from_secs(10));
    assert!(
        inicio.elapsed() < tope,
        "it took {:?} (threshold {tope:?})",
        inicio.elapsed()
    );
    assert!(esperar_muerte(supervisor, Duration::from_secs(5)));
    assert!(esperar_muerte(trabajador, Duration::from_secs(5)));
}

#[test]
fn cancelar_mata_el_grupo_entero_nieto_incluido_y_deja_recibo_cancelado() {
    let b = Banco::nuevo("cancelar");
    let (id, _) = b.lanzar(json!({ "modo": "nieto", "segundos": 600 }));
    let salida = b.carpeta_trabajo(&id).join("salida");
    let nieto: i32 = esperar_fichero(&salida.join("nieto.pid"), Duration::from_secs(10))
        .trim()
        .parse()
        .unwrap();
    let trabajador: i32 = esperar_fichero(&salida.join("trabajador.pid"), Duration::from_secs(10))
        .trim()
        .parse()
        .unwrap();
    assert!(!muerto(nieto) && !muerto(trabajador));
    let s = b.talos(&["cancelar", &id]);
    validar_recibo(&s.json);
    assert_codigo(&s, "no_evaluable", "cancelado");
    eprintln!("medida: cancelar {:?}", s.duracion);
    // Medido 28-11: 43–83 ms.
    let tope = umbral(Duration::from_millis(400));
    assert!(
        s.duracion < tope,
        "cancelar took {:?} (threshold {tope:?})",
        s.duracion
    );
    assert!(
        esperar_muerte(trabajador, Duration::from_secs(5)),
        "the worker is still alive"
    );
    assert!(
        esperar_muerte(nieto, Duration::from_secs(5)),
        "the grandchild (another session) is still alive"
    );
    // Cancelar otra vez devuelve el mismo recibo.
    assert_eq!(b.talos(&["cancelar", &id]).json, s.json);
}

#[test]
fn cancelar_un_trabajo_en_cola_lo_cierra_sin_correrlo() {
    let b = Banco::con("cancelar_cola", ejecutores(1, 200, 60));
    let (primero, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 30.0 }));
    b.esperar_estado(&primero, Duration::from_secs(10), |e| {
        e["fase"] == "corriendo"
    });
    let contador = b.dir.join("contador.txt");
    let (segundo, s) = b.lanzar(json!({ "modo": "tarda", "segundos": 1.0, "contador": contador }));
    assert_eq!(s.json["estado"], "en_cola", "{}", s.json);
    let c = b.talos(&["cancelar", &segundo]);
    assert_codigo(&c, "no_evaluable", "cancelado");
    assert!(!contador.exists(), "the queued job got to run");
    b.talos(&["cancelar", &primero]);
}

/// Espera a que el trabajador deje su pid en `salida/<nombre>` (lo escribe cuando ya tiene puesto su manejo de SIGTERM).
fn pid_en_salida(b: &Banco, id: &str, nombre: &str) -> i32 {
    esperar_fichero(
        &b.carpeta_trabajo(id).join("salida").join(nombre),
        Duration::from_secs(10),
    )
    .trim()
    .parse()
    .unwrap()
}

/// D-036: al cancelar, el trabajador recibe primero SIGTERM y tiene una gracia para limpiar. Uno que lo atrapa, deja su
/// marca y sale no espera la gracia: con 30 s de gracia, `cancelar` vuelve con el recibo mucho antes.
#[test]
fn cancelar_avisa_con_sigterm_y_el_que_lo_atrapa_limpia_y_sale_sin_agotar_la_gracia() {
    let mut b = Banco::nuevo("cancelar_term");
    b.env_extra.push(("TALOS_GRACIA_S".into(), "30".into()));
    let marca = b.dir.join("limpio.txt");
    let (id, _) = b.lanzar(json!({ "modo": "atrapa_term", "marca": marca }));
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let s = b.talos(&["cancelar", &id]);
    assert_codigo(&s, "no_evaluable", "cancelado");
    assert!(
        marca.exists(),
        "the worker did not receive SIGTERM before dying (it left no mark)"
    );
    eprintln!("measured: cancelar with SIGTERM caught {:?}", s.duracion);
    // Medido 29-11: ~50 ms (como cancelar antes de D-036).
    let tope = umbral(Duration::from_millis(400));
    assert!(
        s.duracion < tope,
        "cancelar took {:?} (threshold {tope:?}): it waited the whole grace period",
        s.duracion
    );
    assert!(esperar_muerte(trabajador, Duration::from_secs(5)));
}

/// D-036: uno que ignora SIGTERM muere por `cgroup.kill` cuando pasa la gracia, con su nieto de otra sesión.
#[test]
fn cancelar_a_un_trabajador_que_ignora_sigterm_lo_mata_tras_la_gracia_con_su_nieto() {
    let mut b = Banco::nuevo("cancelar_ignora");
    b.env_extra.push(("TALOS_GRACIA_S".into(), "1".into()));
    let (id, _) = b.lanzar(json!({ "modo": "ignora_term", "nieto": true }));
    let nieto = pid_en_salida(&b, &id, "nieto.pid");
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let s = b.talos(&["cancelar", &id]);
    assert_codigo(&s, "no_evaluable", "cancelado");
    eprintln!("measured: cancelar with SIGTERM ignored {:?}", s.duracion);
    // Medido 29-11: ~1,05 s con 1 s de gracia.
    assert!(
        s.duracion >= Duration::from_millis(900),
        "cancelar came back in {:?}: it did not wait the 1 s grace period",
        s.duracion
    );
    let tope = umbral(Duration::from_secs(4));
    assert!(
        s.duracion < tope,
        "cancelar took {:?} (threshold {tope:?})",
        s.duracion
    );
    assert!(esperar_muerte(trabajador, Duration::from_secs(5)));
    assert!(
        esperar_muerte(nieto, Duration::from_secs(5)),
        "the grandchild that ignores SIGTERM is still alive"
    );
}

/// D-036 con `tiempo_agotado`: igual que al cancelar, primero SIGTERM; el que lo ignora muere tras la gracia.
#[test]
fn el_tiempo_agotado_tambien_para_en_dos_tiempos() {
    let mut b = Banco::con("tiempo_term", ejecutores(2, 200, 1));
    b.env_extra.push(("TALOS_GRACIA_S".into(), "30".into()));
    let marca = b.dir.join("limpio.txt");
    let inicio = Instant::now();
    let r = recibo_de(&b, json!({ "modo": "atrapa_term", "marca": marca }));
    assert_codigo(&r, "no_evaluable", "tiempo_agotado");
    assert!(
        marca.exists(),
        "SIGTERM did not arrive when the time ran out"
    );
    eprintln!(
        "measured: tiempo_agotado with SIGTERM caught {:?}",
        inicio.elapsed()
    );
    // Medido 29-11: ~1,1 s con tope de 1 s.
    let tope = umbral(Duration::from_secs(3));
    assert!(inicio.elapsed() < tope, "it took {:?}", inicio.elapsed());

    let mut b = Banco::con("tiempo_ignora", ejecutores(2, 200, 1));
    b.env_extra.push(("TALOS_GRACIA_S".into(), "1".into()));
    let inicio = Instant::now();
    let (id, _) = b.lanzar(json!({ "modo": "ignora_term" }));
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_codigo(&r, "no_evaluable", "tiempo_agotado");
    eprintln!(
        "measured: tiempo_agotado with SIGTERM ignored {:?}",
        inicio.elapsed()
    );
    assert!(
        inicio.elapsed() >= Duration::from_millis(1900),
        "it finished in {:?}: it did not wait cap (1 s) + grace period (1 s)",
        inicio.elapsed()
    );
    assert!(esperar_muerte(trabajador, Duration::from_secs(5)));
}

/// Los puntos de montaje de este espacio de montaje que quedan bajo `dir` (de `/proc/self/mountinfo`).
fn montajes_bajo(dir: &std::path::Path) -> Vec<std::path::PathBuf> {
    let dir = std::fs::canonicalize(dir).unwrap_or_else(|_| dir.to_path_buf());
    std::fs::read_to_string("/proc/self/mountinfo")
        .unwrap()
        .lines()
        .filter_map(|l| l.split(' ').nth(4))
        .map(|p| std::path::PathBuf::from(p.replace("\\040", " ")))
        .filter(|p| p.starts_with(&dir))
        .collect()
}

/// Si una prueba falla a medias, que no quede ningún montaje vivo bajo su carpeta.
struct SinMontajes(std::path::PathBuf);

impl Drop for SinMontajes {
    fn drop(&mut self) {
        for m in montajes_bajo(&self.0) {
            let _ = std::process::Command::new("fusermount3")
                .args(["-u", "-z"])
                .arg(&m)
                .status();
        }
    }
}

fn ruta_en_el_path(programa: &str) -> std::path::PathBuf {
    let path = std::env::var("PATH").unwrap_or_default();
    path.split(':')
        .map(|d| std::path::Path::new(d).join(programa))
        .find(|p| p.is_file())
        .unwrap_or_else(|| panic!("there is no {programa} in the PATH"))
}

/// D-036 (2): el trabajador deja un montaje FUSE muerto en `salida/` (como el AppImage de Bambu Studio); al cerrar
/// el trabajo, el núcleo lo desmonta y la carpeta se puede recorrer y borrar. FUSE de verdad, sin privilegios.
#[test]
fn un_montaje_fuse_que_deja_el_trabajador_se_desmonta_al_cerrar_el_trabajo() {
    let b = Banco::nuevo("fuse");
    let _limpia = SinMontajes(b.dir.clone());
    let (id, _) = b.lanzar(json!({ "modo": "monta_fuse" }));
    let punto = esperar_fichero(
        &b.carpeta_trabajo(&id).join("salida/montado"),
        Duration::from_secs(10),
    );
    assert_eq!(
        montajes_bajo(&b.carpeta_trabajo(&id)),
        vec![std::path::PathBuf::from(punto.trim())],
        "the worker did not get to mount"
    );
    let s = b.talos(&["cancelar", &id]);
    assert_codigo(&s, "no_evaluable", "cancelado");
    esperar_cierre(&b, &id);
    assert_eq!(
        montajes_bajo(&b.carpeta_trabajo(&id)),
        Vec::<std::path::PathBuf>::new(),
        "something of the job is still mounted: {}",
        b.registro(&id)
    );
    std::fs::read_dir(punto.trim()).expect("the folder of the mount cannot be walked");
    assert!(
        !b.registro(&id).contains("still mounted"),
        "{}",
        b.registro(&id)
    );
}

/// D-036 (2): sin `fusermount` con el que desmontar, el cierre no falla y `registro.log` dice la ruta y la orden.
#[test]
fn sin_fusermount_el_cierre_no_falla_y_el_registro_dice_como_desmontar() {
    let mut b = Banco::nuevo("fuse_sin");
    let _limpia = SinMontajes(b.dir.clone());
    let bin = b.dir.join("bin");
    std::fs::create_dir_all(&bin).unwrap();
    for p in ["python3", "systemd-run"] {
        std::os::unix::fs::symlink(ruta_en_el_path(p), bin.join(p)).unwrap();
    }
    b.env_extra
        .push(("PATH".into(), bin.to_string_lossy().into_owned()));
    let fusermount = ruta_en_el_path("fusermount3");
    let (id, _) = b.lanzar(json!({ "modo": "monta_fuse", "fusermount": fusermount }));
    let punto = esperar_fichero(
        &b.carpeta_trabajo(&id).join("salida/montado"),
        Duration::from_secs(10),
    );
    let s = b.talos(&["cancelar", &id]);
    assert_codigo(&s, "no_evaluable", "cancelado");
    esperar_cierre(&b, &id);
    let registro = b.registro(&id);
    assert!(
        registro.contains(&format!("still mounted: {}", punto.trim()))
            && registro.contains(&format!("fusermount3 -u -z '{}'", punto.trim())),
        "{registro}"
    );
}

/// D-036 en el cierre sin supervisor: con el supervisor colgado, `estado` también avisa con SIGTERM antes de matar.
#[test]
fn el_cierre_sin_supervisor_tambien_para_en_dos_tiempos() {
    let mut b = Banco::nuevo("colgado_term");
    b.env_extra.push(("TALOS_LATIDO_MAX_S".into(), "2".into()));
    b.env_extra.push(("TALOS_GRACIA_S".into(), "30".into()));
    let marca = b.dir.join("limpio.txt");
    let (id, _) = b.lanzar(json!({ "modo": "atrapa_term", "marca": marca }));
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let supervisor = b.estado_interno(&id)["pid_supervisor"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGSTOP);
    let inicio = Instant::now();
    let r = b.esperar_recibo(&id, Duration::from_secs(20));
    assert_codigo(&r, "no_evaluable", "caida");
    assert!(
        marca.exists(),
        "without a supervisor, SIGTERM did not reach the worker"
    );
    eprintln!("measured: hung with SIGTERM caught {:?}", inicio.elapsed());
    // Medido 29-11: ~2,0 s con TALOS_LATIDO_MAX_S=2.
    let tope = umbral(Duration::from_secs(10));
    assert!(inicio.elapsed() < tope, "it took {:?}", inicio.elapsed());
    assert!(esperar_muerte(supervisor, Duration::from_secs(5)));
    assert!(esperar_muerte(trabajador, Duration::from_secs(5)));
}

#[test]
fn peticion_truncada_o_con_bytes_basura_da_error_controlado_sin_trabajo() {
    let b = Banco::nuevo("peticion_mala");
    let buena = json!({ "formato": "talos-peticion/1", "orden": "operacion_falsa" }).to_string();
    let casos: Vec<Vec<u8>> = vec![
        buena.as_bytes()[..buena.len() / 2].to_vec(),
        vec![0x00, 0x7f, 0x80, 0xff, b'{'],
        b"".to_vec(),
        br#"{"formato":"talos-peticion/1","orden":"operacion_falsa","sobra":true}"#.to_vec(),
    ];
    for bytes in casos {
        let p = b.peticion_bytes(&bytes);
        let s = b.talos(&["lanzar", p.to_str().unwrap()]);
        assert_eq!(s.codigo, 3, "{}", s.json);
        assert_eq!(s.json["estado"], "error");
        assert_eq!(s.json["codigo"], "peticion_invalida", "{}", s.json);
        assert!(!s.json["mensaje"].as_str().unwrap().is_empty());
    }
    let s = b.talos(&["lanzar", "/no/existe.json"]);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("peticion_invalida"))
    );
    assert!(
        !b.estado.join("trabajos").exists()
            || std::fs::read_dir(b.estado.join("trabajos"))
                .unwrap()
                .count()
                == 0
    );
}

#[test]
fn fichero_de_ejecutores_invalido_da_error_controlado_sin_trabajo() {
    let b = Banco::nuevo("ejecutores_malos");
    let p = b.peticion(json!({ "modo": "tarda" }));
    let bueno = serde_json::to_string(&ejecutores(1, 100, 10)).unwrap();
    let mut malos: Vec<Vec<u8>> = vec![
        bueno.as_bytes()[..bueno.len() - 3].to_vec(),
        vec![0xff, 0xfe, 0x00],
        bueno.replace("\"turnos\":1", "\"turnos\":0").into_bytes(),
        bueno
            .replace("\"memoria_max_mb\":100", "\"memoria_max_mb\":0")
            .into_bytes(),
        bueno
            .replace("talos-ejecutores/1", "talos-ejecutores/9")
            .into_bytes(),
    ];
    malos.push(
        bueno
            .replace("\"tiempo_max_s\":10", "\"tiempo_max_s\":10,\"extra\":1")
            .into_bytes(),
    );
    for malo in malos {
        std::fs::write(&b.ejecutores, &malo).unwrap();
        let s = b.talos(&["lanzar", p.to_str().unwrap()]);
        assert_eq!(s.codigo, 3, "{}", s.json);
        assert_eq!(s.json["codigo"], "ejecutores_invalidos", "{}", s.json);
    }
    std::fs::remove_file(&b.ejecutores).unwrap();
    let s = b.talos(&["lanzar", p.to_str().unwrap()]);
    assert_eq!(s.json["codigo"], "ejecutores_invalidos");
    let s = b
        .orden(&["lanzar", p.to_str().unwrap()])
        .env_remove("TALOS_EJECUTORES")
        .output()
        .unwrap();
    let v: Value = serde_json::from_slice(&s.stdout).unwrap();
    assert_eq!(
        (s.status.code(), v["codigo"].as_str()),
        (Some(3), Some("ejecutores_invalidos"))
    );
    assert!(
        !b.estado.join("trabajos").exists()
            || std::fs::read_dir(b.estado.join("trabajos"))
                .unwrap()
                .count()
                == 0
    );
}

#[test]
fn estado_y_cancelar_con_id_raro_o_desconocido_o_espera_de_mas_dan_error_controlado() {
    let b = Banco::nuevo("ids");
    for args in [
        vec!["estado", "../../etc"],
        vec!["estado", "ABC"],
        vec!["cancelar", "../x"],
        vec!["estado", &"a".repeat(64)],
        vec!["cancelar", &"b".repeat(64)],
        vec!["estado", &"a".repeat(64), "--esperar", "31"],
        vec!["estado", &"a".repeat(64), "--esperar", "-1"],
        vec!["estado", &"a".repeat(64), "--esperar", "nada"],
        vec!["estado"],
        vec!["inventada"],
        vec![],
    ] {
        let s = b.talos(&args);
        assert_eq!(s.codigo, 3, "{args:?}: {}", s.json);
        assert_eq!(s.json["estado"], "error", "{args:?}");
        assert!(s.json["codigo"].is_string());
    }
}

#[test]
fn ficheros_del_trabajo_danados_dan_error_controlado_sin_panico() {
    let b = Banco::nuevo("danados");
    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 0.1 }));
    b.esperar_recibo(&id, ESPERA_LARGA);
    // Hasta que sale, el supervisor todavía puede escribir estado.json y pisaría lo que se dañe aquí.
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    std::fs::write(carpeta.join("recibo.json"), b"{\"formato\": \"talos-rec").unwrap();
    let s = b.talos(&["estado", &id]);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("recibo_ilegible"))
    );
    std::fs::remove_file(carpeta.join("recibo.json")).unwrap();
    std::fs::write(carpeta.join("estado.json"), [0xffu8, 0x00, 0x80]).unwrap();
    // Sin supervisor y con peticion.json legible, el trabajo se cierra como `caida` (B1).
    let s = b.talos(&["estado", &id]);
    assert_codigo(&s, "no_evaluable", "caida");
    std::fs::remove_file(carpeta.join("recibo.json")).unwrap();
    std::fs::write(carpeta.join("estado.json"), [0xffu8, 0x00, 0x80]).unwrap();
    std::fs::remove_file(carpeta.join("peticion.json")).unwrap();
    let s = b.talos(&["estado", &id]);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("estado_ilegible"))
    );
    assert!(
        s.json["mensaje"]
            .as_str()
            .unwrap()
            .contains(&carpeta.display().to_string()),
        "it does not say which folder to delete: {}",
        s.json
    );
}

#[test]
fn estado_json_danado_sin_supervisor_para_el_ambito_del_trabajo_y_se_puede_reintentar() {
    let b = Banco::nuevo("estado_danado");
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 30.0 }));
    let s = b.talos(&["lanzar", p.to_str().unwrap()]);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    let e = b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    let supervisor = e["pid_supervisor"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGKILL);
    assert!(esperar_muerte(supervisor, Duration::from_secs(5)));
    std::fs::write(b.carpeta_trabajo(&id).join("estado.json"), b"{}").unwrap();
    // Un ámbito de este trabajo que estado.json ya no puede decir: lo dice `ambito`, que el supervisor escribe aparte.
    let mut resto = std::process::Command::new("systemd-run")
        .args(["--user", "--scope", "--quiet", "--collect"])
        .arg(format!(
            "--unit=talos-{}-1-{}",
            &id[..16],
            std::process::id()
        ))
        .args(["sleep", "300"])
        .stdin(Stdio::null())
        .spawn()
        .unwrap();
    let pid = resto.id() as i32;
    let inicio = Instant::now();
    while !std::fs::read_to_string(format!("/proc/{pid}/cgroup"))
        .unwrap_or_default()
        .contains(&format!("talos-{}", &id[..16]))
    {
        assert!(
            inicio.elapsed() < Duration::from_secs(5),
            "the scope was not opened"
        );
        std::thread::sleep(Duration::from_millis(20));
    }
    let grupo = format!(
        "/sys/fs/cgroup{}",
        std::fs::read_to_string(format!("/proc/{pid}/cgroup"))
            .unwrap()
            .trim()
            .trim_start_matches("0::")
    );
    std::fs::write(b.carpeta_trabajo(&id).join("ambito"), &grupo).unwrap();
    let s = b.talos(&["estado", &id]);
    assert_codigo(&s, "no_evaluable", "caida");
    let parado = esperar_muerte(pid, Duration::from_secs(5));
    let _ = resto.kill();
    let _ = resto.wait();
    assert!(parado, "the scope of the job is still alive");
    assert_eq!(b.talos(&["estado", &id]).json, s.json);
    let otra = b.talos(&["lanzar", "--reintentar", p.to_str().unwrap()]);
    assert_eq!(otra.codigo, 0, "{}", otra.json);
    b.talos(&["cancelar", &id]);
}

#[test]
fn la_peticion_y_los_ejecutores_se_leen_con_tope_y_solo_de_ficheros_regulares() {
    let b = Banco::nuevo("lecturas_con_tope");
    let fifo = b.dir.join("peticion.fifo");
    let st = std::process::Command::new("mkfifo")
        .arg(&fifo)
        .status()
        .unwrap();
    assert!(st.success());
    for (args, codigo) in [
        (vec!["lanzar", fifo.to_str().unwrap()], "peticion_invalida"),
        (vec!["lanzar", "/dev/zero"], "peticion_invalida"),
    ] {
        let s = b.talos_con_limite(&args, Duration::from_secs(5));
        assert_eq!(
            (s.codigo, s.json["codigo"].as_str()),
            (3, Some(codigo)),
            "{args:?}: {}",
            s.json
        );
    }
    let p = b.peticion(json!({ "modo": "tarda" }));
    for ejecutores in [fifo.to_str().unwrap(), "/dev/zero"] {
        let s = b.talos_con_limite(
            &["lanzar", p.to_str().unwrap(), "--ejecutores", ejecutores],
            Duration::from_secs(5),
        );
        assert_eq!(
            s.json["codigo"], "ejecutores_invalidos",
            "{ejecutores}: {}",
            s.json
        );
    }
    // Por la entrada estándar, más de 8 MiB no se aceptan.
    let mut hijo = b
        .orden(&["lanzar", "-"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut entrada = hijo.stdin.take().unwrap();
    let escritor = std::thread::spawn(move || {
        use std::io::Write;
        let trozo = vec![b' '; 1 << 20];
        for _ in 0..16 {
            if entrada.write_all(&trozo).is_err() {
                break;
            }
        }
    });
    let out = hijo.wait_with_output().unwrap();
    let _ = escritor.join();
    let v: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(v["codigo"], "peticion_invalida", "{v}");
    assert!(v["mensaje"].as_str().unwrap().contains("is over"), "{v}");
}

/// Un `systemd-run` falso delante en PATH: con `guion` como cuerpo.
fn con_systemd_run_falso(b: &mut Banco, guion: &str) {
    let dir = b.dir.join("bin-falso");
    std::fs::create_dir_all(&dir).unwrap();
    let ruta = dir.join("systemd-run");
    escribir_ejecutable(&ruta, &format!("#!/bin/sh\n{guion}\n"));
    let path = format!(
        "{}:{}",
        dir.display(),
        std::env::var("PATH").unwrap_or_default()
    );
    b.env_extra.push(("PATH".into(), path));
}

#[test]
fn si_systemd_run_falla_el_trabajo_se_rechaza_con_tope_no_disponible() {
    let mut b = Banco::nuevo("systemd_run_falla");
    con_systemd_run_falso(&mut b, "echo 'Failed to connect to bus' >&2; exit 1");
    let (id, s) = b.lanzar(json!({ "modo": "tarda", "segundos": 0.1 }));
    validar_recibo(&s.json);
    assert_codigo(&s, "rechazado", "tope_no_disponible");
    assert!(
        b.registro(&id).contains("Failed to connect to bus"),
        "without the detail in the log"
    );
}

#[test]
fn si_systemd_run_se_cuelga_lanzar_no_deja_el_trabajo_lanzando_para_siempre() {
    let mut b = Banco::nuevo("systemd_run_colgado");
    let pid_falso = b.dir.join("falso.pid");
    con_systemd_run_falso(
        &mut b,
        &format!("echo $$ > '{}'; exec sleep 600", pid_falso.display()),
    );
    let inicio = Instant::now();
    let (_, s) = b.lanzar(json!({ "modo": "tarda", "segundos": 0.1 }));
    eprintln!(
        "measured: lanzar with systemd-run hung {:?}",
        inicio.elapsed()
    );
    validar_recibo(&s.json);
    assert_codigo(&s, "rechazado", "tope_no_disponible");
    // Espera de arranque: 10 s.
    let tope = umbral(Duration::from_secs(12));
    assert!(
        inicio.elapsed() < tope,
        "it took {:?} (threshold {tope:?})",
        inicio.elapsed()
    );
    let pid: i32 = std::fs::read_to_string(&pid_falso)
        .unwrap()
        .trim()
        .parse()
        .unwrap();
    assert!(
        esperar_muerte(pid, Duration::from_secs(5)),
        "the hung systemd-run is still alive"
    );
}

#[test]
fn un_recibo_json_que_no_publico_el_nucleo_no_vale_ni_aunque_llegue_primero() {
    let b = Banco::nuevo("forja");
    // El trabajador escribe el recibo final él mismo (un fallo de rutas basta) y sale con 1.
    let (id, _) = b.lanzar(json!({ "modo": "forja", "rc": 1 }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_codigo(&r, "no_evaluable", "caida");
    assert_ne!(r.json["contexto"]["generado"], "1999-01-01T00:00:00+00:00");
    assert!(
        b.registro(&id).contains("that the core did not publish"),
        "{}",
        b.registro(&id)
    );
    let en_disco: Value =
        serde_json::from_slice(&std::fs::read(b.carpeta_trabajo(&id).join("recibo.json")).unwrap())
            .unwrap();
    assert_eq!(en_disco, r.json);

    // Variante: recibo.json como enlace al recibo de otro trabajo.
    let (otro, _) = b.lanzar(json!({ "modo": "falla" }));
    b.esperar_recibo(&otro, ESPERA_LARGA);
    let enlace = b.carpeta_trabajo(&otro).join("recibo.json");
    let (id, _) = b.lanzar(json!({ "modo": "forja", "rc": 0, "enlace": enlace }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.json["id_trabajo"], id.as_str());
    assert_codigo(&r, "no_evaluable", "caida");
}

#[test]
fn un_recibo_publicado_que_alguien_cambia_despues_no_se_sirve() {
    let b = Banco::nuevo("cambiado");
    let (id, _) = b.lanzar(json!({ "modo": "falla" }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.codigo, 1);
    esperar_cierre(&b, &id);
    // Sigue cumpliendo el esquema, pero no es lo que publicó el núcleo.
    let mut cambiado = r.json.clone();
    cambiado["veredicto"] = json!("pasa");
    cambiado["codigo"] = json!("hecho");
    validar_recibo(&cambiado);
    let ruta = b.carpeta_trabajo(&id).join("recibo.json");
    std::fs::write(&ruta, serde_json::to_vec_pretty(&cambiado).unwrap()).unwrap();
    let s = b.talos(&["estado", &id]);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("recibo_ilegible")),
        "{}",
        s.json
    );
    // Un enlace en su lugar tampoco.
    std::fs::remove_file(&ruta).unwrap();
    std::os::unix::fs::symlink("/dev/zero", &ruta).unwrap();
    let s = b.talos_con_limite(&["estado", &id], Duration::from_secs(5));
    assert_eq!(s.json["codigo"], "recibo_ilegible", "{}", s.json);
}

#[test]
fn un_recibo_del_trabajador_que_es_enlace_fifo_o_demasiado_grande_da_recibo_invalido_sin_colgarse()
{
    let b = Banco::nuevo("recibo_raro");
    for parametros in [
        json!({ "modo": "enlace_recibo", "destino": "/dev/zero" }),
        json!({ "modo": "fifo_recibo" }),
        json!({ "modo": "recibo_grande", "mb": 2 }),
    ] {
        let (id, _) = b.lanzar(parametros.clone());
        let r = b.esperar_recibo(&id, Duration::from_secs(20));
        assert_codigo(&r, "no_evaluable", "recibo_invalido");
        // `estado` nunca vuelca más que un recibo pequeño.
        assert!(
            r.json.to_string().len() < 64 * 1024,
            "{parametros}: receipt of {} bytes",
            r.json.to_string().len()
        );
    }
}

#[test]
fn un_progreso_que_es_un_fifo_no_cuelga_al_supervisor_y_el_tiempo_maximo_y_cancelar_siguen_valiendo(
) {
    let b = Banco::con("fifo_progreso", ejecutores(2, 200, 2));
    let inicio = Instant::now();
    let (id, _) = b.lanzar(json!({ "modo": "fifo_progreso", "segundos": 300 }));
    let r = b.esperar_recibo(&id, Duration::from_secs(20));
    assert_codigo(&r, "no_evaluable", "tiempo_agotado");
    eprintln!(
        "measured: tiempo_agotado with the progress in a FIFO {:?}",
        inicio.elapsed()
    );
    let tope = umbral(Duration::from_secs(6));
    assert!(
        inicio.elapsed() < tope,
        "it took {:?} (threshold {tope:?})",
        inicio.elapsed()
    );

    let b = Banco::con("fifo_cancelar", ejecutores(2, 200, 60));
    let (id, _) = b.lanzar(json!({ "modo": "fifo_progreso", "segundos": 300 }));
    b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    std::thread::sleep(Duration::from_millis(300));
    let c = b.talos(&["cancelar", &id]);
    assert_codigo(&c, "no_evaluable", "cancelado");
    eprintln!(
        "measured: cancelar with the progress in a FIFO {:?}",
        c.duracion
    );
    let tope = umbral(Duration::from_secs(2));
    assert!(
        c.duracion < tope,
        "cancelar took {:?} (threshold {tope:?})",
        c.duracion
    );
}

#[test]
fn la_ultima_linea_de_progreso_llega_aunque_el_trabajador_escriba_megas() {
    let b = Banco::nuevo("progreso_largo");
    let (id, _) = b.lanzar(json!({ "modo": "progreso_largo", "mb": 8 }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa", "{}", r.json);
    let progreso = std::fs::read_to_string(b.carpeta_trabajo(&id).join("progreso.jsonl")).unwrap();
    let ultima: Value = serde_json::from_str(progreso.lines().last().unwrap()).unwrap();
    assert_eq!(ultima["texto"], "ULTIMA", "{ultima}");
    assert!(
        progreso.len() < 4 << 20,
        "progreso.jsonl of {} bytes",
        progreso.len()
    );
}

#[test]
fn registro_log_tiene_tope_y_guarda_el_principio_el_final_y_cuanto_se_corto() {
    let mut e = ejecutores(2, 200, 60);
    e["registro_max_mb"] = json!(1);
    let b = Banco::con("registro_tope", e);
    let (id, _) = b.lanzar(json!({ "modo": "stdout", "mb": 3 }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa", "{}", r.json);
    let bytes = std::fs::read(b.carpeta_trabajo(&id).join("registro.log")).unwrap();
    assert!(
        bytes.len() < (1 << 20) + 16 * 1024,
        "registro.log of {} bytes",
        bytes.len()
    );
    let texto = String::from_utf8_lossy(&bytes);
    assert!(texto.contains("PRINCIPIO"), "the beginning is missing");
    assert!(texto.contains("FINAL"), "the end is missing");
    assert!(
        texto.contains("bytes of the worker's output"),
        "it does not say how much was cut"
    );
    assert!(
        !b.carpeta_trabajo(&id).join("registro.cola").exists(),
        "the file of the tail was left"
    );
}

#[test]
fn si_muere_el_supervisor_mueren_el_trabajador_y_sus_nietos_sin_que_nadie_pregunte() {
    let b = Banco::con("huerfano", ejecutores(1, 200, 60));
    let (id, _) = b.lanzar(json!({ "modo": "nieto", "segundos": 30 }));
    let salida = b.carpeta_trabajo(&id).join("salida");
    let nieto: i32 = esperar_fichero(&salida.join("nieto.pid"), Duration::from_secs(10))
        .trim()
        .parse()
        .unwrap();
    let e = b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    let trabajador = e["pid_trabajador"].as_i64().unwrap() as i32;
    matar(e["pid_supervisor"].as_i64().unwrap() as i32, libc::SIGKILL);
    assert!(
        esperar_muerte(trabajador, Duration::from_secs(3)),
        "the worker is still alive without a supervisor"
    );
    assert!(
        esperar_muerte(nieto, Duration::from_secs(3)),
        "the grandchild is still alive without a supervisor"
    );
    // El turno queda libre: otro trabajo corre y acaba.
    let (otro, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 0.2 }));
    assert_eq!(
        b.esperar_recibo(&otro, ESPERA_LARGA).json["veredicto"],
        "pasa"
    );
    assert_eq!(b.esperar_recibo(&id, ESPERA_LARGA).json["codigo"], "caida");
}

#[test]
fn estado_no_mata_un_grupo_de_control_ajeno_aunque_lo_diga_estado_json() {
    let b = Banco::nuevo("victima");
    let mut victima = std::process::Command::new("systemd-run")
        .args(["--user", "--scope", "--quiet", "--collect"])
        .arg(format!(
            "--unit=prueba-victima-{}-{}",
            std::process::id(),
            b.dir.file_name().unwrap().to_string_lossy()
        ))
        .args(["sleep", "300"])
        .stdin(Stdio::null())
        .spawn()
        .unwrap();
    let pid = victima.id() as i32;
    let mut ruta = String::new();
    for _ in 0..100 {
        ruta = std::fs::read_to_string(format!("/proc/{pid}/cgroup")).unwrap_or_default();
        if ruta.contains("prueba-victima") {
            break;
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    let grupo = format!("/sys/fs/cgroup{}", ruta.trim().trim_start_matches("0::"));
    assert!(grupo.ends_with(".scope"), "{grupo}");

    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 30.0 }));
    let e = b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    let supervisor = e["pid_supervisor"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGKILL);
    assert!(esperar_muerte(supervisor, Duration::from_secs(5)));
    let mut e = b.estado_interno(&id);
    e["grupo"] = json!(grupo);
    std::fs::write(
        b.carpeta_trabajo(&id).join("estado.json"),
        serde_json::to_vec(&e).unwrap(),
    )
    .unwrap();
    let s = b.talos(&["estado", &id]);
    assert_codigo(&s, "no_evaluable", "caida");
    std::thread::sleep(Duration::from_millis(200));
    let viva = !muerto(pid);
    let _ = victima.kill();
    let _ = victima.wait();
    assert!(viva, "estado killed somebody else's scope {grupo}");
    assert!(b.registro(&id).contains("ignored"), "{}", b.registro(&id));
}

#[test]
fn todo_umbral_pedido_tiene_que_volver_en_el_recibo_con_el_mismo_valor() {
    let b = Banco::nuevo("umbrales");
    for quitar in [false, true] {
        let p = b.peticion_texto(
            &json!({
                "formato": "talos-peticion/1", "orden": "operacion_falsa",
                "umbrales": { "hueco_min": { "valor": 0.4, "unidad": "mm", "origen": "regla_de_ale" } },
                "parametros": { "modo": "umbral_cambiado", "quitar": quitar }
            })
            .to_string(),
        );
        let s = b.talos(&["lanzar", p.to_str().unwrap()]);
        let r = b.esperar_recibo(s.json["id_trabajo"].as_str().unwrap(), ESPERA_LARGA);
        assert_codigo(&r, "no_evaluable", "recibo_invalido");
        assert_eq!(r.json["umbrales"]["hueco_min"]["valor"], 0.4, "{}", r.json);
    }
    // Un umbral con el prefijo del núcleo no se puede pedir: se pisaría con el tope aplicado.
    let p = b.peticion_texto(
        &json!({
            "formato": "talos-peticion/1", "orden": "operacion_falsa",
            "umbrales": { "nucleo_memoria_max": { "valor": 1, "origen": "regla_de_ale" } },
            "parametros": { "modo": "tarda" }
        })
        .to_string(),
    );
    let s = b.talos(&["lanzar", p.to_str().unwrap()]);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("peticion_invalida")),
        "{}",
        s.json
    );
}

#[test]
fn el_trabajador_recibe_un_entorno_minimo_mas_la_lista_blanca_y_ningun_secreto() {
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["entorno"] = json!(["TALOS_PRUEBA_PERMITIDA"]);
    let mut b = Banco::con("entorno", e);
    for (k, v) in [
        ("SECRETO_DE_PRUEBA", "tok_123"),
        ("GITHUB_TOKEN", "ghp_falso"),
        ("DBUS_SESSION_BUS_ADDRESS", "unix:path=/no/existe"),
        ("TALOS_PRUEBA_PERMITIDA", "si"),
        ("LC_TIME", "C"),
    ] {
        b.env_extra.push((k.into(), v.into()));
    }
    let r = recibo_de(&b, json!({ "modo": "entorno" }));
    let vistas: Vec<String> = r.json["datos"]["entorno"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap().to_string())
        .collect();
    for prohibida in [
        "SECRETO_DE_PRUEBA",
        "GITHUB_TOKEN",
        "DBUS_SESSION_BUS_ADDRESS",
        "XDG_RUNTIME_DIR",
        "TALOS_EJECUTORES",
        "TALOS_ESTADO",
    ] {
        assert!(
            !vistas.iter().any(|v| v == prohibida),
            "{prohibida} reached the worker: {vistas:?}"
        );
    }
    for necesaria in [
        "PATH",
        "HOME",
        "TALOS_PRUEBA_PERMITIDA",
        "LC_TIME",
        "TMPDIR",
    ] {
        assert!(
            vistas.iter().any(|v| v == necesaria),
            "{necesaria} is missing: {vistas:?}"
        );
    }
    for v in &vistas {
        assert!(
            [
                "PATH",
                "HOME",
                "LANG",
                "TZ",
                "TMPDIR",
                "TALOS_PRUEBA_PERMITIDA"
            ]
            .contains(&v.as_str())
                || v.starts_with("LC_"),
            "variable that should not be there: {v} ({vistas:?})"
        );
    }
}

#[test]
fn el_trabajador_escribe_sus_temporales_en_el_trabajo_y_se_borran_al_cerrarlo() {
    let mut b = Banco::nuevo("tmpdir");
    let tmp_de_quien_lanza = b.dir.join("tmp-de-quien-lanza");
    std::fs::create_dir(&tmp_de_quien_lanza).unwrap();
    b.env_extra
        .push(("TMPDIR".into(), tmp_de_quien_lanza.display().to_string()));
    let (id, _) = b.lanzar(json!({ "modo": "tmpdir", "mb": 20 }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa", "{}", r.json);
    let tmp = b.carpeta_trabajo(&id).join("tmp");
    assert_eq!(
        r.json["datos"]["tmpdir"]
            .as_str()
            .map(std::path::PathBuf::from),
        Some(tmp.clone()),
        "{}",
        r.json
    );
    esperar_cierre(&b, &id);
    assert!(
        !tmp.exists(),
        "tmp/ of the job is still there after closing it"
    );
    assert_eq!(
        std::fs::read_dir(&tmp_de_quien_lanza).unwrap().count(),
        0,
        "the worker wrote in the TMPDIR of whoever launches"
    );
}

/// Los ficheros de la carpeta de un trabajo (nombre → bytes), `registro.log` incluido.
fn ficheros_del_trabajo(b: &Banco, id: &str) -> std::collections::BTreeMap<String, Vec<u8>> {
    std::fs::read_dir(b.carpeta_trabajo(id))
        .unwrap()
        .flatten()
        .filter(|f| f.file_type().unwrap().is_file())
        .map(|f| f.file_name().to_string_lossy().into_owned())
        .map(|n| {
            let bytes = std::fs::read(b.carpeta_trabajo(id).join(&n)).unwrap();
            (n, bytes)
        })
        .collect()
}

/// A3 de `docs/revisiones/2026-11-29-orden-y-mcp.md` (D-031): un `estado.json` de otra versión (otro formato de la
/// familia, o el de este binario con un campo que no conoce) da `estado_de_otra_version` y no se toca nada por ningún
/// camino que lo lea; uno dañado con `recibo.json` da `estado_ilegible` sin apartar ni publicar; sin `recibo.json`, se
/// sigue cerrando como `caida`. Con el código de antes, la sonda s17 apartaba el recibo «pasa» y publicaba `caida`.
#[test]
fn un_estado_de_otra_version_o_danado_con_recibo_no_aparta_ni_sustituye_el_recibo_publicado() {
    let b = Banco::nuevo("otra_version");
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 0.1 }));
    let s = b.talos(&["lanzar", p.to_str().unwrap()]);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    let recibo = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(recibo.json["veredicto"], "pasa");
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    let original = std::fs::read(carpeta.join("estado.json")).unwrap();
    let valor: Value = serde_json::from_slice(&original).unwrap();
    assert_eq!(valor["formato"], "talos-estado-interno/2");
    let con = |f: &dyn Fn(&mut Value)| {
        let mut v = valor.clone();
        f(&mut v);
        serde_json::to_vec_pretty(&v).unwrap()
    };
    let otras: Vec<(&str, Vec<u8>)> = vec![
        (
            "campo desconocido",
            con(&|v| v["campo_de_una_version_nueva"] = json!(1)),
        ),
        (
            "formato /3",
            con(&|v| v["formato"] = json!("talos-estado-interno/3")),
        ),
        (
            "formato /1",
            con(&|v| v["formato"] = json!("talos-estado-interno/1")),
        ),
        // R5: un campo nuevo dentro de un objeto anidado, con el formato de este binario.
        (
            "unknown field in ejecutor",
            con(&|v| v["ejecutor"]["campo_nuevo"] = json!(1)),
        ),
        (
            "unknown field in cierre_pendiente",
            con(&|v| {
                v["cierre_pendiente"] =
                    json!({ "codigo": null, "mensaje": "", "segundos": 0.0, "campo_nuevo": 1 })
            }),
        ),
    ];
    for (que, bytes) in otras {
        std::fs::write(carpeta.join("estado.json"), &bytes).unwrap();
        let antes = ficheros_del_trabajo(&b, &id);
        for args in [
            vec!["estado", id.as_str()],
            vec!["estado", id.as_str(), "--esperar", "1"],
            vec!["cancelar", id.as_str()],
            vec!["lanzar", p.to_str().unwrap()],
            vec!["lanzar", "--reintentar", p.to_str().unwrap()],
        ] {
            // D-040: un formato ANTERIOR con reintentar sí tiene salida (se aparta y se relanza): lo prueba
            // `reintentar.rs`. Aquí solo lo que no la tiene.
            if que == "formato /1" && args.contains(&"--reintentar") {
                continue;
            }
            let s = b.talos(&args);
            assert_eq!(
                (s.codigo, s.json["codigo"].as_str()),
                (3, Some("estado_de_otra_version")),
                "{que} {args:?}: {}",
                s.json
            );
            eprintln!("measured: {que} {args:?} {:?}", s.duracion);
            let tope = umbral(Duration::from_secs(5));
            assert!(
                s.duracion < tope,
                "{que} {args:?} waited {:?} (threshold {tope:?})",
                s.duracion
            );
        }
        assert_eq!(
            ficheros_del_trabajo(&b, &id),
            antes,
            "{que}: something in the job's folder was touched"
        );
        assert!(!carpeta.join("intentos").exists(), "{que}: it was retried");
    }
    // Dañado de verdad, con recibo: ni se sirve ni se sustituye; `cancelar` tampoco deja su marca (R12).
    std::fs::write(carpeta.join("estado.json"), &original[..original.len() / 2]).unwrap();
    let antes = ficheros_del_trabajo(&b, &id);
    for args in [
        vec!["estado", id.as_str()],
        vec!["cancelar", id.as_str()],
        vec!["lanzar", "--reintentar", p.to_str().unwrap()],
    ] {
        let s = b.talos(&args);
        assert_eq!(
            (s.codigo, s.json["codigo"].as_str()),
            (3, Some("estado_ilegible")),
            "{args:?}: {}",
            s.json
        );
        let m = s.json["mensaje"].as_str().unwrap();
        assert!(
            m.contains("recibo.json") && m.contains(&carpeta.display().to_string()),
            "{m}"
        );
    }
    assert_eq!(
        ficheros_del_trabajo(&b, &id),
        antes,
        "something was touched"
    );
    assert_eq!(
        std::fs::read(carpeta.join("recibo.json")).unwrap(),
        antes["recibo.json"]
    );
    // Dañado y sin recibo: como hasta ahora, `caida` (y se puede reintentar).
    std::fs::remove_file(carpeta.join("recibo.json")).unwrap();
    let s = b.talos(&["estado", &id]);
    assert_codigo(&s, "no_evaluable", "caida");
    assert!(std::fs::read_dir(&carpeta)
        .unwrap()
        .flatten()
        .all(|f| !f.file_name().to_string_lossy().starts_with("recibo.ajeno")));
}

/// S6: un `estado.json` cuyo `formato` no es de la familia `talos-estado-interno/` es un estado dañado, no uno bueno:
/// con `recibo.json` presente, `estado_ilegible` sin servirlo ni tocar nada (D-031). Antes se servía el recibo.
#[test]
fn un_estado_de_otra_familia_de_formato_es_un_estado_danado() {
    let b = Banco::nuevo("otra_familia");
    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 0.1 }));
    assert_eq!(
        b.esperar_recibo(&id, ESPERA_LARGA).json["veredicto"],
        "pasa"
    );
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    let mut v = b.estado_interno(&id);
    for formato in [json!("otra-cosa/2"), json!(2), Value::Null] {
        v["formato"] = formato.clone();
        std::fs::write(carpeta.join("estado.json"), serde_json::to_vec(&v).unwrap()).unwrap();
        let antes = ficheros_del_trabajo(&b, &id);
        let s = b.talos(&["estado", &id]);
        assert_eq!(
            (s.codigo, s.json["codigo"].as_str()),
            (3, Some("estado_ilegible")),
            "{formato}: {}",
            s.json
        );
        assert_eq!(
            ficheros_del_trabajo(&b, &id),
            antes,
            "{formato}: something was touched"
        );
    }
}

/// H1 / D-041: un trabajador que al recibir SIGTERM vuelca un recibo `pasa` y sale con 0 tras un `cancelar` cierra
/// `cancelado` (del núcleo, reintentable). Su recibo se queda en `salida/` sin publicar, y `reintentar` lo vuelve a
/// ejecutar. Antes se publicaba `pasa` y `reintentar` daba `reintentar_no_permitido`.
#[test]
fn cancelar_a_uno_que_escribe_su_recibo_al_recibir_sigterm_cierra_cancelado_y_se_puede_reintentar()
{
    let b = Banco::nuevo("h1_cancelar");
    let p = b.peticion(json!({ "modo": "recibo_en_term" }));
    let s = b.talos(&["lanzar", p.to_str().unwrap()]);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    pid_en_salida(&b, &id, "trabajador.pid");
    let c = b.talos(&["cancelar", &id]);
    assert_codigo(&c, "no_evaluable", "cancelado");
    esperar_cierre(&b, &id);
    assert_eq!(b.talos(&["estado", &id]).json["codigo"], "cancelado");
    let salida = b.carpeta_trabajo(&id).join("salida/recibo.json");
    assert_eq!(
        leer_json(&salida)["veredicto"],
        "pasa",
        "the receipt the worker wrote in the grace period was deleted"
    );
    let r = b.talos(&["lanzar", "--reintentar", p.to_str().unwrap()]);
    assert_eq!(r.codigo, 0, "{}", r.json);
    assert_eq!(r.json["id_trabajo"], id.as_str());
    b.talos(&["cancelar", &id]);
}

/// H1 / D-041 con el tiempo agotado: lo mismo, `tiempo_agotado` aunque el trabajador vuelque su recibo y salga con 0.
#[test]
fn el_tiempo_agotado_no_publica_el_recibo_que_vuelca_el_trabajador_en_la_gracia() {
    let b = Banco::con("h1_tiempo", ejecutores(2, 200, 1));
    let p = b.peticion(json!({ "modo": "recibo_en_term" }));
    let s = b.talos(&["lanzar", p.to_str().unwrap()]);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_codigo(&r, "no_evaluable", "tiempo_agotado");
    assert!(b.carpeta_trabajo(&id).join("salida/recibo.json").exists());
    esperar_cierre(&b, &id);
    let r = b.talos(&["lanzar", "--reintentar", p.to_str().unwrap()]);
    // Aceptado: en curso (0) o, en un corredor lento, ya cerrado con su `tiempo_agotado` (2, D-022); no un error.
    assert!(
        (r.codigo == 0 && r.json["formato"] == "talos-estado/1")
            || (r.codigo == 2 && r.json["codigo"] == "tiempo_agotado"),
        "reintento no aceptado: {} {}",
        r.codigo,
        r.json
    );
    assert_codigo(
        &b.esperar_recibo(&id, ESPERA_LARGA),
        "no_evaluable",
        "tiempo_agotado",
    );
}

/// D-041, el caso contrario: un trabajo que acabó y publicó su recibo ANTES de que llegue `cancelar` sigue sirviéndolo.
#[test]
fn cancelar_un_trabajo_que_ya_publico_su_recibo_lo_devuelve_tal_cual() {
    let b = Banco::nuevo("h1_contrario");
    let (id, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 0.1 }));
    let r = b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa");
    let c = b.talos(&["cancelar", &id]);
    assert_eq!(c.json, r.json);
    assert_eq!(b.talos(&["estado", &id]).json, r.json);
    assert!(
        !b.carpeta_trabajo(&id).join("cancelar").exists(),
        "cancelar left its mark in a closed job"
    );
}

/// H6 / D-041: `TALOS_GRACIA_S` enorme no tumba las llamadas (antes, *panic* «overflow when adding duration to
/// instant», sin JSON): la gracia se queda en su tope de 8 s.
#[test]
fn una_gracia_enorme_en_el_entorno_se_queda_en_8_s_sin_caerse() {
    let mut b = Banco::nuevo("h6_gracia");
    b.env_extra
        .push(("TALOS_GRACIA_S".into(), u64::MAX.to_string()));
    let (id, _) = b.lanzar(json!({ "modo": "ignora_term" }));
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let s = b.talos(&["cancelar", &id]);
    eprintln!(
        "measured: cancelar with a huge TALOS_GRACIA_S {:?}",
        s.duracion
    );
    assert_codigo(&s, "no_evaluable", "cancelado");
    assert!(
        s.duracion >= Duration::from_millis(7_500),
        "it did not wait the capped grace period (8 s): {:?}",
        s.duracion
    );
    // D-025: `cancelar` no pasa de sus 10 s (plazo de contrato, sin `umbral`).
    assert!(
        s.duracion < Duration::from_millis(10_500),
        "{:?}",
        s.duracion
    );
    assert!(esperar_muerte(trabajador, Duration::from_secs(5)));
}

/// H2 / D-041: el plazo de `cancelar` se calcula una vez. Con el supervisor colgado (se ve a los 3 s) y un trabajador
/// que ignora SIGTERM, la gracia que empieza al verlo colgado no alarga la llamada más allá de sus 10 s, y lo que
/// devuelve es el recibo si el trabajo ya se cerró (antes: 22,8 s y «corriendo» con gracia 20; sonda s1).
#[test]
fn cancelar_con_el_supervisor_colgado_no_pasa_de_sus_10_s_y_devuelve_el_recibo() {
    let mut b = Banco::nuevo("h2_plazo");
    b.env_extra.push(("TALOS_GRACIA_S".into(), "8".into()));
    b.env_extra.push(("TALOS_LATIDO_MAX_S".into(), "3".into()));
    let (id, _) = b.lanzar(json!({ "modo": "ignora_term", "nieto": true }));
    let nieto = pid_en_salida(&b, &id, "nieto.pid");
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let supervisor = b.estado_interno(&id)["pid_supervisor"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGSTOP);
    let s = b.talos(&["cancelar", &id]);
    eprintln!(
        "measured: cancelar with the supervisor hung {:?}",
        s.duracion
    );
    assert!(
        s.duracion < Duration::from_millis(10_500),
        "cancelar went over its 10 s: {:?}",
        s.duracion
    );
    assert_codigo(&s, "no_evaluable", "cancelado");
    for pid in [trabajador, nieto, supervisor] {
        assert!(
            esperar_muerte(pid, Duration::from_secs(5)),
            "{pid} is still alive"
        );
    }
}

/// Un banco sin tope de memoria (sin `systemd-run` en el PATH y `permitir_sin_tope`), con `TALOS_GRACIA_S=2`.
fn banco_sin_tope(nombre: &str) -> Banco {
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["argv"][0] = json!(python_absoluto());
    e["permitir_sin_tope"] = json!(true);
    let mut b = Banco::con(nombre, e);
    b.env_extra.push(("PATH".into(), "/no/existe".into()));
    b.env_extra.push(("TALOS_GRACIA_S".into(), "2".into()));
    b
}

/// H3 / D-041: sin tope y con el supervisor parado, tras la gracia se mata el grupo de procesos entero aunque el
/// líder ya no viva: el hijo que ignora SIGTERM no sobrevive (sonda s3). Por `cancelar` y por `estado`.
#[test]
fn sin_tope_tras_la_gracia_se_mata_el_grupo_de_procesos_aunque_el_lider_haya_muerto() {
    for por_estado in [false, true] {
        let mut b = banco_sin_tope(if por_estado {
            "h3_estado"
        } else {
            "h3_cancelar"
        });
        b.env_extra.push(("TALOS_LATIDO_MAX_S".into(), "3".into()));
        let (id, _) = b.lanzar(json!({ "modo": "hijo_ignora" }));
        let hijo = pid_en_salida(&b, &id, "hijo.pid");
        pid_en_salida(&b, &id, "trabajador.pid");
        assert_eq!(b.estado_interno(&id)["sin_tope"], true);
        let supervisor = b.estado_interno(&id)["pid_supervisor"].as_i64().unwrap() as i32;
        matar(supervisor, libc::SIGSTOP);
        let r = if por_estado {
            b.esperar_recibo(&id, Duration::from_secs(20))
        } else {
            b.talos(&["cancelar", &id])
        };
        let vivo = !esperar_muerte(hijo, Duration::from_secs(3));
        let _ = unsafe { libc::kill(supervisor, libc::SIGKILL) };
        if vivo {
            let _ = unsafe { libc::kill(hijo, libc::SIGKILL) };
        }
        assert_codigo(
            &r,
            "no_evaluable",
            if por_estado { "caida" } else { "cancelado" },
        );
        assert!(
            !vivo,
            "por_estado={por_estado}: the child of the same group is still alive after the receipt"
        );
    }
}

/// H4 / D-041: si muere el supervisor, la guardia también para en dos tiempos: el trabajador recibe SIGTERM y tiene su
/// gracia para limpiar (antes moría en 10 ms sin la marca: sonda s5).
#[test]
fn si_muere_el_supervisor_la_guardia_avisa_con_sigterm_y_deja_la_gracia() {
    let mut b = Banco::nuevo("h4_guardia");
    b.env_extra.push(("TALOS_GRACIA_S".into(), "8".into()));
    let marca = b.dir.join("limpio.txt");
    let (id, _) = b.lanzar(json!({ "modo": "atrapa_term", "marca": marca }));
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let supervisor = b.estado_interno(&id)["pid_supervisor"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGKILL);
    assert!(esperar_muerte(trabajador, Duration::from_secs(5)));
    assert!(marca.exists(), "the worker died without receiving SIGTERM");
    assert_codigo(
        &b.esperar_recibo(&id, ESPERA_LARGA),
        "no_evaluable",
        "caida",
    );
}

/// H4 / D-041: y al que ignora SIGTERM (con su nieto de otra sesión) la guardia lo mata al acabar la gracia, sin que
/// nadie pregunte.
#[test]
fn si_muere_el_supervisor_la_guardia_mata_tras_la_gracia_al_que_ignora_sigterm() {
    let mut b = Banco::nuevo("h4_ignora");
    b.env_extra.push(("TALOS_GRACIA_S".into(), "1".into()));
    let (id, _) = b.lanzar(json!({ "modo": "ignora_term", "nieto": true }));
    let nieto = pid_en_salida(&b, &id, "nieto.pid");
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let supervisor = b.estado_interno(&id)["pid_supervisor"].as_i64().unwrap() as i32;
    let inicio = Instant::now();
    matar(supervisor, libc::SIGKILL);
    assert!(
        !esperar_muerte(trabajador, Duration::from_millis(500)),
        "it died before the grace period: not in two steps"
    );
    for pid in [trabajador, nieto] {
        assert!(
            esperar_muerte(pid, umbral(Duration::from_secs(3))),
            "{pid} is still alive after the grace period"
        );
    }
    eprintln!(
        "measured: the guard killed after the grace period in {:?}",
        inicio.elapsed()
    );
    assert_codigo(
        &b.esperar_recibo(&id, ESPERA_LARGA),
        "no_evaluable",
        "caida",
    );
}

/// Mutante M1 (revisión de la parada): el SIGTERM llega también a los procesos de un subgrupo de control que el
/// trabajador cree dentro del suyo (`trabajo/sub/`), no solo a los de `trabajo/`.
#[test]
fn el_sigterm_llega_tambien_a_un_subgrupo_de_control_del_trabajador() {
    let mut b = Banco::nuevo("m1_subgrupo");
    b.env_extra.push(("TALOS_GRACIA_S".into(), "8".into()));
    let marca = b.dir.join("hijo-limpio.txt");
    let (id, _) = b.lanzar(json!({ "modo": "subgrupo", "marca": marca }));
    pid_en_salida(&b, &id, "trabajador.pid");
    let c = b.talos(&["cancelar", &id]);
    assert_codigo(&c, "no_evaluable", "cancelado");
    assert!(
        marca.exists(),
        "the child of the subgroup did not receive SIGTERM"
    );
}

/// Mutante M3: si el trabajador sale con el SIGTERM, lo que queda de su grupo (un nieto de otra sesión que tarda en
/// limpiar) tiene el resto de la gracia antes de `cgroup.kill`.
#[test]
fn un_nieto_que_tarda_en_limpiar_tiene_el_resto_de_la_gracia_aunque_el_trabajador_ya_salio() {
    let mut b = Banco::nuevo("m3_nieto");
    b.env_extra.push(("TALOS_GRACIA_S".into(), "8".into()));
    let marca = b.dir.join("nieto-limpio.txt");
    let (id, _) = b.lanzar(json!({ "modo": "nieto_limpia", "marca": marca, "limpia": 0.5 }));
    pid_en_salida(&b, &id, "trabajador.pid");
    let c = b.talos(&["cancelar", &id]);
    assert_codigo(&c, "no_evaluable", "cancelado");
    assert!(
        marca.exists(),
        "the grandchild was given no time to clean up"
    );
}

/// Mutante M4: con el supervisor parado (latido de serie: no se le da por colgado), es `cancelar` quien remata tras la
/// gracia al trabajador que ignora SIGTERM.
#[test]
fn con_el_supervisor_parado_cancelar_remata_tras_la_gracia_al_que_ignora_sigterm() {
    let mut b = Banco::nuevo("m4_remate");
    b.env_extra.push(("TALOS_GRACIA_S".into(), "1".into()));
    let (id, _) = b.lanzar(json!({ "modo": "ignora_term" }));
    let trabajador = pid_en_salida(&b, &id, "trabajador.pid");
    let supervisor = b.estado_interno(&id)["pid_supervisor"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGSTOP);
    let c = b
        .orden(&["cancelar", &id])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let muerto_a_tiempo = esperar_muerte(trabajador, umbral(Duration::from_secs(3)));
    matar(supervisor, libc::SIGKILL);
    let _ = c.wait_with_output();
    assert!(
        muerto_a_tiempo,
        "cancelar did not finish off the worker with the supervisor stopped"
    );
}

/// Mutante M5 (a): sin tope y con el supervisor colgado, el cierre sin supervisor también avisa con SIGTERM antes del
/// SIGKILL al grupo de procesos.
#[test]
fn sin_tope_el_cierre_sin_supervisor_tambien_avisa_con_sigterm() {
    let mut b = banco_sin_tope("m5_sin_tope");
    b.env_extra.push(("TALOS_LATIDO_MAX_S".into(), "2".into()));
    let marca = b.dir.join("limpio.txt");
    let (id, _) = b.lanzar(json!({ "modo": "atrapa_term", "marca": marca }));
    pid_en_salida(&b, &id, "trabajador.pid");
    let supervisor = b.estado_interno(&id)["pid_supervisor"].as_i64().unwrap() as i32;
    matar(supervisor, libc::SIGSTOP);
    let r = b.esperar_recibo(&id, Duration::from_secs(20));
    let _ = unsafe { libc::kill(supervisor, libc::SIGKILL) };
    assert_codigo(&r, "no_evaluable", "caida");
    assert!(
        marca.exists(),
        "without a cap, closing without a supervisor killed without SIGTERM"
    );
}

/// Mutante M5 (b): con la carpeta de estado dada por un enlace, el montaje que deja el trabajador también se encuentra
/// (mountinfo trae la ruta resuelta) y se desmonta.
#[test]
fn con_la_carpeta_de_estado_por_un_enlace_el_montaje_tambien_se_desmonta() {
    let b = Banco::nuevo("m5_enlace");
    let _limpia = SinMontajes(b.dir.clone());
    let real = b.dir.join("estado-real");
    std::fs::create_dir_all(&real).unwrap();
    std::os::unix::fs::symlink(&real, &b.estado).unwrap();
    let (id, _) = b.lanzar(json!({ "modo": "monta_fuse" }));
    esperar_fichero(
        &b.carpeta_trabajo(&id).join("salida/montado"),
        Duration::from_secs(10),
    );
    assert_eq!(
        montajes_bajo(&real).len(),
        1,
        "the worker did not get to mount"
    );
    assert_codigo(&b.talos(&["cancelar", &id]), "no_evaluable", "cancelado");
    assert_eq!(
        montajes_bajo(&real),
        Vec::<std::path::PathBuf>::new(),
        "{}",
        b.registro(&id)
    );
}
