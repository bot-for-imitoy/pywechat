'''
监听器在"会话列表暂时读不到"时的行为（`linux/monitor.py`）。

背景（2026-12-01 实测）：用户点侧边栏「通讯录」时微信会**销毁**会话列表控件，
`session_rows()` 抛 `NotFoundError`。修复前 `Listener.run()` 没有人接，
**监听线程直接终止**：用户以为还在监听，实际已经死了，而且没有任何提示。

现在的契约（三条边界，每条都有断言）：

1. **未登录必停**：读不到列表 + 不在登录态 -> `ListenAbandoned`，不许跳过；
2. **跳过有上限**：连续 N 轮读不到 -> `ListenAbandoned` + WARNING 日志；
3. **状态可查**：`Listener.panel()` 里有跳过轮数 / 连续跳过 / 最后成功时间 /
   停止原因；`listen_on_*(panel={})` 在返回或抛异常时都会填好。

另有一组"登录态探测策略"的测试：**不在热路径上探测**——正常快路径（缓存直读 +
有行）一次都不查；只有"读不到期间的退避点"和"可疑成功（0 行 / 走了整树重扫）"才查。

全部用假客户端 + 假时钟，毫秒级跑完，不连 AT-SPI、不碰微信。
'''
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from pyweixin.Errors import NotFoundError
from pyweixin.linux import monitor
from pyweixin.linux.monitor import ListenAbandoned, _SessionListener

#: 合法的会话行（与 `parse_chat_row` 的输入格式一致）
ROWS = [
    '文件传输助手\n\n\n',
    '公众号\n[5条] 某某直播间: 直播\n20:00\n',
    '好友群C\n[2条] 张三: 在吗\n昨天 08:08\n',
]


class UnstableClient:
    '''会话列表会"暂时消失"的假客户端。

    `gone=True` 时 `session_rows()` 抛 `NotFoundError` —— 与真机上切到「通讯录」
    时的行为一致（见 docs/MENU-MAP.md 9.12）。
    '''

    def __init__(self, rows=None, logged_in=True, gone_after=None,
                 rescans=None):
        self._rows = list(rows or ROWS)
        self.gone = False
        #: 模拟"整树重扫次数"（`session_list_stats()` 里的 rescans）；None = 客户端没这个能力
        self.rescans = rescans
        #: 第 N 次 session_rows() 之后开始"消失"（模拟用户在监听中途切页）
        self.gone_after = gone_after
        #: 让 session_rows() 抛任意异常（构造之后再设，测"不许吞别的错"）
        self.fail_with = None
        self.logged_in = logged_in
        self.rows_calls = 0
        self.login_calls = 0

    def session_rows(self):
        self.rows_calls += 1
        if self.fail_with is not None:
            raise self.fail_with
        if self.gone_after is not None and self.rows_calls > self.gone_after:
            self.gone = True
        if self.gone:
            raise NotFoundError('找不到会话列表(AT-SPI 里没有 role=list, name=会话 的节点)')
        if self.rescans is not None:
            self.rescans += 1            # 这次读取走了整树重扫（模拟缓存失效后的读）
        return list(self._rows)

    def session_list_stats(self):
        if self.rescans is None:
            return None                  # 没有这个能力 -> 监听器不该崩
        return {'rescans': self.rescans, 'fast_hits': 0, 'fallbacks': 0}

    def is_logged_in(self):
        self.login_calls += 1
        return self.logged_in


class NoLoginProbeClient(UnstableClient):
    '''没有 `is_logged_in()` 的客户端（老替身/第三方实现）。'''

    is_logged_in = None          # 属性存在但不可调用 -> getattr 拿到 None


def make_listener(client, **kwargs):
    kwargs.setdefault('interval', 0)
    kwargs.setdefault('clock', lambda: 0.0)
    kwargs.setdefault('sleep', lambda s: None)
    return _SessionListener(client, **kwargs)


