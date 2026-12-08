'''
S0 骨架的验收测试。

四组断言：

1. **接口面对齐**：Linux 侧必须能解析出 Windows 的每一个公开名（不能 AttributeError）
2. **分级已登记**：AST 扫出来的名字集合 == 注册表集合，无遗漏无多余
3. **桩可调用且说明原因**：C 级说"不可行"，planned 说"阶段"
4. **安全默认**：dry_run=True 时不碰任何 UI；白名单/限速生效

另外覆盖 `empirical` 的解析规则、`models` 的不可变性、`files` 的本地扫描。
全部不依赖 DISPLAY / AT-SPI / 微信。
'''
import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin import linux
from pyweixin.linux import compat, empirical, models, safety
from pyweixin.linux.runtime import (LinuxRuntimeError, Runtime, RuntimeConfig,
                                    default_runtime)
from pyweixin.linux.safety import (AllowList, AuditLog, DryRunResult, RateLimited,
                                  RateLimiter, SafetyPolicy, SendBlocked)

SRC = ROOT / 'src' / 'pyweixin'


# --------------------------------------------------------------------------- #
# 独立实现一遍 AST 扫描，避免"测试直接复用了被测代码"
# --------------------------------------------------------------------------- #
def scan_windows_names() -> set[str]:
    names = set()

    def qualify(module, cls, member):
        if module == 'utils':
            return f'utils.{cls}.{member}' if cls else f'utils.{member}'
        if module == 'WeChatTools':
            return f'{cls}.{member}'
        return f'{module}.{cls}.{member}'

    for module, rel in (('WeChatAuto', 'WeChatAuto.py'),
                        ('WeChatTools', 'WeChatTools.py'),
                        ('utils', 'utils.py')):
        tree = ast.parse((SRC / rel).read_text(encoding='utf-8'))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, ast.FunctionDef) and not sub.name.startswith('_'):
                        names.add(qualify(module, node.name, sub.name))
            elif isinstance(node, ast.FunctionDef) and not node.name.startswith('_'):
                names.add(qualify(module, None, node.name))
    return names


def resolve(name: str):
    '''按 Windows 的写法解析到 Linux 门面上的成员。'''
    parts = name.split('.')
    if parts[0] == 'WeChatAuto':
        return getattr(getattr(linux.WeChatAuto, parts[1]), parts[2])
    if parts[0] == 'utils':
        if len(parts) == 3:
            return getattr(getattr(linux.utils, parts[1]), parts[2])
        return getattr(linux.utils, parts[1])
    return getattr(getattr(linux, parts[0]), parts[1])


class TestSurfaceParity(unittest.TestCase):
    def test_registry_matches_windows_source(self):
        windows = scan_windows_names()
        registered = set(compat.names())
        self.assertEqual(windows - registered, set(), '注册表缺少这些 Windows 名字')
        self.assertEqual(registered - windows, set(), '注册表登记了 Windows 不存在的名字')

    def test_surface_size(self):
        self.assertEqual(len(compat.all_specs()), 141)

    def test_every_name_resolvable(self):
        for spec in compat.all_specs():
            with self.subTest(name=spec.name):
                member = resolve(spec.name)
                self.assertTrue(callable(member),
                                f'{spec.name} 解析到不可调用对象：{member!r}')

    def test_no_attribute_error(self):
        for spec in compat.all_specs():
            with self.subTest(name=spec.name):
                try:
                    resolve(spec.name)
                except AttributeError as exc:
                    self.fail(f'出现 AttributeError（不允许）：{spec.name}: {exc}')

    def test_aliases_exist(self):
        self.assertIs(linux.Navigator.open_chat, linux.Navigator.open_dialog_window)
        self.assertIs(getattr(linux.Navigator, 'capture_login_qrcode'),
                      getattr(linux.Navigator, 'capture_Login_QRCode'))

    def test_linux_auto_alias(self):
        from pyweixin import linux_auto
        self.assertIs(linux_auto.LinuxAuto, linux.WeChatAuto)


