"""End-to-end checks of authentication and authorization with real JWTs.

These tests do not override get_current_user: every request goes through
sign-in, token decoding and the permission checks of the application.
"""
from datetime import timedelta

import pytest
import jwt
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy import text

from ..database import get_db
from ..main import app
from ..services.security.auth import generate_access_token, get_current_user
from .utils import engine, init_admin, override_get_db

client = TestClient(app)

PASSWORD = 'secret123'


def register(username: str, role: str = 'user'):
  return client.post('/api/auth/register', json={
    'username': username,
    'email': f'{username}@example.com',
    'first_name': 'Test',
    'last_name': 'User',
    'password': PASSWORD,
    'role': role,
    'phone_number': '0911234567',
  })


def sign_in(username: str, password: str = PASSWORD):
  return client.post('/api/auth/signin', data={'username': username, 'password': password})


def bearer(username: str, password: str = PASSWORD):
  token = sign_in(username, password).json()['access_token']
  return {'Authorization': f'Bearer {token}'}


@pytest.fixture(autouse=True)
def real_auth():
  # Other test modules replace get_current_user for the whole app; undo that here.
  saved = dict(app.dependency_overrides)
  app.dependency_overrides.clear()
  app.dependency_overrides[get_db] = override_get_db
  yield
  app.dependency_overrides.clear()
  app.dependency_overrides.update(saved)
  with engine.connect() as conn:
    conn.execute(text('DELETE FROM todos;'))
    conn.execute(text('TRUNCATE users RESTART IDENTITY CASCADE;'))
    conn.commit()


def create_todo(headers: dict, title: str = 'private'):
  response = client.post('/api/v1/todos', headers=headers, json={
    'title': title, 'description': 'only for the owner', 'priority': 3, 'complete': 0,
  })
  assert response.status_code == status.HTTP_201_CREATED
  todos = client.get('/api/v1/todos', headers=headers).json()
  return next(todo['id'] for todo in todos if todo['title'] == title)


def test_register_ignores_a_requested_admin_role():
  assert register('mallory', role='admin').status_code == status.HTTP_201_CREATED
  headers = bearer('mallory')
  token = headers['Authorization'].split()[1]
  user_id = jwt.decode(token, options={'verify_signature': False})['id']

  me = client.get(f'/api/v1/users/{user_id}', headers=headers).json()
  assert me['role'] == 'user'
  assert client.get('/api/v1/admin/todos', headers=headers).status_code == status.HTTP_403_FORBIDDEN


def test_a_user_cannot_read_change_or_delete_another_users_todo():
  register('alice')
  register('bob')
  alice, bob = bearer('alice'), bearer('bob')
  todo_id = create_todo(alice)

  assert client.get(f'/api/v1/todos/{todo_id}', headers=bob).status_code == status.HTTP_404_NOT_FOUND
  changed = client.put(f'/api/v1/todos/{todo_id}', headers=bob, json={
    'title': 'taken', 'description': 'changed by bob', 'priority': 1, 'complete': 1,
  })
  assert changed.status_code == status.HTTP_404_NOT_FOUND
  assert client.delete(f'/api/v1/todos/{todo_id}', headers=bob).status_code == status.HTTP_404_NOT_FOUND

  owned = client.get(f'/api/v1/todos/{todo_id}', headers=alice)
  assert owned.status_code == status.HTTP_200_OK
  assert owned.json()['title'] == 'private'


def test_admin_can_still_read_every_todo():
  register('alice')
  todo_id = create_todo(bearer('alice'))
  init_admin()

  admin = bearer('admin01', 'admin1234')
  assert client.get(f'/api/v1/todos/{todo_id}', headers=admin).status_code == status.HTTP_200_OK
  assert client.get('/api/v1/admin/todos', headers=admin).status_code == status.HTTP_200_OK


@pytest.mark.parametrize('token', ['not-a-jwt', 'eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4IiwiaWQiOjF9.'])
def test_an_invalid_token_is_rejected_with_401(token):
  response = client.get('/api/v1/todos', headers={'Authorization': f'Bearer {token}'})
  assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_an_expired_token_is_rejected_with_401():
  register('alice')
  token = generate_access_token('alice', 1, 'user', timedelta(minutes=-1))
  response = client.get('/api/v1/todos', headers={'Authorization': f'Bearer {token}'})
  assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_unknown_user_and_wrong_password_get_the_same_401():
  register('alice')
  unknown = sign_in('nobody')
  wrong = sign_in('alice', 'wrong-password')
  assert unknown.status_code == wrong.status_code == status.HTTP_401_UNAUTHORIZED
  assert unknown.json() == wrong.json()
