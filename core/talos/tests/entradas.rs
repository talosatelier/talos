//! Entradas de una petición: el trabajador lee la copia que pesó el núcleo (C1) y ninguna sale de la carpeta base
//! (D-023). Con el binario ensamblado.

mod comun;

use std::os::unix::fs::PermissionsExt;
use std::time::Duration;

use comun::*;
use serde_json::{json, Value};
use talos_contrato::sha256_hex;

fn peticion_con(b: &Banco, ruta: &str, parametros: Value) -> std::path::PathBuf {
    b.peticion_texto(
        &json!({
            "format": "talos-request/1", "command": "operacion_falsa",
            "inputs": [{ "role": "part", "path": ruta }],
            "parameters": parametros
        })
        .to_string(),
    )
}

#[test]
fn el_trabajador_lee_la_copia_que_peso_el_nucleo_aunque_la_entrada_cambie_despues() {
    let b = Banco::nuevo("copia");
    std::fs::write(b.dir.join("pieza.stl"), b"version A").unwrap();
    let p = peticion_con(
        &b,
        "pieza.stl",
        json!({ "mode": "lee_entrada", "antes": 1.0 }),
    );
    let s = b.talos(&["submit", p.to_str().unwrap()]);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    std::fs::write(b.dir.join("pieza.stl"), b"version B distinta").unwrap();

    let r = b.esperar_recibo(&id, ESPERA_LARGA).json;
    let a = sha256_hex(b"version A");
    assert_eq!(r["inputs"][0]["sha256"], a.as_str(), "{r}");
    assert_eq!(
        r["data"]["sha_leido"],
        a.as_str(),
        "the worker did not read what was measured: {r}"
    );
    // La copia vive en el trabajo, de solo lectura, y es la carpeta base del trabajador.
    let copia = b.carpeta_trabajo(&id).join("inputs/pieza.stl");
    assert_eq!(std::fs::read(&copia).unwrap(), b"version A");
    assert_eq!(
        std::fs::metadata(&copia).unwrap().permissions().mode() & 0o222,
        0
    );
    assert_eq!(
        r["data"]["base_folder"],
        b.carpeta_trabajo(&id).join("inputs").to_str().unwrap()
    );
    // Para la persona, la carpeta base sigue siendo la suya.
    let base = std::fs::canonicalize(&b.dir).unwrap();
    assert_eq!(r["context"]["base_folder"], base.to_str().unwrap());

    // Pedir otra vez la versión A devuelve ese recibo; la B es otro trabajo.
    std::fs::write(b.dir.join("pieza.stl"), b"version A").unwrap();
    let otra = b.talos(&["submit", p.to_str().unwrap()]);
    assert_eq!(otra.json["job_id"], id.as_str());
    std::fs::write(b.dir.join("pieza.stl"), b"version B distinta").unwrap();
    let b_id = b.talos(&["submit", p.to_str().unwrap()]).json["job_id"].clone();
    assert_ne!(b_id, id.as_str());
    let rb = b.esperar_recibo(b_id.as_str().unwrap(), ESPERA_LARGA).json;
    assert_eq!(
        rb["data"]["sha_leido"],
        sha256_hex(b"version B distinta").as_str()
    );
}

#[test]
fn una_entrada_que_no_es_un_fichero_regular_o_pasa_del_tope_se_rechaza_sin_colgarse() {
    let mut e = ejecutores(1, 200, 60);
    e["max_input_mb"] = json!(1);
    let b = Banco::con("no_regular", e);
    let fifo = b.dir.join("tuberia");
    let c = std::ffi::CString::new(fifo.to_str().unwrap()).unwrap();
    // SAFETY: `mkfifo` con una ruta terminada en nulo que es nuestra.
    assert_eq!(unsafe { libc::mkfifo(c.as_ptr(), 0o600) }, 0);
    std::fs::create_dir(b.dir.join("folder")).unwrap();
    std::fs::write(b.dir.join("justa.bin"), vec![7u8; 1 << 20]).unwrap();
    std::fs::write(b.dir.join("grande.bin"), vec![7u8; (1 << 20) + 1]).unwrap();
    for (ruta, codigo) in [
        ("tuberia", "input_not_allowed"),
        ("folder", "input_not_allowed"),
        ("grande.bin", "input_not_allowed"),
    ] {
        let p = peticion_con(&b, ruta, json!({ "mode": "tarda" }));
        let s = b.talos_con_limite(&["submit", p.to_str().unwrap()], Duration::from_secs(5));
        assert_eq!(
            (s.codigo, s.json["code"].as_str()),
            (3, Some(codigo)),
            "{ruta}: {}",
            s.json
        );
        assert!(
            s.json["message"].as_str().unwrap().contains(ruta),
            "the message does not say which input: {}",
            s.json
        );
    }
    let p = peticion_con(&b, "justa.bin", json!({ "mode": "tarda", "seconds": 0.1 }));
    let s = b.talos(&["submit", p.to_str().unwrap()]);
    let r = b.esperar_recibo(s.json["job_id"].as_str().unwrap(), ESPERA_LARGA);
    assert_eq!(r.json["inputs"][0]["bytes"], 1 << 20);
    // Ningún trabajo a medias: solo el de la entrada buena.
    let trabajos: Vec<_> = std::fs::read_dir(b.estado.join("jobs"))
        .unwrap()
        .flatten()
        .collect();
    assert_eq!(trabajos.len(), 1, "{trabajos:?}");
}

