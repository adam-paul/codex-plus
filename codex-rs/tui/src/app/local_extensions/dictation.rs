//! Local dictation belongs to the focused draft. A live preview grows inside the
//! composer until EOF. Only the final text is inserted, as one ordinary edit.
//! Neither cancellation nor streaming changes the draft, undo history or clipboard.
use super::App;
use crate::bottom_pane::BottomPane;
use crate::keymap::KeymapContext;
use crate::tui::Tui;
use crate::tui::TuiEvent;
use crossterm::event::KeyCode;
use crossterm::event::KeyEventKind;
use crossterm::event::KeyModifiers;
use crossterm::event::KeyboardEnhancementFlags as Flags;
use crossterm::event::PopKeyboardEnhancementFlags;
use crossterm::event::PushKeyboardEnhancementFlags;
use ratatui::style::Stylize;
use ratatui::text::Line;
use std::io;
use std::process::Stdio;
use std::sync::Arc;
use std::time::Duration;
use std::time::Instant;
use tokio::io::AsyncBufReadExt;
use tokio::io::BufReader;
use tokio::process::Child;
use tokio::process::Command;
use tokio::sync::mpsc;

const LIMIT: Duration = Duration::from_secs(15 * 60);
const LISTENER: &str = include_str!("../../../../local-dictation/listen.py");

#[derive(serde::Deserialize)]
#[serde(rename_all = "lowercase")]
enum Update {
    Commit(String),
    Partial(String),
    Level(u8),
    Done(bool),
    Error(String),
}

#[derive(Default)]
struct Transcript {
    stable: String,
    partial: String,
}

impl Transcript {
    fn commit(&mut self, words: &str) {
        self.partial.clear();
        if !words.is_empty() {
            if !self.stable.is_empty() {
                self.stable.push(' ');
            }
            self.stable.push_str(words);
        }
    }

    fn preview(&self) -> String {
        match (self.stable.is_empty(), self.partial.is_empty()) {
            (true, _) => self.partial.clone(),
            (_, true) => self.stable.clone(),
            _ => format!("{} {}", self.stable, self.partial),
        }
    }
}

// Zellij forwards F6 auto-repeat as ordinary presses and drops releases. Allow
// for the desktop repeat delay, then stop shortly after the last heartbeat.
// A native release always wins, including before the first repeat.
#[derive(Default)]
struct Hold {
    last_repeat: Option<Instant>,
}

impl Hold {
    fn expired(&self, start: Instant, now: Instant) -> bool {
        match self.last_repeat {
            Some(last) => now.duration_since(last) >= Duration::from_millis(160),
            None => now.duration_since(start) >= Duration::from_millis(800),
        }
    }
}

// Ghostty normally runs with key-up reports disabled in Codex. Request
// them only during a hold and restore the terminal mode on every exit.
struct KeyReports;
impl Drop for KeyReports {
    fn drop(&mut self) {
        let _ = crossterm::execute!(io::stdout(), PopKeyboardEnhancementFlags);
    }
}

pub(super) struct Recording {
    recorder: Child,
    _decoder: Child,
    events: mpsc::Receiver<Update>,
    hold: Option<Hold>,
    reports: Option<KeyReports>,
    started: Instant,
    stopped: Option<Instant>,
    last_audio: Option<Instant>,
    levels: String,
    text: Transcript,
    revision: u64,
    owner: Arc<()>,
    text_changed: bool,
}

impl Recording {
    fn start(hold: bool, revision: u64) -> io::Result<Self> {
        let reports = if hold && !crate::tui::reports_key_releases() {
            crossterm::execute!(
                io::stdout(),
                PushKeyboardEnhancementFlags(
                    Flags::DISAMBIGUATE_ESCAPE_CODES
                        | Flags::REPORT_ALTERNATE_KEYS
                        | Flags::REPORT_EVENT_TYPES
                )
            )?;
            Some(KeyReports)
        } else {
            None
        };
        let python = dirs::home_dir()
            .ok_or_else(|| io::Error::other("No home directory"))?
            .join(".local/share/codex-dictation/venv/bin/python");
        let (pcm, output) = io::pipe()?;
        let recorder = Command::new("pw-record")
            .args([
                "--raw",
                "--rate=16000",
                "--channels=1",
                "--format=s16",
                "--latency=50ms",
                &format!("--sample-count={}", LIMIT.as_secs() * 16000),
                "-",
            ])
            .stdin(Stdio::null())
            .stdout(output)
            .stderr(Stdio::null())
            .kill_on_drop(true)
            .spawn()?;
        let mut decoder = Command::new(python)
            .args(["-I", "-B", "-c", LISTENER])
            .stdin(pcm)
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .kill_on_drop(true)
            .spawn()?;
        let stdout = decoder
            .stdout
            .take()
            .ok_or_else(|| io::Error::other("No decoder output"))?;
        let (tx, events) = mpsc::channel(64);
        tokio::spawn(async move {
            let mut lines = BufReader::new(stdout).lines();
            while let Ok(Some(line)) = lines.next_line().await {
                let Ok(event) = serde_json::from_str::<Update>(&line) else {
                    break;
                };
                if tx.send(event).await.is_err() {
                    break;
                }
            }
        });
        Ok(Self {
            recorder,
            _decoder: decoder,
            events,
            hold: hold.then(Hold::default),
            reports,
            started: Instant::now(),
            stopped: None,
            last_audio: None,
            levels: String::new(),
            text: Transcript::default(),
            revision,
            owner: Arc::new(()),
            text_changed: true,
        })
    }

