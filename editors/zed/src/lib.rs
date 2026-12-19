//! Zed support for Lizp: launches the in-tree Python language server.
//!
//! The server is `tools/lizp-lsp` from the BVM repository. It is found, in
//! order, from the `lsp.lizp-lsp.binary` settings, in the open worktree, or as
//! `lizp-lsp` on `PATH`, and runs under `python3` from the worktree's shell
//! environment (for example the activated west virtualenv).

use zed_extension_api::{self as zed, settings::LspSettings, LanguageServerId, Result};

const SERVER_NAME: &str = "lizp-lsp";
const LAUNCHER: &str = "tools/lizp-lsp";

/// What settings and the environment provide, gathered before any decision.
#[derive(Debug, Default)]
struct Inputs {
    /// `lsp.lizp-lsp.binary.path` and `.arguments`.
    settings_path: Option<String>,
    settings_arguments: Option<Vec<String>>,
    /// The worktree root, when it contains `tools/lizp-lsp`.
    repository_root: Option<String>,
    /// `lizp-lsp` found on `PATH`.
    launcher_on_path: Option<String>,
    /// `python3` found on `PATH`.
    python: Option<String>,
}

/// Choose the server command and its arguments.
fn resolve(inputs: Inputs) -> std::result::Result<(String, Vec<String>), String> {
    if let Some(path) = inputs.settings_path {
        return Ok((path, inputs.settings_arguments.unwrap_or_default()));
    }
    let launcher = match (inputs.repository_root, inputs.launcher_on_path) {
        (Some(root), _) => format!("{}/{}", root.trim_end_matches('/'), LAUNCHER),
        (None, Some(path)) => path,
        (None, None) => {
            return Err(format!(
                "Lizp: cannot find {LAUNCHER}. Open the BVM repository, put \
                 {SERVER_NAME} on PATH, or set lsp.{SERVER_NAME}.binary.path"
            ))
        }
    };
    let python = inputs.python.ok_or_else(|| {
        format!(
            "Lizp: python3 is not on PATH. Activate the west environment with pygls \
             installed, or set lsp.{SERVER_NAME}.binary.path to its python"
        )
    })?;
    let mut arguments = vec![launcher];
    arguments.extend(inputs.settings_arguments.unwrap_or_default());
    Ok((python, arguments))
}

struct LizpExtension;

impl zed::Extension for LizpExtension {
    fn new() -> Self {
        LizpExtension
    }

    fn language_server_command(
        &mut self,
        _language_server_id: &LanguageServerId,
        worktree: &zed::Worktree,
    ) -> Result<zed::Command> {
        let binary = LspSettings::for_worktree(SERVER_NAME, worktree)
            .ok()
            .and_then(|settings| settings.binary);
        let (settings_path, settings_arguments) = match binary {
            Some(binary) => (binary.path, binary.arguments),
            None => (None, None),
        };
        let inputs = Inputs {
            settings_path,
            settings_arguments,
            repository_root: worktree.read_text_file(LAUNCHER).ok().map(|_| worktree.root_path()),
            launcher_on_path: worktree.which(SERVER_NAME),
            python: worktree.which("python3"),
        };
        let (command, args) = resolve(inputs)?;
        Ok(zed::Command {
            command,
            args,
            env: worktree.shell_env(),
        })
    }

    fn language_server_initialization_options(
        &mut self,
        _language_server_id: &LanguageServerId,
        worktree: &zed::Worktree,
    ) -> Result<Option<zed::serde_json::Value>> {
        // For example {"commandsDir": "/abs/app/build"}; see spec/lizp-commands-v1.md.
        Ok(LspSettings::for_worktree(SERVER_NAME, worktree)
            .ok()
            .and_then(|settings| settings.initialization_options))
    }
}

zed::register_extension!(LizpExtension);

#[cfg(test)]
mod tests {
    use super::*;

    fn some(value: &str) -> Option<String> {
        Some(value.to_string())
    }

    #[test]
    fn settings_path_wins() {
        let resolved = resolve(Inputs {
            settings_path: some("/venv/bin/python"),
            settings_arguments: Some(vec!["/bvm/tools/lizp-lsp".into()]),
            repository_root: some("/other"),
            python: some("/usr/bin/python3"),
            ..Inputs::default()
        });
        assert_eq!(resolved, Ok(("/venv/bin/python".into(), vec!["/bvm/tools/lizp-lsp".into()])));
    }

    #[test]
    fn worktree_launcher_runs_under_python() {
        let resolved = resolve(Inputs {
            repository_root: some("/bvm/"),
            launcher_on_path: some("/bin/lizp-lsp"),
            python: some("/venv/bin/python3"),
            ..Inputs::default()
        });
        assert_eq!(resolved, Ok(("/venv/bin/python3".into(), vec!["/bvm/tools/lizp-lsp".into()])));
    }

    #[test]
    fn path_launcher_and_extra_arguments() {
        let resolved = resolve(Inputs {
            settings_arguments: Some(vec!["-v".into()]),
            launcher_on_path: some("/bin/lizp-lsp"),
            python: some("/usr/bin/python3"),
            ..Inputs::default()
        });
        assert_eq!(resolved, Ok(("/usr/bin/python3".into(), vec!["/bin/lizp-lsp".into(), "-v".into()])));
    }

    #[test]
    fn missing_launcher_or_python_explains_settings() {
        let error = resolve(Inputs { python: some("/usr/bin/python3"), ..Inputs::default() });
        assert!(error.unwrap_err().contains("lsp.lizp-lsp.binary.path"));
        let error = resolve(Inputs { repository_root: some("/bvm"), ..Inputs::default() });
        assert!(error.unwrap_err().contains("python3 is not on PATH"));
    }
}
