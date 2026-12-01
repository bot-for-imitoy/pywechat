'''
「子树快照」快速路径的单元测试(`platform/linux/subtree.py`)。

全部用假 proxy / 假快照,不连 AT-SPI、不碰微信,毫秒级跑完。

重点覆盖**失效恢复**(验收第 3 条):缓存节点死了、被回收成别的控件、坐标飘了、
读到空列表 —— 每一种都必须**回退整树重扫**并让结果仍然正确,而且 fallback
计数要能查。这里同时是那份"绝不静默读空"的契约的可执行版本。
'''
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from pyweixin.platform.linux.atspi import Node, Snapshot
from pyweixin.platform.linux.subtree import (CachedSubtreeChildren, SubtreeInvalid,
                                             MAX_COORD, RECT_DRIFT_TOLERANCE)
from pyweixin.platform.selector import translate

#: 会话列表的选择器(和 `Uielements.Lists.ConversationList` 同一份语义)
LIST_SELECTOR = translate({'title': '会话', 'control_type': 'List'})

ROWS = ['张三\n晚上一起吃饭?\n12:00', '群聊(8)\n[3条] 李四: 收到\n11:30',
        '公众号\n[2条] 某号: 标题\n昨天']


class FakeObj:
    '''假 AT-SPI proxy:只实现 subtree 用到的几个方法。'''

    def __init__(self, role='list', name='会话', rect=(241, 141, 240, 797),
                 items=None, child_role='list item', dead=False,
                 extents_error=False, child_none_at=None, showing=True):
        self.role = role
        self.name = name
        self.rect = rect
        self.items = list(ROWS if items is None else items)
        self.child_role = child_role
        self.dead = dead
        self.extents_error = extents_error
        self.child_none_at = child_none_at
        self.showing = showing
        #: 记录被问了什么(确认只读、没调 Action)
        self.calls = []

    def get_role_name(self):
        self.calls.append('get_role_name')
        if self.dead:
            raise RuntimeError('GLib.Error: Object does not exist at path')
        return self.role

    def get_name(self):
        self.calls.append('get_name')
        if self.dead:
            raise RuntimeError('GLib.Error: Object does not exist at path')
        return self.name

    def get_extents(self):
        self.calls.append('get_extents')
        if self.extents_error:
            raise RuntimeError('GLib.Error: Component not available')
        return self.rect

    def get_child_count(self):
        self.calls.append('get_child_count')
        return len(self.items)

    def get_child_at_index(self, i):
        self.calls.append(f'get_child_at_index({i})')
        if self.child_none_at is not None and i == self.child_none_at:
            return None
        return _FakeItem(self.child_role, self.items[i])


class _FakeItem:
    def __init__(self, role, name):
        self.role = role
        self.name = name

    def get_role_name(self):
        return self.role

    def get_name(self):
        return self.name


def make_node(obj, role='list', name='会话', rect=(241, 141, 240, 797)) -> Node:
    x, y, w, h = rect
    return Node(0, role, name, x, y, w, h, 0, None, obj, showing=True)


def make_cache(first_obj=None, rescan_rows=None, **kwargs):
    '''返回 (cache, calls)。`calls` 记录整树重扫次数。

    `first_obj` 用于第一次重扫（测试要拿住那个 proxy 再弄坏它）；
    之后每次重扫都**重建**一个新节点 —— 模拟真实环境里"重建窗口后重扫拿到新对象"。
    '''
    rows = list(ROWS if rescan_rows is None else rescan_rows)
    calls = []

    def rescan():
        calls.append(1)
        obj = first_obj if (first_obj is not None and len(calls) == 1) \
            else FakeObj(items=rows)
        node = make_node(obj)
        return node, list(rows)

    cache = CachedSubtreeChildren(rescan=rescan, selector=LIST_SELECTOR,
                                  extents_fn=lambda o: o.get_extents(),
                                  showing_fn=lambda o: o.showing, **kwargs)
    return cache, calls