    fn stop(&mut self) {
        if self.stopped.is_none() {
            self.reports = None;
            self.stopped = Some(Instant::now());
            // Closing the only writer delivers EOF to Whisper after the queued samples.
            let _ = self.recorder.start_kill();
        }
    }

    fn poll(&mut self) -> Result<bool, String> {
        loop {
            match self.events.try_recv() {
                Ok(Update::Level(level)) => {
                    self.last_audio = Some(Instant::now());
                    if self.levels.chars().count() >= 12 {
                        self.levels.remove(0);
                    }
                    self.levels
                        .push(['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'][usize::from(level.min(7))]);
                }
                Ok(Update::Partial(s)) => {
                    self.text.partial = s;
                    self.text_changed = true;
                }
                Ok(Update::Commit(s)) => {
                    self.text.commit(&s);
                    self.text_changed = true;
                }
                Ok(Update::Done(true)) if self.last_audio.is_some() => return Ok(true),
                Ok(Update::Done(_)) => return Err("No audio from PipeWire".into()),
                Ok(Update::Error(s)) => return Err(s),
                Err(mpsc::error::TryRecvError::Disconnected) => {
                    return Err("Whisper worker exited".into());
                }
                Err(mpsc::error::TryRecvError::Empty) => break,
            }
        }
        if self.started.elapsed() >= LIMIT
            || self
                .hold
                .as_ref()
                .is_some_and(|h| h.expired(self.started, Instant::now()))
        {
            self.stop();
        }
        if let Some(stop) = self.stopped {
            if stop.elapsed() > Duration::from_secs(20) {
                return Err("Whisper timed out".into());
            }
        } else if self.last_audio.unwrap_or(self.started).elapsed() > Duration::from_secs(8) {
            return Err("No audio from PipeWire".into());
        }
        Ok(false)
    }

    fn update_preview(&mut self, pane: &mut BottomPane) {
        let elapsed = self
            .stopped
            .unwrap_or_else(Instant::now)
            .duration_since(self.started)
            .as_secs();
        let label = if self.stopped.is_some() {
            "◌ Finishing".yellow()
        } else if self.last_audio.is_none() {
            "◌ Starting".yellow()
        } else {
            "● Recording".red().bold()
        };
        let action = if self.stopped.is_some() {
            ""
        } else if self.hold.is_some() {
            "Release F6 · "
        } else {
            "F5 or Enter stop · "
        };
        let status = Line::from(vec![
            label,
            format!(
                "  {:02}:{:02}/{:02}:00  ",
                elapsed / 60,
                elapsed % 60,
                LIMIT.as_secs() / 60
            )
            .into(),
            format!("{:▁<12}", self.levels).cyan(),
            format!("  {action}Esc cancel").dim(),
        ]);
        let edit = std::mem::take(&mut self.text_changed).then(|| {
            let words = self.text.preview();
            if words.is_empty() {
                String::new()
            } else {
                spaced(
                    &pane.composer_text(),
                    pane.dictation_composer().current_cursor(),
                    &words,
                )
            }
        });
        pane.dictation_composer()
            .preview_dictation(&self.owner, status, edit.as_deref());
    }
}

