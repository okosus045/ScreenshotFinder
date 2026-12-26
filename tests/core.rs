use image::RgbImage;
use screenshotfinder::*;
use std::path::{Path, PathBuf};
fn build_names(p: &Path) -> Index {
    build(p, &Options::default(), &|| false, &|_| {}).unwrap()
}
#[test]
fn filename_only() {
    let d = tempfile::tempdir().unwrap();
    std::fs::write(d.path().join("screenshot.png"), b"not an image").unwrap();
    let i = build_names(d.path());
    assert_eq!(i.stats.indexed_files, 1);
    assert_eq!(i.stats.ocr_completed, 0);
    assert_eq!(i.search("SCREEN", 10, false).unwrap()[0].source, "filename");
    assert!(i.preview(Path::new("screenshot.png")).is_err())
}
#[test]
fn query_casefold() {
    let d = tempfile::tempdir().unwrap();
    std::fs::write(d.path().join("Straße Test.png"), b"fake").unwrap();
    let i = build_names(d.path());
    assert_eq!(i.search("\"STRASSE Test\"", 5, false).unwrap().len(), 1);
    assert_eq!(terms("Hi hi").unwrap(), vec!["hi"]);
    assert!(i.search("no match", 5, false).unwrap().is_empty())
}
#[test]
fn invalid_query() {
    for q in ["", "x", "\"unclosed", "\\"] {
        assert!(terms(q).is_err())
    }
    assert!(terms(&"x".repeat(257)).is_err())
}
#[test]
fn snippet_unicode() {
    let s = format!("{}Straße Test{}", "x".repeat(70), "y".repeat(200));
    let t = excerpt(&s, &["strasse".into()]);
    assert!(t.contains("Straße"));
    assert!(t.chars().count() <= 162);
    assert!(t.starts_with('…'))
}
#[test]
fn controls() {
    assert_eq!(normalize("test\u{202e}\x1b x"), "test x");
    assert_eq!(display_path("a\u{202e}b"), "a\\u202eb")
}
#[test]
fn recursive() {
    let d = tempfile::tempdir().unwrap();
    std::fs::create_dir(d.path().join("sub")).unwrap();
    std::fs::write(d.path().join("one.png"), b"x").unwrap();
    std::fs::write(d.path().join("sub/two.png"), b"x").unwrap();
    assert_eq!(build_names(d.path()).stats.indexed_files, 1);
    let i = build(
        d.path(),
        &Options {
            recursive: true,
            ..Default::default()
        },
        &|| false,
        &|_| {},
    )
    .unwrap();
    assert_eq!(i.stats.indexed_files, 2)
}
#[cfg(unix)]
#[test]
fn symlink_skips() {
    let d = tempfile::tempdir().unwrap();
    let o = tempfile::tempdir().unwrap();
    std::fs::write(o.path().join("secret.png"), b"private").unwrap();
    std::os::unix::fs::symlink(o.path().join("secret.png"), d.path().join("linked.png")).unwrap();
    std::os::unix::fs::symlink(o.path(), d.path().join("sub")).unwrap();
    let i = build(
        d.path(),
        &Options {
            recursive: true,
            ..Default::default()
        },
        &|| false,
        &|_| {},
    )
    .unwrap();
    assert_eq!(i.stats.indexed_files, 0);
    assert_eq!(i.stats.skipped["linked_path"], 2)
}
#[test]
fn cap_cancel() {
    let d = tempfile::tempdir().unwrap();
    for i in 0..5 {
        std::fs::write(d.path().join(format!("{i}.png")), b"fake").unwrap();
    }
    let i = build(
        d.path(),
        &Options {
            max_files: 2,
            ..Default::default()
        },
        &|| false,
        &|_| {},
    )
    .unwrap();
    assert_eq!(i.stats.indexed_files, 2);
    assert!(i.stats.limited);
    assert!(build(d.path(), &Options::default(), &|| true, &|_| {}).is_err())
}
#[test]
fn preview_changed() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("a.png");
    RgbImage::new(4, 4).save(&p).unwrap();
    let i = build_names(d.path());
    assert_eq!(i.preview(Path::new("a.png")).unwrap().dimensions(), (4, 4));
    assert!(i.preview(Path::new("../a.png")).is_err());
    RgbImage::new(5, 5).save(&p).unwrap();
    assert!(i.preview(Path::new("a.png")).is_err())
}
#[test]
fn stats_private() {
    let d = tempfile::tempdir().unwrap();
    std::fs::write(d.path().join("private-name.png"), b"x").unwrap();
    let i = build_names(d.path());
    assert!(!serde_json::to_string(&i.stats)
        .unwrap()
        .contains("private-name"));
}
#[test]
fn cli() {
    let p = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("examples/screenshots");
    let r = std::process::Command::new(env!("CARGO_BIN_EXE_screenshotfinder"))
        .arg(&p)
        .args(["--query", "capture-002", "--json"])
        .output()
        .unwrap();
    assert!(r.status.success());
    let s = String::from_utf8(r.stdout).unwrap();
    assert!(s.contains("capture-002"));
    assert!(!s.contains("capture-001"));
    assert!(
        !std::process::Command::new(env!("CARGO_BIN_EXE_screenshotfinder"))
            .arg(p)
            .output()
            .unwrap()
            .status
            .success()
    )
}
#[test]
fn real_ocr_if_installed() {
    if ocr::engine("eng").is_err() {
        return;
    }
    let p = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("examples/screenshots");
    let i = build(
        &p,
        &Options {
            ocr: true,
            ..Default::default()
        },
        &|| false,
        &|_| {},
    )
    .unwrap();
    assert_eq!(i.stats.ocr_completed, 3);
    let r = i.search("\"gateway diagnostics\"", 10, false).unwrap();
    assert_eq!(r.len(), 1);
    assert!(r[0].file.contains("capture-001"));
    assert!(r[0].snippet.is_empty());
    assert!(i.search("gateway", 10, true).unwrap()[0]
        .snippet
        .to_lowercase()
        .contains("gateway"))
}
#[cfg(unix)]
#[test]
fn timeout_reaps_child() {
    use std::os::unix::fs::PermissionsExt;
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("fake-ocr");
    std::fs::write(&p, b"#!/bin/sh\nexec /bin/sleep 20\n").unwrap();
    std::fs::set_permissions(&p, std::fs::Permissions::from_mode(0o700)).unwrap();
    let start = std::time::Instant::now();
    assert!(ocr::run(&RgbImage::new(2, 2), &p, "eng", false, 1, &|| false).is_err());
    assert!(start.elapsed() < std::time::Duration::from_secs(5));
}
