//! Replays live or restored token usage when a client attaches to an existing thread.
//!
//! The message processor decides when replay is allowed and preserves JSON-RPC response
//! ordering. This module owns notification construction and the attribution rules that
//! map the latest persisted `TokenCount` back to a v2 turn id.
//!
//! Rollout histories can contain explicit turn ids or generated turn ids. When explicit
//! ids do not match the rebuilt thread, replay falls back to the active turn position at
//! the time the `TokenCount` was persisted so the notification still targets the
//! corresponding rebuilt turn.

use std::sync::Arc;

use codex_app_server_protocol::ServerNotification;
use codex_app_server_protocol::ThreadHistoryBuilder;
use codex_app_server_protocol::ThreadTokenUsage;
use codex_app_server_protocol::ThreadTokenUsageUpdatedNotification;
use codex_app_server_protocol::Turn;
use codex_app_server_protocol::TurnStatus;
use codex_core::CodexThread;
use codex_protocol::ThreadId;
use codex_protocol::protocol::Event;
use codex_protocol::protocol::EventMsg;
use codex_protocol::protocol::TokenUsageInfo;
use codex_rollout::RolloutItem;

use crate::outgoing_message::ConnectionId;
use crate::outgoing_message::OutgoingMessageSender;

/// Keeps the usage and its actual turn together for the lifetime of this runtime.
#[derive(Clone)]
pub(super) enum TokenUsageSnapshot {
    Available { turn_id: String, info: TokenUsageInfo },
    // Absence permits fallback to the initial rollout. Rollback must block that fallback.
    Invalidated,
}

impl TokenUsageSnapshot {
    pub(super) fn from_legacy_rollout(items: &[RolloutItem]) -> Option<Self> {
        for (index, item) in items.iter().enumerate().rev() {
            match item.event_msg() {
                Some(EventMsg::ThreadRolledBack(_)) => return Some(Self::Invalidated),
                Some(EventMsg::TokenCount(count)) => {
                    let Some(info) = &count.info else {
                        continue;
                    };
                    // Match the generated turn indices used by thread/read.
                    let history = super::legacy_api_history_builder(&items[..index]);
                    return Some(Self::Available {
                        turn_id: history.active_turn_id()?.to_owned(),
                        info: info.clone(),
                    });
                }
                _ => {}
            }
        }
        None
    }

    pub(super) fn remember_restored(self, conversation: &CodexThread) {
        conversation.thread_extension_data().get_or_init(|| self);
    }
}

pub(super) fn observe_token_usage(conversation: &CodexThread, event: &Event) {
    match &event.msg {
        EventMsg::TokenCount(count) => {
            if let Some(info) = &count.info {
                conversation.thread_extension_data().insert(TokenUsageSnapshot::Available {
                    turn_id: event.id.clone(),
                    info: info.clone(),
                });
            }
        }
        EventMsg::ThreadRolledBack(_) => {
            conversation
                .thread_extension_data()
                .insert(TokenUsageSnapshot::Invalidated);
        }
        _ => {}
    }
}

/// Sends a restored token usage update to the connection that attached to a thread.
///
/// Keeping lifecycle replay connection-scoped avoids duplicate rollout records
/// and sends the snapshot only to the client that attached.
pub(super) async fn send_thread_token_usage_update_to_connection(
    outgoing: &Arc<OutgoingMessageSender>,
    connection_id: ConnectionId,
    thread_id: ThreadId,
    conversation: &CodexThread,
    legacy_fallback_turn_id: Option<String>,
) {
    let data = conversation.thread_extension_data();
    let snapshot = if let Some(snapshot) = data.get::<TokenUsageSnapshot>() {
        Arc::unwrap_or_clone(snapshot)
    } else if let Some((turn_id, info)) = conversation.restored_paginated_token_usage() {
        TokenUsageSnapshot::Available { turn_id, info }
    } else {
        let Some(turn_id) = legacy_fallback_turn_id.filter(|turn_id| !turn_id.is_empty()) else {
            return;
        };
        let Some(info) = conversation.token_usage_info().await else {
            return;
        };
        data.get::<TokenUsageSnapshot>()
            .map_or(TokenUsageSnapshot::Available { turn_id, info }, Arc::unwrap_or_clone)
    };
    let TokenUsageSnapshot::Available { turn_id, info } = snapshot else {
        return;
    };
    let notification = ThreadTokenUsageUpdatedNotification {
        thread_id: thread_id.to_string(),
        turn_id,
        token_usage: ThreadTokenUsage::from(info),
    };
    outgoing
        .send_server_notification_to_connections(
            &[connection_id],
            ServerNotification::ThreadTokenUsageUpdated(notification),
        )
        .await;
}

pub(super) fn restored_token_usage_turn_id(
    rollout_items: &[RolloutItem],
    turns: &[Turn],
) -> String {
    latest_token_usage_turn_id_from_rollout_items(rollout_items, turns)
        .unwrap_or_else(|| latest_token_usage_turn_id(turns))
}