impl App {
    pub(in crate::app) fn handle_dictation(&mut self, tui: &Tui, event: &TuiEvent) -> bool {
        let trigger = match event {
            TuiEvent::Key(key)
                if key.kind == KeyEventKind::Press
                    && key.modifiers.is_empty()
                    && matches!(key.code, KeyCode::F(5 | 6)) =>
            {
                Some(key.code)
            }
            _ => None,
        };
        if self.thread_views.local_extensions.recording.is_none() && trigger.is_none() {
            return false;
        }
        let eligible = self.overlay.is_none()
            && !self.workspace_center_owns_input()
            && !self.sidebar_has_focus()
            && self.chat_widget.can_launch_external_editor()
            && !self.chat_widget.realtime_conversation_is_running()
            && self.voice_owner_thread_id().is_none()
            && self
                .active_keymap_contexts()
                .contains(KeymapContext::Composer);
        let Some(mut recording) = self.thread_views.local_extensions.recording.take() else {
            if !eligible {
                return false;
            }
            self.chat_widget.flush_pending_composer_input();
            match Recording::start(
                trigger == Some(KeyCode::F(6)),
                self.chat_widget.composer_text_revision(),
            ) {
                Ok(mut recording) => {
                    recording.update_preview(self.chat_widget.dictation_pane());
                    self.thread_views.local_extensions.recording = Some(recording);
                }
                Err(e) => self.dictation_notice(format!("Cannot start dictation: {e}")),
            }
            tui.frame_requester().schedule_frame();
            return true;
        };
        let input = matches!(
            event,
            TuiEvent::Key(_) | TuiEvent::Paste(_) | TuiEvent::Mouse(_)
        );
        if !eligible
            || !self
                .chat_widget
                .dictation_pane()
                .dictation_composer()
                .owns_dictation(&recording.owner)
            || recording.revision != self.chat_widget.composer_text_revision()
        {
            self.chat_widget
                .dictation_pane()
                .dictation_composer()
                .clear_dictation();
            tui.frame_requester().schedule_frame();
            return input;
        }
        if let TuiEvent::Key(key) = event {
            if key.kind == KeyEventKind::Press
                && (key.code == KeyCode::Esc
                    || (key.code == KeyCode::Char('c') && key.modifiers == KeyModifiers::CONTROL))
            {
                self.dictation_notice("Dictation cancelled".into());
                return true;
            }
            if trigger == Some(KeyCode::F(5))
                || (key.kind == KeyEventKind::Press
                    && key.code == KeyCode::Enter
                    && key.modifiers.is_empty())
            {
                recording.stop();
            } else if key.code == KeyCode::F(6)
                && let Some(hold) = &mut recording.hold
            {
                match key.kind {
                    KeyEventKind::Release => recording.stop(),
                    KeyEventKind::Press | KeyEventKind::Repeat => {
                        hold.last_repeat = Some(Instant::now())
                    }
                }
            }
        }
        if matches!(event, TuiEvent::FocusLost | TuiEvent::Resume) {
            recording.stop();
        }
        match recording.poll() {
            Ok(false) => {
                recording.update_preview(self.chat_widget.dictation_pane());
                let frame_ms = if recording.hold.is_some() && recording.stopped.is_none() {
                    40
                } else {
                    90
                };
                self.thread_views.local_extensions.recording = Some(recording);
                tui.frame_requester()
                    .schedule_frame_in(Duration::from_millis(frame_ms));
            }
            Ok(true) => {
                let text = &recording.text.stable;
                if text.is_empty() {
                    self.dictation_notice("No speech detected".into());
                } else {
                    let pane = self.chat_widget.dictation_pane();
                    pane.dictation_composer().clear_dictation();
                    let draft = pane.composer_text();
                    let cursor = pane.dictation_composer().current_cursor();
                    let spoken = spaced(&draft, cursor, text);
                    pane.insert_str(&spoken);
                }
            }
            Err(message) => self.dictation_notice(message),
        }
        input
    }

    fn dictation_notice(&mut self, message: String) {
        self.chat_widget
            .dictation_pane()
            .dictation_composer()
            .clear_dictation();
        self.chat_widget
            .dictation_pane()
            .show_footer_flash(Line::from(message), Duration::from_secs(4));
        self.chat_widget.request_redraw();
    }
}

fn spaced(draft: &str, cursor: usize, text: &str) -> String {
    let (left, right) = draft.split_at(cursor);
    let before = if left.ends_with(char::is_alphanumeric) || left.ends_with(['.', '?', '!', ',']) {
        " "
    } else {
        ""
    };
    let after = if right.starts_with(char::is_alphanumeric) {
        " "
    } else {
        ""
    };
    format!("{before}{text}{after}")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn release_fallback_allows_repeat_delay_then_expires() {
        let start = Instant::now();
        let mut hold = Hold::default();
        let at = |ms| start + Duration::from_millis(ms);
        assert!(!hold.expired(start, at(600)));
        assert!(hold.expired(start, at(800)));
        hold.last_repeat = Some(at(1200));
        assert!(!hold.expired(start, at(1310)));
        assert!(hold.expired(start, at(1360)));
    }

    #[test]
    fn spacing_at_cursor() {
        let mut draft = String::from("a b");
        draft.insert_str(2, &spaced(&draft, 2, "word"));
        assert_eq!(draft, "a word b");
        assert_eq!(spaced("café", 5, "oui"), " oui");
        assert_eq!(spaced("", 0, "a"), "a");
    }

    #[test]
    fn partial_is_replaced_and_long_text_is_retained() {
        let mut t = Transcript {
            partial: "stale".into(),
            ..Default::default()
        };
        t.commit(&"é".repeat(1100));
        t.commit("next");
        assert_eq!(t.preview().chars().count(), 1105);
        assert!(t.preview().ends_with(" next"));
        assert!(!t.preview().contains("stale"));
    }
}
