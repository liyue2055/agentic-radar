"""Beat definitions: what the daily collector searches for each beat."""

BEATS = {
    "claude-code": [
        "Claude Code release notes",
        "Anthropic Claude Code update",
        "site:claude.com Claude Code changelog",
    ],
    "codex": [
        "OpenAI Codex release",
        "ChatGPT Codex agent update",
        "site:github.com openai/codex releases",
        "site:openai.com Codex",
        "site:help.openai.com Codex",
    ],
    "meta": [
        "Meta AI agent news",
        "Meta Llama agentic AI",
        "site:research.meta.ai Muse",
    ],
    "muse": [
        "Muse Spark",
        "Meta Muse agent",
        "site:research.meta.ai Muse Ember",
        "site:artificialanalysis.ai Muse Ember",
    ],
    "gemini": [
        "Google Gemini agent release",
        "Gemini robotics agentic",
        "site:blog.google Gemini agent",
        "site:deepmind.google Gemini",
        "site:ai.google.dev Gemini API pricing",
    ],
    "openai": [
        "OpenAI agent announcement",
        "OpenAI operator agent",
        "site:openai.com agent announcement",
        "site:openai.com research agent safety",
        "site:openai.com Agents API",
        "site:microsoft.com Foundry Copilot model",
    ],
    "anthropic": [
        "Anthropic agent announcement",
        "Anthropic computer use",
        "site:claude.com Claude Duet",
        "site:anthropic.com research",
        "site:support.claude.com Claude",
    ],
    "kimi": [
        "Moonshot Kimi model release",
        "Kimi K2 agent",
        "site:huggingface.co Kimi model weights",
        "site:moonshot.cn Kimi release",
        "site:kimi.com Kimi release",
        "site:artificialanalysis.ai Kimi K3.2 Flash",
    ],
    "minimax": [
        "MiniMax model release",
        "MiniMax agent",
        "site:huggingface.co MiniMax model weights",
    ],
    "glm": [
        "Zhipu GLM release",
        "GLM coding agent",
        "site:huggingface.co zai-org",
        "site:huggingface.co GLM model weights",
        "site:zhipu.ai GLM release",
        "site:github.com vllm-project vllm releases",
    ],
    "mistral": [
        "Mistral model release",
        "Mistral agentic AI",
        "site:docs.mistral.ai models deprecated retired",
        "site:huggingface.co Mistral model weights",
        "site:mistral.ai model release",
        "site:mistral.ai security Vibe",
        "OpenRouter Mistral model",
    ],
}
