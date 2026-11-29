import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from ...database import get_db
from ...repositories import user as user_repo
from ..security.utils import (ALGORITHM, SECRECT_KEY, bcrypt_context,
                              oauth2_bearer)

logger = logging.getLogger(__name__)

def generate_access_token(username: str,
                          user_id: int,
                          role: str,
                          expires_delta: timedelta):
    data = {
        'sub': username,
        'id': user_id,
        'role': role,
        'exp': datetime.now(timezone.utc) + expires_delta
    }

    return jwt.encode(data, SECRECT_KEY, algorithm=ALGORITHM)

def authenticate_user(db: Session, username: str, password: str):
    # An unknown username and a wrong password return the same result, so the
    # sign-in response does not reveal which usernames exist.
    user = user_repo.get_user_by_username(db=db, username=username)
    if user is None:
        return False

    if not bcrypt_context.verify(password, user.hashed_password):
        return False

    return user

def unauthorized(detail: str = 'Could not validate credentials'):
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                         detail=detail,
                         headers={'WWW-Authenticate': 'Bearer'})

def get_current_user(token: Annotated[str, Depends(oauth2_bearer)],
                     db: Annotated[Session, Depends(get_db)]):
    # A bad signature, an expired token or a token without "exp" ends here with 401,
    # never with an anonymous request reaching the route.
    try:
        claims = jwt.decode(token, SECRECT_KEY, algorithms=[ALGORITHM],
                            options={'require': ['exp', 'sub']})
    except jwt.InvalidTokenError as e:
        logger.info('Rejected JWT: %s', e)
        raise unauthorized()

    user_id = claims.get('id')
    if not isinstance(user_id, int) or user_id < 0:
        raise unauthorized('Unauthorized user_id')

    # Load the user through the request's own session (closed by get_db), so the role
    # comes from the database and not from the token.
    user = user_repo.get_user_by_id(db=db, user_id=user_id)
    if user is None or user.username != claims['sub']:
        raise unauthorized('Unauthorized user')

    return user
