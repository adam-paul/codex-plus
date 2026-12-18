//! Local fork only. Explicit user opens arrive here after Codex resolves the thread path.
//! Model-requested previews go straight to open_document_tab and never launch a viewer.

use crate::app_event::AppEvent;
use crate::app_event_sender::AppEventSender;
use crate::history_cell;
use codex_utils_path_uri::PathUri;
use std::env;
use std::os::unix::fs::PermissionsExt;
use std::path::PathBuf;
use std::process::Stdio;
use tokio::process::Command;

const DESKTOP_FORMATS: &[&str] = &[
    "pdf", "html", "htm", "zip", "docx", "xlsx", "pptx", "odt", "ods", "odp",
];

async fn desktop_file(path: &PathUri) -> Option<PathBuf> {
    let native = path.to_abs_path().ok()?;
    let extension = native.as_path().extension()?.to_str()?;
    if !DESKTOP_FORMATS
        .iter()
        .any(|ext| ext.eq_ignore_ascii_case(extension))
    {
        return None;
    }

    // A link named report.pdf could point to a launcher or a different document type.
    let target = tokio::fs::canonicalize(native.as_path()).await.ok()?;
    if !target
        .extension()?
        .to_str()?
        .eq_ignore_ascii_case(extension)
    {
        return None;
    }
    let meta = tokio::fs::metadata(&target).await.ok()?;
    (meta.is_file() && meta.permissions().mode() & 0o111 == 0).then_some(target)
}

/// Decline to the existing sidebar when no local viewer can be started.
pub(super) async fn open(path: &PathUri, events: &AppEventSender) -> bool {
    if env::var_os("CODEX_DESKTOP_LINKS").is_some_and(|value| value == "0")
        || (env::var_os("DISPLAY").is_none() && env::var_os("WAYLAND_DISPLAY").is_none())
    {
        return false;
    }
    let Some(file) = desktop_file(path).await else {
        return false;
    };
    let Ok(mut child) = Command::new("/usr/bin/gio")
        .arg("open")
        .arg(&file)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    else {
        return false;
    };
    let events = events.clone();
    tokio::spawn(async move {
        if !matches!(child.wait().await, Ok(status) if status.success()) {
            events.send(AppEvent::InsertHistoryCell(Box::new(
                history_cell::new_error_event(format!(
                    "Could not open {} in the default desktop app.",
                    file.display()
                )),
            )));
        }
    });
    true
}

#[cfg(test)]
mod tests {
    use super::*;
    use pretty_assertions::assert_eq;
    use std::fs;
    use std::os::unix::fs::symlink;
    use url::Url;

    #[tokio::test]
    async fn desktop_links_only_accept_local_documents() -> std::io::Result<()> {
        let dir = tempfile::tempdir()?;
        let root = dir.path().canonicalize()?;
        let uri =
            |name: &str| PathUri::try_from(Url::from_file_path(root.join(name)).unwrap()).unwrap();
        for name in [
            "report #2 & 50%.PDF",
            "index.html",
            "bundle.zip",
            "slides.pptx",
        ] {
            fs::write(root.join(name), "fixture")?;
            assert_eq!(desktop_file(&uri(name)).await, Some(root.join(name)));
        }
        for name in [
            "code.rs",
            "notes.md",
            "image.png",
            "run.desktop",
            "report.pdf.sh",
        ] {
            fs::write(root.join(name), "fixture")?;
            assert_eq!(desktop_file(&uri(name)).await, None);
        }
        symlink("run.desktop", root.join("fake.pdf"))?;
        fs::create_dir(root.join("folder.zip"))?;
        fs::write(root.join("executable.pdf"), "fixture")?;
        fs::set_permissions(
            root.join("executable.pdf"),
            fs::Permissions::from_mode(0o755),
        )?;
        for name in ["fake.pdf", "folder.zip", "executable.pdf", "missing.pdf"] {
            assert_eq!(desktop_file(&uri(name)).await, None);
        }
        Ok(())
    }
}
