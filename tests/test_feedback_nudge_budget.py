from unittest import mock

from test_ws import Base
from ws import core


class NudgeBudgetTests(Base):
    def test_daily_feedback_check_stops_at_its_time_budget(self):
        for n in range(1, 9):
            core.feedback_add(self.root, f'Synthetic feedback {n}', 'bug')
            core.feedback_link(self.root, n, core.PROJECT_URL + f'/issues/{n}')
        calls, clock = [], [1000.0]

        def slow(url):
            calls.append(url)
            clock[0] += 5  # each request uses its full timeout
            raise OSError('timed out')
        with mock.patch.dict('os.environ', {'WS_OFFLINE': '0'}), \
                mock.patch.object(core, 'check_update', return_value={'update_available': False}), \
                mock.patch.object(core, '_get_json', side_effect=slow), \
                mock.patch.object(core.time, 'monotonic', side_effect=lambda: clock[0]):
            core.notices(self.root)
        self.assertLessEqual(len(calls), 2, calls)  # 6 s budget: at most two 5 s requests, not one per issue
