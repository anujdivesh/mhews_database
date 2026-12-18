"""The API must let anyone read, and let only authenticated users write.

Endpoints are taken from the router, so a newly registered endpoint or @action
is covered without editing this file.

    python manage.py test api
"""

from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from api.urls import router
from category.models import Category

WRITE_METHODS = ["post", "put", "patch", "delete"]
SOME_ID = 999999  # permission is checked before the object is looked up


def endpoints():
    """(label, url, methods) for every route the router serves."""
    for prefix, viewset, _ in router.registry:
        yield f"{prefix} list", f"/api/{prefix}/", ["get", "post"]
        yield f"{prefix} detail", f"/api/{prefix}/{SOME_ID}/", ["get", "put", "patch", "delete"]
        for action in viewset.get_extra_actions():
            url = f"/api/{prefix}/{SOME_ID}/{action.url_path}/" if action.detail else f"/api/{prefix}/{action.url_path}/"
            yield f"{prefix} {action.url_path}", url, list(action.mapping)


class WritesNeedAuthenticationTests(APITestCase):
    def test_anonymous_writes_are_refused_everywhere(self):
        checked = 0
        for label, url, methods in endpoints():
            for method in methods:
                if method not in WRITE_METHODS:
                    continue
                with self.subTest(endpoint=label, method=method.upper()):
                    response = getattr(self.client, method)(url, {}, format="json")
                    self.assertEqual(response.status_code, 401, f"{method.upper()} {url} -> {response.status_code}")
                checked += 1
        self.assertGreater(checked, 40)  # sanity: the router really was walked

    def test_wrong_token_is_refused(self):
        self.client.credentials(HTTP_AUTHORIZATION="Token not-a-real-token")
        for label, url, methods in endpoints():
            for method in set(methods) & set(WRITE_METHODS):
                with self.subTest(endpoint=label, method=method.upper()):
                    self.assertEqual(getattr(self.client, method)(url, {}, format="json").status_code, 401)

    def test_anonymous_reads_are_allowed(self):
        for prefix, _, _ in router.registry:
            with self.subTest(endpoint=prefix):
                self.assertEqual(self.client.get(f"/api/{prefix}/").status_code, 200)


class AuthenticatedWritesWorkTests(APITestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("harvester", password="test-password-123")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=user).key}")

    def test_token_user_can_create_update_and_delete(self):
        created = self.client.post("/api/categories/", {"name": "Test category"}, format="json")
        self.assertEqual(created.status_code, 201)
        pk = created.json()["id"]
        self.assertEqual(self.client.patch(f"/api/categories/{pk}/", {"name": "Renamed"}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/categories/{pk}/").status_code, 204)
        self.assertFalse(Category.objects.filter(pk=pk).exists())


class LoginEndpointsStayOpenTests(APITestCase):
    def test_token_endpoint_needs_correct_password(self):
        get_user_model().objects.create_user("harvester", password="test-password-123")
        bad = self.client.post("/api/token/", {"username": "harvester", "password": "wrong"}, format="json")
        good = self.client.post("/api/token/", {"username": "harvester", "password": "test-password-123"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(good.status_code, 200)
        self.assertIn("token", good.json())
