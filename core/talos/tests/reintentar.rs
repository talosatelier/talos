//! D-021, D-022 y M3: reintentar es expreso, los códigos de salida de `submit` y `estado`, y cada
//! `what_would_work` del núcleo, seguido al pie de la letra, funciona. Con el binario ensamblado.

mod comun;

use std::time::Duration;

use comun::*;
use serde_json::{json, Value};

fn lanzar_p(b: &Banco, p: &std::path::Path, reintentar: bool) -> Salida {
    let mut args = vec!["submit"];
    if reintentar {
        args.push("--retry");
    }
    args.push(p.to_str().unwrap());
    b.talos(&args)
}

fn recibo_tras(b: &Banco, s: &Salida) -> Value {
    b.esperar_recibo(s.json["job_id"].as_str().unwrap(), ESPERA_LARGA)
        .json
}

/// Lo que dice `what_would_work`, para comprobar que la prueba sigue ese consejo y no otro.
fn consejo(r: &Value) -> String {
    r["what_would_work"]
        .as_str()
        .unwrap_or_default()
        .to_string()
}

#[test]
fn lanzar_sale_con_0_al_aceptar_y_estado_sin_recibo_con_75() {
    let b = Banco::nuevo("salidas");
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 1.0 }));
    let s = lanzar_p(&b, &p, false);
    assert_eq!(s.codigo, 0, "{}", s.json);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    assert_eq!(b.talos(&["status", &id]).codigo, 75);
    // Con recibo, lanzar sale con el código del veredicto.
    b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(lanzar_p(&b, &p, false).codigo, 0);
    let f = b.peticion(json!({ "mode": "fails" }));
    let s = lanzar_p(&b, &f, false);
    recibo_tras(&b, &s);
    assert_eq!(lanzar_p(&b, &f, false).codigo, 1);
}

#[test]
fn sin_reintentar_se_devuelve_el_recibo_guardado_y_con_un_recibo_de_la_operacion_se_rechaza() {
    let b = Banco::nuevo("sin_reintentar");
    let contador = b.dir.join("contador.txt");
    let p = b.peticion(json!({ "mode": "fails", "contador": contador }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["code"], "falla_simulada");
    let s = lanzar_p(&b, &p, true);
    assert_eq!(
        (s.codigo, s.json["code"].as_str()),
        (3, Some("retry_not_allowed")),
        "{}",
        s.json
    );
    assert_eq!(
        std::fs::read_to_string(&contador).unwrap().lines().count(),
        1
    );
}

#[test]
fn un_recibo_de_la_operacion_con_un_codigo_del_nucleo_tampoco_se_reintenta() {
    let b = Banco::nuevo("codigo_ajeno");
    let contador = b.dir.join("contador.txt");
    let p = b.peticion(json!({ "mode": "codigo_ajeno", "code": "crashed", "contador": contador }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(
        (r["code"].as_str(), r["tools"][0]["name"].as_str()),
        (Some("crashed"), Some("operacion_falsa")),
        "{r}"
    );
    let s = lanzar_p(&b, &p, true);
    assert_eq!(
        (s.codigo, s.json["code"].as_str()),
        (3, Some("retry_not_allowed")),
        "{}",
        s.json
    );
    assert_eq!(
        std::fs::read_to_string(&contador).unwrap().lines().count(),
        1
    );
}

#[test]
fn caida_se_reintenta_con_reintentar_y_el_intento_anterior_se_guarda() {
    let b = Banco::nuevo("caida_reintento");
    let marca = b.dir.join("marca");
    let p = b.peticion(json!({ "mode": "falla_una_vez", "marca": marca }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["code"], "crashed", "{r}");
    assert!(consejo(&r).contains("talos submit --retry"), "{r}");
    // Sin la opción, el mismo recibo.
    assert_eq!(lanzar_p(&b, &p, false).json, r);
    let s = lanzar_p(&b, &p, true);
    assert_eq!(s.codigo, 0, "{}", s.json);
    let id = s.json["job_id"].as_str().unwrap();
    let r2 = recibo_tras(&b, &s);
    assert_eq!(r2["verdict"], "passes", "{r2}");
    let anterior = b.carpeta_trabajo(id).join("attempts/1/receipt.json");
    assert_eq!(leer_json(&anterior)["code"], "crashed");
}

#[test]
fn memoria_se_arregla_subiendo_memoria_max_mb_y_reintentando() {
    let b = Banco::con("memoria_consejo", ejecutores(1, 100, 60));
    let p = b.peticion(json!({ "mode": "reserva", "mb": 160 }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["code"], "out_of_memory", "{r}");
    assert!(consejo(&r).contains("max_memory_mb") && consejo(&r).contains("--retry"));
    b.poner_ejecutores(&ejecutores(1, 400, 60));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, true));
    assert_eq!(r["verdict"], "passes", "{r}");
    assert_eq!(r["thresholds"].get("core_max_memory"), None);
}

#[test]
fn tiempo_agotado_se_arregla_subiendo_tiempo_max_s_y_reintentando() {
    let b = Banco::con("tiempo_consejo", ejecutores(1, 200, 1));
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 2.0 }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["code"], "timed_out", "{r}");
    assert!(consejo(&r).contains("max_time_s") && consejo(&r).contains("--retry"));
    b.poner_ejecutores(&ejecutores(1, 200, 30));
    assert_eq!(
        recibo_tras(&b, &lanzar_p(&b, &p, true))["verdict"],
        "passes"
    );
}

#[test]
fn cancelado_se_reintenta() {
    let b = Banco::nuevo("cancelado_consejo");
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 0.5 }));
    let s = lanzar_p(&b, &p, false);
    let c = b.talos(&["cancel", s.json["job_id"].as_str().unwrap()]);
    assert_eq!(c.json["code"], "canceled", "{}", c.json);
    assert!(consejo(&c.json).contains("--retry"));
    assert_eq!(
        recibo_tras(&b, &lanzar_p(&b, &p, true))["verdict"],
        "passes"
    );
}