# --------------------------------------------------------------------------- #
# 快速路径
# --------------------------------------------------------------------------- #
class TestFastPath(unittest.TestCase):
    def test_first_call_scans_then_reads_cached_node(self):
        cache, calls = make_cache(FakeObj())
        self.assertEqual(cache.names(), ROWS)
        self.assertEqual(len(calls), 1, '首次必须整树重扫一次')

        self.assertEqual(cache.names(), ROWS, '第二次读缓存节点')
        self.assertEqual(cache.names(), ROWS)
        self.assertEqual(len(calls), 1, '缓存有效时不许再重扫')

        self.assertEqual(cache.stats.rescans, 1)
        self.assertEqual(cache.stats.fast_hits, 2)
        self.assertEqual(cache.stats.fallbacks, 0)

    def test_fast_path_is_read_only(self):
        obj = FakeObj()
        cache, _ = make_cache(obj)
        cache.names()
        cache.names()
        for c in obj.calls:
            self.assertTrue(c.startswith('get_') or c.startswith('get_child'),
                            f'出现非只读调用: {c}')

    def test_rect_is_refreshed_when_window_moves_within_tolerance(self):
        '''窗口小范围移动(在容差内)不该回退,但缓存的坐标要跟着更新。'''
        obj = FakeObj(rect=(241, 141, 240, 797))
        cache, calls = make_cache(obj)
        cache.names()
        node = cache._node
        obj.rect = (241 + 300, 141 + 50, 240, 797)   # 窗口挪了
        self.assertEqual(cache.names(), ROWS)
        self.assertEqual(len(calls), 1, '容差内的移动不应该触发重扫')
        self.assertEqual((node.x, node.y), (541, 191), '坐标应刷新为实时值')
        self.assertEqual(cache.stats.fallbacks, 0)


