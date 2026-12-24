use std::env;

fn main() {
    println!("cargo:rerun-if-env-changed=LIG_RELEASE_TAG");
    println!("cargo:rerun-if-changed=build.rs");

    let tag = env::var("LIG_RELEASE_TAG").unwrap_or_default();
    let version = if tag.is_empty() {
        String::from("0.0.0-dev")
    } else {
        release_version(&tag).unwrap_or_else(|| {
            panic!("invalid LIG_RELEASE_TAG {tag:?}: expected vMAJOR.MINOR or vMAJOR.MINOR.PATCH");
        })
    };
    println!("cargo:rustc-env=LIG_VERSION={version}");
}

fn release_version(tag: &str) -> Option<String> {
    let parts: Vec<_> = tag.strip_prefix('v')?.split('.').collect();
    if !(2..=3).contains(&parts.len()) {
        return None;
    }
    if !parts.iter().all(|part| {
        !part.is_empty()
            && part.bytes().all(|byte| byte.is_ascii_digit())
            && (part.len() == 1 || !part.starts_with('0'))
            && part.parse::<u32>().is_ok()
    }) {
        return None;
    }
    if parts.len() == 2 {
        Some(format!("{}.{}.0", parts[0], parts[1]))
    } else {
        Some(parts.join("."))
    }
}

#[cfg(test)]
mod tests {
    use super::release_version;

    #[test]
    fn normalize_release_tags() {
        assert_eq!(release_version("v0.5").as_deref(), Some("0.5.0"));
        assert_eq!(release_version("v1.2.3").as_deref(), Some("1.2.3"));
        for tag in ["", "0.5", "v0", "v1.2.3.4", "v01.2", "v1.", "v1.2-beta", "v1.2\n"] {
            assert_eq!(release_version(tag), None, "{tag:?}");
        }
    }
}
