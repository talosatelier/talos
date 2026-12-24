//! Text for a terminal: what could disturb it, and a path to copy and paste.

use std::ffi::OsStr;

/// Could move the terminal, paint it, start a line, or show a text in another order (the marks for text from right to left).
pub fn disturbs(c: char) -> bool {
    c.is_control()
        || matches!(c, '\u{61c}' | '\u{200e}' | '\u{200f}' | '\u{2028}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
}

/// An argument, to copy it and paste it in the terminal.
pub fn quoted(a: &OsStr) -> String {
    let t = a.to_string_lossy();
    let simple = |c: char| c.is_ascii_alphanumeric() || "/._-+:@%".contains(c);
    if !t.is_empty() && t.chars().all(simple) {
        t.into_owned()
    } else if t.contains(disturbs) {
        // `$'…'`, which names by their bytes the characters that cannot be shown.
        let mut out = String::new();
        for c in t.chars() {
            match c {
                _ if disturbs(c) => out.extend(c.to_string().bytes().map(|b| format!("\\{b:03o}"))),
                '\'' | '\\' => out.extend(['\\', c]),
                _ => out.push(c),
            }
        }
        format!("$'{out}'")
    } else {
        format!("'{}'", t.replace('\'', r"'\''"))
    }
}