class TestGrading(unittest.TestCase):
    def test_grades_are_valid(self):
        for spec in compat.all_specs():
            with self.subTest(name=spec.name):
                self.assertIn(spec.grade, ('A', 'B', 'C'))
                self.assertIn(spec.status, ('implemented', 'planned', 'infeasible'))

    def test_infeasible_iff_grade_c(self):
        for spec in compat.all_specs():
            with self.subTest(name=spec.name):
                self.assertEqual(spec.grade == 'C', spec.status == 'infeasible')

    def test_c_stub_reason(self):
        spec = compat.get('WeChatAuto.Call.voice_call')
        self.assertEqual(spec.grade, 'C')
        with self.assertRaises(NotImplementedError) as ctx:
            resolve(spec.name)('张三')
        msg = str(ctx.exception)
        self.assertIn('不可行', msg)
        self.assertIn(spec.note, msg)
        self.assertIn('docs/LINUX-PARITY.md', msg)

    def test_registry_regenerable(self):
        # 2026-12-04 全量回填后钉死：_registry.py 必须可由 gen_registry 无损生成
        # （改注册表 -> 走 scripts/gen_registry.py，不再手改 _registry.py）
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            '_genreg', str(ROOT / 'scripts' / 'gen_registry.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        gen = {e['name']: e for e in mod.build()}
        for s in compat.all_specs():
            g = gen.get(s.name)
            self.assertIsNotNone(g, s.name)
            for f in ('grade', 'phase', 'note', 'status'):
                self.assertEqual(getattr(s, f), g[f], f'{s.name}.{f}')

    def test_planned_stub_reason(self):
        # 用一个仍然是 planned 的名字（历史样本 pull_messages/save_media/message_chain/
        #     post_moments/open_chatfiles 全都被实现掉了——这就是推进的证明；
        #     现用 open_search：搜一搜窗函数，未排期，长期稳定）
        spec = compat.get('Navigator.open_search')
        self.assertEqual(spec.status, 'planned')
        with self.assertRaises(NotImplementedError) as ctx:
            resolve(spec.name)('张三', 10)
        msg = str(ctx.exception)
        self.assertIn('尚未实现', msg)
        self.assertIn(spec.phase, msg)

    def test_implemented_are_not_stubs(self):
        for spec in compat.all_specs():
            if spec.status != 'implemented':
                continue
            with self.subTest(name=spec.name):
                member = resolve(spec.name)
                self.assertFalse(hasattr(member, '_linux_spec'),
                                 f'{spec.name} 声称已实现但仍是桩')

    def test_summary_math(self):
        s = linux.summary()
        self.assertEqual(s['total'], s['grades']['A'] + s['grades']['B'] + s['grades']['C'])
        self.assertEqual(s['reachable'], s['total'] - s['grades']['C'])
        self.assertAlmostEqual(s['alignment_rate'],
                               s['implemented'] / s['reachable'], places=4)

    def test_describe_accepts_short_names(self):
        self.assertIn('等级=C', linux.describe('Call.voice_call'))
        self.assertIn('等级=A', linux.describe('Messages.send_messages_to_friend'))


class TestImportHygiene(unittest.TestCase):
    def test_import_without_display_or_atspi(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ('DISPLAY', 'DBUS_SESSION_BUS_ADDRESS', 'AT_SPI_BUS_ADDRESS')}
        env['PYTHONPATH'] = str(ROOT / 'src')
        code = ('import pyweixin; '
                'from pyweixin import WeChatAuto, Tools, Navigator, linux; '
                'assert pyweixin.PLATFORM == "linux"; '
                'print(len(linux.surface()))')
        out = subprocess.run([sys.executable, '-c', code], env=env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), '141')

    def test_linux_package_does_not_import_platform_at_import_time(self):
        # 只是 import 门面，不应该把 AT-SPI/X11 模块拉进来
        env = {k: v for k, v in os.environ.items()
               if k not in ('DISPLAY', 'DBUS_SESSION_BUS_ADDRESS')}
        env['PYTHONPATH'] = str(ROOT / 'src')
        code = ('import sys; import pyweixin.linux; '
                'bad=[m for m in ("gi","pywinauto","win32gui") if m in sys.modules]; '
                'print(bad)')
        out = subprocess.run([sys.executable, '-c', code], env=env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), '[]')


