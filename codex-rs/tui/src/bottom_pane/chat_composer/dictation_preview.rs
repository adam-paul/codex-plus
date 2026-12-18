//! Transient speech preview kept independent of the editable draft.

use super::ChatComposer;
use crate::bottom_pane::textarea::TextArea;
use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use ratatui::style::Stylize;
use ratatui::text::Line;
use ratatui::widgets::StatefulWidgetRef;
use ratatui::widgets::Widget;
use std::sync::Arc;

pub(super) struct DictationPreview {
    owner: std::sync::Weak<()>,
    status: Line<'static>,
    textarea: TextArea,
}

impl ChatComposer {
    pub(super) fn draft_or_preview_height(&self, width: u16) -> u16 {
        match self.live_dictation() {
            Some(preview) => preview.textarea.desired_height(width).saturating_add(1),
            None => self.draft.textarea.desired_height(width),
        }
    }

    pub(super) fn live_dictation(&self) -> Option<&DictationPreview> {
        self.dictation
            .as_deref()
            .filter(|p| p.owner.strong_count() > 0)
    }

    pub(crate) fn owns_dictation(&self, owner: &Arc<()>) -> bool {
        self.live_dictation()
            .is_some_and(|p| p.owner.ptr_eq(&Arc::downgrade(owner)))
    }

    pub(crate) fn clear_dictation(&mut self) {
        self.dictation = None;
    }

    pub(crate) fn preview_dictation(
        &mut self,
        owner: &Arc<()>,
        status: Line<'static>,
        edit: Option<&str>,
    ) {
        if !self.owns_dictation(owner) {
            self.dictation = Some(Box::new(DictationPreview {
                owner: Arc::downgrade(owner),
                status: Line::default(),
                textarea: TextArea::new(),
            }));
        }
        let preview = self.dictation.as_deref_mut().expect("created above");
        preview.status = status;
        // Meter ticks leave the wrap cache intact. Rebuild only on a new speech hypothesis.
        if let Some(edit) = edit {
            let draft = &self.draft.textarea;
            preview
                .textarea
                .set_text_with_elements(draft.text(), &draft.text_elements());
            preview.textarea.set_cursor(draft.cursor());
            if !edit.is_empty() {
                preview
                    .textarea
                    .insert_str_at_target(draft.edit_target(), edit);
            }
        }
    }
}

impl DictationPreview {
    pub(super) fn render(
        &self,
        composer_rect: Rect,
        textarea_rect: Rect,
        buf: &mut Buffer,
        mask_char: Option<char>,
    ) {
        // Use the same wrap, cursor-follow and clipping policy as the editable draft.
        let mut state = crate::bottom_pane::TextAreaState::default();
        if let Some(mask) = mask_char {
            self.textarea
                .render_ref_masked(textarea_rect, buf, &mut state, mask);
        } else if self.textarea.text().is_empty() {
            "Listening…".dim().render(textarea_rect, buf);
        } else {
            StatefulWidgetRef::render_ref(&(&self.textarea), textarea_rect, buf, &mut state);
        }
        if composer_rect.height >= 4 {
            let status = Rect::new(textarea_rect.x, composer_rect.y + 1, textarea_rect.width, 1);
            self.status.clone().render(status, buf);
        }
        if state.scroll > 0
            && !textarea_rect.is_empty()
            && textarea_rect.right() < composer_rect.right()
        {
            buf.set_span(textarea_rect.right(), textarea_rect.y, &"↑".dim(), 1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::bottom_pane::chat_composer::test_support::new_test_composer;
    use crate::render::renderable::Renderable;
    use pretty_assertions::assert_eq;

    #[test]
    fn dictation_grows_in_the_input_and_leaves_draft_untouched() {
        let (mut composer, _rx) = new_test_composer();
        composer.insert_str("Start end");
        composer.draft.textarea.set_cursor(6);
        let original_height = composer.desired_height(40);
        let owner = Arc::new(());
        let live = format!("first {}last ", "speech ".repeat(32));
        composer.preview_dictation(&owner, Line::from("Recording"), Some(&live));
        let height = composer.desired_height(40);
        assert!(height > original_height + 4);
        let area = Rect::new(0, 0, 40, height);
        let mut buf = Buffer::empty(area);
        composer.render(area, &mut buf);
        let rows = buf
            .content
            .chunks(40)
            .map(|row| row.iter().map(|c| c.symbol()).collect::<String>())
            .collect::<Vec<_>>();
        assert!(rows[1].contains("Recording"));
        assert!(rows[2].contains("Start first"));
        assert!(rows.join(" ").contains("last end"));
        assert_eq!(composer.current_text(), "Start end");
        composer.preview_dictation(&owner, Line::from("Recording"), Some("changed "));
        assert_eq!(
            composer.live_dictation().unwrap().textarea.text(),
            "Start changed end"
        );
        drop(owner);
        assert_eq!(composer.desired_height(40), original_height);
        assert_eq!(composer.current_cursor(), 6);
    }
}
