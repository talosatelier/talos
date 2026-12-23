//! D-021, D-022 y M3: reintentar es expreso, los códigos de salida de `lanzar` y `estado`, y cada
//! `que_si_funcionaria` del núcleo, seguido al pie de la letra, funciona. Con el binario ensamblado.

mod comun;

use std::time::Duration;

use comun::*;
use serde_json::{json, Value};

fn lanzar_p(b: &Banco, p: &std::path::Path, reintentar: bool) -> Salida {
    let mut args = vec!["lanzar"];
    if reintentar {
        args.push("--reintentar");
    }
    args.push(p.to_str().unwrap());
    b.talos(&args)
}

fn recibo_tras(b: &Banco, s: &Salida) -> Value {
    b.esperar_recibo(s.json["id_trabajo"].as_str().unwrap(), ESPERA_LARGA)
        .json
}

/// Lo que dice `que_si_funcionaria`, para comprobar que la prueba sigue ese consejo y no otro.
fn consejo(r: &Value) -> String {
    r["que_si_funcionaria"]
        .as_str()
        .unwrap_or_default()
        .to_string()
}

#[test]
fn lanzar_sale_con_0_al_aceptar_y_estado_sin_recibo_con_75() {
    let b = Banco::nuevo("salidas");
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 1.0 }));
    let s = lanzar_p(&b, &p, false);
    assert_eq!(s.codigo, 0, "{}", s.json);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    assert_eq!(b.talos(&["estado", &id]).codigo, 75);
    // Con recibo, lanzar sale con el código del veredicto.
    b.esperar_recibo(&id, ESPERA_LARGA);
    assert_eq!(lanzar_p(&b, &p, false).codigo, 0);
    let f = b.peticion(json!({ "modo": "falla" }));
    let s = lanzar_p(&b, &f, false);
    recibo_tras(&b, &s);
    assert_eq!(lanzar_p(&b, &f, false).codigo, 1);
}

#[test]
fn sin_reintentar_se_devuelve_el_recibo_guardado_y_con_un_recibo_de_la_operacion_se_rechaza() {
    let b = Banco::nuevo("sin_reintentar");
    let contador = b.dir.join("contador.txt");
    let p = b.peticion(json!({ "modo": "falla", "contador": contador }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["codigo"], "falla_simulada");
    let s = lanzar_p(&b, &p, true);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("reintentar_no_permitido")),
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
    let p = b.peticion(json!({ "modo": "codigo_ajeno", "codigo": "caida", "contador": contador }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(
        (
            r["codigo"].as_str(),
            r["herramientas"][0]["nombre"].as_str()
        ),
        (Some("caida"), Some("operacion_falsa")),
        "{r}"
    );
    let s = lanzar_p(&b, &p, true);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("reintentar_no_permitido")),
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
    let p = b.peticion(json!({ "modo": "falla_una_vez", "marca": marca }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["codigo"], "caida", "{r}");
    assert!(consejo(&r).contains("talos lanzar --reintentar"), "{r}");
    // Sin la opción, el mismo recibo.
    assert_eq!(lanzar_p(&b, &p, false).json, r);
    let s = lanzar_p(&b, &p, true);
    assert_eq!(s.codigo, 0, "{}", s.json);
    let id = s.json["id_trabajo"].as_str().unwrap();
    let r2 = recibo_tras(&b, &s);
    assert_eq!(r2["veredicto"], "pasa", "{r2}");
    let anterior = b.carpeta_trabajo(id).join("intentos/1/recibo.json");
    assert_eq!(leer_json(&anterior)["codigo"], "caida");
}

#[test]
fn memoria_se_arregla_subiendo_memoria_max_mb_y_reintentando() {
    let b = Banco::con("memoria_consejo", ejecutores(1, 100, 60));
    let p = b.peticion(json!({ "modo": "reserva", "mb": 160 }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["codigo"], "memoria", "{r}");
    assert!(consejo(&r).contains("memoria_max_mb") && consejo(&r).contains("--reintentar"));
    b.poner_ejecutores(&ejecutores(1, 400, 60));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, true));
    assert_eq!(r["veredicto"], "pasa", "{r}");
    assert_eq!(r["umbrales"].get("nucleo_memoria_max"), None);
}

#[test]
fn tiempo_agotado_se_arregla_subiendo_tiempo_max_s_y_reintentando() {
    let b = Banco::con("tiempo_consejo", ejecutores(1, 200, 1));
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 2.0 }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["codigo"], "tiempo_agotado", "{r}");
    assert!(consejo(&r).contains("tiempo_max_s") && consejo(&r).contains("--reintentar"));
    b.poner_ejecutores(&ejecutores(1, 200, 30));
    assert_eq!(
        recibo_tras(&b, &lanzar_p(&b, &p, true))["veredicto"],
        "pasa"
    );
}

