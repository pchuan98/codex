//! Keep the usage restored from a paginated rollout paired with its saved turn.

use codex_protocol::protocol::EventMsg;
use codex_protocol::protocol::ThreadHistoryMode;
use codex_protocol::protocol::TokenUsageInfo;
use codex_rollout::RolloutItem;

use super::Session;

pub(crate) struct RestoredPaginatedTokenUsage {
    pub(crate) turn_id: String,
    pub(crate) info: TokenUsageInfo,
}

impl Session {
    pub(super) async fn restore_token_usage(&self, items: &[RolloutItem]) {
        let latest_usage_record = Self::last_token_usage_record_from_rollout(items);
        let latest_usage = items.iter().enumerate().rev().find_map(|(index, item)| {
            let Some(EventMsg::TokenCount(count)) = item.event_msg() else {
                return None;
            };
            count.info.as_ref().map(|info| (index, info))
        });
        let mut state = self.state.lock().await;
        state.latest_token_usage_record = latest_usage_record;
        let Some((index, info)) = latest_usage else {
            return;
        };
        state.set_token_info(Some(info.clone()));
        let paginated = state.session_configuration.history_mode == ThreadHistoryMode::Paginated;
        drop(state);
        if paginated
            && !items[index + 1..]
                .iter()
                .any(|item| matches!(item.event_msg(), Some(EventMsg::ThreadRolledBack(_))))
            && let Some(turn_id) = token_count_turn_id(&items[..index])
        {
            self.services
                .thread_extension_data
                .insert(RestoredPaginatedTokenUsage {
                    turn_id: turn_id.to_owned(),
                    info: info.clone(),
                });
        }
    }
}

fn token_count_turn_id(prefix: &[RolloutItem]) -> Option<&str> {
    // A compacted suffix can begin in the middle of a turn. Its companion TurnContext
    // can still name the turn even when the preceding TurnStarted was trimmed.
    prefix
        .iter()
        .rev()
        .take_while(|item| !matches!(item.event_msg(), Some(EventMsg::ThreadRolledBack(_))))
        .find_map(|item| match item {
            RolloutItem::TurnContext(context) => context.turn_id.as_deref(),
            _ => match item.event_msg()? {
                EventMsg::TurnStarted(event) => Some(event.turn_id.as_str()),
                EventMsg::TurnComplete(event) => Some(event.turn_id.as_str()),
                EventMsg::TurnAborted(event) => event.turn_id.as_deref(),
                _ => None,
            },
        })
        .filter(|turn_id| !turn_id.is_empty())
}