#[test]
fn una_entrada_no_sale_de_la_carpeta_base_ni_por_texto_ni_por_enlace() {
    let b = Banco::nuevo("fuera");
    let base = b.dir.join("base");
    std::fs::create_dir_all(base.join("sub")).unwrap();
    std::fs::write(b.dir.join("fuera.txt"), b"secreto").unwrap();
    let fifo = b.dir.join("fuera.fifo");
    let c = std::ffi::CString::new(fifo.to_str().unwrap()).unwrap();
    // SAFETY: `mkfifo` con una ruta terminada en nulo que es nuestra.
    assert_eq!(unsafe { libc::mkfifo(c.as_ptr(), 0o600) }, 0);
    std::os::unix::fs::symlink("../fuera.txt", base.join("enlace_fuera")).unwrap();
    std::os::unix::fs::symlink("../fuera.fifo", base.join("enlace_fifo")).unwrap();
    std::os::unix::fs::symlink("/dev/zero", base.join("enlace_cero")).unwrap();
    std::fs::write(base.join("sub/dentro.txt"), b"dentro").unwrap();
    std::os::unix::fs::symlink("sub/dentro.txt", base.join("enlace_dentro")).unwrap();
    // Un enlace absoluto no pasa aunque apunte dentro: RESOLVE_BENEATH (D-030, core/README.md «Qué NO cubre»).
    std::os::unix::fs::symlink(base.join("sub/dentro.txt"), base.join("absoluto_dentro")).unwrap();

    let lanzar_en_base = |ruta: &str| {
        let p = peticion_con(&b, ruta, json!({ "mode": "tarda", "seconds": 0.1 }));
        let mut c = b.orden(&["submit", p.to_str().unwrap()]);
        c.current_dir(&base);
        salida_con_limite(c, Duration::from_secs(5))
    };
    // El texto lo rechaza la petición (invalid_request); lo que se abre y no vale, el núcleo (D-030).
    for (ruta, codigo) in [
        ("../fuera.txt", "invalid_request"),
        ("sub/../../fuera.txt", "invalid_request"),
        ("~/fuera.txt", "invalid_request"),
        ("a\\b", "invalid_request"),
        ("file:fuera.txt", "invalid_request"),
        ("enlace_fuera", "input_not_allowed"),
        ("enlace_fifo", "input_not_allowed"),
        ("enlace_cero", "input_not_allowed"),
        ("absoluto_dentro", "input_not_allowed"),
    ] {
        let s = lanzar_en_base(ruta);
        assert_eq!(
            (s.codigo, s.json["code"].as_str()),
            (3, Some(codigo)),
            "{ruta}: {}",
            s.json
        );
    }
    let s = lanzar_en_base("enlace_dentro");
    let id = s.json["job_id"].as_str().unwrap().to_string();
    let r = b.esperar_recibo(&id, ESPERA_LARGA).json;
    assert_eq!(r["inputs"][0]["path"], "enlace_dentro");
    assert_eq!(r["inputs"][0]["sha256"], sha256_hex(b"dentro").as_str());
}