#[test]
fn tope_no_disponible_se_arregla_con_permitir_sin_tope_y_reintentando() {
    let mut e = ejecutores(1, 200, 60);
    let python = std::process::Command::new("sh")
        .args(["-c", "command -v python3"])
        .output()
        .unwrap();
    e["commands"]["operacion_falsa"]["argv"][0] =
        json!(String::from_utf8_lossy(&python.stdout).trim());
    let mut b = Banco::con("tope_consejo", e.clone());
    b.env_extra.push(("PATH".into(), "/no/existe".into()));
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 0.1 }));
    let r = lanzar_p(&b, &p, false).json;
    assert_eq!(r["code"], "limit_not_available", "{r}");
    assert!(consejo(&r).contains("allow_without_limit") && consejo(&r).contains("--retry"));
    e["allow_without_limit"] = json!(true);
    b.poner_ejecutores(&e);
    assert_eq!(
        recibo_tras(&b, &lanzar_p(&b, &p, true))["verdict"],
        "passes"
    );
}

/// D-035: `invalid_receipt` se reintenta; ya no hace falta (ni vale, D-028) subir la versión en los ejecutores.
/// Antes esta prueba exigía `retry_not_allowed` con la misma versión y arreglaba subiéndola a 0.1.1.
#[test]
fn recibo_invalido_se_arregla_corrigiendo_el_trabajador_y_reintentando() {
    let mut e = ejecutores(1, 200, 60);
    let b = Banco::con("invalido_consejo", e.clone());
    let p = b.peticion(json!({ "mode": "invalid_receipt", "variante": "campo_de_mas" }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["code"], "invalid_receipt", "{r}");
    assert!(consejo(&r).contains("--retry"), "{r}");
    // Sin corregir, reintentar lo vuelve a ejecutar (y vuelve a salir inválido).
    let s = lanzar_p(&b, &p, true);
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert_eq!(recibo_tras(&b, &s)["code"], "invalid_receipt");
    let o = &mut e["commands"]["operacion_falsa"];
    let argv = o["argv"].as_array_mut().unwrap();
    argv.push(json!("--arreglado"));
    b.poner_ejecutores(&e);
    // Corregido, sin pedirlo: el recibo guardado.
    assert_eq!(lanzar_p(&b, &p, false).json["code"], "invalid_receipt");
    let s = lanzar_p(&b, &p, true);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["verdict"], "passes");
    for k in ["1", "2"] {
        let anterior = leer_json(
            &b.carpeta_trabajo(&id)
                .join(format!("attempts/{k}/receipt.json")),
        );
        assert_eq!(anterior["code"], "invalid_receipt", "intento {k}");
    }
}

