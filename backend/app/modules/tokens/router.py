from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import SignedInPerson
from app.modules.tokens import service
from app.modules.tokens.schemas import TokenCreate, TokenCreated, TokenRead

router = APIRouter(prefix="/teams/{team_id}/tokens", tags=["tokens"])


@router.get("", response_model=list[TokenRead])
def list_api_tokens(team_id: UUID, db: DbSession, user: SignedInPerson) -> list[TokenRead]:
    return service.list_tokens(db, team_id, user)


@router.post("", response_model=TokenCreated, status_code=status.HTTP_201_CREATED)
def create_api_token(
    team_id: UUID, data: TokenCreate, db: DbSession, user: SignedInPerson, request: Request
) -> TokenCreated:
    """The answer holds the token. It is shown once and stored as a hash."""
    return service.create_token(db, team_id, user, data, request)


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_token(
    team_id: UUID, token_id: UUID, db: DbSession, user: SignedInPerson, request: Request
) -> None:
    service.revoke_token(db, team_id, token_id, user, request)
