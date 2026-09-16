//! Let Chinese punctuation border strong emphasis without changing displayed text or byte offsets.
//!
//! Only the parser's copy substitutes punctuation beside an exact, unescaped `**` run when the
//! other side is CJK text. Restore punctuation before downstream rendering and copy processing.
//! Code, HTML, links, images, and reference definitions retain CommonMark's literal boundaries.

use pulldown_cmark::Event;
use pulldown_cmark::Options;
use pulldown_cmark::Parser;
use pulldown_cmark::Tag;
use std::borrow::Cow;
use std::collections::BTreeSet;
use std::ops::Range;

pub(super) struct CjkEmphasis<'a> {
    pub(super) markdown: Cow<'a, str>,
    replacements: Vec<(usize, char)>,
    marker: char,
}

impl<'a> CjkEmphasis<'a> {
    pub(super) fn new(input: &'a str, options: Options) -> Self {
        let mut prepared = Self {
            markdown: Cow::Borrowed(input),
            replacements: Vec::new(),
            marker: '\u{e000}',
        };
        for (start, _) in input.match_indices("**") {
            let end = start + 2;
            let before = input[..start].chars().next_back();
            let after = input[end..].chars().next();
            if before == Some('*')
                || after == Some('*')
                || input[..start]
                    .bytes()
                    .rev()
                    .take_while(|byte| *byte == b'\\')
                    .count()
                    % 2
                    != 0
            {
                continue;
            }
            if let (Some(punctuation), Some(next)) = (before, after)
                && is_cjk_punctuation(punctuation)
                && is_cjk_text(next)
            {
                prepared
                    .replacements
                    .push((start - punctuation.len_utf8(), punctuation));
            }
            if let (Some(previous), Some(punctuation)) = (before, after)
                && is_cjk_text(previous)
                && is_cjk_punctuation(punctuation)
            {
                prepared.replacements.push((end, punctuation));
            }
        }
        if prepared.replacements.is_empty() {
            return prepared;
        }

        let parser = Parser::new_ext(input, options);
        let mut protected: Vec<_> = parser
            .reference_definitions()
            .iter()
            .map(|(_, definition)| definition.span.clone())
            .collect();
        // Reserve a three-byte, non-punctuation marker absent from both raw and decoded text.
        let mut used: BTreeSet<_> = input.chars().filter(|ch| is_marker(*ch)).collect();
        for (event, range) in parser.into_offset_iter() {
            if let Event::Text(text) = &event
                && !matches!(text, pulldown_cmark::CowStr::Borrowed(_))
            {
                used.extend(text.chars().filter(|ch| is_marker(*ch)));
            }
            if matches!(
                event,
                Event::Code(_)
                    | Event::Html(_)
                    | Event::InlineHtml(_)
                    | Event::Start(
                        Tag::CodeBlock(_) | Tag::HtmlBlock | Tag::Link { .. } | Tag::Image { .. }
                    )
            ) {
                protected.push(range);
            }
        }
        protected.sort_unstable_by_key(|range| range.start);
        // Matches arrive in source order. Two runs may share the same punctuation.
        prepared.replacements.dedup_by_key(|(offset, _)| *offset);
        let mut protected = protected.iter().peekable();
        prepared.replacements.retain(|(offset, _)| {
            while protected.next_if(|range| range.end <= *offset).is_some() {}
            protected.peek().is_none_or(|range| !range.contains(offset))
        });
        if prepared.replacements.is_empty() {
            return prepared;
        }
        let Some(marker) = ('\u{e000}'..='\u{f8ff}').find(|ch| !used.contains(ch)) else {
            prepared.replacements.clear();
            return prepared;
        };
        prepared.marker = marker;
        let mut masked = String::with_capacity(input.len());
        let mut copied = 0;
        for &(offset, punctuation) in &prepared.replacements {
            masked.push_str(&input[copied..offset]);
            masked.push(marker);
            copied = offset + punctuation.len_utf8();
        }
        masked.push_str(&input[copied..]);
        prepared.markdown = Cow::Owned(masked);
        prepared
    }

    pub(super) fn events<'b>(
        &'b self,
        events: impl Iterator<Item = (Event<'b>, Range<usize>)> + 'b,
    ) -> impl Iterator<Item = (Event<'b>, Range<usize>)> + 'b {
        events.map(|(event, range)| {
            let Event::Text(text) = event else {
                return (event, range);
            };
            if self.replacements.is_empty() || !text.contains(self.marker) {
                return (Event::Text(text), range);
            }
            let start = self
                .replacements
                .partition_point(|(offset, _)| *offset < range.start);
            let mut replacements = self.replacements[start..]
                .iter()
                .take_while(|(offset, _)| *offset < range.end);
            let restored: String = text
                .chars()
                .map(|ch| {
                    if ch == self.marker {
                        replacements
                            .next()
                            .map_or(ch, |(_, punctuation)| *punctuation)
                    } else {
                        ch
                    }
                })
                .collect();
            (Event::Text(restored.into()), range)
        })
    }
}

fn is_marker(ch: char) -> bool {
    ('\u{e000}'..='\u{f8ff}').contains(&ch)
}

fn is_cjk_text(ch: char) -> bool {
    matches!(
        ch as u32,
        0x3040..=0x30ff
            | 0x3400..=0x4dbf
            | 0x4e00..=0x9fff
            | 0xac00..=0xd7af
            | 0xf900..=0xfaff
            | 0x20000..=0x323af
    )
}

fn is_cjk_punctuation(ch: char) -> bool {
    matches!(
        ch,
        '、' | '。' | '〃' | '〈' | '〉' | '《' | '》' | '「' | '」'
            | '『' | '』' | '【' | '】' | '〔' | '〕' | '〖' | '〗' | '〘' | '〙'
            | '〚' | '〛' | '！' | '（' | '）' | '，' | '：' | '；' | '？'
            | '［' | '］' | '｛' | '｝' | '“' | '”' | '‘' | '’' | '…' | '—'
    )
}
