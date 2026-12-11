"""内置队伍代码都要能加载：语法对、定义了该有的类、类继承 BaseChar。

移植自 coco-ww tests/test_team_code.py，断言原样保留。
改动：队伍目录从本仓库的 data/custom_teams 读（安装时才拷进 working），
不在 cwd 下的 configs 里找；模块名加本仓库前缀避免和真实缓存冲突。
"""

import json
import unittest
from pathlib import Path

from src.char import CustomCharLoader as loader

REPO = Path(__file__).resolve().parents[2]
TEAMS = REPO / "data" / "custom_teams"


def team_folders():
    # 和 list_custom_teams 一样不看 .xxx 临时目录和 .backup 备份
    return sorted(p for p in TEAMS.iterdir()
                  if p.is_dir() and not p.name.startswith('.') and not p.name.endswith('.backup'))


def code_files(folder, class_name):
    for path in (folder / f'{class_name}.py', folder / f'{class_name}{loader.TEAM_IMPORT_SUFFIX}'):
        if path.is_file():
            yield path


class TeamCodeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.char_classes = loader._registered_char_classes()

    def test_there_are_teams(self):
        self.assertTrue(team_folders())

    def test_manifests_are_valid(self):
        for folder in team_folders():
            with self.subTest(team=folder.name):
                manifest = json.loads((folder / loader.TEAM_MANIFEST_FILE).read_text(encoding='utf-8'))
                self.assertIsInstance(manifest, dict)
                self.assertIn(manifest.get('code_mode', loader.TEAM_CODE_MODE_IMPORT),
                              (loader.TEAM_CODE_MODE_IMPORT, loader.TEAM_CODE_MODE_BUILTIN))

    def test_every_code_file_loads(self):
        loaded = 0
        for folder in team_folders():
            for class_name in folder.name.split('__'):
                if class_name not in self.char_classes:
                    with self.subTest(team=folder.name, char=class_name):
                        self.fail('队伍目录名里有框架不认识的角色')
                    continue
                for path in code_files(folder, class_name):
                    name = path.relative_to(TEAMS).as_posix()
                    with self.subTest(file=name):
                        loader._validate_character_code(path.read_text(encoding='utf-8'), class_name, path)
                        module = 'coco_merge_team_test_' + name.replace('/', '_').replace('.', '_')
                        cls = loader._load_class_from_file(self.char_classes[class_name], path, module)
                        self.assertEqual(cls.__name__, class_name)
                        loaded += 1
        self.assertGreater(loaded, 0)


if __name__ == "__main__":
    unittest.main()