#[test]
fn cancelado_se_reintenta() {
    let b = Banco::nuevo("cancelado_consejo");
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 0.5 }));
    let s = lanzar_p(&b, &p, false);
    let c = b.talos(&["cancelar", s.json["id_trabajo"].as_str().unwrap()]);
    assert_eq!(c.json["codigo"], "cancelado", "{}", c.json);
    assert!(consejo(&c.json).contains("--reintentar"));
    assert_eq!(
        recibo_tras(&b, &lanzar_p(&b, &p, true))["veredicto"],
        "pasa"
    );
}

#[test]
fn tope_no_disponible_se_arregla_con_permitir_sin_tope_y_reintentando() {
    let mut e = ejecutores(1, 200, 60);
    let python = std::process::Command::new("sh")
        .args(["-c", "command -v python3"])
        .output()
        .unwrap();
    e["ordenes"]["operacion_falsa"]["argv"][0] =
        json!(String::from_utf8_lossy(&python.stdout).trim());
    let mut b = Banco::con("tope_consejo", e.clone());
    b.env_extra.push(("PATH".into(), "/no/existe".into()));
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 0.1 }));
    let r = lanzar_p(&b, &p, false).json;
    assert_eq!(r["codigo"], "tope_no_disponible", "{r}");
    assert!(consejo(&r).contains("permitir_sin_tope") && consejo(&r).contains("--reintentar"));
    e["permitir_sin_tope"] = json!(true);
    b.poner_ejecutores(&e);
    assert_eq!(
        recibo_tras(&b, &lanzar_p(&b, &p, true))["veredicto"],
        "pasa"
    );
}

/// D-035: `recibo_invalido` se reintenta; ya no hace falta (ni vale, D-028) subir la versión en los ejecutores.
/// Antes esta prueba exigía `reintentar_no_permitido` con la misma versión y arreglaba subiéndola a 0.1.1.
#[test]
fn recibo_invalido_se_arregla_corrigiendo_el_trabajador_y_reintentando() {
    let mut e = ejecutores(1, 200, 60);
    let b = Banco::con("invalido_consejo", e.clone());
    let p = b.peticion(json!({ "modo": "recibo_invalido", "variante": "campo_de_mas" }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["codigo"], "recibo_invalido", "{r}");
    assert!(consejo(&r).contains("--reintentar"), "{r}");
    // Sin corregir, reintentar lo vuelve a ejecutar (y vuelve a salir inválido).
    let s = lanzar_p(&b, &p, true);
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert_eq!(recibo_tras(&b, &s)["codigo"], "recibo_invalido");
    let o = &mut e["ordenes"]["operacion_falsa"];
    let argv = o["argv"].as_array_mut().unwrap();
    argv.push(json!("--arreglado"));
    b.poner_ejecutores(&e);
    // Corregido, sin pedirlo: el recibo guardado.
    assert_eq!(lanzar_p(&b, &p, false).json["codigo"], "recibo_invalido");
    let s = lanzar_p(&b, &p, true);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["veredicto"], "pasa");
    for k in ["1", "2"] {
        let anterior = leer_json(
            &b.carpeta_trabajo(&id)
                .join(format!("intentos/{k}/recibo.json")),
        );
        assert_eq!(anterior["codigo"], "recibo_invalido", "intento {k}");
    }
}