# --------------------------------------------------------------------------- #
# 失效恢复（验收第 3 条）
# --------------------------------------------------------------------------- #
class TestInvalidationFallback(unittest.TestCase):
    '''每种失效都必须：回退重扫 + 计数 + 结果仍然正确。'''

    def _assert_recovered(self, cache, calls, reason_prefix, expected_rows):
        # 节点此刻已经坏了：这次读必须回退重扫，且结果仍然正确
        rows = cache.names()
        self.assertEqual(rows, expected_rows, '回退重扫后结果必须仍然正确')
        self.assertEqual(len(calls), 2, '失效必须触发整树重扫')
        self.assertEqual(cache.stats.fallbacks, 1)
        self.assertTrue(cache.stats.last_fallback_reason.startswith(reason_prefix),
                        cache.stats.last_fallback_reason)
        self.assertGreater(cache.stats.last_fallback_at, 0)

        # 恢复后应重新走快路径（没有变成"永远慢"）
        rows = cache.names()
        self.assertEqual(rows, expected_rows)
        self.assertEqual(len(calls), 2, '恢复后不许每轮都重扫')
        self.assertEqual(cache.stats.fast_hits, 1)

    def _broken_cache(self, mutate):
        '''先建好缓存，再把**缓存里那个 proxy** 弄坏（模拟窗口重建后的样子）。'''
        cache, calls = make_cache(FakeObj())
        cache.names()
        mutate(cache._obj)
        return cache, calls

    def test_dead_proxy(self):
        '''proxy 抛异常（窗口销毁后最常见的形态）。'''
        cache, calls = self._broken_cache(lambda o: setattr(o, 'dead', True))
        self._assert_recovered(cache, calls, 'proxy_dead', ROWS)

    def test_path_recycled_to_other_node(self):
        '''对象路径被回收成别的控件：名字/角色变了。'''
        cache, calls = self._broken_cache(lambda o: setattr(o, 'name', '联系人'))
        self._assert_recovered(cache, calls, 'identity_changed', ROWS)

    def test_path_recycled_to_same_name_but_wrong_role(self):
        cache, calls = self._broken_cache(lambda o: setattr(o, 'role', 'label'))
        self._assert_recovered(cache, calls, 'identity_changed', ROWS)

    def test_rect_drift_beyond_tolerance(self):
        '''坐标漂到很远 = 已指向别处（窗口重建后读到错位数据的防线）。'''
        cache, calls = self._broken_cache(
            lambda o: setattr(o, 'rect', (241, 141 + RECT_DRIFT_TOLERANCE + 1, 240, 797)))
        self._assert_recovered(cache, calls, 'rect_drift', ROWS)

    def test_degenerate_rect(self):
        cache, calls = self._broken_cache(lambda o: setattr(o, 'rect', (241, 141, 0, 0)))
        self._assert_recovered(cache, calls, 'rect_degenerate', ROWS)

    def test_rect_out_of_range(self):
        '''绝对值大到不可能是屏幕坐标 —— 脏数据。'''
        cache, calls = self._broken_cache(
            lambda o: setattr(o, 'rect', (MAX_COORD + 10, 141, 240, 797)))
        self._assert_recovered(cache, calls, 'rect_out_of_range', ROWS)

    def test_extents_unavailable(self):
        cache, calls = self._broken_cache(
            lambda o: setattr(o, 'extents_error', True))
        self._assert_recovered(cache, calls, 'extents_failed', ROWS)

    def test_hidden_widget_is_invalid(self):
        '''真机形态：控件被销毁后 Qt 只把 SHOWING 置 False（不抛异常、不置 DEFUNCT）。

        见 `platform/linux/subtree.py` 文档里的对照表 —— 这条是那份实测的
        **可执行版本**：只查名字/子节点数量会被这个形态骗过去。
        '''
        cache, calls = self._broken_cache(lambda o: setattr(o, 'showing', False))
        self._assert_recovered(cache, calls, 'not_showing', ROWS)

    def test_silently_empty_children_is_never_returned(self):
        '''**最关键的一条**：Qt 静默返回 0 个子节点时，绝不把空列表当结果。'''
        cache, calls = self._broken_cache(lambda o: setattr(o, 'items', []))
        self._assert_recovered(cache, calls, 'child_count=0', ROWS)

    def test_children_that_are_not_list_items(self):
        '''节点还在，但子节点换成了别的控件（如 label）—— 不是会话列表了。'''
        cache, calls = self._broken_cache(
            lambda o: setattr(o, 'child_role', 'label'))
        self._assert_recovered(cache, calls, 'child_role', ROWS)

    def test_empty_child_name(self):
        cache, calls = self._broken_cache(lambda o: setattr(o, 'items', ['', 'b', 'c']))
        self._assert_recovered(cache, calls, 'child_name_empty', ROWS)

    def test_child_proxy_none(self):
        cache, calls = self._broken_cache(lambda o: setattr(o, 'child_none_at', 1))
        self._assert_recovered(cache, calls, 'child_none', ROWS)

    def test_no_proxy_falls_back_every_time_but_stays_correct(self):
        '''没有 proxy（纯快照环境：测试/降级路径）时一直走重扫，但结果正确。'''
        cache, calls = make_cache(None)
        # make_cache 里 rescan 返回的节点带 proxy；这里改成不带 proxy 的节点
        node = make_node(None)

        def rescan():
            calls.append(1)
            return node, list(ROWS)

        cache = CachedSubtreeChildren(rescan=rescan, selector=LIST_SELECTOR,
                                      extents_fn=lambda o: o.get_extents(),
                                      showing_fn=lambda o: o.showing)
        self.assertEqual(cache.names(), ROWS)
        self.assertEqual(cache.names(), ROWS)
        self.assertEqual(len(calls), 2, '无 proxy 时只能重扫（诚实变慢，不返回空）')
        self.assertEqual(cache.stats.fallbacks, 1)
        self.assertEqual(cache.stats.last_fallback_reason, 'no_proxy')

    def test_fallback_reasons_accumulate(self):
        '''原因按类累计，便于判断"永久失效"的具体形态。'''
        cache, _ = make_cache(FakeObj())
        cache.names()
        cache._obj.dead = True
        cache.names()                     # proxy_dead ×1（重扫后缓存换成新 proxy）
        cache._obj.items = []
        cache.names()                     # child_count=0 ×1
        self.assertEqual(cache.stats.fallbacks, 2)
        self.assertEqual(cache.stats.fallback_reasons.get('child_count=0'), 1)
        self.assertEqual(cache.stats.fallback_reasons.get('proxy_dead'), None)
        self.assertTrue(any(k.startswith('proxy_dead') for k in
                            cache.stats.fallback_reasons), cache.stats.fallback_reasons)
        self.assertEqual(
            sum(cache.stats.fallback_reasons.values()), 2)


# --------------------------------------------------------------------------- #
# 计数可观测性
# --------------------------------------------------------------------------- #
class TestStatsObservable(unittest.TestCase):
    def test_stats_dict_and_line(self):
        cache, _ = make_cache(FakeObj())
        cache.names()
        d = cache.stats.as_dict()
        for key in ('fast_hits', 'rescans', 'fallbacks', 'fallback_reasons',
                    'last_fallback_reason', 'last_fallback_at'):
            self.assertIn(key, d)
        self.assertIn('fast_hits=0', cache.stats.line())
        self.assertIn('rescans=1', cache.stats.line())

    def test_reset_stats_keeps_cache(self):
        cache, calls = make_cache(FakeObj())
        cache.names()
        cache.reset_stats()
        self.assertEqual(cache.stats.rescans, 0)
        cache.names()
        self.assertEqual(len(calls), 1, '清零计数不该丢缓存')

    def test_invalidate_forces_rescan_without_counting_fallback(self):
        cache, calls = make_cache(FakeObj())
        cache.names()
        cache.invalidate()
        cache.names()
        self.assertEqual(len(calls), 2)
        self.assertEqual(cache.stats.fallbacks, 0, '主动作废不是"失效回退"')


