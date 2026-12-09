"""0.8.0 configs bound to the removed free channel must still accept a new provider."""
import unittest

from integration import providers


class RetiredBindingUpgradeTest(unittest.TestCase):
    def test_adding_a_provider_is_not_blocked_by_a_free_channel_binding(self):
        config = {
            'provider_schema': 1,
            'multi_model': True,
            'default_binding': {'provider_id': 'ofm-standalone', 'model_id': 'auto', 'fallbacks': []},
            'roles': {'A': {'provider_id': 'ofm-standalone', 'model_id': 'auto', 'fallbacks': []}},
            'providers': {'ofm-standalone': {'id': 'ofm-standalone', 'name': '免费', 'protocol': 'ofm_standalone',
                                             'base_url': 'http://127.0.0.1:9/v1', 'api_key': 'x',
                                             'enabled': True, 'revision': 1}},
        }
        doc, identity = providers.save(config, None, {'name': 'DeepSeek', 'base_url': 'https://api.deepseek.com/v1',
                                                       'api_key': 'sk-test'})
        self.assertEqual('openai_compatible', doc['providers'][identity]['protocol'])
        # The stale binding still refuses to run instead of silently using something else.
        with self.assertRaisesRegex(ValueError, '免费渠道'):
            providers.resolve(doc, doc['default_binding'])


if __name__ == '__main__':
    unittest.main()
