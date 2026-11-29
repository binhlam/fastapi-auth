import os

from dotenv import load_dotenv
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext

load_dotenv()

bcrypt_context = CryptContext(schemes=['bcrypt'], deprecated='auto')
oauth2_bearer = OAuth2PasswordBearer(tokenUrl='/api/auth/signin')

SECRECT_KEY = os.getenv("SECRECT_KEY")
# Only HMAC algorithms are accepted, so a token signed with "none" or a public key is never trusted.
ALGORITHM = os.getenv("ALGORITHM", "HS256")
if ALGORITHM not in {"HS256", "HS384", "HS512"}:
    raise RuntimeError(f"Unsupported JWT algorithm: {ALGORITHM}")
if not SECRECT_KEY:
    raise RuntimeError("SECRECT_KEY must be set")