#[test]
fn orden_desconocida_se_arregla_declarandola_y_volviendo_a_lanzar() {
    let mut e = ejecutores(1, 200, 60);
    let b = Banco::con("desconocida_consejo", e.clone());
    let p = b.peticion_texto(
        r#"{"formato":"talos-peticion/1","orden":"nueva","parametros":{"modo":"tarda","segundos":0.1}}"#,
    );
    let r = lanzar_p(&b, &p, false).json;
    assert_eq!(r["codigo"], "orden_desconocida", "{r}");
    assert!(consejo(&r).contains("executors file"), "{r}");
    e["ordenes"]["nueva"] = e["ordenes"]["operacion_falsa"].clone();
    b.poner_ejecutores(&e);
    let s = lanzar_p(&b, &p, false);
    assert_eq!(recibo_tras(&b, &s)["veredicto"], "pasa");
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
    // Daña peticion.json del trabajo y sigue con el systemd-run de verdad.
    escribir_ejecutable(
        &dir.join("systemd-run"),
        &format!(
            "#!/bin/sh\nest=''; prev=''; for a; do [ \"$prev\" = --estado ] && est=$a; prev=$a; id=$a; done\n\
             printf 'basura' > \"$est/trabajos/$id/peticion.json\"\nexec '{real}' \"$@\"\n"
        ),
    );
    let path = format!("{}:{}", dir.display(), std::env::var("PATH").unwrap());
    b.env_extra.push(("PATH".into(), path));
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 0.1 }));
    let r = recibo_tras(&b, &lanzar_p(&b, &p, false));
    assert_eq!(r["codigo"], "trabajo_danado", "{r}");
    assert!(consejo(&r).contains("--reintentar"), "{r}");
    b.env_extra.clear();
    assert_eq!(
        recibo_tras(&b, &lanzar_p(&b, &p, true))["veredicto"],
        "pasa"
    );
}

#[test]
fn sin_espacio_se_arregla_liberando_sitio_y_reintentando() {
    let b = Banco::nuevo("sin_espacio_consejo");
    let marca = b.dir.join("marca");
    // El disco se llena mientras corre (lo llena otro) y el trabajador falla antes del primer latido (1 s): así
    // `sin_espacio` sale de la clasificación y no del latido.
    let p = b.peticion(json!({ "modo": "falla_una_vez", "antes": 0.4, "marca": marca }));
    let guion = format!(
        r#"
"$TALOS" lanzar '{p}' > "$OUT/lanzar.json"
ID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["id_trabajo"])' "$OUT/lanzar.json")
dd if=/dev/zero of="$D/relleno" bs=4k 2>/dev/null
for i in $(seq 200); do "$TALOS" estado "$ID" > "$OUT/e.json"; grep -q '"estado": "sin_espacio"' "$OUT/e.json" && break; sleep 0.05; done
rm -f "$D/relleno"
"$TALOS" estado "$ID" --esperar 10 > "$OUT/recibo.json"
"$TALOS" lanzar --reintentar '{p}' > /dev/null
"$TALOS" estado "$ID" --esperar 10 > "$OUT/final.json"
"#,
        p = p.display()
    );
    let Some(out) = en_disco_pequeno(&b, 512, &guion) else {
        return;
    };
    let r = leer_json(&out.join("recibo.json"));
    assert_eq!(r["codigo"], "sin_espacio", "{r}");
    assert!(consejo(&r).contains("--reintentar"), "{r}");
    assert_eq!(leer_json(&out.join("final.json"))["veredicto"], "pasa");
}

