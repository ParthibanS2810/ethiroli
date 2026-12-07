//! Safe file upload sanitization and two-stage path-traversal / UNC-SSRF download validation.

use std::path::{Component, Path, PathBuf};

/// Sanitize a user-supplied filename for safe storage under `api/uploads/`.
pub fn safe_name(raw: &str) -> String {
    let base = Path::new(raw)
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("upload.bin");
    let cleaned: String = base
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_') { c } else { '_' })
        .collect();
    let trimmed = cleaned.trim_start_matches('.');
    let out = if trimmed.is_empty() { "upload.bin" } else { trimmed };
    out.chars().take(200).collect()
}

/// Lexically normalize an absolute path without touching the filesystem.
/// Rejects relative paths, `..` escapes, and Windows verbatim (`\\?\`) or device (`\\.\`) / UNC paths.
pub fn lexical_abs(raw: &str) -> Option<PathBuf> {
    if raw.starts_with(r"\\?\") || raw.starts_with(r"\\.\") || raw.starts_with("//") || raw.starts_with(r"\\") {
        return None;
    }
    let p = Path::new(raw);
    if !p.is_absolute() {
        return None;
    }
    let mut out = PathBuf::new();
    for comp in p.components() {
        match comp {
            Component::Prefix(_) | Component::RootDir => out.push(comp.as_os_str()),
            Component::CurDir => {}
            Component::Normal(seg) => out.push(seg),
            Component::ParentDir => {
                if !out.pop() {
                    return None;
                }
            }
        }
    }
    Some(out)
}

/// Verify `candidate` is inside one of `allowed_roots` both lexically and after `canonicalize()`.
pub async fn resolve_allowed(raw: &str, allowed_roots: &[PathBuf]) -> Result<PathBuf, FileGuardError> {
    let lex = lexical_abs(raw).ok_or(FileGuardError::Forbidden)?;
    if !allowed_roots.iter().any(|root| lex.starts_with(root)) {
        return Err(FileGuardError::Forbidden);
    }

    if !tokio::fs::try_exists(&lex).await.unwrap_or(false) {
        return Err(FileGuardError::NotFound);
    }

    let real = tokio::fs::canonicalize(&lex)
        .await
        .map_err(|_| FileGuardError::NotFound)?;
    let mut real_allowed = false;
    for root in allowed_roots {
        if let Ok(canon_root) = tokio::fs::canonicalize(root).await
            && real.starts_with(&canon_root)
        {
            real_allowed = true;
            break;
        }
    }
    if !real_allowed {
        return Err(FileGuardError::Forbidden);
    }
    Ok(real)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FileGuardError {
    Forbidden,
    NotFound,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sanitizes_filenames_and_blocks_unc() {
        assert_eq!(safe_name("../../etc/passwd"), "passwd");
        assert_eq!(safe_name("...hidden.wav"), "hidden.wav");
        assert_eq!(safe_name("tamil குரல்.wav"), "tamil______.wav");

        assert!(lexical_abs("relative/file.wav").is_none());
        assert!(lexical_abs(r"\\?\C:\Windows\System32").is_none());
        assert!(lexical_abs(r"\\evil\share\file").is_none());
        assert!(lexical_abs("//evil/share/file").is_none());
        assert_eq!(
            lexical_abs("/tmp/ethiroli/outputs/../outputs/a.wav").unwrap(),
            PathBuf::from("/tmp/ethiroli/outputs/a.wav")
        );
    }
}