#[test]
fn orden_desconocida_se_arregla_declarandola_y_volviendo_a_lanzar() {
    let mut e = ejecutores(1, 200, 60);
    let b = Banco::con("desconocida_consejo", e.clone());
    let p = b.peticion_texto(
        r#"{"format":"talos-request/1","command":"nueva","parameters":{"mode":"tarda","seconds":0.1}}"#,
    );
    let r = lanzar_p(&b, &p, false).json;
    assert_eq!(r["code"], "unknown_command", "{r}");
    assert!(consejo(&r).contains("executors file"), "{r}");
    e["commands"]["nueva"] = e["commands"]["operacion_falsa"].clone();
    b.poner_ejecutores(&e);
    let s = lanzar_p(&b, &p, false);
    assert_eq!(recibo_tras(&b, &s)["verdict"], "passes");
}

#[test]
fn trabajo_danado_se_arregla_reintentando() {
    let mut b = Banco::nuevo("peticion_danada");
    let real = std::process::Command::new("sh")
        .args(["-c", "command -v systemd-run"])
        .output()
        .unwrap();
    let real = String::from_utf8_lossy(&real.stdout).trim().to_string();
    let dir = b.dir.join("bin-falso");
    std::fs::create_dir_all(&dir).unwrap();
    // Daña request.json del trabajo y sigue con el systemd-run de verdad.
    escribir_ejecutable(
        &dir.join("systemd-run"),
        &format!(
            "#!/bin/sh\nest=''; prev=''; for a; do [ \"$prev\" = --state ] && est=$a; prev=$a; id=$a; done\n\
             printf 'basura' > \"$est/jobs/$id/request.json\"\nexec '{real}' \"$@\"\n"
        ),
    );
    let path = format!("{}:{}", dir.display(), std::env::var("PATH").unwrap());
    b.env_extra.push(("PATH".into(), path));
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 0.1 }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["code"], "damaged_job", "{r}");
    assert!(consejo(&r).contains("--retry"), "{r}");
    b.env_extra.clear();
    assert_eq!(
        recibo_tras(&b, &lanzar_p(&b, &p, true))["verdict"],
        "passes"
    );
}

#[test]
fn sin_espacio_se_arregla_liberando_sitio_y_reintentando() {
    let b = Banco::nuevo("sin_espacio_consejo");
    let marca = b.dir.join("marca");
    // El disco se llena mientras corre (lo llena otro) y el trabajador falla antes del primer latido (1 s): así
    // `no_space` sale de la clasificación y no del latido.
    let p = b.peticion(json!({ "mode": "falla_una_vez", "antes": 0.4, "marca": marca }));
    let guion = format!(
        r#"
"$TALOS" submit '{p}' > "$OUT/lanzar.json"
ID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["job_id"])' "$OUT/lanzar.json")
dd if=/dev/zero of="$D/relleno" bs=4k 2>/dev/null
for i in $(seq 200); do "$TALOS" status "$ID" > "$OUT/e.json"; grep -q '"status": "no_space"' "$OUT/e.json" && break; sleep 0.05; done
rm -f "$D/relleno"
"$TALOS" status "$ID" --wait 10 > "$OUT/receipt.json"
"$TALOS" submit --retry '{p}' > /dev/null
"$TALOS" status "$ID" --wait 10 > "$OUT/final.json"
"#,
        p = p.display()
    );
    let Some(out) = en_disco_pequeno(&b, 512, &guion) else {
        return;
    };
    let r = leer_json(&out.join("receipt.json"));
    assert_eq!(r["code"], "no_space", "{r}");
    assert!(consejo(&r).contains("--retry"), "{r}");
    assert_eq!(leer_json(&out.join("final.json"))["verdict"], "passes");
}

#[test]
fn cada_codigo_del_nucleo_tiene_su_prueba_de_que_si_funcionaria() {
    // Si se añade un código al núcleo sin prueba aquí, esta lista deja de coincidir.
    let probados = [
        "out_of_memory",
        "crashed",
        "timed_out",
        "canceled",
        "invalid_receipt",
        "unknown_command",
        "limit_not_available",
        "damaged_job",
        "no_space",
    ];
    let codigos: Vec<&str> = talos_nucleo::recibos::CodigoNucleo::TODOS
        .iter()
        .map(|c| c.codigo())
        .collect();
    assert_eq!(codigos, probados);
    let _ = Duration::ZERO;
}

