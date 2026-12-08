import json
import unittest
from unittest.mock import patch
from manager import test_app as fixture
from manager import app as module
from integration import model_roles


class ProviderApiTests(unittest.TestCase):
    setUp=fixture.ManagerTests.setUp
    tearDown=fixture.ManagerTests.tearDown

    def initialize(self):
        path=self.root/'ai.json'
        path.write_text(json.dumps({'base_url':'https://one.invalid/v1','api_key':'PRIVATE-ONE','model':'same'}),encoding='utf-8')
        response=self.client.post('/api/ai/providers/migrate',headers=self.headers,json={})
        self.assertEqual(response.status_code,200,response.text)
        self.assertNotIn('PRIVATE-ONE',response.text)
        return response.json()

    def test_free_channel_import_migrates_the_existing_configuration_once(self):
        from integration import free_channels

        project = self.app.state.store.register(self.project)
        path = self.root / "ai.json"
        original = {"base_url": "https://one.invalid/v1", "api_key": "fixture-existing", "model": "legacy"}
        path.write_text(json.dumps(original), encoding="utf-8")
        catalog = {"endpoint": "http://127.0.0.1:43121/v1", "checked_at": "2026-12-03T00:00:00+08:00",
                   "models": [{"id": "fixture-model", "channel": "trae"}]}
        with patch.object(free_channels, "scan", return_value=(catalog, "fixture-channel")), \
                patch.object(free_channels, "cache_path", return_value=self.root / "channel-catalog.json"):
            response = self.client.post("/api/ai/free-channels/import", headers=self.headers,
                json={"channel_id": "trae", "authorize_project": True, "project_id": project})
        self.assertEqual(response.status_code, 200, response.text)
        configured = module.load_ai()
        added = configured["providers"][response.json()["id"]]
        self.assertEqual(added["allowed_projects"], [str(self.project.resolve())])
        self.assertEqual(added["models"], ["fixture-model"])
        self.assertEqual(model_roles.connection("B", configured)["api_key"], "fixture-existing")
        self.assertNotIn("fixture-channel", path.read_text(encoding="utf-8"))

    def test_free_channel_import_preserves_a_newer_settings_write(self):
        from integration import free_channels

        project = self.app.state.store.register(self.project)
        path = self.root / "ai.json"
        original = {"base_url": "https://one.invalid/v1", "api_key": "fixture-existing", "model": "legacy"}
        path.write_text(json.dumps(original), encoding="utf-8")
        catalog = {"endpoint": "http://127.0.0.1:43121/v1", "checked_at": "2026-12-03T00:00:00+08:00",
                   "models": [{"id": "fixture-model", "channel": "trae"}]}

        def scan(_port):
            manager = {**original, "model": "changed-during-scan"}
            path.write_text(json.dumps(manager), encoding="utf-8")
            return catalog, "fixture-channel"

        with patch.object(free_channels, "scan", side_effect=scan), \
                patch.object(free_channels, "cache_path", return_value=self.root / "channel-catalog.json"):
            response = self.client.post("/api/ai/free-channels/import", headers=self.headers,
                json={"channel_id": "trae", "authorize_project": True, "project_id": project})
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                         {**original, "model": "changed-during-scan"})
        self.assertFalse((self.root / "channel-catalog.json").exists())

    def test_migration_binding_and_legacy_writes_stay_in_sync(self):
        doc=self.initialize()
        first=doc['default_binding']['provider_id']
        second=self.client.post('/api/ai/providers',headers=self.headers,json={'name':'second','base_url':'https://two.invalid/v1','api_key':'PRIVATE-TWO'}).json()['id']
        response=self.client.put('/api/ai/bindings',headers=self.headers,json={'roles':{'B':{'provider_id':second,'model_id':'same'}}})
        self.assertEqual(response.status_code,200,response.text)
        self.assertNotIn('PRIVATE-TWO',response.text)
        denied=self.client.delete('/api/ai/providers/'+second,headers=self.headers)
        self.assertEqual(denied.status_code,400)
        cleared=self.client.put('/api/ai/bindings',headers=self.headers,json={'roles':{'B':{}}})
        self.assertEqual(cleared.status_code,200,cleared.text)
        self.assertEqual(self.client.delete('/api/ai/providers/'+second,headers=self.headers).status_code,200)
        updated=self.client.put('/api/ai',headers=self.headers,json={'base_url':'https://one.invalid/v1','model':'new'})
        self.assertEqual(updated.status_code,200,updated.text)
        current=json.loads((self.root/'ai.json').read_text(encoding='utf-8'))
        self.assertEqual(current['default_binding'],{'provider_id':first,'model_id':'new','fallbacks':[]})
        self.assertNotIn('PRIVATE-ONE',(self.root/'ai.json').read_text(encoding='utf-8'))
        self.assertEqual(model_roles.connection('B',module.load_ai())['api_key'],'PRIVATE-ONE')

    def test_invalid_binding_and_price_do_not_modify_file(self):
        doc=self.initialize();path=self.root/'ai.json';original=path.read_bytes()
        for fallback in ([None],['invalid']):
            response=self.client.put('/api/ai/bindings',headers=self.headers,json={'default_binding':{**doc['default_binding'],'fallbacks':fallback}})
            self.assertEqual(response.status_code,400,response.text)
            self.assertEqual(path.read_bytes(),original)
        response=self.client.put('/api/ai/providers/'+doc['default_binding']['provider_id'],headers=self.headers,json={'pricing':{'same':{'input':'-1','output':'2'}}})
        self.assertEqual(response.status_code,400,response.text)
        self.assertEqual(path.read_bytes(),original)

    def test_provider_probe_handles_timeout_and_empty_without_500(self):
        from integration import model_roles

        self.initialize()
        created = self.client.post(
            '/api/ai/providers',
            headers=self.headers,
            json={'name': 'probe-p', 'base_url': 'https://probe.invalid/v1', 'api_key': 'KEY-PROBE'},
        ).json()
        pid = created['id']

        class _TimeoutClient:
            timeout = 30
            async def chat(self, *args, **kwargs):
                raise TimeoutError('timed out')

        class _EmptyClient:
            timeout = 30
            async def chat(self, *args, **kwargs):
                return ''

        with patch.object(model_roles, 'service', return_value=_TimeoutClient()):
            res_timeout = self.client.post(f'/api/ai/providers/{pid}/test', headers=self.headers, json={'model_id': 'm1'})
        self.assertEqual(res_timeout.status_code, 504)

        with patch.object(model_roles, 'service', return_value=_EmptyClient()):
            res_empty = self.client.post(f'/api/ai/providers/{pid}/test', headers=self.headers, json={'model_id': 'm1'})
        self.assertEqual(res_empty.status_code, 502)


