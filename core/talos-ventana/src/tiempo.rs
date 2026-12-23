//! `contexto.generado` de un recibo (ISO 8601 con zona, `2026-12-01T21:08:47.838+01:00`) a milisegundos desde
//! 1970 en UTC, para ordenar por «más reciente» aunque dos recibos lleven zonas distintas (horario de verano). El
//! texto no se compara como texto: `…T21:00+02:00` es anterior a `…T20:30+01:00`.

/// Milisegundos UTC de `AAAA-MM-DDTHH:MM:SS[.fracción](Z|±HH:MM)`; `None` si no tiene esa forma.
pub fn milisegundos(texto: &str) -> Option<i64> {
    let b = texto.as_bytes();
    let num = |desde: usize, cifras: usize| -> Option<i64> {
        let trozo = b.get(desde..desde + cifras)?;
        trozo.iter().try_fold(0i64, |n, c| {
            c.is_ascii_digit().then(|| n * 10 + i64::from(c - b'0'))
        })
    };
    let signo_en = |i: usize, c: u8| b.get(i) == Some(&c);
    if !(signo_en(4, b'-')
        && signo_en(7, b'-')
        && (signo_en(10, b'T') || signo_en(10, b't'))
        && signo_en(13, b':')
        && signo_en(16, b':'))
    {
        return None;
    }
    let (ano, mes, dia) = (num(0, 4)?, num(5, 2)?, num(8, 2)?);
    let (hora, min, seg) = (num(11, 2)?, num(14, 2)?, num(17, 2)?);
    if !(1..=12).contains(&mes) || !(1..=31).contains(&dia) || hora > 23 || min > 59 || seg > 60 {
        return None;
    }
    let mut i = 19;
    let mut ms = 0i64;
    if b.get(i) == Some(&b'.') {
        i += 1;
        let inicio = i;
        while b.get(i).is_some_and(u8::is_ascii_digit) {
            if i - inicio < 3 {
                ms = ms * 10 + i64::from(b[i] - b'0');
            }
            i += 1;
        }
        if i == inicio {
            return None;
        }
        for _ in (i - inicio).min(3)..3 {
            ms *= 10;
        }
    }
    let desfase_min = match b.get(i) {
        Some(b'Z') | Some(b'z') if i + 1 == b.len() => 0,
        Some(&s @ (b'+' | b'-')) if i + 6 == b.len() && b[i + 3] == b':' => {
            let (h, m) = (num(i + 1, 2)?, num(i + 4, 2)?);
            if h > 23 || m > 59 {
                return None;
            }
            let d = h * 60 + m;
            if s == b'-' {
                -d
            } else {
                d
            }
        }
        _ => return None,
    };
    let dias = dias_desde_1970(ano, mes, dia);
    let segundos = dias * 86_400 + hora * 3600 + min * 60 + seg - desfase_min * 60;
    Some(segundos * 1000 + ms)
}

/// Días desde el 1-1-1970 del calendario gregoriano (algoritmo de Howard Hinnant, `days_from_civil`).
fn dias_desde_1970(ano: i64, mes: i64, dia: i64) -> i64 {
    let a = if mes <= 2 { ano - 1 } else { ano };
    let era = a.div_euclid(400);
    let ano_de_era = a - era * 400;
    let mes_desde_marzo = (mes + 9) % 12;
    let dia_del_ano = (153 * mes_desde_marzo + 2) / 5 + dia - 1;
    let dia_de_era = ano_de_era * 365 + ano_de_era / 4 - ano_de_era / 100 + dia_del_ano;
    era * 146_097 + dia_de_era - 719_468
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn generado_se_pasa_a_milisegundos_utc_teniendo_en_cuenta_la_zona() {
        assert_eq!(milisegundos("1970-01-01T00:00:00Z"), Some(0));
        assert_eq!(milisegundos("1970-01-01T01:00:00.5+01:00"), Some(500));
        // `date -d 2026-12-01T21:08:47.838+01:00 +%s%3N` = 1796155727838
        assert_eq!(
            milisegundos("2026-12-01T21:08:47.838+01:00"),
            Some(1_796_155_727_838)
        );
        // 21:00 en verano (+02:00) es antes que 20:30 en invierno (+01:00) del mismo día.
        let verano = milisegundos("2026-06-01T21:00:00.000+02:00").unwrap();
        let invierno = milisegundos("2026-06-01T20:30:00.000+01:00").unwrap();
        assert!(verano < invierno);
        assert_eq!(
            milisegundos("2000-02-29T12:00:00.123456-03:30"),
            Some(951_838_200_123)
        );
    }

    #[test]
    fn lo_que_no_tiene_forma_de_fecha_con_zona_no_da_fecha() {
        for malo in [
            "",
            "2026-12-01",
            "2026-12-01T21:08:47",
            "2026-12-01T21:08:47.+01:00",
            "2026-13-01T21:08:47Z",
            "2026-12-01T21:08:47+0100",
            "2026-12-01T21:08:47Zx",
            "２０２６-12-01T21:08:47Z",
        ] {
            assert_eq!(milisegundos(malo), None, "{malo}");
        }
    }
}