/// Los ficheros de una carpeta y de sus subcarpetas (ruta relativa → bytes).
fn arbol(dir: &std::path::Path) -> std::collections::BTreeMap<String, Vec<u8>> {
    fn recorrer(
        raiz: &std::path::Path,
        d: &std::path::Path,
        m: &mut std::collections::BTreeMap<String, Vec<u8>>,
    ) {
        for f in std::fs::read_dir(d).unwrap().flatten() {
            let p = f.path();
            let tipo = f.file_type().unwrap();
            if tipo.is_dir() {
                recorrer(raiz, &p, m);
            } else if tipo.is_symlink() {
                let rel = p.strip_prefix(raiz).unwrap().to_string_lossy().into_owned();
                let destino = std::fs::read_link(&p).unwrap();
                m.insert(rel, format!("-> {}", destino.display()).into_bytes());
            } else {
                let rel = p.strip_prefix(raiz).unwrap().to_string_lossy().into_owned();
                m.insert(rel, std::fs::read(&p).unwrap());
            }
        }
    }
    let mut m = std::collections::BTreeMap::new();
    recorrer(dir, dir, &mut m);
    m
}

/// D-040 (R6): un trabajo cuyo estado es de un formato ANTERIOR tiene salida con reintentar y el cerrojo de cierre
/// libre: el intento entero se aparta a `attempts/<n>/` tal cual (sin interpretarlo) y la petición se vuelve a
/// ejecutar. Sin reintentar sigue siendo `state_of_another_version` sin tocar nada (D-031).
#[test]
fn un_trabajo_de_un_formato_anterior_se_aparta_entero_y_se_vuelve_a_ejecutar_con_reintentar() {
    let b = Banco::nuevo("formato_anterior");
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 0.1 }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["verdict"], "passes");
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    let mut viejo: Value = leer_json(&carpeta.join("status.json"));
    viejo["format"] = json!("talos-internal-status/1");
    viejo["campo_de_entonces"] = json!("x");
    std::fs::write(
        carpeta.join("status.json"),
        serde_json::to_vec(&viejo).unwrap(),
    )
    .unwrap();
    let antes = arbol(&carpeta);

    let s = lanzar_p(&b, &p, false);
    assert_eq!(
        (s.codigo, s.json["code"].as_str()),
        (3, Some("state_of_another_version")),
        "{}",
        s.json
    );
    assert_eq!(
        arbol(&carpeta),
        antes,
        "without retrying, something was touched"
    );

    let s = lanzar_p(&b, &p, true);
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert_eq!(s.json["job_id"], id.as_str());
    let r = recibo_tras(&b, &s);
    assert_eq!(r["verdict"], "passes", "{r}");
    assert_eq!(
        leer_json(&carpeta.join("status.json"))["format"],
        "talos-internal-status/2"
    );
    // Lo de antes, entero y sin tocar, en attempts/1/ (los cerrojos se quedan en la carpeta del trabajo).
    let apartado = arbol(&carpeta.join("attempts/1"));
    let esperado: std::collections::BTreeMap<String, Vec<u8>> = antes
        .into_iter()
        .filter(|(k, _)| k != "close.lock" && k != "space.lock")
        .collect();
    assert_eq!(
        apartado, esperado,
        "the previous attempt was not set aside as it was"
    );
}

/// Para `pid` con SIGSTOP y espera a que de verdad esté parado (estado `T` en `/proc`): `kill` vuelve antes, y en un
/// corredor lento el proceso aún puede acabar lo que estaba escribiendo.
fn parar_del_todo(pid: i32) {
    matar(pid, libc::SIGSTOP);
    let inicio = std::time::Instant::now();
    loop {
        let estado = std::fs::read_to_string(format!("/proc/{pid}/stat")).unwrap_or_default();
        let parado = estado
            .rfind(')')
            .and_then(|i| estado[i + 1..].split_whitespace().next())
            .is_some_and(|e| e == "T" || e == "time");
        if parado {
            return;
        }
        assert!(
            inicio.elapsed() < Duration::from_secs(10),
            "{pid} did not stop: {estado}"
        );
        std::thread::sleep(Duration::from_millis(5));
    }
}