def stop_after(n):
    '''跑 n 轮就停（让 run() 在假时钟下也能确定地结束）。'''
    counter = {'n': 0}

    def _stop():
        counter['n'] += 1
        return counter['n'] > n
    return _stop


# --------------------------------------------------------------------------- #
# 边界 1：UI 暂时不可见 -> 跳过，不许终止
# --------------------------------------------------------------------------- #
class TestTransientUnavailableIsSkipped(unittest.TestCase):
    def test_poll_returns_none_instead_of_raising(self):
        client = UnstableClient()
        listener = make_listener(client)
        client.gone = True
        self.assertIsNone(listener.poll(0.0), '暂时不可见应当"本轮无变化"，不是抛错')
        self.assertEqual(client.login_calls, 1, '必须查一次登录态来区分"暂时不可见"')
        panel = listener.panel()
        self.assertEqual(panel['skipped_rounds'], 1)
        self.assertEqual(panel['consecutive_skipped'], 1)
        self.assertIn('会话列表当前不可见', panel['last_skip_reason'])

    def test_run_keeps_going_while_ui_is_gone(self):
        client = UnstableClient()
        listener = make_listener(client, stop=stop_after(5))
        client.gone = True
        events = listener.run(duration=10_000)
        self.assertEqual(events, [])
        panel = listener.panel()
        self.assertGreaterEqual(panel['skipped_rounds'], 2, panel)
        self.assertGreaterEqual(panel['rounds'], 2, panel)
        self.assertEqual(panel['stop_reason'], 'stopped')

    def test_baseline_survives_the_gap(self):
        '''跳过期间**不动 diff 基线**，所以恢复后仍能算出这期间的真实变化。'''
        client = UnstableClient()
        listener = make_listener(client)
        client.gone = True
        for _ in range(3):
            self.assertIsNone(listener.poll(0.0))
        # UI 回来了，而且期间来了新消息（未读 2 -> 6）
        client.gone = False
        client._rows[2] = '好友群C\n[6条] 张三: 在吗\n昨天 08:08\n'
        self.assertEqual(listener.poll(0.0), {'好友群C': 4})


# --------------------------------------------------------------------------- #
# 边界 2：未登录 -> 必须终止并报错（不吞）
# --------------------------------------------------------------------------- #
class TestNotLoggedInAborts(unittest.TestCase):
    def test_poll_raises_when_logged_out(self):
        client = UnstableClient(logged_in=False)
        listener = make_listener(client)
        client.gone = True
        with self.assertRaises(ListenAbandoned):
            for _ in range(listener.LOGIN_FALSE_GRACE_ROUNDS + 3):
                listener.poll(0.0)
        self.assertTrue(listener.panel()['stop_reason'].startswith('not_logged_in'),
                        listener.panel())

    def test_run_raises_when_logged_out(self):
        client = UnstableClient(logged_in=False)
        listener = make_listener(client, stop=stop_after(50))
        client.gone = True
        with self.assertRaises(ListenAbandoned):
            listener.run(duration=10_000)

    def test_client_without_login_probe_is_abandoned(self):
        '''确认不了登录态就不许"当没变化"——宁可停下来让人看到。'''
        client = NoLoginProbeClient()
        listener = make_listener(client)
        client.gone = True
        with self.assertRaises(ListenAbandoned):
            listener.poll(0.0)

    def test_is_logged_in_failure_counts_as_not_logged_in(self):
        class Boom(UnstableClient):
            def is_logged_in(self):
                raise RuntimeError('AT-SPI 断了')

        client = Boom()
        listener = make_listener(client)
        client.gone = True
        with self.assertRaises(ListenAbandoned):
            for _ in range(listener.LOGIN_FALSE_GRACE_ROUNDS + 3):
                listener.poll(0.0)

    def test_runtime_kind_not_login_propagates_unchanged(self):
        '''走 runtime 层时 `kind='not_login'` 是** unambiguous** 的"不能监听"，
        原样抛出（调用方现有的登录处理不用改），不会被"跳过"吞掉。'''
        from pyweixin.linux.runtime import LinuxRuntimeError

        client = UnstableClient(logged_in=False)
        listener = make_listener(client)
        client.fail_with = LinuxRuntimeError('not_login', '微信未登录')
        with self.assertRaises(LinuxRuntimeError) as ctx:
            listener.poll(0.0)
        self.assertEqual(ctx.exception.kind, 'not_login')
        self.assertEqual(listener.panel()['skipped_rounds'], 0, '未登录不许被算成跳过')


