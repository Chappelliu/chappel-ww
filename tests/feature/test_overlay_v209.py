"""coco-ww v2.0.9 同步进来的 overlay 新行为（双模态按队友定、说明标题/模态解析、SendInput 松开）。

在仓库根用 tools/run_feature_tests.py 跑。
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.combat import MacroKit as kit_module
from src.endgame import axis_catalog
from src.endgame.characters import mode_by_team, team_modes


class ModeRulesTest(unittest.TestCase):
    def test_hsin_modes_by_teammates(self):
        self.assertEqual(mode_by_team('Hsin', ('Hsin', 'Suoming', 'ShoreKeeper'))[0], '同奏')
        self.assertEqual(mode_by_team('Hsin', ('Hsin', 'Douling', 'Verina'))[0], '电磁')
        self.assertEqual(mode_by_team('Hsin', ('Hsin', 'Lily', 'ShoreKeeper'))[0], '同奏')

    def test_other_dual_mode_characters(self):
        cases = [
            ('Aemeath', ('Aemeath', 'Denia', 'ShoreKeeper'), '聚爆'),
            ('Aemeath', ('Aemeath', 'Linnai', 'Mornye'), '震谐'),
            ('Lucilla', ('Lucilla', 'Xigelika', 'ShoreKeeper'), '声骸'),
            ('Lucilla', ('Lucilla', 'Suisui', 'ShoreKeeper'), '霜渐'),
            ('Denia', ('Denia', 'Luhesi', 'Mornye'), '集谐'),
            ('Denia', ('Denia', 'Changli', 'ShoreKeeper'), '聚爆'),
            ('Linnai', ('Linnai', 'Luhesi', 'Mornye'), '集谐'),
            ('Linnai', ('Linnai', 'Jinhsi', 'ShoreKeeper'), '震谐'),
            ('Anna', ('Anna', 'Suoming', 'Mornye'), '恒谐'),
            ('Anna', ('Anna', 'Aemeath', 'Mornye'), '震谐'),
        ]
        for name, members, expected in cases:
            with self.subTest(name=name, members=members):
                self.assertEqual(mode_by_team(name, members)[0], expected)

    def test_written_mode_wins_and_all_members_get_one(self):
        members = ('Hsin', 'Suoming', 'ShoreKeeper')
        self.assertEqual(team_modes(members), {'Hsin': '同奏'})
        self.assertEqual(team_modes(members, written={'Hsin': '电磁'}), {'Hsin': '电磁'})


class ModeParseTest(unittest.TestCase):
    def test_hsin_and_aemeath_accept_bare_words(self):
        self.assertEqual(axis_catalog.parse_char_modes('心电磁一号位', '', ('Hsin', 'Lily', 'Suoming')),
                         {'Hsin': '电磁'})
        self.assertEqual(axis_catalog.parse_char_modes('', '震谐爱弥斯', ('Aemeath', 'Linnai', 'Mornye')),
                         {'Aemeath': '震谐'})

    def test_other_characters_need_the_mode_word(self):
        members = ('Lucilla', 'Rover', 'ShoreKeeper')
        self.assertEqual(axis_catalog.parse_char_modes('', '共鸣模态·霜渐', members), {'Lucilla': '霜渐'})
        self.assertEqual(axis_catalog.parse_char_modes('', '声骸技能队', members), {})

    def test_description_title(self):
        self.assertEqual(axis_catalog.description_title('标题行\n内容', 'x'), '标题行')
        self.assertEqual(axis_catalog.description_title('【使用说明】\n1. 第一条',
                                                        'Phoebe_Rover_Zani - 4终夜循环'), '4终夜循环')
        self.assertEqual(axis_catalog.description_title('', '包名'), '包名')


class ReleaseAttackTest(unittest.TestCase):
    def make_kit(self):
        kit = object.__new__(kit_module.MacroKit)
        kit.logger = mock.MagicMock()
        kit.task = mock.MagicMock()
        return kit

    def test_send_input_hold_is_released_with_send_input(self):
        kit = self.make_kit()
        with mock.patch.object(kit_module, 'send_input_left', return_value=True) as send:
            kit.attack_down(True)
            kit.release_attack()
        send.assert_has_calls([mock.call(False), mock.call(True)])
        self.assertFalse(kit.si_holding)
        self.assertFalse(kit.holding_attack)
        kit.task.mouse_up.assert_not_called()

    def test_postmessage_hold_still_uses_mouse_up(self):
        kit = self.make_kit()
        kit.holding_attack = True
        kit.release_attack()
        kit.task.mouse_up.assert_called_once()
        self.assertFalse(kit.holding_attack)

    def test_send_input_failure_falls_back_to_mouse_up(self):
        kit = self.make_kit()
        kit.si_holding = True
        kit.holding_attack = True
        with mock.patch.object(kit_module, 'send_input_left', return_value=False):
            kit.release_attack()
        kit.logger.warning.assert_called_once()
        self.assertFalse(kit.si_holding)
        self.assertFalse(kit.holding_attack)


class WorkshopCacheTest(unittest.TestCase):
    GOOD = [{'name': 'good'}]
    NEW = [{'name': 'new'}]

    @staticmethod
    def fetch(result, cache):
        from src.gui import CharacterCodeTab
        real_save = axis_catalog.save_workshop_codes
        with mock.patch.object(axis_catalog, 'save_workshop_codes',
                               side_effect=lambda codes: real_save(codes, cache)), \
                mock.patch.object(CharacterCodeTab, 'fetch_all_workshop_teams', return_value=result):
            return CharacterCodeTab.fetch_and_cache_workshop_teams()

    def test_empty_result_keeps_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / 'workshop_codes.json'
            axis_catalog.save_workshop_codes(self.GOOD, cache)
            self.assertEqual(self.fetch([], cache), [])
            self.assertEqual(axis_catalog.load_cached_workshop_codes(cache), self.GOOD)

    def test_non_empty_result_updates_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / 'workshop_codes.json'
            axis_catalog.save_workshop_codes(self.GOOD, cache)
            self.assertEqual(self.fetch(self.NEW, cache), self.NEW)
            self.assertEqual(axis_catalog.load_cached_workshop_codes(cache), self.NEW)


if __name__ == '__main__':
    unittest.main()
