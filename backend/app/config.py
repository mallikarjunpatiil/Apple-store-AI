from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    GEMINI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    LLM_MODEL: str = "gemini-flash-lite-latest"
    LLM_FALLBACK_MODELS: list[str] = ["gemini-3-flash-preview", "gemini-3.8-flash"]

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@postgres:5432/shopping_bot"
    MCP_SERVER_URL: str = "http://mcp-server:8001/sse"

    MAX_HISTORY_MESSAGES: int = 12
    MAX_CONTEXT_TOKENS: int = 6000
    CORS_ORIGINS: list[str] = ["*"]


settings = Settings()
