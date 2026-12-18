//! Fork integration for the focused composer and explicit document opens.
//! Keep one recording across all views. A parked view must never own a live microphone.
//! The preview stays in the composer so it can read the draft without exposing it here.

use super::App;

#[cfg(target_os = "linux")]
mod desktop_links;
mod dictation;

#[derive(Default)]
pub(super) struct LocalExtensions {
    recording: Option<dictation::Recording>,
}

#[cfg(target_os = "linux")]
impl App {
    pub(super) async fn open_local_document(
        &mut self,
        server: &crate::app_server_session::AppServerSession,
        path: &codex_utils_path_uri::PathUri,
        location: Option<&crate::markdown_render::SourceLocation>,
        focus: bool,
    ) -> bool {
        focus
            && location.is_none()
            && !server.uses_remote_workspace()
            && desktop_links::open(path, self.chat_widget.event_sender()).await
    }
}