# --------------------------------------------------------------------------- #
# 边界 3：连续跳过有上限 -> 放弃并告警
# --------------------------------------------------------------------------- #
class TestConsecutiveSkipLimit(unittest.TestCase):
    def test_exceeding_limit_raises_and_warns(self):
        client = UnstableClient()
        listener = make_listener(client, max_consecutive_unavailable=3)
        client.gone = True            # 构造已成功，从这里开始"消失"
        self.assertIsNone(listener.poll(0.0), '第 1 轮：跳过')
        self.assertIsNone(listener.poll(0.0), '第 2 轮：跳过')
        with self.assertLogs('pyweixin.linux.monitor', level='WARNING') as logs:
            with self.assertRaises(ListenAbandoned):
                listener.poll(0.0)      # 第 3 轮：到上限，放弃 + 告警
        self.assertTrue(any('放弃' in m for m in logs.output), logs.output)
        panel = listener.panel()
        self.assertEqual(panel['skipped_rounds'], 3)
        self.assertTrue(panel['stop_reason'].startswith('unavailable_too_long'),
                        panel)

    def test_limit_resets_after_a_successful_round(self):
        '''成功读到一次就清零连续计数（不是"累计几次就死"）。'''
        client = UnstableClient()
        listener = make_listener(client, max_consecutive_unavailable=3)
        for _ in range(2):
            client.gone = True
            self.assertIsNone(listener.poll(0.0))
            client.gone = False
            self.assertIsNone(listener.poll(0.0))
        panel = listener.panel()
        self.assertEqual(panel['skipped_rounds'], 2)
        self.assertEqual(panel['consecutive_skipped'], 0)
        self.assertEqual(panel['stop_reason'], '')

    def test_time_cap_abandons_even_below_round_limit(self):
        '''轮数没到，但这段"读不到"已经持续超时就放弃（两个上限取先到者）。'''
        client = UnstableClient()
        listener = make_listener(client, max_consecutive_unavailable=10_000,
                                 max_unavailable_seconds=30.0)
        self.assertIsNone(listener.poll(100.0))        # 这一轮成功 -> 锚点 100s
        client.gone = True
        self.assertIsNone(listener.poll(110.0))        # gap 10s
        self.assertIsNone(listener.poll(120.0))        # gap 20s
        with self.assertLogs('pyweixin.linux.monitor', level='WARNING'):
            with self.assertRaises(ListenAbandoned) as ctx:
                listener.poll(131.0)                    # 31s > 30s
        self.assertIn('unavailable_too_long', str(ctx.exception))
        self.assertEqual(listener.panel()['gap_seconds'], 31.0)

    def test_time_cap_resets_after_success(self):
        client = UnstableClient()
        listener = make_listener(client, max_unavailable_seconds=30.0,
                                 max_consecutive_unavailable=10_000)
        self.assertIsNone(listener.poll(100.0))        # 成功，锚点 100s
        client.gone = True
        self.assertIsNone(listener.poll(125.0))        # gap 25s（还没到 30s）
        client.gone = False
        self.assertIsNone(listener.poll(130.0))        # 读到 UI -> gap 清零、锚点 130s
        self.assertIsNone(listener.panel()['gap_seconds'])
        client.gone = True
        self.assertIsNone(listener.poll(140.0))        # 新的 gap 只有 10s
        self.assertEqual(listener.panel()['consecutive_skipped'], 1)
        self.assertEqual(listener.panel()['gap_seconds'], 10.0)

    def test_default_time_cap_is_five_minutes(self):
        client = UnstableClient()
        listener = make_listener(client)
        self.assertEqual(listener.max_unavailable_seconds, 300.0)
        self.assertEqual(monitor.Listener.MAX_UNAVAILABLE_SECONDS, 300.0)

    def test_default_limit_is_60_rounds(self):
        client = UnstableClient()
        listener = make_listener(client)
        self.assertEqual(listener.max_consecutive_unavailable, 60)
        self.assertEqual(monitor.Listener.MAX_CONSECUTIVE_UNAVAILABLE, 60)
        self.assertEqual(listener.panel()['skip_limit'], 60)

    def test_run_stops_at_limit(self):
        client = UnstableClient()
        listener = make_listener(client, max_consecutive_unavailable=2)
        client.gone = True
        with self.assertRaises(ListenAbandoned):
            listener.run(duration=10_000)