/// D-040: con el supervisor vivo (cerrojo cogido) o con un formato POSTERIOR, reintentar no toca nada.
#[test]
fn con_supervisor_vivo_o_formato_posterior_reintentar_no_toca_un_estado_de_otra_version() {
    let b = Banco::nuevo("formato_vivo");
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 30.0 }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    b.esperar_estado(&id, Duration::from_secs(10), |e| e["phase"] == "running");
    // Parado, el supervisor sigue con el cerrojo (cuenta como vivo) y no reescribe status.json; el trabajador, parado
    // también, no escribe su progreso entre las dos fotos. Se espera a que los dos estén parados de verdad y se lee el
    // estado después, así no se pisa una escritura que el supervisor tuviera a medias.
    let e = b.estado_interno(&id);
    let supervisor = e["supervisor_pid"].as_i64().unwrap() as i32;
    let trabajador = e["worker_pid"].as_i64().unwrap() as i32;
    parar_del_todo(supervisor);
    parar_del_todo(trabajador);
    let carpeta = b.carpeta_trabajo(&id);
    let mut viejo = b.estado_interno(&id);
    viejo["format"] = json!("talos-internal-status/1");
    std::fs::write(
        carpeta.join("status.json"),
        serde_json::to_vec(&viejo).unwrap(),
    )
    .unwrap();
    let antes = arbol(&carpeta);
    let s = lanzar_p(&b, &p, true);
    let vivo = (s.codigo, s.json["code"].as_str().map(String::from));
    let tras_vivo = arbol(&carpeta);
    matar(supervisor, libc::SIGKILL);
    assert_eq!(
        vivo,
        (3, Some("state_of_another_version".into())),
        "{}",
        s.json
    );
    assert_eq!(
        tras_vivo, antes,
        "with the supervisor alive, something was touched"
    );

    // Ya sin supervisor y con un formato posterior: tampoco.
    esperar_muerte(supervisor, Duration::from_secs(5));
    viejo["format"] = json!("talos-internal-status/3");
    std::fs::write(
        carpeta.join("status.json"),
        serde_json::to_vec(&viejo).unwrap(),
    )
    .unwrap();
    let antes = arbol(&carpeta);
    let s = lanzar_p(&b, &p, true);
    assert_eq!(
        (s.codigo, s.json["code"].as_str()),
        (3, Some("state_of_another_version")),
        "{}",
        s.json
    );
    assert_eq!(
        arbol(&carpeta),
        antes,
        "with a later format, something was touched"
    );
    assert!(!carpeta.join("attempts").exists());
}

/// D-040 (R11): se guardan los 5 últimos intentos; al apartar el sexto se borra el más antiguo.
#[test]
fn se_guardan_los_cinco_ultimos_intentos() {
    let b = Banco::nuevo("cinco_intentos");
    let p = b.peticion(json!({ "mode": "senal", "senal": "KILL" }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["code"], "crashed");
    for _ in 0..6 {
        esperar_cierre(&b, &id);
        let s = lanzar_p(&b, &p, true);
        // Aceptado: o el estado en curso (0) o, si el trabajo ya acabó antes de que `submit` vuelva, su recibo `crashed`
        // (2, D-022). Un error (3) es que no se aceptó.
        assert!(
            (s.codigo == 0 && s.json["format"] == "talos-status/1")
                || (s.codigo == 2 && s.json["code"] == "crashed"),
            "reintento no aceptado: {} {}",
            s.codigo,
            s.json
        );
        assert_eq!(recibo_tras(&b, &s)["code"], "crashed");
    }
    let mut intentos: Vec<u32> = std::fs::read_dir(b.carpeta_trabajo(&id).join("attempts"))
        .unwrap()
        .flatten()
        .map(|f| f.file_name().to_string_lossy().parse().unwrap())
        .collect();
    intentos.sort();
    assert_eq!(intentos, [2, 3, 4, 5, 6]);
}

/// H8 / D-040: «anterior» es un entero sin signo ni ceros delante entre 1 y el del binario − 1. `/0`, `/01`, `/+1`,
/// `/1.5` son de otra versión que no es anterior: con reintentar tampoco se toca nada. `/1` sí se aparta.
#[test]
fn solo_un_numero_de_formato_bien_escrito_y_menor_cuenta_como_anterior() {
    let b = Banco::nuevo("formato_raro");
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 0.1 }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["verdict"], "passes");
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    let bueno: Value = leer_json(&carpeta.join("status.json"));
    for formato in [
        "talos-internal-status/0",
        "talos-internal-status/01",
        "talos-internal-status/+1",
        "talos-internal-status/1.5",
        "talos-internal-status/",
    ] {
        let mut v = bueno.clone();
        v["format"] = json!(formato);
        std::fs::write(carpeta.join("status.json"), serde_json::to_vec(&v).unwrap()).unwrap();
        let antes = arbol(&carpeta);
        let s = lanzar_p(&b, &p, true);
        assert_eq!(
            (s.codigo, s.json["code"].as_str()),
            (3, Some("state_of_another_version")),
            "{formato}: {}",
            s.json
        );
        assert_eq!(arbol(&carpeta), antes, "{formato}: something was touched");
    }
}