#[test]
fn cada_codigo_del_nucleo_tiene_su_prueba_de_que_si_funcionaria() {
    // Si se añade un código al núcleo sin prueba aquí, esta lista deja de coincidir.
    let probados = [
        "memoria",
        "caida",
        "tiempo_agotado",
        "cancelado",
        "recibo_invalido",
        "orden_desconocida",
        "tope_no_disponible",
        "trabajo_danado",
        "sin_espacio",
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
/// libre: el intento entero se aparta a `intentos/<n>/` tal cual (sin interpretarlo) y la petición se vuelve a
/// ejecutar. Sin reintentar sigue siendo `estado_de_otra_version` sin tocar nada (D-031).
#[test]
fn un_trabajo_de_un_formato_anterior_se_aparta_entero_y_se_vuelve_a_ejecutar_con_reintentar() {
    let b = Banco::nuevo("formato_anterior");
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 0.1 }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["veredicto"], "pasa");
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    let mut viejo: Value = leer_json(&carpeta.join("estado.json"));
    viejo["formato"] = json!("talos-estado-interno/1");
    viejo["campo_de_entonces"] = json!("x");
    std::fs::write(
        carpeta.join("estado.json"),
        serde_json::to_vec(&viejo).unwrap(),
    )
    .unwrap();
    let antes = arbol(&carpeta);

    let s = lanzar_p(&b, &p, false);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("estado_de_otra_version")),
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
    assert_eq!(s.json["id_trabajo"], id.as_str());
    let r = recibo_tras(&b, &s);
    assert_eq!(r["veredicto"], "pasa", "{r}");
    assert_eq!(
        leer_json(&carpeta.join("estado.json"))["formato"],
        "talos-estado-interno/2"
    );
    // Lo de antes, entero y sin tocar, en intentos/1/ (los cerrojos se quedan en la carpeta del trabajo).
    let apartado = arbol(&carpeta.join("intentos/1"));
    let esperado: std::collections::BTreeMap<String, Vec<u8>> = antes
        .into_iter()
        .filter(|(k, _)| k != "cierre.lock" && k != "espacio.lock")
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
            .is_some_and(|e| e == "T" || e == "t");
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
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 30.0 }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    b.esperar_estado(&id, Duration::from_secs(10), |e| e["fase"] == "corriendo");
    // Parado, el supervisor sigue con el cerrojo (cuenta como vivo) y no reescribe estado.json; el trabajador, parado
    // también, no escribe su progreso entre las dos fotos. Se espera a que los dos estén parados de verdad y se lee el
    // estado después, así no se pisa una escritura que el supervisor tuviera a medias.
    let e = b.estado_interno(&id);
    let supervisor = e["pid_supervisor"].as_i64().unwrap() as i32;
    let trabajador = e["pid_trabajador"].as_i64().unwrap() as i32;
    parar_del_todo(supervisor);
    parar_del_todo(trabajador);
    let carpeta = b.carpeta_trabajo(&id);
    let mut viejo = b.estado_interno(&id);
    viejo["formato"] = json!("talos-estado-interno/1");
    std::fs::write(
        carpeta.join("estado.json"),
        serde_json::to_vec(&viejo).unwrap(),
    )
    .unwrap();
    let antes = arbol(&carpeta);
    let s = lanzar_p(&b, &p, true);
    let vivo = (s.codigo, s.json["codigo"].as_str().map(String::from));
    let tras_vivo = arbol(&carpeta);
    matar(supervisor, libc::SIGKILL);
    assert_eq!(
        vivo,
        (3, Some("estado_de_otra_version".into())),
        "{}",
        s.json
    );
    assert_eq!(
        tras_vivo, antes,
        "with the supervisor alive, something was touched"
    );

    // Ya sin supervisor y con un formato posterior: tampoco.
    esperar_muerte(supervisor, Duration::from_secs(5));
    viejo["formato"] = json!("talos-estado-interno/3");
    std::fs::write(
        carpeta.join("estado.json"),
        serde_json::to_vec(&viejo).unwrap(),
    )
    .unwrap();
    let antes = arbol(&carpeta);
    let s = lanzar_p(&b, &p, true);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("estado_de_otra_version")),
        "{}",
        s.json
    );
    assert_eq!(
        arbol(&carpeta),
        antes,
        "with a later format, something was touched"
    );
    assert!(!carpeta.join("intentos").exists());
}