class TestSubtreeInvalidReason(unittest.TestCase):
    def test_reason_is_stable_string(self):
        exc = SubtreeInvalid('proxy_dead:GLib.Error')
        self.assertEqual(exc.reason, 'proxy_dead:GLib.Error')
        self.assertEqual(str(exc), 'proxy_dead:GLib.Error')


# --------------------------------------------------------------------------- #
# 和 LinuxWeChat 的接线
# --------------------------------------------------------------------------- #
def build_tree(rows):
    '''构造一棵带「会话」列表的假快照(节点没有 proxy,模拟纯快照环境)。'''
    nodes = []

    def add(role, name, rect, parent, depth, obj=None):
        x, y, w, h = rect
        idx = len(nodes)
        nodes.append(Node(idx, role, name, x, y, w, h, depth, parent, obj,
                          showing=True))
        return idx

    root = add('application', 'wechat', (0, 0, 0, 0), None, 0)
    frame = add('frame', '微信', (180, 60, 1240, 880), root, 1)
    nodes[root].children.append(frame)
    lst = add('list', '会话', (241, 141, 240, 797), frame, 2)
    nodes[frame].children.append(lst)
    for r in rows:
        item = add('list item', r, (241, 141, 240, 55), lst, 3)
        nodes[lst].children.append(item)
    return Snapshot('wechat', nodes)


class FakeSession:
    def __init__(self, snap):
        self.snap = snap
        self.scale = 1.0
        self.invalidated = 0

    def snapshot(self, app_name, force=False):
        return self.snap

    def invalidate(self, app_name=None):
        self.invalidated += 1


class FakeX11:
    dry_run = True

    def screen_size(self):
        return (1600, 1000)


class FakeBackend:
    def __init__(self, session):
        self.session = session
        self.x11 = FakeX11()


class TestLinuxWeChatWiring(unittest.TestCase):
    def _bot(self, rows=ROWS):
        from pyweixin import linux_auto as wx
        from pyweixin.platform.linux.element import LinuxWindowSpecification

        snap = build_tree(rows)
        session = FakeSession(snap)
        backend = FakeBackend(session)

        class _Bot(wx.LinuxWeChat):
            def main_window(self, timeout=5.0):
                return LinuxWindowSpecification(
                    session, backend.x11, {'role': 'frame', 'title': '微信'},
                    app_name='wechat', snap=snap)

        return _Bot(backend=backend), session

    def test_session_rows_returns_names_and_counts(self):
        bot, session = self._bot()
        self.assertEqual(bot.session_rows(), ROWS)
        stats = bot.session_list_stats()
        self.assertEqual(stats['rescans'], 1)
        self.assertGreaterEqual(session.invalidated, 1,
                                '重扫前必须让快照缓存失效')

    def test_stats_visible_from_module_level_api(self):
        from pyweixin import linux_auto as wx
        bot, _ = self._bot()
        wx._default = bot                     # 让模块级函数用这个实例
        try:
            bot.session_rows()
            self.assertIn('fast_hits', wx.session_list_stats())
            wx.reset_session_list_stats()
            self.assertEqual(wx.session_list_stats()['rescans'], 0)
        finally:
            wx._default = None

    def test_missing_session_list_raises_not_found(self):
        '''列表不存在时的异常语义与旧实现一致（不给上层塞空列表）。'''
        from pyweixin import linux_auto as wx
        from pyweixin.platform.linux.element import LinuxWindowSpecification
        from pyweixin.Errors import NotFoundError

        snap = build_tree([])
        # 去掉列表节点：只有 frame
        snap.nodes[2].role = 'label'
        session = FakeSession(snap)
        backend = FakeBackend(session)

        class _Bot(wx.LinuxWeChat):
            def main_window(self, timeout=5.0):
                return LinuxWindowSpecification(
                    session, backend.x11, {'role': 'frame', 'title': '微信'},
                    app_name='wechat', snap=snap)

        bot = _Bot(backend=backend)
        with self.assertRaises(NotFoundError):
            bot.session_rows()


if __name__ == '__main__':
    unittest.main()