/// H7 / D-040: `intentos` que no es una carpeta de verdad (un enlace a otra carpeta, un fichero): error, sin mover ni
/// borrar nada, ni dentro ni en lo que apunta el enlace (antes se movía el intento a `fuera/6` y se borraba `fuera/1`).
#[test]
fn intentos_que_no_es_una_carpeta_de_verdad_da_error_sin_mover_ni_borrar_nada() {
    let b = Banco::nuevo("intentos_enlace");
    let p = b.peticion(json!({ "mode": "senal", "senal": "KILL" }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["code"], "crashed");
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    let fuera = b.dir.join("fuera");
    for k in 1..=5 {
        std::fs::create_dir_all(fuera.join(k.to_string())).unwrap();
        std::fs::write(fuera.join(k.to_string()).join("datum"), b"de fuera").unwrap();
    }
    std::os::unix::fs::symlink(&fuera, carpeta.join("attempts")).unwrap();
    for que in ["enlace", "file"] {
        if que == "file" {
            std::fs::remove_file(carpeta.join("attempts")).unwrap();
            std::fs::write(carpeta.join("attempts"), b"no soy una carpeta").unwrap();
        }
        let (antes, fuera_antes) = (arbol(&carpeta), arbol(&fuera));
        let s = lanzar_p(&b, &p, true);
        assert_eq!(
            (s.codigo, s.json["code"].as_str()),
            (3, Some("unreadable_state")),
            "{que}: {}",
            s.json
        );
        assert!(
            s.json["message"].as_str().unwrap().contains("attempts"),
            "{}",
            s.json
        );
        assert_eq!(
            arbol(&carpeta),
            antes,
            "{que}: the job's folder was touched"
        );
        assert_eq!(
            arbol(&fuera),
            fuera_antes,
            "{que}: what is outside was touched"
        );
    }
}

/// H5 / D-041: antes de apartar un intento de un formato anterior se para (en dos tiempos) lo que quede vivo del
/// ámbito que dejó anotado su supervisor (fichero `ambito`). Aquí mueren a la vez supervisor y guardia
/// (`cgroup.kill` de `sup/`): el trabajador muere por PDEATHSIG y su hijo, que ignora SIGTERM, queda vivo en el ámbito
/// (sonda s9b: seguía vivo a los 17 s, sin nadie que lo mirase).
#[test]
fn reintentar_un_formato_anterior_para_antes_lo_que_queda_vivo_de_su_ambito() {
    let mut b = Banco::nuevo("h5_apartar");
    b.env_extra.push(("TALOS_GRACE_S".into(), "1".into()));
    let p = b.peticion(json!({ "mode": "hijo_ignora" }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    let salida = b.carpeta_trabajo(&id).join("output");
    let hijo: i32 = esperar_fichero(&salida.join("child.pid"), Duration::from_secs(10))
        .trim()
        .parse()
        .unwrap();
    esperar_fichero(&salida.join("trabajador.pid"), Duration::from_secs(10));
    let estado = b.estado_interno(&id);
    let ambito = std::path::PathBuf::from(estado["group"].as_str().expect("without a scope"));
    let supervisor = estado["supervisor_pid"].as_i64().unwrap() as i32;
    std::fs::write(ambito.join("sup/cgroup.kill"), "1").unwrap();
    assert!(esperar_muerte(supervisor, Duration::from_secs(5)));
    std::thread::sleep(Duration::from_millis(300));
    assert!(
        !muerto(hijo),
        "the child died by itself: the test proves nothing"
    );
    let mut viejo = b.estado_interno(&id);
    viejo["format"] = json!("talos-internal-status/1");
    let carpeta = b.carpeta_trabajo(&id);
    std::fs::write(
        carpeta.join("status.json"),
        serde_json::to_vec(&viejo).unwrap(),
    )
    .unwrap();
    let s = lanzar_p(&b, &p, true);
    let vivo = !esperar_muerte(hijo, Duration::from_secs(1));
    if vivo {
        let _ = std::fs::write(ambito.join("cgroup.kill"), "1");
    }
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert!(!vivo, "the child of the attempt set aside is still alive");
    assert!(carpeta.join("attempts/1/status.json").exists());
    b.talos(&["cancel", &id]);
}
