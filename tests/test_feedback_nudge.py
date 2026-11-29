from unittest import mock

from test_ws import Base
from ws import core, support


class FeedbackNudgeEvidenceTests(Base):
    CLOSED = '2026-11-01T00:00:00Z'
    RELEASED = '2026-11-10T00:00:00Z'

    def link_feedback(self):
        core.feedback_add(self.root, 'A synthetic feedback item', 'bug')
        url = core.PROJECT_URL + '/issues/5'
        core.feedback_link(self.root, 1, url)
        return url

    def fake_github(self, url):
        if url.endswith('/issues/5'):
            return {'state': 'closed', 'closed_at': self.CLOSED}
        if url.endswith('/issues/5/timeline?per_page=100'):
            return []
        if '/releases?per_page=' in url:
            return [
                {'draft': False, 'published_at': self.RELEASED, 'tag_name': 'v1.3.0', 'body': 'Fixes #5'},
                {'draft': False, 'published_at': '2026-10-20T00:00:00Z', 'tag_name': 'v1.2.0', 'body': 'Earlier release'},
            ]
        return {'update_available': False}

    def test_nudge_uses_release_evidence_from_feedback_sync(self):
        self.link_feedback()
        with mock.patch.dict('os.environ', {'WS_OFFLINE': '0'}), \
                mock.patch.object(core, 'check_update', return_value={'update_available': False}), \
                mock.patch.object(core, '_get_json', side_effect=self.fake_github):
            notices = core.notices(self.root)
        fixed = next(n for n in notices if n['kind'] == 'fixed')
        self.assertIn('Release 1.3.0 notes mention it', fixed['message'])
        self.assertIn('releases/tag/v1.3.0', fixed['message'])
        self.assertNotIn('update to get the fix if released', fixed['message'].lower())
        self.assertEqual(fixed, support.feedback_notice(core.PROJECT_URL + '/issues/5',
                         {'version': '1.3.0', 'url': core.PROJECT_URL + '/releases/tag/v1.3.0'}))

    def test_nudge_says_release_is_unconfirmed_without_release_notes(self):
        self.link_feedback()
        def no_release(url):
            if url.endswith('/issues/5'):
                return {'state': 'closed', 'closed_at': self.CLOSED}
            if url.endswith('/issues/5/timeline?per_page=100'):
                return []
            if '/releases?per_page=' in url:
                return []
            return {'update_available': False}
        with mock.patch.dict('os.environ', {'WS_OFFLINE': '0'}), \
                mock.patch.object(core, 'check_update', return_value={'update_available': False}), \
                mock.patch.object(core, '_get_json', side_effect=no_release):
            notices = core.notices(self.root)
        fixed = next(n for n in notices if n['kind'] == 'fixed')
        self.assertIn('release not confirmed', fixed['message'])

    def test_nudge_offline_does_not_make_network_calls(self):
        self.link_feedback()
        with mock.patch.dict('os.environ', {'WS_OFFLINE': '1'}), \
                mock.patch.object(core, '_get_json', side_effect=AssertionError('network must stay off')) as fetch:
            notices = core.notices(self.root)
        self.assertNotIn('fixed', {n['kind'] for n in notices})
        fetch.assert_not_called()
