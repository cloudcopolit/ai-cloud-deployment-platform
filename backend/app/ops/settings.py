from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpsSettings(BaseSettings):
    """Read by the operations console only. Without them it does not start."""

    model_config = SettingsConfigDict(env_prefix="OPS_", env_file=".env", extra="ignore")

    url: str  # where staff open the console; the only origin that may change something
    # Staff are members of this GitHub organization who are also on the list of staff
    github_org: str
    # an OAuth app of its own, with {url}/api/auth/callback as its callback
    github_client_id: str
    github_client_secret: str
    github_web_url: str = "https://github.com"
    session_hours: int = Field(8, ge=1, le=24)
    idle_minutes: int = Field(60, ge=5, le=480)


ops_settings = OpsSettings()