class TestSafetyDefaults(unittest.TestCase):
    def test_dry_run_default(self):
        self.assertTrue(SafetyPolicy().dry_run)
        self.assertFalse(SafetyPolicy.live().dry_run)

    def test_allowlist_unrestricted_by_default(self):
        self.assertFalse(AllowList().restricted)
        self.assertEqual(AllowList().check('张三'), '张三')

    def test_allowlist_blocks(self):
        al = AllowList({'文件传输助手'})
        self.assertEqual(al.check('  文件传输助手 '), '文件传输助手')
        with self.assertRaises(SendBlocked):
            al.check('张三')

    def test_rate_limiter(self):
        rl = RateLimiter(min_interval=10, per_minute=5)
        rl.acquire(now=1000.0)
        with self.assertRaises(RateLimited):
            rl.acquire(now=1001.0)
        rl.acquire(now=1011.0)          # 间隔够了

    def test_rate_limiter_per_minute(self):
        rl = RateLimiter(min_interval=0, per_minute=2)
        rl.acquire(now=1000.0)
        rl.acquire(now=1000.1)
        with self.assertRaises(RateLimited):
            rl.acquire(now=1000.2)

    def test_audit_log_never_stores_body(self):
        with tempfile.TemporaryDirectory() as td:
            log = AuditLog(path=os.path.join(td, 'a.jsonl'))
            log.record('send_text', '文件传输助手', '超级机密的正文', dry_run=True)
            content = Path(log.path).read_text(encoding='utf-8')
            self.assertNotIn('超级机密的正文', content)
            self.assertIn('"length": 7', content)
            self.assertEqual(len(log.tail(1)), 1)

    def test_dry_run_send_does_not_touch_backend(self):
        class Exploding:
            def __getattr__(self, item):
                raise AssertionError(f'不允许触碰驱动：{item}')

        with tempfile.TemporaryDirectory() as td:
            policy = SafetyPolicy(dry_run=True, audit=AuditLog(path=os.path.join(td, 'a.jsonl')))
            rt = Runtime(driver=Exploding(), config=RuntimeConfig(policy=policy))
            res = rt.send_text('文件传输助手', 'hi')
            self.assertIsInstance(res, DryRunResult)
            self.assertTrue(res.would_send)
            self.assertEqual(res.length, 2)
            self.assertFalse(hasattr(rt, '_client') and rt._client is not None)

    def test_dry_run_respects_whitelist(self):
        with tempfile.TemporaryDirectory() as td:
            policy = SafetyPolicy(dry_run=True, allow=AllowList({'文件传输助手'}),
                                  audit=AuditLog(path=os.path.join(td, 'a.jsonl')))
            rt = Runtime(driver=object(), config=RuntimeConfig(policy=policy))
            with self.assertRaises(LinuxRuntimeError) as ctx:
                rt.send_text('张三', 'hi')
            self.assertEqual(ctx.exception.kind, 'blocked')