/// Identifies the turn that was active when the latest `TokenCount` record appeared.
///
/// The id is preferred when it still appears in the rebuilt thread. The position is a
/// fallback for histories whose implicit turn ids are regenerated during reconstruction.
fn latest_token_usage_turn_id_from_rollout_items(
    rollout_items: &[RolloutItem],
    turns: &[Turn],
) -> Option<String> {
    let token_count_index = rollout_items.iter().rposition(|item| {
        matches!(
            item,
            RolloutItem::EventMsg {
                event: EventMsg::TokenCount(_),
                ..
            }
        )
    })?;
    let mut builder = ThreadHistoryBuilder::new();
    for item in &rollout_items[..token_count_index] {
        builder.handle_rollout_item(item);
    }

    if turns.is_empty() {
        return builder.active_turn_id_if_explicit().or_else(|| {
            // A compaction checkpoint can cut off TurnStarted. Only trust a
            // saved context from the turn that owns this count.
            let start = builder.active_turn_start_index()?;
            let [RolloutItem::Compacted(_), rest @ ..] = &rollout_items[start..token_count_index]
            else {
                return None;
            };
            let context = rest.iter().rev().find_map(|item| match item {
                RolloutItem::TurnContext(context) => Some(context),
                _ => None,
            })?;
            context.turn_id.clone()
        });
    }

    let active_turn_id = builder.active_turn_id()?;
    if turns.iter().any(|turn| turn.id == active_turn_id) {
        Some(active_turn_id.to_string())
    } else {
        builder
            .active_turn_position()
            .and_then(|position| turns.get(position))
            .map(|turn| turn.id.clone())
    }
}

/// Chooses a fallback turn id that should own a replayed token usage update.
///
/// Normal replay derives the owner from the rollout position of the latest
/// `TokenCount` event. This fallback only preserves a stable wire shape for
/// unusual histories where that rollout information cannot be read.
fn latest_token_usage_turn_id(turns: &[Turn]) -> String {
    turns
        .iter()
        .rev()
        .find(|turn| matches!(turn.status, TurnStatus::Completed | TurnStatus::Failed))
        .or_else(|| turns.last())
        .map(|turn| turn.id.clone())
        .unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;
    use codex_app_server_protocol::build_turns_from_rollout_items;
    use codex_protocol::protocol::AgentMessageEvent;
    use codex_protocol::protocol::TokenCountEvent;
    use codex_protocol::protocol::UserMessageEvent;
    use pretty_assertions::assert_eq;

    #[test]
    fn replay_attribution_uses_already_loaded_history() {
        let rollout_items = token_usage_history();
        let turns = build_turns_from_rollout_items(&rollout_items);

        assert_eq!(
            latest_token_usage_turn_id_from_rollout_items(&rollout_items, turns.as_slice()),
            Some(turns[0].id.clone())
        );
    }

    #[test]
    fn replay_attribution_falls_back_to_rebuilt_turn_position() {
        let rollout_items = token_usage_history();
        let mut turns = build_turns_from_rollout_items(&rollout_items);
        turns[0].id = "rebuilt-turn-id".to_string();

        assert_eq!(
            latest_token_usage_turn_id_from_rollout_items(&rollout_items, turns.as_slice()),
            Some("rebuilt-turn-id".to_string())
        );
    }

    #[test]
    fn replay_attribution_rejects_suffix_generated_turn_ids() {
        let rollout_items = token_usage_history();

        assert_eq!(
            latest_token_usage_turn_id_from_rollout_items(&rollout_items, /*turns*/ &[]),
            None
        );
    }

    #[test]
    fn replay_attribution_uses_latest_token_count_and_ignores_tail_turn() {
        let mut rollout_items = token_usage_history();
        rollout_items.extend(token_usage_history());
        let turns = build_turns_from_rollout_items(&rollout_items);

        assert_eq!(
            latest_token_usage_turn_id_from_rollout_items(&rollout_items, turns.as_slice()),
            Some(turns[2].id.clone())
        );
    }

    fn token_usage_history() -> Vec<RolloutItem> {
        vec![
            RolloutItem::EventMsg(EventMsg::UserMessage(UserMessageEvent {
                client_id: None,
                message: "first turn".to_string(),
                images: None,
                local_images: Vec::new(),
                text_elements: Vec::new(),
                ..Default::default()
            })),
            RolloutItem::EventMsg(EventMsg::AgentMessage(AgentMessageEvent {
                file_environment: None,
                moderation: None,
                message: "first answer".to_string(),
                phase: None,
                memory_citation: None,
                delivery: None,
                questions: None,
            })),
            RolloutItem::EventMsg(EventMsg::TokenCount(TokenCountEvent {
                info: None,
                rate_limits: None,
            })),
            RolloutItem::EventMsg(EventMsg::UserMessage(UserMessageEvent {
                client_id: None,
                message: "second turn".to_string(),
                images: None,
                local_images: Vec::new(),
                text_elements: Vec::new(),
                ..Default::default()
            })),
        ]
    }
}