class OpenRouterSignInTests(unittest.TestCase):
    setUp=fixture.ManagerTests.setUp
    tearDown=fixture.ManagerTests.tearDown

    def test_sign_in_saves_the_key_as_the_openrouter_provider_and_logout_forgets_it(self):
        from integration import openrouter_login, providers
        self.addCleanup(openrouter_login.cancel_all)
        self.assertFalse(self.client.get('/api/ai/openrouter',headers=self.headers).json()['signedIn'])
        with patch.object(providers,'discover',side_effect=ValueError('offline')):
            started=self.client.post('/api/ai/openrouter/login',headers=self.headers,json={'open_browser':False})
            self.assertEqual(started.status_code,200,started.text)
            view=started.json()
            self.assertEqual('pending',view['status'])
            flow=openrouter_login._FLOWS[view['loginId']]
            with patch.object(openrouter_login,'exchange',return_value='sk-or-v1-fixture'):
                self.assertTrue(flow.complete({'state':flow.state,'code':'c1'}))
        polled=self.client.get(f"/api/ai/openrouter/login/{view['loginId']}",headers=self.headers).json()
        self.assertEqual('success',polled['status'])
        status=self.client.get('/api/ai/openrouter',headers=self.headers).json()
        self.assertTrue(status['signedIn'])
        self.assertEqual(polled['providerId'],status['providerId'])
        listing=self.client.get('/api/ai/providers',headers=self.headers)
        self.assertNotIn('sk-or-v1-fixture',listing.text)
        provider=next(p for p in listing.json()['providers'] if p['id']==status['providerId'])
        self.assertEqual('https://openrouter.ai/api/v1',provider['base_url'])
        # a second sign-in updates the same provider instead of adding another
        again=openrouter_login.LoginFlow(on_key=flow.on_key)
        self.addCleanup(again.stop)
        with patch.object(providers,'discover',side_effect=ValueError('offline')), \
             patch.object(openrouter_login,'exchange',return_value='sk-or-v1-second'):
            self.assertTrue(again.complete({'state':again.state,'code':'c2'}))
        self.assertEqual(status['providerId'],again.provider_id)
        gone=self.client.delete('/api/ai/openrouter',headers=self.headers)
        self.assertEqual(gone.status_code,200,gone.text)
        self.assertFalse(gone.json()['signedIn'])
