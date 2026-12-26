use crate::Result;
use image::{ImageEncoder, RgbImage};
use std::{
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::mpsc,
    time::{Duration, Instant},
};
pub fn validate_lang(s: &str) -> Result<()> {
    if s.is_empty()
        || s.len() > 80
        || s.split('+')
            .any(|p| p.is_empty() || !p.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_'))
    {
        return Err("Invalid Tesseract language code".into());
    }
    Ok(())
}
pub fn engine(lang: &str) -> Result<PathBuf> {
    validate_lang(lang)?;
    let name = if cfg!(windows) {
        "tesseract.exe"
    } else {
        "tesseract"
    };
    for d in std::env::split_paths(&std::env::var_os("PATH").unwrap_or_default()) {
        if !d.is_absolute() {
            continue;
        }
        let p = d.join(name);
        if let Ok(p) = p.canonicalize() {
            if p.is_file() {
                return Ok(p);
            }
        }
    }
    Err("Trusted local Tesseract not found on PATH; manual/filename mode remains available".into())
}
pub fn run(
    image: &RgbImage,
    exe: &Path,
    lang: &str,
    tsv: bool,
    timeout: u64,
    cancel: &impl Fn() -> bool,
) -> Result<String> {
    validate_lang(lang)?;
    if !(1..=60).contains(&timeout) {
        return Err("OCR timeout must be 1–60 seconds".into());
    }
    if cancel() {
        return Err("Cancelled".into());
    }
    let mut input = vec![];
    image::codecs::png::PngEncoder::new(&mut input).write_image(
        image.as_raw(),
        image.width(),
        image.height(),
        image::ExtendedColorType::Rgb8,
    )?;
    if cancel() {
        return Err("Cancelled".into());
    }
    let mut cmd = Command::new(exe);
    cmd.args(["stdin", "stdout", "-l", lang, "--psm", "11"]);
    if tsv {
        cmd.arg("tsv");
    }
    cmd.stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    let mut child = cmd.spawn().map_err(|_| "OCR engine failed to start")?;
    let mut stdin = child.stdin.take().unwrap();
    let stdout = child.stdout.take().unwrap();
    let (tx, rx) = mpsc::channel();
    let (txw, rxw) = mpsc::channel();
    std::thread::spawn(move || {
        let res = stdin.write_all(&input);
        drop(stdin);
        let _ = txw.send(res.is_ok());
    });
    std::thread::spawn(move || {
        let mut buf = vec![];
        let ok = stdout
            .take(8 * 1024 * 1024 + 1)
            .read_to_end(&mut buf)
            .is_ok();
        let _ = tx.send(if ok && buf.len() <= 8 * 1024 * 1024 {
            Some(buf)
        } else {
            None
        });
    });
    let deadline = Instant::now() + Duration::from_secs(timeout);
    let mut data = None;
    let mut wrote = None;
    let res = loop {
        if cancel() {
            break Err("Cancelled".into());
        }
        if Instant::now() >= deadline {
            break Err("ocr_timeout".into());
        }
        if data.is_none() {
            match rx.try_recv() {
                Ok(Some(b)) => data = Some(b),
                Ok(None) | Err(mpsc::TryRecvError::Disconnected) => {
                    break Err("OCR output limit or read error".into())
                }
                _ => {}
            }
        }
        if wrote.is_none() {
            if let Ok(v) = rxw.try_recv() {
                wrote = Some(v)
            }
        }
        match child.try_wait() {
            Ok(Some(status)) => {
                if !status.success() {
                    break Err("ocr_failed".into());
                }
                if let (Some(b), Some(true)) = (&data, wrote) {
                    break Ok(String::from_utf8_lossy(b).into_owned());
                }
                if wrote == Some(false) {
                    break Err("OCR input write failed".into());
                }
            }
            Ok(None) => {}
            Err(_) => break Err("OCR wait failed".into()),
        }
        std::thread::sleep(Duration::from_millis(20));
    };
    if child.try_wait().ok().flatten().is_none() {
        let _ = child.kill();
        let _ = child.wait();
    }
    res
}