class TestEmpirical(unittest.TestCase):
    def test_parse_row_with_unread_and_mute(self):
        row = empirical.parse_chat_row('公众号\n[5条] 某某直播间: 直播\n20:00\n')
        self.assertEqual(row.name, '公众号')
        self.assertEqual(row.unread, 5)
        self.assertFalse(row.muted)

    def test_parse_row_muted(self):
        row = empirical.parse_chat_row('测试群B\n\n\n消息免打扰\n')
        self.assertEqual(row.name, '测试群B')
        self.assertTrue(row.muted)
        self.assertEqual(row.unread, 0)

    def test_parse_row_plain(self):
        row = empirical.parse_chat_row('文件传输助手\n\n\n')
        self.assertEqual(row.name, '文件传输助手')
        self.assertEqual(row.preview, '')

    def test_windows_regex_does_not_match_linux_format(self):
        # 这条断言记录了"不能直接复用 Windows 正则"这个事实
        self.assertIsNone(empirical.UNREAD_TEXT.search('[5条] 预览'))
        self.assertIsNotNone(empirical.UNREAD_BRACKET.search('[5条] 预览'))

    def test_classify_text(self):
        self.assertEqual(empirical.classify_text('[图片]'), 'image')
        self.assertEqual(empirical.classify_text('[文件] a.pdf'), 'file')
        self.assertEqual(empirical.classify_text('普通文本'), 'text')
        self.assertEqual(empirical.classify_text('[微信红包]恭喜发财'), 'redpacket')

    def test_time_only(self):
        for s in ('20:20', '昨天 08:08', '星期四 20:25', '2026年11月26日'):
            self.assertTrue(empirical.TIME_ONLY.match(s), s)
        self.assertFalse(empirical.TIME_ONLY.match('[图片]'))

    def test_bubble_direction_logic(self):
        # 左侧全背景 -> 没有头像 -> 自己发的
        bg = (0x1E, 0x1E, 0x1F)
        w, h = 20, 10
        pixels = [bg] * (w * h)
        self.assertTrue(empirical.is_self_bubble_from_pixels(pixels, w, h))
        # 左侧有大量非背景像素 -> 有头像 -> 对方发的
        pixels2 = [(255, 200, 100)] * (w * h)
        self.assertFalse(empirical.is_self_bubble_from_pixels(pixels2, w, h))

    def test_bubble_direction_bad_input(self):
        self.assertIsNone(empirical.is_self_bubble_from_pixels([], 0, 0))


class TestModels(unittest.TestCase):
    def test_frozen(self):
        m = models.Message(content='hi')
        with self.assertRaises(Exception):
            m.content = 'changed'

    def test_to_dict(self):
        row = models.ChatRow(name='A', unread=2, muted=True)
        d = row.to_dict()
        self.assertEqual(d['name'], 'A')
        self.assertEqual(d['unread'], 2)
        self.assertTrue(d['muted'])

    def test_message_defaults(self):
        m = models.Message(content='x')
        self.assertEqual(m.kind, 'text')
        self.assertIsNone(m.is_self)


class TestFileLibrary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        base = root / 'wxid_test_abcd' / 'msg'
        (base / 'file' / 'chatA').mkdir(parents=True)
        (base / 'attach' / 'chatA').mkdir(parents=True)
        (base / 'video' / 'chatB').mkdir(parents=True)
        (base / 'file' / 'chatA' / 'a.pdf').write_bytes(b'x' * 10)
        (base / 'attach' / 'chatA' / 'b.png').write_bytes(b'y' * 20)
        (base / 'video' / 'chatB' / 'c.mp4').write_bytes(b'z' * 30)

    def tearDown(self):
        self.tmp.cleanup()

    def test_accounts_and_conversations(self):
        from pyweixin.linux.files import FileLibrary
        lib = FileLibrary(root=str(self.root))
        self.assertTrue(lib.available)
        self.assertEqual(lib.accounts(), ['wxid_test_abcd'])
        self.assertEqual(lib.conversations(), ['chatA', 'chatB'])

    def test_iter_and_kinds(self):
        from pyweixin.linux.files import FileLibrary
        lib = FileLibrary(root=str(self.root))
        names = sorted(e.name for e in lib.iter_files())
        self.assertEqual(names, ['a.pdf', 'b.png', 'c.mp4'])
        kinds = {e.name: e.kind for e in lib.iter_files()}
        self.assertEqual(kinds['a.pdf'], 'doc')
        self.assertEqual(kinds['b.png'], 'image')
        self.assertEqual(kinds['c.mp4'], 'video')

    def test_filter_by_kind_and_conversation(self):
        from pyweixin.linux.files import FileLibrary
        lib = FileLibrary(root=str(self.root))
        self.assertEqual([e.name for e in lib.iter_files(kind='image')], ['b.png'])
        self.assertEqual([e.name for e in lib.iter_files(conversation='chatB')], ['c.mp4'])

    def test_stats(self):
        from pyweixin.linux.files import FileLibrary
        lib = FileLibrary(root=str(self.root))
        st = lib.stats()
        self.assertEqual(st['total_files'], 3)
        self.assertEqual(st['total_bytes'], 60)

    def test_missing_root_is_safe(self):
        from pyweixin.linux.files import FileLibrary
        lib = FileLibrary(root=str(self.root / 'nope'))
        self.assertFalse(lib.available)
        self.assertEqual(lib.accounts(), [])
        self.assertEqual(list(lib.iter_files()), [])


