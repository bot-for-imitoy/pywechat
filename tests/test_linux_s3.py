'''
S3 验收测试（第一批：零风险工具 + 通讯录只读枚举 + 历史滚动原型）。

全部 fake：不连微信、不点任何会话。重点覆盖
"虚拟列表滚动采集"的边界（重叠、到底、每屏行数）与路径解析。
'''
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.platform.base import Rect
from pyweixin.linux import contacts, empirical, history, paths, scrolling
from pyweixin.linux.runtime import RuntimeConfig
from pyweixin.linux.safety import AllowList, AuditLog, SafetyPolicy


# --------------------------------------------------------------------------- #
# 假件
# --------------------------------------------------------------------------- #
class El:
    def __init__(self, role, name, rect=(0, 0, 200, 40)):
        self.role = role
        self._name = name
        self._rect = Rect(*rect)
        self.clicks = 0

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return True

    def click_input(self, coords=None):
        self.clicks += 1


class FakeList:
    '''按"滚一格翻一页"的假虚拟列表。'''

    def __init__(self, pages, role='list', name='通讯录', rect=(0, 0, 240, 800),
                 advance_sign=1):
        # advance_sign: 哪个方向的滚动会让列表前进（通讯录=向下=-1，消息=向上=+1）
        self.advance_sign = advance_sign
        self.pages = pages
        self.page = 0
        self.role = role
        self._name = name
        self._rect = Rect(*rect)
        self.scrolls = []

    def children(self):
        return [El('list item', n) for n in self.pages[self.page]]

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return True

    def window_text(self):
        return self._name

    def click_input(self, coords=None):
        pass


class FakeX11:
    def __init__(self, container=None):
        self.container = container
        self.scrolls = []

    def scroll(self, x, y, clicks):
        self.scrolls.append((x, y, clicks))
        if self.container is None:
            return
        # 正数=向上=下一页；负数=向下=上一页
        step = clicks * getattr(self.container, 'advance_sign', 1)
        if step > 0:
            self.container.page = min(self.container.page + step,
                                      len(self.container.pages) - 1)
        elif step < 0:
            self.container.page = max(self.container.page + step, 0)


class FakeSpec:
    """模拟未绑定快照的定位器：resolve() 每次拿到最新的假列表。"""

    def __init__(self, el):
        self.el = el

    def exists(self):
        return True

    def resolve(self):
        return self.el

    def children(self):
        return self.el.children()

    def rectangle(self):
        return self.el.rectangle()


class FakeRT:
    def __init__(self, container=None, app_elements=None):
        self._tmp = tempfile.mkdtemp(prefix='pyweixin-s3-')
        self.config = RuntimeConfig(policy=SafetyPolicy(
            dry_run=True, allow=AllowList({'文件传输助手'}),
            audit=AuditLog(path=os.path.join(self._tmp, 'a.jsonl'))))
        self.container = container
        self.x11 = FakeX11(container)
        self._app = list(app_elements or [])
        self.opened = []
        self.clicks = []
        self.client = self

    def main_window(self, timeout=0):
        return El('frame', '微信')

    @property
    def driver(self):
        return self

    def desktop(self):
        return self

    def window(self, **criteria):
        return FakeSpec(self.container)

    def app_elements(self):
        return list(self._app)

    def click_element(self, el):
        self.clicks.append(el)
        el.click_input()

    def open_chat(self, friend):
        self.opened.append(friend)

    def require_login(self):
        return True

    def current_chat(self):
        return '文件传输助手'

    def read_messages(self, count=10):
        return []


