# FastAPI JWT Authorization

A small FastAPI service that shows authentication and authorization done carefully: who is calling,
what that caller may touch, and what happens when a token is wrong. The domain is a todo list on
purpose. It is simple enough that the access rules stay in view.

## What it demonstrates

Knowing who the user is solves only half of the problem. Most real access bugs sit in the other
half: a valid user reaching a record that belongs to someone else, or a client granting itself a
role. Each rule below is enforced in the service layer and has a test that sends real tokens through
the whole request path.

| Threat | Rule in this service | Result for the attacker |
|---|---|---|
| Self-assigned admin role | Registration accepts no role; every new account is `user` | `403` on admin routes |
| Reading or changing another user's todo (IDOR) | Read, update and delete check the owner; admins may access all | `404`, so the ID is not confirmed |
| Forged, malformed or `alg: none` token | Signature verified with a pinned HMAC algorithm | `401` |
| Expired token, or one without `exp` | `exp` and `sub` are required claims | `401` |
| Stale role inside an old token | The user and role are loaded from the database on every request | The current role applies |
| Finding valid usernames at sign-in | Unknown user and wrong password give the same answer | Identical `401` |

## Design

```
api/            HTTP routes, status codes
services/       business rules and permission checks
  security/     password hashing, token creation, get_current_user
repositories/   SQLAlchemy queries
models/         tables (users, todos)
schemas/        request and response shapes (Pydantic)
migrations/     Alembic
```

- **Authentication.** `POST /api/auth/signin` checks the bcrypt hash and returns a JWT access token
  that is valid for 20 minutes. `get_current_user` verifies the token and loads the user through the
  request's own database session.
- **Authorization.** Two roles, `user` and `admin`. Permission checks live in the services, next to
  the data access they protect, so a route cannot skip them.
- **Configuration.** The signing key comes from the environment. The service refuses to start
  without it or with an algorithm other than HS256, HS384 or HS512.

## API

| Method and path | Access |
|---|---|
| `POST /api/auth/register` | public |
| `POST /api/auth/signin` | public |
| `GET /api/v1/todos` | own todos; admin sees all |
| `POST /api/v1/todos` | signed-in user |
| `GET`, `PUT`, `DELETE /api/v1/todos/{id}` | owner or admin |
| `GET`, `PUT /api/v1/users/{id}`, `PUT /api/v1/users/{id}/change_password` | the user or admin |
| `GET /api/v1/admin/todos` | admin |

Interactive documentation is served at `http://127.0.0.1:8000/docs`.

## Run it

```sh
cp .env.example .env        # then set SECRECT_KEY: openssl rand -hex 32
docker-compose up --build   # applies the migrations and starts the API on port 8000
```

```sh
curl -X POST http://127.0.0.1:8000/api/auth/signin -d 'username=alice&password=secret123'
curl http://127.0.0.1:8000/api/v1/todos -H 'Authorization: Bearer <access_token>'
```

There is no endpoint that creates an admin. Promote the first one in the database:
`UPDATE users SET role = 'admin' WHERE username = '...';`

## Tests

The tests need a PostgreSQL database named in `DATABASE_URL`.

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
pytest
```

`app/tests/test_security.py` holds the access-control tests. They register users, sign in and call
the API with real tokens, without replacing the authentication dependency. CI runs the full suite
against PostgreSQL on every pull request.

## Limits and next steps

- Access tokens cannot be revoked before they expire. Next: refresh tokens with rotation and a
  server-side revocation list.
- No rate limiting on sign-in.
- Roles are two fixed strings. Finer permissions would need a policy layer.
