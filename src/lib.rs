pub mod common;
pub mod imageinput;
pub mod ocr;
use image::RgbImage;
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::{Path, PathBuf},
};
use unicode_casefold::UnicodeCaseFold;
pub type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;
fn linked(m: &fs::Metadata) -> bool {
    if m.file_type().is_symlink() {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if m.file_attributes() & 0x400 != 0 {
            return true;
        }
    }
    false
}
pub fn safe_text(c: char) -> bool {
    !c.is_control()
        && !matches!(c,'\u{00ad}'|'\u{061c}'|'\u{180e}'|'\u{200b}'..='\u{200f}'|'\u{202a}'..='\u{202e}'|'\u{2060}'..='\u{206f}'|'\u{feff}')
}
pub fn normalize(s: &str) -> String {
    s.chars()
        .map(|c| if safe_text(c) { c } else { ' ' })
        .collect::<String>()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}
pub fn display_path(s: &str) -> String {
    s.chars()
        .map(|c| {
            if safe_text(c) {
                c.to_string()
            } else {
                format!("\\u{:04x}", c as u32)
            }
        })
        .collect()
}
fn fold(s: &str) -> String {
    s.case_fold().collect()
}
pub fn terms(query: &str) -> Result<Vec<String>> {
    if query.chars().count() > 256 {
        return Err("Query must be 2–256 characters".into());
    }
    let q = normalize(query);
    let mut parts = vec![];
    let mut current = String::new();
    let mut quote = None;
    let mut escape = false;
    for c in q.chars() {
        if escape {
            current.push(c);
            escape = false;
            continue;
        }
        if c == '\\' && quote != Some('\'') {
            escape = true;
            continue;
        }
        if let Some(ch) = quote {
            if c == ch {
                quote = None
            } else {
                current.push(c)
            }
        } else if c == '"' || c == '\'' {
            quote = Some(c)
        } else if c.is_whitespace() {
            if !current.is_empty() {
                parts.push(fold(&normalize(&current)));
                current.clear();
            }
        } else {
            current.push(c)
        }
    }
    if quote.is_some() || escape {
        return Err("Unclosed quote or escape".into());
    }
    if !current.is_empty() {
        parts.push(fold(&normalize(&current)))
    }
    let mut seen = BTreeSet::new();
    parts.retain(|p| !p.is_empty() && seen.insert(p.clone()));
    if parts.is_empty() || parts.len() > 12 || !parts.iter().any(|p| p.chars().count() >= 2) {
        return Err("Use 1–12 terms, at least one with two characters".into());
    }
    Ok(parts)
}
pub fn excerpt(text: &str, terms: &[String]) -> String {
    let f = fold(text);
    let Some(offset) = terms.iter().filter_map(|t| f.find(t)).min() else {
        return String::new();
    };
    let mut n = 0;
    let mut original = 0;
    for (i, c) in text.chars().enumerate() {
        n += c
            .to_string()
            .case_fold()
            .map(|c| c.len_utf8())
            .sum::<usize>();
        if offset < n {
            original = i;
            break;
        }
    }
    let left = original.saturating_sub(44);
    let total = text.chars().count();
    let right = (left + 160).min(total);
    format!(
        "{}{}{}",
        if left > 0 { "…" } else { "" },
        text.chars()
            .skip(left)
            .take(right - left)
            .collect::<String>(),
        if right < total { "…" } else { "" }
    )
}
#[derive(Clone, Debug)]
pub struct Record {
    pub relative: PathBuf,
    pub text: String,
    signature: imageinput::Signature,
}
#[derive(Clone, Serialize, Debug)]
pub struct Match {
    #[serde(skip)]
    pub relative: PathBuf,
    pub file: String,
    pub snippet: String,
    pub source: String,
    #[serde(skip)]
    pub score: usize,
}
#[derive(Clone, Default, Debug, Serialize)]
pub struct Stats {
    pub indexed_files: usize,
    pub scanned_candidates: usize,
    pub ocr_completed: usize,
    pub indexed_text_chars: usize,
    pub skipped: BTreeMap<String, usize>,
    pub limited: bool,
}
pub struct Index {
    root: PathBuf,
    records: Vec<Record>,
    pub stats: Stats,
}
impl Index {
    pub fn search(&self, query: &str, limit: usize, show_excerpts: bool) -> Result<Vec<Match>> {
        let t = terms(query)?;
        if !(1..=200).contains(&limit) {
            return Err("Result limit 1–200".into());
        }
        let mut out = vec![];
        for r in &self.records {
            let name = fold(&r.relative.to_string_lossy().replace('\\', "/"));
            let body = fold(&r.text);
            if !t.iter().all(|t| name.contains(t) || body.contains(t)) {
                continue;
            }
            let n = t.iter().filter(|t| name.contains(*t)).count();
            let o: Vec<_> = t.iter().filter(|t| body.contains(*t)).cloned().collect();
            let source = if n > 0 && !o.is_empty() {
                "filename + OCR"
            } else if n > 0 {
                "filename"
            } else {
                "OCR"
            };
            out.push(Match {
                relative: r.relative.clone(),
                file: display_path(&r.relative.to_string_lossy()),
                snippet: if show_excerpts {
                    excerpt(&r.text, &o)
                } else {
                    String::new()
                },
                source: source.into(),
                score: 3 * n + o.len(),
            });
        }
        out.sort_by_key(|r| (std::cmp::Reverse(r.score), fold(&r.file), r.file.clone()));
        out.truncate(limit);
        Ok(out)
    }
    pub fn preview(&self, relative: &Path) -> Result<RgbImage> {
        let r = self
            .records
            .iter()
            .find(|r| r.relative == relative)
            .ok_or("Not indexed")?;
        let p = self.root.join(relative);
        safe_image(&p, &self.root, 32 * 1024 * 1024, &r.signature)
    }
}
#[derive(Clone, Debug)]
pub struct Options {
    pub ocr: bool,
    pub language: String,
    pub recursive: bool,
    pub max_files: usize,
    pub max_mib: u64,
    pub timeout: u64,
}
impl Default for Options {
    fn default() -> Self {
        Self {
            ocr: false,
            language: "eng".into(),
            recursive: false,
            max_files: 200,
            max_mib: 16,
            timeout: 20,
        }
    }
}
fn path_checked(path: &Path, root: &Path) -> Result<()> {
    if !path.canonicalize()?.starts_with(root) {
        return Err("Outside selected root".into());
    }
    let rel = path.strip_prefix(root)?;
    let mut cur = root.to_owned();
    if linked(&fs::symlink_metadata(&cur)?) {
        return Err("Linked root".into());
    }
    for c in rel.components() {
        match c {
            std::path::Component::Normal(s) => cur.push(s),
            _ => return Err("Invalid relative path".into()),
        }
        if linked(&fs::symlink_metadata(&cur)?) {
            return Err("Linked path".into());
        }
    }
    Ok(())
}
fn safe_image(
    path: &Path,
    root: &Path,
    max_bytes: u64,
    signature: &imageinput::Signature,
) -> Result<RgbImage> {
    path_checked(path, root)?;
    if imageinput::source_stat(path, max_bytes)?.0 != *signature {
        return Err("Indexed image changed".into());
    }
    let im = imageinput::open_image(path, max_bytes, 16_000_000, 12000, false)?;
    path_checked(path, root)?;
    if im.signature != *signature || imageinput::source_stat(path, max_bytes)?.0 != *signature {
        return Err("Indexed image changed".into());
    }
    Ok(common::clean(im.image))
}
fn skip(s: &mut Stats, key: &str) {
    *s.skipped.entry(key.into()).or_insert(0) += 1;
}
pub fn build(
    folder: &Path,
    o: &Options,
    cancel: &impl Fn() -> bool,
    progress: &impl Fn(&Stats),
) -> Result<Index> {
    if !(1..=1000).contains(&o.max_files)
        || !(1..=32).contains(&o.max_mib)
        || !(1..=60).contains(&o.timeout)
    {
        return Err("Invalid index limits".into());
    }
    let m = fs::symlink_metadata(folder)?;
    if linked(&m) || !m.is_dir() {
        return Err("Choose a real directory, not link".into());
    }
    let root = folder.canonicalize()?;
    let exe = if o.ocr {
        Some(ocr::engine(&o.language)?)
    } else {
        None
    };
    let mut records = vec![];
    let mut stats = Stats::default();
    let mut stack = vec![(root.clone(), 0u32)];
    let mut visited = 0;
    while let Some((dir, depth)) = stack.pop() {
        if cancel() {
            return Err("Cancelled".into());
        }
        if path_checked(&dir, &root).is_err() {
            skip(&mut stats, "linked_or_changed_directory");
            continue;
        }
        let listing = match fs::read_dir(&dir) {
            Ok(v) => v,
            Err(_) => {
                skip(&mut stats, "inaccessible_directory");
                continue;
            }
        };
        let mut children = vec![];
        for ent in listing {
            if cancel() {
                return Err("Cancelled".into());
            }
            if visited >= 20000 {
                stats.limited = true;
                break;
            }
            visited += 1;
            match ent {
                Ok(e) => children.push(e),
                Err(_) => skip(&mut stats, "inaccessible_entry"),
            }
        }
        children.sort_by_key(|e| (fold(&e.file_name().to_string_lossy()), e.file_name()));
        for e in children {
            if cancel() {
                return Err("Cancelled".into());
            }
            if stats.scanned_candidates >= o.max_files {
                stats.limited = true;
                break;
            }
            let path = e.path();
            let m = match fs::symlink_metadata(&path) {
                Ok(m) => m,
                Err(_) => {
                    skip(&mut stats, "inaccessible_entry");
                    continue;
                }
            };
            if linked(&m) {
                skip(&mut stats, "linked_path");
                continue;
            }
            if m.is_dir() {
                if o.recursive && depth < 32 {
                    stack.push((path, depth + 1))
                } else if o.recursive {
                    skip(&mut stats, "depth_limit")
                }
                continue;
            }
            if !m.is_file()
                || !matches!(
                    path.extension()
                        .and_then(|e| e.to_str())
                        .unwrap_or("")
                        .to_ascii_lowercase()
                        .as_str(),
                    "png" | "jpg" | "jpeg" | "webp" | "bmp" | "gif" | "tif" | "tiff" | "avif"
                )
            {
                continue;
            }
            stats.scanned_candidates += 1;
            let signature = imageinput::sig(&m);
            let mut body = String::new();
            if let Some(exe) = &exe {
                let left = 2_000_000usize.saturating_sub(stats.indexed_text_chars);
                if left == 0 {
                    skip(&mut stats, "text_budget")
                } else if m.len() > o.max_mib * 1024 * 1024 {
                    skip(&mut stats, "file_size_limit")
                } else {
                    match safe_image(&path, &root, o.max_mib * 1024 * 1024, &signature) {
                        Ok(im) => match ocr::run(&im, exe, &o.language, false, o.timeout, cancel) {
                            Ok(t) => {
                                body = normalize(&t).chars().take(left.min(32000)).collect();
                                stats.ocr_completed += 1;
                                stats.indexed_text_chars += body.chars().count()
                            }
                            Err(err) => {
                                if cancel() {
                                    return Err("Cancelled".into());
                                }
                                skip(
                                    &mut stats,
                                    if err.to_string() == "ocr_timeout" {
                                        "ocr_timeout"
                                    } else {
                                        "ocr_failed"
                                    },
                                )
                            }
                        },
                        Err(_) => skip(&mut stats, "unreadable_or_changed_image"),
                    }
                }
            }
            records.push(Record {
                relative: path.strip_prefix(&root)?.to_owned(),
                text: body,
                signature,
            });
            stats.indexed_files = records.len();
            progress(&stats);
        }
        if stats.scanned_candidates >= o.max_files || visited >= 20000 {
            stats.limited = true;
            break;
        }
    }
    if cancel() {
        return Err("Cancelled".into());
    }
    Ok(Index {
        root,
        records,
        stats,
    })
}
