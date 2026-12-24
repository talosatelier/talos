//! Carpeta de estado (B8, B9): relativa no vale, y los fallos de primer uso dicen qué carpeta y qué hacer.

mod comun;

use std::os::unix::fs::PermissionsExt;

use comun::*;
use serde_json::json;

fn error_de_carpeta(s: &Salida) -> String {
    assert_eq!(s.codigo, 3, "{}", s.json);
    assert_eq!(s.json["status"], "error", "{}", s.json);
    assert_eq!(s.json["code"], "invalid_state_folder", "{}", s.json);
    s.json["message"].as_str().unwrap().to_string()
}

#[test]
fn talos_estado_relativa_se_rechaza_en_todas_las_ordenes_y_no_crea_nada() {
    let mut b = Banco::nuevo("relativa");
    b.env_extra
        .push(("TALOS_STATE".into(), "est-relativa".into()));
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 0.1 }));
    let id = "a".repeat(64);
    for args in [
        vec!["submit", p.to_str().unwrap()],
        vec!["status", &id],
        vec!["cancel", &id],
    ] {
        let m = error_de_carpeta(&b.talos(&args));
        assert!(
            m.contains("est-relativa") && m.contains("absolute path"),
            "{args:?}: {m}"
        );
    }
    assert!(
        !b.dir.join("est-relativa").exists(),
        "the relative folder was created"
    );
}

#[test]
fn una_carpeta_de_estado_que_es_un_fichero_un_enlace_roto_o_sin_permiso_lo_dice_con_su_ruta() {
    let mut b = Banco::nuevo("primer_uso");
    let p = b.peticion(json!({ "mode": "tarda", "seconds": 0.1 }));
    let fichero = b.dir.join("es-un-fichero");
    std::fs::write(&fichero, b"no soy una carpeta").unwrap();
    let roto = b.dir.join("enlace-roto");
    std::os::unix::fs::symlink(b.dir.join("no-existe"), &roto).unwrap();
    let sin_permiso = b.dir.join("solo-lectura");
    std::fs::create_dir(&sin_permiso).unwrap();
    std::fs::set_permissions(&sin_permiso, std::fs::Permissions::from_mode(0o555)).unwrap();

    let id = "a".repeat(64);
    for (carpeta, pista, tambien_estado) in [
        (&fichero, "is a file", true),
        (&roto, "broken symbolic link", true),
        (&sin_permiso, "write permission", false),
    ] {
        b.env_extra = vec![("TALOS_STATE".into(), carpeta.display().to_string())];
        let m = error_de_carpeta(&b.talos(&["submit", p.to_str().unwrap()]));
        assert!(
            m.contains(&carpeta.display().to_string()) && m.contains(pista),
            "{}: {m}",
            carpeta.display()
        );
        assert!(m.contains("TALOS_STATE"), "it does not say what to do: {m}");
        let s = b.talos(&["status", &id]);
        if tambien_estado {
            let m = error_de_carpeta(&s);
            assert!(m.contains(pista), "{m}");
        } else {
            // `status` solo lee: con la carpeta sin permiso de escritura dice que no conoce el trabajo.
            assert_eq!(s.json["code"], "unknown_job", "{}", s.json);
        }
    }
    assert!(!b.dir.join("no-existe").exists());
    std::fs::set_permissions(&sin_permiso, std::fs::Permissions::from_mode(0o755)).unwrap();
}