# --------------------------------------------------------------------------- #
# 登录态探测的退避（第 1 轮必查，之后最多间隔 3 轮）
# --------------------------------------------------------------------------- #
class TestLoginProbeBackoff(unittest.TestCase):
    '''查登录态**只在两种场合**发生：读不到期间的退避探测、以及"可疑成功"。

    规则（见 `_SessionListener._should_probe_login` / `_suspicious_success_reason`）：
    ① 第 1 轮必查、之后最多间隔 `LOGIN_PROBE_INTERVAL_ROUNDS` 轮（不是指数退避）；
    ② **恢复当轮不查**（列表可读即已登录）；只在 0 行 / 走了整树重扫 这两种
       **可疑成功**时补查（这两种路径本来就慢，多 5–10ms 无感）；
    ③ 5 分钟封顶仍然生效（两个上限互补，不是替代）。
    '''

    def test_backoff_limits_probe_frequency(self):
        '''连续跳 20 轮：登录探测次数必须远小于 20（每轮探测 5–10ms，也不该白花）。'''
        client = UnstableClient()
        listener = make_listener(client, max_consecutive_unavailable=10_000,
                                 max_unavailable_seconds=10_000.0)
        client.gone = True
        for _ in range(20):
            self.assertIsNone(listener.poll(0.0))
        panel = listener.panel()
        # 第 1/4/7/10/13/16/19 轮各查一次
        self.assertEqual(panel['login_probes'], 7, panel)
        self.assertEqual(panel['login_probe_skipped'], 13, panel)
        self.assertLess(panel['login_probes'], 20)
        # 每次探测之后最多隔 LOGIN_PROBE_INTERVAL_ROUNDS 轮，不存在"越来越稀"
        self.assertGreaterEqual(
            panel['login_probes'],
            -(-panel['skipped_rounds'] // listener.LOGIN_PROBE_INTERVAL_ROUNDS))

    def test_backoff_is_not_exponential(self):
        '''40 轮里探测次数应当线性增长（指数退避会明显更少）。'''
        client = UnstableClient()
        listener = make_listener(client, max_consecutive_unavailable=10_000,
                                 max_unavailable_seconds=10_000.0)
        client.gone = True
        for _ in range(40):
            listener.poll(0.0)
        self.assertEqual(listener.panel()['login_probes'], 14)   # ceil(40/3)+1

    def test_restore_does_not_probe_on_fast_hit(self):
        '''恢复当轮走**快路径**（有行、没重扫）-> 一律不探测。

        理由：会话列表能读出来本身就证明已登录（数据来源就是登录后的 UI 树）。
        这条路径是热路径（15ms 级），探测会把它打回 ~2.8s，所以绝不能加。
        '''
        client = UnstableClient()          # rescans=None：没这个能力也不该崩
        listener = make_listener(client)
        client.gone = True
        listener.poll(0.0)                 # 第 1 轮：探测（已登录）
        listener.poll(0.0)                 # 第 2 轮：退避，不探测
        self.assertEqual(listener.panel()['login_probes'], 1)

        client.gone = False                # 列表回来了（快路径、有行）
        self.assertIsNone(listener.poll(0.0))
        panel = listener.panel()
        self.assertEqual(panel['login_probes'], 1, '快路径恢复不许探测')
        self.assertEqual(panel['consecutive_skipped'], 0)
        self.assertIsNone(panel['gap_seconds'])

    def test_restore_probes_when_fallback(self):
        '''恢复当轮若走了**整树重扫**（缓存失效过）-> 补探测一次。'''
        client = UnstableClient()
        listener = make_listener(client)
        client.gone = True
        listener.poll(0.0)
        self.assertEqual(listener.panel()['login_probes'], 1)

        client.gone = False
        client.rescans = 41                # 从这一轮起"每次读取都算重扫"
        self.assertIsNone(listener.poll(0.0))
        self.assertEqual(listener.panel()['login_probes'], 2, '重扫来的数据要再确认')

    def test_empty_list_probes_login(self):
        '''读到 0 行 = 可疑成功 -> 探测一次；否则会静默把"假空列表"当结果。'''
        client = UnstableClient()
        listener = make_listener(client)
        client._rows = []
        self.assertIsNone(listener.poll(0.0))
        self.assertEqual(listener.panel()['login_probes'], 1)

    def test_fast_hit_with_rows_never_probes_across_many_rounds(self):
        '''正常监听：连续 15 轮快路径 + 有行 -> login_probes 恒为 0。'''
        client = UnstableClient()
        listener = make_listener(client)
        for _ in range(15):
            listener.poll(0.0)
        panel = listener.panel()
        self.assertEqual(panel['login_probes'], 0, '正常快路径绝不探测')
        self.assertEqual(panel['skipped_rounds'], 0)

    def test_suspicious_success_logs_and_abandons_when_logged_out(self):
        '''可疑成功 + 登录态为否 -> 放弃（不是把假数据当结果返回）。'''
        client = UnstableClient()
        listener = make_listener(client)
        client._rows = []
        client.logged_in = False
        with self.assertRaises(ListenAbandoned):
            listener.poll(0.0)
        self.assertTrue(listener.panel()['stop_reason'].startswith('not_logged_in'))

    def test_logout_detected_within_backoff(self):
        '''退避期间被登出：最迟在下一个探测轮发现（≤ LOGIN_PROBE_INTERVAL_ROUNDS）。'''
        client = UnstableClient()
        listener = make_listener(client, max_consecutive_unavailable=10_000,
                                 max_unavailable_seconds=10_000.0)
        client.gone = True
        listener.poll(0.0)                 # 第 1 轮：探测 -> 已登录
        client.logged_in = False           # 用户在 gap 里被登出
        with self.assertRaises(ListenAbandoned) as ctx:
            for i in range(1, listener.LOGIN_PROBE_INTERVAL_ROUNDS
                           + listener.LOGIN_FALSE_GRACE_ROUNDS + 4):
                listener.poll(0.0)
                self.assertLess(i, listener.LOGIN_PROBE_INTERVAL_ROUNDS
                                + listener.LOGIN_FALSE_GRACE_ROUNDS + 2,
                                '超过"间隔+宽限"才报，说明退避退过头了')
        self.assertIn('不在登录态', str(ctx.exception))
        self.assertTrue(listener.panel()['stop_reason'].startswith('not_logged_in'))

    def test_time_cap_still_applies_with_backoff(self):
        '''约束 ③：退避生效时，5 分钟（这里用 30s）封顶照样会触发。'''
        client = UnstableClient()
        listener = make_listener(client, max_consecutive_unavailable=10_000,
                                 max_unavailable_seconds=30.0)
        self.assertIsNone(listener.poll(100.0))     # 成功，锚点 100s
        client.gone = True
        self.assertIsNone(listener.poll(110.0))     # gap 10s（顺便探测）
        self.assertIsNone(listener.poll(120.0))     # gap 20s（退避，不探测）
        with self.assertLogs('pyweixin.linux.monitor', level='WARNING'):
            with self.assertRaises(ListenAbandoned):
                listener.poll(131.0)                # gap 31s > 30s
        panel = listener.panel()
        self.assertEqual(panel['login_probes'], 1, '秒数封顶不该靠登录探测触发')
        self.assertEqual(panel['gap_seconds'], 31.0)

    def test_probe_interval_constant_is_three(self):
        self.assertEqual(monitor.Listener.LOGIN_PROBE_INTERVAL_ROUNDS, 3)

    def test_first_skip_always_probes(self):
        '''约束 ①：第 1 轮必查（否则"未登录"永远发现不了）。'''
        client = UnstableClient(logged_in=False)
        listener = make_listener(client)
        client.gone = True
        with self.assertRaises(ListenAbandoned):
            for _ in range(listener.LOGIN_FALSE_GRACE_ROUNDS + 3):
                listener.poll(0.0)
        self.assertGreaterEqual(client.login_calls, 1, "第 1 轮就必须探过")


# --------------------------------------------------------------------------- #
# 边界 4：状态可查
# --------------------------------------------------------------------------- #
class TestPanelObservable(unittest.TestCase):
    def test_panel_fields_present(self):
        client = UnstableClient()
        listener = make_listener(client)
        listener.poll(0.0)
        panel = listener.panel()
        for key in ('rounds', 'events', 'stop_requested', 'stop_reason',
                    'skipped_rounds', 'consecutive_skipped', 'skip_limit',
                    'skip_limit_seconds', 'gap_seconds',
                    'login_probes', 'login_probe_skipped',
                    'last_skip_reason', 'last_ok_elapsed', 'last_ok_at'):
            self.assertIn(key, panel)
        self.assertIsNotNone(panel['last_ok_elapsed'])
        self.assertIn('skipped=', listener.panel_line())

    def test_last_ok_elapsed_frozen_during_gap(self):
        client = UnstableClient()
        listener = make_listener(client)
        listener.note_ok(1.5)
        client.gone = True
        listener.poll(2.0)
        panel = listener.panel()
        self.assertEqual(panel['last_ok_elapsed'], 1.5, '跳过不该刷新"最后成功时间"')
        self.assertEqual(panel['consecutive_skipped'], 1)

    def test_public_api_fills_panel_on_success(self):
        client = UnstableClient()
        panel = {}
        events = monitor.listen_on_session_list(
            client, duration='0.05s', interval=0.001, max_iterations=20, panel=panel)
        self.assertEqual(events, {})
        self.assertEqual(panel['stop_reason'], 'max_iterations')
        self.assertEqual(panel['skipped_rounds'], 0)

    def test_public_api_fills_panel_even_when_abandoned(self):
        # 构造时列表在（能起飞），跑到第 3 次读取时消失 -> 触发跳过上限
        client = UnstableClient(gone_after=2)
        panel = {}
        with self.assertRaises(ListenAbandoned):
            monitor.listen_on_session_list(
                client, duration='0.05s', interval=0.001, max_iterations=50,
                max_consecutive_unavailable=2, panel=panel)
        self.assertTrue(panel['stop_reason'].startswith('unavailable_too_long'), panel)
        self.assertGreaterEqual(panel['skipped_rounds'], 2, panel)
        self.assertIsNotNone(panel['last_ok_elapsed'], panel)

    def test_new_messages_api_also_fills_panel(self):
        client = UnstableClient()
        panel = {}
        monitor.listen_on_new_messages(client, duration='0.05s', interval=0.001,
                                       max_iterations=20, panel=panel)
        self.assertEqual(panel['rounds'], 20)


# --------------------------------------------------------------------------- #
# 不许把别的错误也吞掉
# --------------------------------------------------------------------------- #
class TestOtherErrorsStillPropagate(unittest.TestCase):
    def test_value_error_propagates(self):
        client = UnstableClient()
        listener = make_listener(client)
        client.fail_with = ValueError('解析炸了')
        with self.assertRaises(ValueError):
            listener.poll(0.0)

    def test_runtime_not_started_propagates(self):
        from pyweixin.linux.runtime import LinuxRuntimeError

        client = UnstableClient()
        listener = make_listener(client)
        client.fail_with = LinuxRuntimeError('not_started', '微信没启动')
        with self.assertRaises(LinuxRuntimeError):
            listener.poll(0.0)

    def test_construction_fails_loudly_when_list_missing(self):
        '''启动监听时列表就不在 -> 立刻抛（不给"带病启动"的机会）。'''
        client = UnstableClient()
        client.gone = True
        with self.assertRaises(NotFoundError):
            make_listener(client)


if __name__ == '__main__':
    unittest.main()


class TestNeverReplyFilter(unittest.TestCase):
    '''对齐 Windows `Special_Labels.NeverReply`（`src/pyweixin/Uielements.py:923`）。

    Windows 在扫描/监听里过滤这批系统号（`WeChatAuto.py:236/4462` 按
    automation_id、:257/:266 按名字）；Linux 没有 automation_id，按**标题**过滤。
    '''

    def test_default_list_matches_windows(self):
        from pyweixin.linux.empirical import NEVER_REPLY
        self.assertEqual(NEVER_REPLY, ('微信团队', '微信支付', '订阅号', '腾讯新闻',
                                       '服务通知', '微信游戏', '公众号', '服务号'))

    def test_listener_ignores_system_accounts(self):
        client = UnstableClient()          # ROWS 里第 2 行是「公众号」，未读 5
        listener = make_listener(client)
        names = {r.name for r in listener._rows()}
        self.assertNotIn('公众号', names)
        # 未读数变化也不该报（否则等于没过滤）
        client._rows[1] = '公众号\n[9条] 某某直播间: 直播\n20:00\n'
        self.assertIsNone(listener.poll(0.0))

    def test_never_reply_can_be_extended(self):
        client = UnstableClient()
        listener = make_listener(client, never_reply=['好友群C'])
        names = {r.name for r in listener._rows()}
        self.assertNotIn('好友群C', names)
        self.assertNotIn('公众号', names)

    def test_filter_can_be_disabled(self):
        client = UnstableClient()
        listener = make_listener(client, filter_never_reply=False)
        names = {r.name for r in listener._rows()}
        self.assertIn('公众号', names)

    def test_filter_off_reports_system_account_changes(self):
        """`filter_never_reply=False` 时必须能报出公众号的变化（否则等于悄悄丢信息）。"""
        client = UnstableClient()
        listener = make_listener(client, filter_never_reply=False)
        client._rows[1] = '公众号\n[9条] 某某直播间: 直播\n20:00\n'
        self.assertEqual(listener.poll(0.0), {'公众号': 4})


class TestLoginFalseGrace(unittest.TestCase):
    """`is_logged_in()` 的瞬时假阴性**不许**把监听误杀（#26）。

    实测：点「进入微信」后约 2s 内 `session_rows()` 已可读、`is_logged_in()` 仍 False。
    """

    def test_transient_false_is_tolerated(self):
        client = UnstableClient(logged_in=False)
        listener = make_listener(client)
        client.gone = True
        # 第一次 False：宽限，不抛
        self.assertIsNone(listener.poll(0.0))
        self.assertEqual(listener.panel()['login_false_streak'], 1)
        # 登录态恢复：清零，继续跳过
        client.logged_in = True
        self.assertIsNone(listener.poll(0.0))
        self.assertEqual(listener.panel()['login_false_streak'], 0)
        self.assertGreaterEqual(listener.panel()['login_grace_used'], 1)

    def test_persistent_false_still_abandons(self):
        client = UnstableClient(logged_in=False)
        listener = make_listener(client)
        client.gone = True
        with self.assertRaises(ListenAbandoned):
            for _ in range(listener.LOGIN_FALSE_GRACE_ROUNDS + 3):
                listener.poll(0.0)