class TestApiSurfaceJson(unittest.TestCase):
    def test_json_matches_registry(self):
        path = ROOT / 'docs' / 'api-surface.json'
        self.assertTrue(path.exists(), 'docs/api-surface.json 缺失')
        data = json.loads(path.read_text(encoding='utf-8'))
        names_json = {e['name'] for e in data['entries']}
        self.assertEqual(names_json, set(compat.names()))
        self.assertEqual(data['summary'], linux.summary())

    def test_json_entries_have_grade_and_status(self):
        data = json.loads((ROOT / 'docs' / 'api-surface.json').read_text(encoding='utf-8'))
        for e in data['entries']:
            with self.subTest(name=e['name']):
                self.assertIn(e['linux']['grade'], ('A', 'B', 'C'))
                self.assertIn(e['linux']['status'], ('implemented', 'planned', 'infeasible'))


if __name__ == '__main__':
    unittest.main(verbosity=2)


class TestBubbleRealColors(unittest.TestCase):
    """消息方向判定：用**真实实测颜色**，不能用代码常量自证。

    2026-12-01 发现：原测试用 BG_DARK 自身当背景色，属循环论证；
    换成真机实测背景 (37,37,38) 后暴露两个问题：
      1. BG_DARK 原值 (30,30,31) 是猜的，实测是 (37,37,38)；
      2. 颜色距离阈值复用了像素计数阈值 120，导致白色头像
         到 BG_LIGHT 距离仅 8.7 -> 永远判成背景。
    """

    def _px(self, color, w=20, h=10):
        return [color] * (w * h)

    def test_real_dark_background_is_self(self):
        from pyweixin.linux import empirical
        self.assertTrue(empirical.is_self_bubble_from_pixels(
            self._px((37, 37, 38)), 20, 10))

    def test_skin_tone_avatar_is_other(self):
        from pyweixin.linux import empirical
        self.assertFalse(empirical.is_self_bubble_from_pixels(
            self._px((230, 190, 160)), 20, 10))

    def test_colorful_avatar_is_other(self):
        from pyweixin.linux import empirical
        self.assertFalse(empirical.is_self_bubble_from_pixels(
            self._px((80, 140, 200)), 20, 10))

    def test_light_background_is_self(self):
        from pyweixin.linux import empirical
        self.assertTrue(empirical.is_self_bubble_from_pixels(
            self._px((250, 250, 250)), 20, 10))

    def test_documented_limitation_pure_white(self):
        """已知局限：纯白头像与浅色背景同色，启发式无法区分。

        这不是 bug，是像素启发式的固有边界。记录下来防止有人误以为是回归。
        """
        from pyweixin.linux import empirical
        self.assertTrue(empirical.is_self_bubble_from_pixels(
            self._px((255, 255, 255)), 20, 10))
