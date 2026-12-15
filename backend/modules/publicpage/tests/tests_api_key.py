from account_auth.models import UserAPIKey

from . import tests as base


class PublicPageSettingsApiKeyTests(base.PublicPageTestCase):
    """The owner settings of a public page work with an API key, like in the browser."""

    def setUp(self):
        super().setUp()
        _, self.secret = UserAPIKey.objects.create_key(name="automation", user=self.owner)
        _, self.stranger_secret = UserAPIKey.objects.create_key(name="stranger", user=self.stranger)

    def url(self, entry):
        return f"/api/publicpage/entries/{entry.uuid}/"

    def use_key(self, secret):
        self.client.credentials(HTTP_AUTHORIZATION=f"Api-Key {secret}")

    def test_key_turns_the_page_on_reads_and_turns_it_off(self):
        self.use_key(self.secret)
        response = self.client.put(self.url(self.drill), {"show_name": True, "note": "Call me"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.get(self.url(self.drill)).json()["note"], "Call me")
        self.assertEqual(self.client.delete(self.url(self.drill)).status_code, 204)
        self.assertEqual(self.client.get(self.url(self.drill)).status_code, 404)

    def test_key_of_a_non_member_cannot_reach_the_entry(self):
        self.use_key(self.stranger_secret)
        self.assertEqual(self.client.get(self.url(self.drill)).status_code, 404)
        self.assertEqual(self.client.put(self.url(self.drill), {}, format="json").status_code, 404)

    def test_request_without_credentials_gets_the_api_key_challenge(self):
        response = self.client.get(self.url(self.drill))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["WWW-Authenticate"], "Api-Key")
