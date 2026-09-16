//! Local resume routing; the selected route still passes upstream policy validation.

use super::ConfigManager;
use std::path::Path;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum ResumeProviderPolicy {
    Saved,
    CurrentOnExplicitOverride,
}

impl ConfigManager {
    pub(crate) fn with_local_resume_provider(mut self) -> Self {
        self.resume_provider_policy = ResumeProviderPolicy::CurrentOnExplicitOverride;
        self
    }

    pub(super) async fn resolve_resume_provider<'a>(
        &self,
        saved: Option<&'a str>,
        requested: Option<&'a str>,
        cwd: Option<&Path>,
    ) -> std::io::Result<Option<&'a str>> {
        if self.resume_provider_policy == ResumeProviderPolicy::CurrentOnExplicitOverride
            && let (Some(saved), Some(requested)) = (saved, requested)
            && saved != requested
        {
            let current = self.load_latest_config(cwd.map(Path::to_path_buf)).await?;
            if current.model_provider_id == requested {
                return Ok(Some(requested));
            }
        }
        Ok(saved)
    }
}