/// D-040 (R11): se guardan los 5 últimos intentos; al apartar el sexto se borra el más antiguo.
#[test]
fn se_guardan_los_cinco_ultimos_intentos() {
    let b = Banco::nuevo("cinco_intentos");
    let p = b.peticion(json!({ "modo": "senal", "senal": "KILL" }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["codigo"], "caida");
    for _ in 0..6 {
        esperar_cierre(&b, &id);
        let s = lanzar_p(&b, &p, true);
        // Aceptado: o el estado en curso (0) o, si el trabajo ya acabó antes de que `lanzar` vuelva, su recibo `caida`
        // (2, D-022). Un error (3) es que no se aceptó.
        assert!(
            (s.codigo == 0 && s.json["formato"] == "talos-estado/1")
                || (s.codigo == 2 && s.json["codigo"] == "caida"),
            "reintento no aceptado: {} {}",
            s.codigo,
            s.json
        );
        assert_eq!(recibo_tras(&b, &s)["codigo"], "caida");
    }
    let mut intentos: Vec<u32> = std::fs::read_dir(b.carpeta_trabajo(&id).join("intentos"))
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
    let p = b.peticion(json!({ "modo": "tarda", "segundos": 0.1 }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["veredicto"], "pasa");
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    let bueno: Value = leer_json(&carpeta.join("estado.json"));
    for formato in [
        "talos-estado-interno/0",
        "talos-estado-interno/01",
        "talos-estado-interno/+1",
        "talos-estado-interno/1.5",
        "talos-estado-interno/",
    ] {
        let mut v = bueno.clone();
        v["formato"] = json!(formato);
        std::fs::write(carpeta.join("estado.json"), serde_json::to_vec(&v).unwrap()).unwrap();
        let antes = arbol(&carpeta);
        let s = lanzar_p(&b, &p, true);
        assert_eq!(
            (s.codigo, s.json["codigo"].as_str()),
            (3, Some("estado_de_otra_version")),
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
    let p = b.peticion(json!({ "modo": "senal", "senal": "KILL" }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    assert_eq!(recibo_tras(&b, &s)["codigo"], "caida");
    esperar_cierre(&b, &id);
    let carpeta = b.carpeta_trabajo(&id);
    let fuera = b.dir.join("fuera");
    for k in 1..=5 {
        std::fs::create_dir_all(fuera.join(k.to_string())).unwrap();
        std::fs::write(fuera.join(k.to_string()).join("dato"), b"de fuera").unwrap();
    }
    std::os::unix::fs::symlink(&fuera, carpeta.join("intentos")).unwrap();
    for que in ["enlace", "fichero"] {
        if que == "fichero" {
            std::fs::remove_file(carpeta.join("intentos")).unwrap();
            std::fs::write(carpeta.join("intentos"), b"no soy una carpeta").unwrap();
        }
        let (antes, fuera_antes) = (arbol(&carpeta), arbol(&fuera));
        let s = lanzar_p(&b, &p, true);
        assert_eq!(
            (s.codigo, s.json["codigo"].as_str()),
            (3, Some("estado_ilegible")),
            "{que}: {}",
            s.json
        );
        assert!(
            s.json["mensaje"].as_str().unwrap().contains("intentos"),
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
    b.env_extra.push(("TALOS_GRACIA_S".into(), "1".into()));
    let p = b.peticion(json!({ "modo": "hijo_ignora" }));
    let s = lanzar_p(&b, &p, false);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    let salida = b.carpeta_trabajo(&id).join("salida");
    let hijo: i32 = esperar_fichero(&salida.join("hijo.pid"), Duration::from_secs(10))
        .trim()
        .parse()
        .unwrap();
    esperar_fichero(&salida.join("trabajador.pid"), Duration::from_secs(10));
    let estado = b.estado_interno(&id);
    let ambito = std::path::PathBuf::from(estado["grupo"].as_str().expect("without a scope"));
    let supervisor = estado["pid_supervisor"].as_i64().unwrap() as i32;
    std::fs::write(ambito.join("sup/cgroup.kill"), "1").unwrap();
    assert!(esperar_muerte(supervisor, Duration::from_secs(5)));
    std::thread::sleep(Duration::from_millis(300));
    assert!(
        !muerto(hijo),
        "the child died by itself: the test proves nothing"
    );
    let mut viejo = b.estado_interno(&id);
    viejo["formato"] = json!("talos-estado-interno/1");
    let carpeta = b.carpeta_trabajo(&id);
    std::fs::write(
        carpeta.join("estado.json"),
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
    assert!(carpeta.join("intentos/1/estado.json").exists());
    b.talos(&["cancelar", &id]);
}