# --------------------------------------------------------------------------- #
class TestPaths(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pyweixin-paths-')
        self.root = os.path.join(self.tmp, 'xwechat_files')
        self.old_env = {k: os.environ.get(k) for k in
                        ('PYWEIXIN_FILES_ROOT', 'PYWEIXIN_ACCOUNT')}
        os.environ['PYWEIXIN_FILES_ROOT'] = self.root
        os.environ.pop('PYWEIXIN_ACCOUNT', None)
        paths.clear_cache()

    def tearDown(self):
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        paths.clear_cache()

    def _account(self, name, hot_age=0):
        base = os.path.join(self.root, name)
        os.makedirs(os.path.join(base, 'config'), exist_ok=True)
        os.makedirs(os.path.join(base, 'db_storage', 'favorite'), exist_ok=True)
        os.makedirs(os.path.join(base, 'msg', 'file'), exist_ok=True)
        os.makedirs(os.path.join(base, 'msg', 'video'), exist_ok=True)
        hot = os.path.join(base, 'config', 'login_configv2.crc')
        with open(hot, 'w') as fh:
            fh.write('x')
        ts = time.time() - hot_age
        os.utime(hot, (ts, ts))
        return base

    def test_wxid_strip(self):
        self.assertEqual(paths.wxid_of('wxid_abc123_d08b'), 'wxid_abc123')
        self.assertEqual(paths.wxid_of('weird'), 'weird')

    def test_current_account_picks_newest(self):
        self._account('wxid_old_1111', hot_age=3600)
        self._account('wxid_new_2222', hot_age=0)
        self.assertEqual(paths.current_account(self.root), 'wxid_new_2222')

    def test_resolve_paths(self):
        self._account('wxid_new_2222')
        p = paths.resolve()
        self.assertIsNotNone(p)
        self.assertEqual(p.wxid, 'wxid_new')
        self.assertTrue(p.db_folder.endswith('db_storage'))
        self.assertTrue(p.chatfiles_folder.endswith(os.path.join('msg', 'file')))
        # Windows（src/pyweixin/WeChatTools.py `where_favoriteTemp_folder`）用的是
        # <wxid>/business/favorite/temp；db_storage/favorite 是收藏的数据库
        self.assertTrue(p.favorite_temp_folder.endswith(
            os.path.join('business', 'favorite', 'temp')))

    def test_env_account_override(self):
        self._account('wxid_a_1111', hot_age=0)
        self._account('wxid_b_2222', hot_age=999)
        os.environ['PYWEIXIN_ACCOUNT'] = 'wxid_b_2222'
        paths.clear_cache()
        self.assertEqual(paths.resolve().account, 'wxid_b_2222')

    def test_missing_root(self):
        os.environ['PYWEIXIN_FILES_ROOT'] = os.path.join(self.tmp, 'nope')
        paths.clear_cache()
        self.assertIsNone(paths.resolve())
        self.assertEqual(paths.list_accounts(os.path.join(self.tmp, 'nope')), [])


class TestToolsFacade(unittest.TestCase):
    def setUp(self):
        self.rt = FakeRT()
        from pyweixin.linux.runtime import set_default_runtime
        set_default_runtime(self.rt)
        self.tmp = tempfile.mkdtemp(prefix='pyweixin-tools-')
        self.old = os.environ.get('PYWEIXIN_FILES_ROOT')
        root = os.path.join(self.tmp, 'xwechat_files')
        base = os.path.join(root, 'wxid_test_abcd')
        for sub in ('config', 'db_storage/favorite', 'msg/file', 'msg/video'):
            os.makedirs(os.path.join(base, sub), exist_ok=True)
        with open(os.path.join(base, 'config', 'login_configv2.crc'), 'w') as fh:
            fh.write('x')
        os.environ['PYWEIXIN_FILES_ROOT'] = root
        paths.clear_cache()

    def tearDown(self):
        from pyweixin.linux.runtime import set_default_runtime
        set_default_runtime(None)
        if self.old is None:
            os.environ.pop('PYWEIXIN_FILES_ROOT', None)
        else:
            os.environ['PYWEIXIN_FILES_ROOT'] = self.old
        paths.clear_cache()

    def test_where_folders(self):
        from pyweixin import linux
        T = linux.Tools
        self.assertTrue(T.where_wxid_folder().endswith('wxid_test_abcd'))
        self.assertTrue(T.where_db_folder().endswith('db_storage'))
        self.assertTrue(T.where_msg_folder().endswith('msg'))
        self.assertTrue(T.where_chatfiles_folder().endswith(os.path.join('msg', 'file')))
        self.assertTrue(T.where_video_folder().endswith(os.path.join('msg', 'video')))
        # 对齐 Windows where_favoriteTemp_folder：<wxid>/business/favorite/temp
        self.assertTrue(T.where_favoriteTemp_folder().endswith(
            os.path.join('business', 'favorite', 'temp')))

    def test_get_current_wxid(self):
        from pyweixin import linux
        self.assertEqual(linux.Tools.get_current_wxid(), 'wxid_test')

    def test_match_duration(self):
        from pyweixin import linux
        self.assertEqual(linux.Tools.match_duration('30s'), 30.0)
        self.assertEqual(linux.Tools.match_duration('2min'), 120.0)
        self.assertIsNone(linux.Tools.match_duration('bad'))

    def test_get_next_item(self):
        from pyweixin import linux
        rows = [El('list item', 'a'), El('list item', 'b')]
        lst = FakeList([['a', 'b']])
        lst.children = lambda: rows
        self.assertEqual(linux.Tools.get_next_item(lst, rows[0]).window_text(), 'b')
        self.assertIsNone(linux.Tools.get_next_item(lst, rows[1]))

    def test_is_scrollable(self):
        from pyweixin import linux
        lst = FakeList([['a', 'b'], ['b', 'c'], ['c', 'd']])
        self.rt.container = lst
        self.rt.x11.container = lst
        self.assertTrue(linux.Tools.is_scrollable(lst))

    def test_is_scrollable_empty(self):
        from pyweixin import linux
        lst = FakeList([[]])
        self.rt.container = lst
        self.rt.x11.container = lst
        self.assertFalse(linux.Tools.is_scrollable(lst))


class TestContactsParsing(unittest.TestCase):
    def test_is_section_header(self):
        for s in ('群聊2', '联系人275', '公众号、服务号36', '企业微信联系人13'):
            self.assertTrue(contacts.is_section_header(s), s)
        for s in ('张三', '联系人', ''):
            self.assertFalse(contacts.is_section_header(s), s)

    def test_section_kind(self):
        self.assertEqual(contacts.section_kind('群聊2'), '群聊')
        self.assertEqual(contacts.section_kind('联系人275'), '联系人')

    def test_slice_section(self):
        names = ['群聊2', 'g1', 'g2', '公众号、服务号36', 'o1', '联系人275', 'a', 'b']
        self.assertEqual(contacts.slice_section(names, '群聊'), ['g1', 'g2'])
        self.assertEqual(contacts.slice_section(names, '联系人'), ['a', 'b'])
        self.assertEqual(contacts.slice_section(names, '企业微信联系人'), [])

    def test_slice_section_last(self):
        names = ['联系人1', 'a', 'b', 'c']
        self.assertEqual(contacts.slice_section(names, '联系人'), ['a', 'b', 'c'])


class TestScrollCollect(unittest.TestCase):
    def test_collect_dedup_overlap(self):
        lst = FakeList([['a', 'b'], ['b', 'c'], ['c', 'd'], ['d', 'e'], ['e', 'f']])
        rt = FakeRT(lst)
        names, stats = scrolling.collect_by_scroll(rt, lst, max_screens=4, step=1,
                                                   settle=0)
        self.assertEqual(names, ['a', 'b', 'c', 'd', 'e', 'f'])
        self.assertEqual(stats.screens, 4)
        self.assertGreater(stats.duplicates, 0)
        self.assertEqual(stats.stopped_reason, 'max_screens')

    def test_collect_stops_when_no_new(self):
        lst = FakeList([['a', 'b'], ['a', 'b'], ['a', 'b']])
        rt = FakeRT(lst)
        names, stats = scrolling.collect_by_scroll(rt, lst, max_screens=5, step=1,
                                                   settle=0)
        self.assertEqual(names, ['a', 'b'])
        self.assertEqual(stats.stopped_reason, 'no_new')

    def test_rows_per_screen_recorded(self):
        lst = FakeList([['a'], ['a', 'b'], ['b', 'c']])
        rt = FakeRT(lst)
        _, stats = scrolling.collect_by_scroll(rt, lst, max_screens=2, step=1,
                                               settle=0)
        self.assertEqual(stats.rows_per_screen[:3], [1, 2, 2])

    def test_merge_overlap(self):
        self.assertEqual(scrolling.merge_overlap(['a', 'b'], ['b', 'c']), ['a', 'b', 'c'])
        self.assertEqual(scrolling.merge_overlap(['a'], ['b']), ['a', 'b'])
        self.assertEqual(scrolling.merge_overlap([], ['x']), ['x'])

    def test_merge_overlap_keeps_duplicates(self):
        # 连发两条相同消息不能被去掉
        self.assertEqual(scrolling.merge_overlap(['好的', '好的'], ['好的', '新']),
                         ['好的', '好的', '新'])


class TestContactsEnum(unittest.TestCase):
    def _pages(self):
        return [
            ['群聊2', 'g1', '公众号、服务号36', '联系人275', 'a', 'b'],
            ['a', 'b', 'c', 'd'],
            ['c', 'd', 'e', 'f'],
        ]

    def test_get_friends_info(self):
        from pyweixin import linux
        lst = FakeList(self._pages(), name='通讯录', advance_sign=-1)
        rt = FakeRT(lst, app_elements=[El('push button', '通讯录'), lst])
        from pyweixin.linux.runtime import set_default_runtime
        set_default_runtime(rt)
        try:
            names = linux.Contacts.get_friends_info()
        finally:
            set_default_runtime(None)
        self.assertEqual(names, ['a', 'b', 'c', 'd', 'e', 'f'])

    def test_get_groups_info(self):
        from pyweixin import linux
        lst = FakeList(self._pages(), name='通讯录', advance_sign=-1)
        rt = FakeRT(lst, app_elements=[El('push button', '通讯录'), lst])
        from pyweixin.linux.runtime import set_default_runtime
        set_default_runtime(rt)
        try:
            names = linux.Contacts.get_groups_info()
        finally:
            set_default_runtime(None)
        self.assertEqual(names, ['g1'])

    def test_expand_section_clicks_header(self):
        lst = FakeList([['群聊2', '公众号、服务号36', '联系人1']])
        rt = FakeRT(lst)
        clicked = contacts.expand_section(rt, lst, '群聊', settle=0)
        self.assertTrue(clicked)
        # 展开后会复核一次；假列表不会真的改变状态，所以至少点了一次
        self.assertGreaterEqual(len(rt.clicks), 1)

    def test_expand_section_skips_when_open(self):
        lst = FakeList([['群聊2', 'g1', '联系人1']])
        rt = FakeRT(lst)
        self.assertFalse(contacts.expand_section(rt, lst, '群聊', settle=0))


class TestHistoryPrototype(unittest.TestCase):
    def test_collect_history_merges_overlap(self):
        lst = FakeList([['m4', 'm5'], ['m3', 'm4', 'm5'], ['m1', 'm2', 'm3']],
                       name='消息')
        rt = FakeRT(lst)
        names, stats = history.collect_history(rt, lst, max_screens=3, step=1,
                                               settle=0, restore_bottom=False)
        self.assertEqual(names, ['m1', 'm2', 'm3', 'm4', 'm5'])
        self.assertEqual(stats.screens, 3)      # 第三次到底后没有新内容
        self.assertEqual(stats.stopped_reason, 'no_new')
        self.assertGreaterEqual(stats.added, 3)

    def test_collect_history_skips_time_rows(self):
        lst = FakeList([['20:20', 'm1', '昨天 08:08', 'm2']], name='消息')
        rt = FakeRT(lst)
        names, _ = history.collect_history(rt, lst, max_screens=0, step=1,
                                           settle=0, restore_bottom=False)
        self.assertEqual(names, ['m1', 'm2'])

    def test_to_messages(self):
        rows = history.to_messages(['[图片]', 'hello'], limit=1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['content'], 'hello')

    def test_pull_messages_facade(self):
        from pyweixin import linux
        lst = FakeList([['m1', 'm2']], name='消息')
        rt = FakeRT(lst)
        rt.client = type('C', (), {'message_list': lambda self: lst})()
        from pyweixin.linux.runtime import set_default_runtime
        set_default_runtime(rt)
        try:
            rows = linux.Messages.pull_messages('文件传输助手', number=5,
                                                max_screens=1, step=1)
        finally:
            set_default_runtime(None)
        self.assertEqual([r['content'] for r in rows], ['m1', 'm2'])


class TestS3AGroup(unittest.TestCase):
    def _pages(self):
        return [
            ['群聊2', '公众号、服务号36', '企业微信联系人3', '联系人275', 'a', 'b'],
            ['a', 'b', 'c', 'd'],
        ]

    def _rt(self):
        from pyweixin.linux.runtime import set_default_runtime
        lst = FakeList(self._pages(), name='通讯录', advance_sign=-1)
        rt = FakeRT(lst, app_elements=[El('push button', '通讯录'), lst])
        set_default_runtime(rt)
        self.addCleanup(lambda: set_default_runtime(None))
        return rt

    def test_section_header_covers_tags_and_recent_groups(self):
        for h in ('标签5', '最近群聊3', '公众号12', '服务号4'):
            self.assertTrue(contacts.is_section_header(h), h)

    def test_official_alias(self):
        names = ['公众号、服务号3', 'o1', 'o2', 'o3', '联系人1', 'a']
        self.assertEqual(contacts.slice_section(names, '公众号'), ['o1', 'o2', 'o3'])
        self.assertEqual(contacts.slice_section(names, '服务号'), ['o1', 'o2', 'o3'])

    def test_wecom_section(self):
        self._rt()
        from pyweixin import linux
        names = linux.Contacts.get_wecom_friends_info()
        self.assertIsInstance(names, list)
        self.assertNotIn('a', names)          # 联系人分区不应混进来

    def test_offacc_and_seracc_share_section(self):
        self._rt()
        from pyweixin import linux
        off = linux.Contacts.get_offAcc_info()
        ser = linux.Contacts.get_serAcc_info()
        self.assertEqual(off, ser)             # 合并分区的已知偏差

    def test_focused_node(self):
        from pyweixin.platform.linux.atspi import Node, Snapshot
        nodes = [Node(0, 'application', 'wechat', 0, 0, 0, 0, 0, None, None),
                 Node(1, 'text', '搜索', 10, 20, 100, 20, 1, 0, None,
                      showing=True, focused=True)]
        snap = Snapshot('wechat', nodes)
        self.assertIsNotNone(snap.focused())
        self.assertEqual(snap.focused().name, '搜索')

    def test_focused_none(self):
        from pyweixin.platform.linux.atspi import Node, Snapshot
        nodes = [Node(0, 'application', 'wechat', 0, 0, 0, 0, 0, None, None)]
        self.assertIsNone(Snapshot('wechat', nodes).focused())

    def test_utils_get_focused_element_returns_element(self):
        self._rt()
        from pyweixin import linux
        from pyweixin.platform.linux.atspi import Node, Snapshot

        nodes = [Node(0, 'application', 'wechat', 0, 0, 0, 0, 0, None, None),
                 Node(1, 'frame', '微信', 0, 0, 100, 100, 1, 0, None, showing=True),
                 Node(2, 'text', '输入', 10, 20, 80, 20, 2, 1, None,
                      showing=True, focused=True)]
        snap = Snapshot('wechat', nodes)
        win = type('W', (), {'resolve': lambda self=None: type('E', (), {'_snap': snap})(),
                             'node': nodes[1]})()
        rt = _get_rt()
        rt.client = type('C', (), {'main_window': lambda self, timeout=0: win})()
        el = linux.utils.get_focused_element()
        self.assertIsNotNone(el)
        self.assertEqual(el.window_text(), '输入')


def _get_rt():
    from pyweixin.linux.runtime import default_runtime
    return default_runtime()


class TestRegistryS3(unittest.TestCase):
    def test_alignment(self):
        from pyweixin import linux
        s = linux.summary()
        self.assertGreaterEqual(s['implemented'], 47)
        self.assertGreater(s['alignment_rate'], 0.35)

    def test_s3_names(self):
        from pyweixin.linux import compat
        for name in ('Tools.where_wxid_folder', 'Tools.where_db_folder',
                     'Tools.get_current_wxid', 'Tools.match_duration',
                     'Tools.is_scrollable', 'Tools.get_next_item',
                     'Navigator.open_contacts',
                     'WeChatAuto.Contacts.get_friends_info',
                     'WeChatAuto.Contacts.get_groups_info',
                     'WeChatAuto.Messages.pull_messages'):
            with self.subTest(name=name):
                spec = compat.get(name)
                self.assertIsNotNone(spec)
                self.assertEqual(spec.status, 'implemented')


if __name__ == '__main__':
    unittest.main(verbosity=2)


class TestWhereWeixinClipboard(unittest.TestCase):
    '''对齐 Windows：`where_weixin(copy_to_clipboard=True)` 会把路径写进剪贴板
    （`src/pyweixin/WeChatTools.py` `Tools.where_weixin`；Linux 走 X11 selection）。'''

    def test_copies_path_when_flag_true(self):
        from unittest import mock
        from pyweixin import linux
        copied = []
        with mock.patch('pyweixin.platform.linux.driver.find_wechat_binary',
                        return_value='/opt/wechat/wechat'), \
             mock.patch('pyweixin.platform.linux.x11.X11.set_clipboard_text',
                        lambda self, text: copied.append(text)):
            self.assertEqual(linux.Tools.where_weixin(copy_to_clipboard=True),
                             '/opt/wechat/wechat')
        self.assertEqual(copied, ['/opt/wechat/wechat'])

    def test_does_not_touch_clipboard_by_default(self):
        from unittest import mock
        from pyweixin import linux
        copied = []
        with mock.patch('pyweixin.platform.linux.driver.find_wechat_binary',
                        return_value='/opt/wechat/wechat'), \
             mock.patch('pyweixin.platform.linux.x11.X11.set_clipboard_text',
                        lambda self, text: copied.append(text)):
            linux.Tools.where_weixin()
        self.assertEqual(copied, [])


class TestNotFriendErrorContract(unittest.TestCase):
    '''对齐 Windows：`NotFriendError`（`src/pyweixin/WeChatAuto.py:3424-3426`）。
    为了让老代码不破，Linux 侧让它**继承** `NotFoundError`。'''

    def test_inherits_notfounderror(self):
        from pyweixin.Errors import NotFriendError, NotFoundError
        self.assertTrue(issubclass(NotFriendError, NotFoundError))

    def test_both_except_clauses_catch_it(self):
        from pyweixin.Errors import NotFriendError, NotFoundError

        def catch_old():
            try:
                raise NotFriendError('非正常好友,无法发送消息')
            except NotFoundError:
                return 'old'
            return None

        def catch_new():
            try:
                raise NotFriendError('非正常好友,无法发送消息')
            except NotFriendError:
                return 'new'
            return None

        self.assertEqual(catch_old(), 'old')
        self.assertEqual(catch_new(), 'new')

    def test_input_box_raises_notfriend(self):
        """没有可见输入框时，抛的必须是 NotFriendError 子类（Windows 同语义）。"""
        from unittest import mock
        from pyweixin import linux_auto as wx
        from pyweixin.Errors import NotFriendError
        from pyweixin.platform.linux.atspi import Node, Snapshot
        from pyweixin.platform.linux.element import LinuxElement

        # 一个"空窗口"：只有 frame，没有下半屏 text 控件
        nodes = [Node(0, 'application', 'wechat', 0, 0, 0, 0, 0, None, None),
                 Node(1, 'frame', '微信', 0, 0, 1200, 800, 1, 0, None)]
        nodes[0].children.append(1)
        snap = Snapshot('wechat', nodes)
        bot = wx.LinuxWeChat(dry_run=True)
        fake_spec = mock.Mock()
        fake_spec.resolve.return_value = LinuxElement(nodes[1], snap, None, None)
        fake_spec.rectangle.return_value = nodes[1].rect
        fake_spec.child_window.return_value = mock.Mock(exists=mock.Mock(return_value=False))
        with mock.patch.object(wx.LinuxWeChat, '_chat_spec', return_value=fake_spec):
            with self.assertRaises(NotFriendError):
                bot._input_box()


def _row_proxy(text, rect):
    from unittest import mock
    from pyweixin.platform.base import Rect
    it = mock.Mock()
    it.window_text.return_value = text
    it.get_name.return_value = text
    it.rectangle.return_value = Rect(*rect)
    st = mock.Mock(); st.contains.return_value = False
    it.get_state_set.return_value = st
    return it


def _open_view_fake(items):
    """open_chat 新行路径的测试替身：rows(with_proxy=True, with_rects=False)。"""
    from unittest import mock
    view = mock.Mock()
    view.rows.return_value = [(it.window_text(), None, it) for it in items]
    return view


class TestOpenChatFailsLoudly(unittest.TestCase):
    """open_chat 的失败语义：点而未切必须抛（H1：硬校验保留）。"""

    def test_raises_when_click_does_not_switch(self):
        from unittest import mock
        from pyweixin import linux_auto as wx
        from pyweixin.Errors import NotFoundError

        bot = wx.LinuxWeChat(dry_run=True)
        fake_item = _row_proxy('群聊\n[1条] x\n12:00', (241, 141, 240, 65))
        view = _open_view_fake([fake_item])
        x11 = mock.Mock()
        fake_backend = mock.Mock(); fake_backend.x11 = x11
        with mock.patch.object(wx.LinuxWeChat, 'session_list_view', return_value=view), \
             mock.patch.object(wx.LinuxWeChat, 'current_chat', return_value='依依'), \
             mock.patch.object(type(bot), 'backend', mock.PropertyMock(return_value=fake_backend)), \
             mock.patch.object(wx.LinuxWeChat, '_open_chat_by_search',
                               side_effect=NotFoundError('搜索也没打开')):
            with self.assertRaises(NotFoundError) as ctx:
                bot.open_chat('群聊(8)')
        self.assertIn('没有打开', str(ctx.exception))

    def test_row_off_first_screen_falls_back_to_rescan(self):
        """HANDOFF §7 回归：目标行不在首屏缓存区 -> 第二轮重扫必须命中，
        且**不得**因一次性扫描器取角标而 IndexError（生产 431 次之源）。"""
        from unittest import mock
        from pyweixin import linux_auto as wx

        bot = wx.LinuxWeChat(dry_run=True)
        hit = _row_proxy('文件传输助手\n[文件] x\n12:00', (241, 141, 240, 65))
        decoy = _row_proxy('陌生人\n[1条] y\n11:00', (241, 210, 240, 65))
        view = mock.Mock()
        calls = {'n': 0}
        def rows(with_proxy=False, with_rects=True):
            calls['n'] += 1
            # 第一轮：只有无关行（目标不在首屏）；invalidate 后第二轮才见目标
            pool = [decoy] if calls['n'] == 1 else [decoy, hit]
            return [(it.window_text(), None, it) for it in pool]
        view.rows.side_effect = rows
        x11 = mock.Mock()
        fake_backend = mock.Mock(); fake_backend.x11 = x11
        with mock.patch.object(wx.LinuxWeChat, 'session_list_view', return_value=view), \
             mock.patch.object(wx.LinuxWeChat, 'current_chat', return_value='依依'), \
             mock.patch.object(type(bot), 'backend', mock.PropertyMock(return_value=fake_backend)), \
             mock.patch.object(wx.LinuxWeChat, '_wait_chat_open', return_value=None):
            bot.open_chat('文件传输助手')      # 不抛
        view.invalidate.assert_called()          # 第一轮落空后触发了重扫
        self.assertGreaterEqual(calls['n'], 2, '第二轮扫描器必须重新生成')
        x11.click.assert_called_once()
        self.assertEqual(x11.click.call_args[0][:2], (301, 173), '仍点标题区')

    def test_noop_when_already_open(self):
        from unittest import mock
        from pyweixin import linux_auto as wx

        bot = wx.LinuxWeChat(dry_run=True)
        with mock.patch.object(wx.LinuxWeChat, 'current_chat', return_value='群聊(8)'):
            # 已经打开时是幂等空操作（零成本短路；不触缓存/不点击）
            self.assertIsNone(bot.open_chat('群聊(8)'))

    def test_waits_when_selection_late(self):
        """行 SELECTED 晚一步才翻 true：必须等到它（判定=选中态，不再全树刷）。"""
        from unittest import mock
        import time as _t
        from pyweixin import linux_auto as wx

        bot = wx.LinuxWeChat(dry_run=True)
        item = _row_proxy('群聊\n[1条] x\n12:00', (241, 141, 240, 65))
        states = [False, False, True]
        item.get_state_set.return_value.contains.side_effect = (
            lambda _st: states.pop(0) if len(states) > 1 else states[0])
        view = _open_view_fake([item])
        x11 = mock.Mock()
        fake_backend = mock.Mock(); fake_backend.x11 = x11
        with mock.patch.object(wx.LinuxWeChat, 'session_list_view', return_value=view), \
             mock.patch.object(wx.LinuxWeChat, 'current_chat', return_value='依依'), \
             mock.patch.object(type(bot), 'backend', mock.PropertyMock(return_value=fake_backend)):
            t0 = _t.time()
            bot.open_chat('群聊(8)')
            self.assertLess(_t.time() - t0, 6.0)


class TestRowTitlePoint(unittest.TestCase):
    """会话行落点：必须点标题区（左半区），不是行中心。"""

    def _row(self, rect=(241, 141, 240, 65)):
        from unittest import mock
        item = mock.Mock()
        item.rectangle.return_value = __import__(
            'pyweixin.platform.base', fromlist=['Rect']).Rect(*rect)
        return item

    def test_point_is_left_of_center(self):
        from pyweixin import linux_auto as wx
        r = self._row()
        x, y = wx.LinuxWeChat._row_title_point(r)
        rect = r.rectangle()
        self.assertGreater(x, rect.left)                  # 不是行首
        self.assertLess(x, rect.left + rect.width // 2)   # 在左半区，不是中心
        self.assertEqual(y, rect.top + rect.height // 2)

    def test_scales_with_row_width(self):
        from pyweixin import linux_auto as wx
        narrow = self._row((0, 0, 160, 60))
        wide = self._row((0, 0, 480, 60))
        xn, _ = wx.LinuxWeChat._row_title_point(narrow)
        xw, _ = wx.LinuxWeChat._row_title_point(wide)
        self.assertLess(xn, 160 // 2, '窄行也要落在左半区')
        self.assertLess(xw, 480 // 2)

    def test_open_chat_clicks_title_area_not_center(self):
        from unittest import mock
        from pyweixin import linux_auto as wx

        bot = wx.LinuxWeChat(dry_run=True)
        item = _row_proxy('群聊\n[图片]\n20:34\n', (241, 141, 240, 65))
        view = _open_view_fake([item])
        x11 = mock.Mock()
        fake_backend = mock.Mock(); fake_backend.x11 = x11
        with mock.patch.object(wx.LinuxWeChat, 'session_list_view', return_value=view), \
             mock.patch.object(wx.LinuxWeChat, 'current_chat', return_value='依依'), \
             mock.patch.object(type(bot), 'backend', mock.PropertyMock(return_value=fake_backend)), \
             mock.patch.object(wx.LinuxWeChat, '_wait_chat_open',
                               side_effect=wx.NotFoundError('没切换')):
            with self.assertRaises(wx.NotFoundError):
                bot.open_chat('群聊(8)')
        x11.click.assert_called_once()
        self.assertEqual(x11.click.call_args[0][:2], (301, 173),
                         '必须点标题区 (301,173)，不是中心 (361,173)')


class TestPanelOpenPredicate(unittest.TestCase):
    '''面板开没开只能用**可见语义项**判断，不能用 kids 数量。'''

    def test_closed_when_only_chrome_visible(self):
        from pyweixin.linux.ui_state import chat_info_panel_open
        named = ['frame:\u5fae\u4fe1', 'button:\u7f6e\u9876', 'list:\u4f1a\u8bdd',
                 'list item:\u4f9d\u4f9d\nhi\n20:01']
        self.assertFalse(chat_info_panel_open(named))

    def test_open_when_panel_marker_visible(self):
        from pyweixin.linux.ui_state import chat_info_panel_open
        for marker in ('\u79fb\u51fa', '\u6dfb\u52a0', '\u804a\u5929\u6210\u5458'):
            self.assertTrue(chat_info_panel_open(['frame:\u5fae\u4fe1', marker]),
                            f'{marker} 出现即视为已打开')

    def test_kids_count_alone_is_not_enough(self):
        '''回归：仅凭"kids=10 没变"不能判断面板开着（关闭时也是 10）。'''
        from pyweixin.linux.ui_state import chat_info_panel_open
        self.assertFalse(chat_info_panel_open([]))


class TestOpenChatInfo(unittest.TestCase):
    '''打开「聊天信息」必须 hover 后再点，**失败要抛异常**并报告耗时。'''

    def _bot(self, opens):
        from unittest import mock
        from pyweixin.platform.linux.atspi import Node, Snapshot
        from pyweixin.platform.base import Rect

        class FakeB: pass
        bot = mock.Mock()
        bot.backend.x11 = mock.Mock()
        bot.backend.x11.move = mock.Mock()
        bot.backend.x11.click = mock.Mock()

        nodes = [Node(0, 'application', 'wechat', 0, 0, 0, 0, 0, None, None),
                 Node(1, 'frame', '微信', 0, 0, 1200, 800, 1, 0, None),
                 Node(2, 'button', '聊天信息', 100, 50, 20, 20, 2, 1, None)]
        for _n in nodes:
            _n.showing = True
        nodes[0].children.append(1); nodes[1].children.append(2)
        snap = Snapshot('wechat', nodes)
        opened = [False]

        def snapshot(app, force=False):
            if opens:                       # 模拟"点开后才出现面板项"
                opened[0] = True
            if opened[0]:
                n = Node(3, 'list item', '移出', 0, 0, 10, 10, 2, 1, None)
                n.showing = True
                snap.nodes.append(n)
                nodes[1].children.append(3)
            return snap
        bot.backend.session = mock.Mock()
        bot.backend.session.snapshot = snapshot
        bot.backend.session.invalidate = mock.Mock()
        bot.backend.desktop = mock.Mock(return_value=mock.Mock(app_name=lambda: 'wechat'))
        return bot

    def test_fails_loudly_when_panel_never_opens(self):
        from pyweixin.linux.ui_state import open_chat_info, PanelNotOpened
        bot = self._bot(opens=False)
        with self.assertRaises(PanelNotOpened):
            open_chat_info(bot, timeout=0.2)

    def test_hovers_before_clicking(self):
        from pyweixin.linux.ui_state import open_chat_info
        bot = self._bot(opens=True)
        took = open_chat_info(bot, timeout=5.0)
        bot.backend.x11.move.assert_called()      # 必须先 hover
        bot.backend.x11.click.assert_called()
        self.assertGreaterEqual(took, 0.0)
