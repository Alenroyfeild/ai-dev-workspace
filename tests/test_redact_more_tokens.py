import time
import unittest

from ws import core

HEX, MIX = '0a1b2c3d4e5f6978', 'q7Zk2Vw9Xr4Tn8Bm5Lp3Hd6Jf1Gs0Cy7Pe2Qa9WuR4tY'  # invented
TOKENS = (
    f'xapp-1-A0123BC456-1234567890-{HEX * 4}', f'glptt-{MIX}', f'glrt-{MIX[:20]}', f'gldt-{MIX[:20]}', f'GOCSPX-{MIX[:28]}', f'ya29.{MIX}', f'whsec_{MIX[:32]}', f'SG.{MIX[:22]}.{MIX[:43]}', f'dop_v1_{HEX * 4}', f'shpat_{HEX * 2}', f'lin_api_{MIX[:40]}',
    f'figd_{MIX}', f'tskey-auth-{MIX[:17]}-{MIX[:32]}', f'ATATT3xFfGF0{MIX}', f'hvs.{MIX}', f'dckr_pat_{MIX[:27]}', f'dapi{HEX * 2}', f'sbp_{HEX * 2}{HEX[:8]}', f'sb_secret_{MIX[:31]}', f'PMAK-{HEX}{HEX[:8]}-{HEX * 2}{HEX[:2]}', f'AGE-SECRET-KEY-1{MIX.upper()}{MIX.upper()[:15]}',
    f'1234567890:AA{MIX[:33]}', f'SK{HEX * 2}', f'gsk_{MIX}', f'xai-{MIX}', f'r8_{MIX[:37]}', f'pplx-{MIX}', f'nvapi-{MIX}', f'tvly-{MIX}', f'rubygems_{HEX * 3}', f'sntrys_{MIX}', f'eyJhbGciOiJkaXIifQ..{MIX[:16]}.{MIX}.{MIX[:22]}',
)
KEPT = ('figd_design_system_tokens_for_the_new_page_layout', 'whsec_ is the prefix', 'tskey-auth-', 'glrt-runner-token-of-the-project', 'SG.values.yaml', 'pul-', 'xai-research-notes-for-the-next-version-of-it', 'SKU0a1b2c', '12345678:AA', 'dapi_reference_page', 'hvs.namespace', 'r8_optimizer_rules_for_the_android_release_build')


class MoreTokensTests(unittest.TestCase):
    def test_each_token_is_hidden_whole(self):
        for token in TOKENS:
            for text, expected in ((f'use {token} now', 'use [REDACTED] now'), (f'"{token}"', '"[REDACTED]"'), (f'({token}).', '([REDACTED]).')): self.assertEqual(core.redact(text), expected, text)

    def test_names_that_look_alike_stay(self):
        for text in KEPT: self.assertEqual(core.redact(f'see {text} there'), f'see {text} there')

    def test_a_private_mark_in_a_token_leaves_no_piece(self):
        for token in TOKENS:
            half = len(token) - 12; out = core.plain_text(f'{token[:half]}<private>{token[half:half + 3]}</private>{token[half + 3:]}'); self.assertNotIn(token[-9:], out); self.assertNotIn(token[half - 9:half], out)

    def test_hostile_input_stays_fast(self):
        for unit in ('eyJ-', 'eyJaaaaaaaaaaaa..', 'whsec_', 'SG.a', '1234567890', 'tskey-ab-', 'hvs.1', 'xai-1', 'figd_1', 'glrt-1'):
            start = time.process_time(); core.redact(unit * (300000 // len(unit))); self.assertLess(time.process_time() - start, 8, unit)


if __name__ == '__main__':
    unittest.main()