/// A1 de `docs/revisiones/2026-11-29-orden-y-mcp.md`: mientras un hilo intercambia `sub/` (carpeta) y `lnk` (enlace a
/// una carpeta de fuera) con `renameat2(RENAME_EXCHANGE)`, `talos submit` nunca copia el fichero de fuera (D-030).
/// Con el código de antes, la sonda s10b lo coló 560 veces de 1 500, la primera en el intento 2.
#[test]
fn la_carrera_de_un_enlace_cambiado_por_una_carpeta_no_cuela_un_fichero_de_fuera() {
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;
    let b = Banco::nuevo("carrera");
    let base = b.dir.join("base");
    let fuera = b.dir.join("fuera");
    std::fs::create_dir_all(base.join("sub")).unwrap();
    std::fs::create_dir_all(&fuera).unwrap();
    std::fs::write(base.join("sub/x.stl"), b"solid dentro\n").unwrap();
    std::fs::write(fuera.join("x.stl"), b"solid FUERA: esto no entra nunca\n").unwrap();
    std::os::unix::fs::symlink("../fuera", base.join("lnk")).unwrap();
    let sha_fuera = sha256_hex(b"solid FUERA: esto no entra nunca\n");
    let parar = Arc::new(AtomicBool::new(false));
    let (a, c) = (
        std::ffi::CString::new(base.join("sub").to_str().unwrap()).unwrap(),
        std::ffi::CString::new(base.join("lnk").to_str().unwrap()).unwrap(),
    );
    let p = parar.clone();
    let hilo = std::thread::spawn(move || {
        while !p.load(Ordering::Relaxed) {
            // SAFETY: `renameat2` con dos rutas terminadas en nulo que son nuestras.
            unsafe {
                libc::renameat2(
                    libc::AT_FDCWD,
                    a.as_ptr(),
                    libc::AT_FDCWD,
                    c.as_ptr(),
                    libc::RENAME_EXCHANGE,
                )
            };
        }
    });
    let peticion = peticion_con(&b, "sub/x.stl", json!({ "mode": "tarda", "seconds": 0 }));
    let mut vistos = std::collections::BTreeMap::new();
    for _ in 0..300 {
        let mut c = b.orden(&["submit", peticion.to_str().unwrap()]);
        c.current_dir(&base);
        let s = salida_con_limite(c, Duration::from_secs(20));
        if let Some(id) = s.json["job_id"].as_str() {
            let t = leer_json(&b.carpeta_trabajo(id).join("request.json"));
            assert_ne!(
                t["inputs"][0]["sha256"],
                sha_fuera.as_str(),
                "it copied the file from outside"
            );
        }
        let clave = s.json["code"]
            .as_str()
            .or(s.json["status"].as_str())
            .unwrap_or("?")
            .to_string();
        *vistos.entry(clave).or_insert(0) += 1;
    }
    parar.store(true, Ordering::Relaxed);
    hilo.join().unwrap();
    eprintln!("300 attempts with the race: {vistos:?}");
    // Los dos estados se vieron: la carrera pasó de verdad.
    assert!(vistos.contains_key("input_not_allowed"), "{vistos:?}");
    assert!(vistos.len() > 1, "{vistos:?}");
}

/// D-034 (M1): como mucho 64 entradas y `max_input_mb` entre todas; la misma ruta repetida cuenta y se copia una vez.
#[test]
fn las_entradas_tienen_tope_de_numero_y_de_suma_y_una_ruta_repetida_cuenta_una_vez() {
    let mut e = ejecutores(1, 200, 60);
    e["max_input_mb"] = json!(1);
    let b = Banco::con("topes_entradas", e);
    std::fs::write(b.dir.join("a.bin"), vec![1u8; 600 << 10]).unwrap();
    std::fs::write(b.dir.join("b.bin"), vec![2u8; 600 << 10]).unwrap();
    std::fs::write(b.dir.join("p.stl"), b"solid p").unwrap();
    let con = |rutas: Vec<&str>| {
        let entradas: Vec<Value> = rutas
            .iter()
            .map(|r| json!({ "role": "part", "path": r }))
            .collect();
        b.peticion_texto(
            &json!({ "format": "talos-request/1", "command": "operacion_falsa", "inputs": entradas,
                     "parameters": { "mode": "tarda", "seconds": 0 } })
            .to_string(),
        )
    };
    for (rutas, que) in [
        (vec!["p.stl"; 65], "65 entradas"),
        (vec!["a.bin", "b.bin"], "1.2 MiB between two"),
        (vec!["a.bin", "./b.bin"], "1.2 MiB with ./"),
    ] {
        let s = b.talos(&["submit", con(rutas).to_str().unwrap()]);
        assert_eq!(
            (s.codigo, s.json["code"].as_str()),
            (3, Some("input_not_allowed")),
            "{que}: {}",
            s.json
        );
    }
    assert!(
        !b.estado.join("jobs").exists()
            || std::fs::read_dir(b.estado.join("jobs"))
                .unwrap()
                .flatten()
                .all(|t| t.file_name().to_string_lossy().starts_with('.')),
        "a job was created"
    );
    for (rutas, n) in [
        (vec!["p.stl"; 64], 64),
        (vec!["a.bin", "a.bin", "./a.bin", "a.bin"], 4),
    ] {
        let s = b.talos(&["submit", con(rutas).to_str().unwrap()]);
        let id = s.json["job_id"]
            .as_str()
            .unwrap_or_else(|| panic!("{}", s.json))
            .to_string();
        let r = b.esperar_recibo(&id, ESPERA_LARGA).json;
        let entradas = r["inputs"].as_array().unwrap();
        assert_eq!(entradas.len(), n, "{r}");
        assert!(entradas
            .iter()
            .all(|x| x["sha256"] == entradas[0]["sha256"] && x["bytes"] == entradas[0]["bytes"]));
    }
}
