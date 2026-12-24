//! Los dos esquemas de `contracts/` aciertan su tabla de casos buenos y malos.
//!
//! Cada tabla (`tests/casos-esquema/*.json`) parte de un caso base válido y cambia una sola cosa por caso,
//! así cada caso malo prueba una regla concreta del esquema.

use std::path::PathBuf;

use serde_json::Value;

fn raiz_repo() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
}

fn leer_json(ruta: &PathBuf) -> Value {
    let texto = std::fs::read_to_string(ruta)
        .unwrap_or_else(|e| panic!("no se lee {}: {e}", ruta.display()));
    serde_json::from_str(&texto).unwrap_or_else(|e| panic!("{} no es JSON: {e}", ruta.display()))
}

/// Separa un puntero JSON en (padre, última clave).
fn partir(puntero: &str) -> (&str, String) {
    let corte = puntero.rfind('/').expect("puntero sin '/'");
    let clave = puntero[corte + 1..].replace("~1", "/").replace("~0", "~");
    (&puntero[..corte], clave)
}

fn poner(doc: &mut Value, puntero: &str, valor: Value) {
    let (padre, clave) = partir(puntero);
    let padre = doc
        .pointer_mut(padre)
        .unwrap_or_else(|| panic!("no existe el padre de {puntero}"));
    match padre {
        Value::Object(mapa) => {
            mapa.insert(clave, valor);
        }
        Value::Array(lista) => {
            let i: usize = clave.parse().expect("índice no numérico");
            lista[i] = valor;
        }
        _ => panic!("el padre de {puntero} no es objeto ni lista"),
    }
}

fn quitar(doc: &mut Value, puntero: &str) {
    let (padre, clave) = partir(puntero);
    let padre = doc
        .pointer_mut(padre)
        .unwrap_or_else(|| panic!("no existe el padre de {puntero}"));
    let quitado = padre
        .as_object_mut()
        .expect("el padre no es objeto")
        .remove(&clave);
    assert!(quitado.is_some(), "{puntero} no existía en la base");
}

struct Caso {
    nombre: String,
    valido: bool,
    documento: Value,
}

fn casos(tabla: &Value) -> Vec<Caso> {
    let base = tabla["base"].clone();
    tabla["cases"]
        .as_array()
        .expect("casos no es lista")
        .iter()
        .map(|c| {
            let mut documento = base.clone();
            if let Some(cambios) = c.get("poner").and_then(Value::as_object) {
                for (puntero, valor) in cambios {
                    poner(&mut documento, puntero, valor.clone());
                }
            }
            if let Some(lista) = c.get("remove").and_then(Value::as_array) {
                for puntero in lista {
                    quitar(
                        &mut documento,
                        puntero.as_str().expect("puntero no es texto"),
                    );
                }
            }
            Caso {
                nombre: c["name"].as_str().expect("caso sin nombre").to_string(),
                valido: c["valido"].as_bool().expect("caso sin `valido`"),
                documento,
            }
        })
        .collect()
}

/// Corre la tabla contra el esquema leído del fichero del repo con un validador de JSON Schema 2020-12.
fn correr_tabla(nombre_tabla: &str) -> Vec<Caso> {
    let tabla = leer_json(
        &PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("tests/casos-esquema")
            .join(nombre_tabla),
    );
    let esquema = leer_json(
        &raiz_repo()
            .join("contracts")
            .join(tabla["schema"].as_str().unwrap()),
    );
    let validador = jsonschema::validator_for(&esquema).expect("el esquema del repo no compila");
    let casos = casos(&tabla);
    assert!(casos.iter().any(|c| c.valido) && casos.iter().any(|c| !c.valido));
    let mut fallos = Vec::new();
    for caso in &casos {
        if validador.is_valid(&caso.documento) != caso.valido {
            fallos.push(format!(
                "«{}»: se esperaba valido={}",
                caso.nombre, caso.valido
            ));
        }
    }
    assert!(
        fallos.is_empty(),
        "casos que no cuadran con el esquema:\n{}",
        fallos.join("\n")
    );
    casos
}

#[test]
fn el_esquema_del_recibo_acepta_los_buenos_y_rechaza_los_malos() {
    let casos = correr_tabla("receipt.json");
    assert!(casos.len() >= 20, "la tabla del recibo se ha quedado corta");
}

#[test]
fn el_esquema_de_la_orden_acepta_los_buenos_y_rechaza_los_malos() {
    correr_tabla("command.json");
}

#[test]
fn la_validacion_del_nucleo_coincide_con_el_esquema_en_cada_caso_del_recibo() {
    for caso in correr_tabla("receipt.json") {
        let del_nucleo = talos_contrato::validar_recibo(&caso.documento);
        assert_eq!(
            del_nucleo.is_ok(),
            caso.valido,
            "«{}»: {:?}",
            caso.nombre,
            del_nucleo
        );
    }
}

#[test]
fn los_recibos_validos_se_leen_con_los_tipos_de_rust_y_vuelven_iguales() {
    for caso in correr_tabla("receipt.json")
        .into_iter()
        .filter(|c| c.valido)
    {
        let recibo: talos_contrato::Recibo = serde_json::from_value(caso.documento.clone())
            .unwrap_or_else(|e| panic!("«{}» no entra en el tipo Recibo: {e}", caso.nombre));
        // Se compara en forma canónica: `0` y `0.0` son el mismo número en JSON.
        let vuelta = serde_json::to_value(&recibo).unwrap();
        assert_eq!(
            talos_contrato::forma_canonica(&vuelta),
            talos_contrato::forma_canonica(&caso.documento),
            "«{}»",
            caso.nombre
        );
    }
}

#[test]
fn el_nucleo_valida_con_el_mismo_fichero_del_repo_no_con_una_copia() {
    let en_disco =
        std::fs::read_to_string(raiz_repo().join("contracts/receipt.schema.json")).unwrap();
    assert_eq!(talos_contrato::ESQUEMA_RECIBO, en_disco);
}
