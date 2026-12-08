"""Pinned file conventions for portable handoffs."""

from copy import deepcopy


REVISION = "2026-12-07"
CAPABILITIES = ("tool_calling", "mcp", "images", "context_limit", "tokenizer", "offline")
TARGETS = {
    "codex": ("codex-cli", "adapters/CODEX.md", "AGENTS.md", "https://developers.openai.com/codex/guides/agents-md/"),
    "claude": ("claude-code", "CLAUDE.md", "CLAUDE.md", "https://code.claude.com/docs/en/memory"),
    "generic": (None, "adapters/HANDOFF.md", None, None),
    "cursor": ("cursor-editor", "adapters/CURSOR.md", "AGENTS.md", "https://cursor.com/docs/context/rules"),
    "gemini": ("gemini-cli", "GEMINI.md", "GEMINI.md", "https://geminicli.com/docs/cli/gemini-md/"),
    "copilot": ("copilot-cli", ".github/copilot-instructions.md", ".github/copilot-instructions.md", "https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions"),
    "local": (None, "adapters/LOCAL.md", None, None),
}


def profile(name, declaration=None):
    if name not in TARGETS:
        raise ValueError("Unknown handoff profile")
    host, entry, native, source = TARGETS[name]
    result = {
        "agent_id": name if host else None, "host_id": host, "model_id": None,
        "revision": REVISION, "archive_entry": entry, "native_path": native,
        "instruction_source": source, "instruction_state": "documented" if source else "manual",
        "export_formats": ["zip"], "capabilities": dict.fromkeys(CAPABILITIES, "unknown"),
        "limitations": "Model and deployment capabilities require separately scoped evidence.",
    }
    if declaration is not None:
        if (not isinstance(declaration, dict) or set(declaration) != {"revision", "profile", "capabilities"}
                or declaration["revision"] != REVISION or declaration["profile"] != name):
            raise ValueError("Declaration must name the current profile revision")
        claims = declaration["capabilities"]
        if (not isinstance(claims, dict) or set(claims) - set(CAPABILITIES)
                or any(state not in ("supported", "unsupported", "unknown") for state in claims.values())):
            raise ValueError("Invalid capability declaration")
        result["declared_for_review"] = deepcopy(claims)
    return result
