//! Cryptographic bearer token generation, 0o600 persistence, and constant-time matching.

use std::fs;
use std::io;
use std::path::Path;

use base64::Engine as _;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use subtle::ConstantTimeEq;

/// Generate a 32-byte random URL-safe bearer token (43 chars).
pub fn generate() -> Result<String, getrandom::Error> {
    let mut buf = [0u8; 32];
    getrandom::fill(&mut buf)?;
    Ok(URL_SAFE_NO_PAD.encode(buf))
}

/// Write token atomically to disk with restrictive Unix permissions (0o700 dir, 0o600 file).
pub fn write_private(path: &Path, token: &str) -> io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(parent, fs::Permissions::from_mode(0o700))?;
        }
    }
    let tmp = path.with_extension("tmp");
    fs::write(&tmp, token.as_bytes())?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&tmp, fs::Permissions::from_mode(0o600))?;
    }
    fs::rename(&tmp, path)?;
    Ok(())
}

/// Constant-time comparison of an `Authorization: Bearer <t>` header against expected token.
pub fn matches(header_value: Option<&str>, expected: &str) -> bool {
    let Some(raw) = header_value else {
        return false;
    };
    let Some(candidate) = raw.strip_prefix("Bearer ").or_else(|| raw.strip_prefix("bearer ")) else {
        return false;
    };
    let a = candidate.as_bytes();
    let b = expected.as_bytes();
    a.len() == b.len() && bool::from(a.ct_eq(b))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn generates_and_matches_constant_time() {
        let tok = generate().unwrap();
        assert_eq!(tok.len(), 43);
        assert!(matches(Some(&format!("Bearer {tok}")), &tok));
        assert!(!matches(Some(&format!("Bearer {tok}x")), &tok));
        assert!(!matches(Some("Basic abc"), &tok));
        assert!(!matches(None, &tok));
    }
}
