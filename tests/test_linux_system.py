'''
`WinSettings.SystemSettings` 的 Linux 移植(`pyweixin.linux.system`)的验收测试。

覆盖三块:

1. **BL-3 剪贴板读写**:CF_HDROP/CF_UNICODETEXT -> X11 text/uri-list、UTF8_STRING、
   image/png 兜底;`parse_uri_list` 纯函数解析规则;
2. **BL-4 音频**:pactl 音量/默认输出设备(含 Windows 的 "cable input" 语义);
3. **BL-5 防息屏**:`xset` 优先、`systemd-inhibit` 子进程兜底、都没有则抛错。

全部用假 x11 / 假命令执行器,**不依赖 DISPLAY、pactl 服务或 AT-SPI**。
'''
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import system
from pyweixin.linux.system import SystemSettings, _PowerHold
from pyweixin.platform.linux.x11 import X11, parse_uri_list


class FakeRun:
    """假命令执行器:记录调用,按命令前缀返回预设结果。"""

    def __init__(self, results=None, default_rc=0):
        self.calls = []
        self.results = results or {}
        self.default_rc = default_rc

    def __call__(self, cmd, timeout=5.0):
        cmd = list(cmd)
        self.calls.append(cmd)
        for key, val in self.results.items():
            if tuple(cmd[:len(key)]) == key:
                rc, out, err = val
                return subprocess.CompletedProcess(cmd, rc, out, err)
        return subprocess.CompletedProcess(cmd, self.default_rc, '', '')


class FakeProcess:
    def __init__(self):
        self.killed = False

    def kill(self):
        self.killed = True


class FakePopen:
    def __init__(self, fail=False):
        self.calls = []
        self.proc = FakeProcess()
        self.fail = fail

    def __call__(self, cmd, **kw):
        self.calls.append(list(cmd))
        if self.fail:
            raise FileNotFoundError('systemd-inhibit')
        return self.proc


class FakeX11:
    def __init__(self, uris=None, image=None, text=None, fail_set=False):
        self.uris = list(uris or [])
        self.image = image
        self.text = text
        self.fail_set = fail_set
        self.set_calls = []

    def set_clipboard_uris(self, paths):
        if self.fail_set:
            raise RuntimeError('xclip missing')
        self.set_calls.append(('uris', list(paths)))

    def set_clipboard_text(self, text):
        if self.fail_set:
            raise RuntimeError('xclip missing')
        self.set_calls.append(('text', text))

    def clipboard_text_or_none(self):
        return self.text

    def get_clipboard_uris(self):
        return list(self.uris)

    def get_clipboard_image(self):
        return self.image


class TestParseUriList(unittest.TestCase):
    def test_crlf_comments_percent_and_non_file(self):
        data = (b'# comment\r\n'
                b'file:///tmp/a%20b.txt\r\n'
                b'file:///tmp/c.txt\r\n'
                b'http://example.com/x\r\n')
        self.assertEqual(parse_uri_list(data), ['/tmp/a b.txt', '/tmp/c.txt'])

    def test_lf_and_trailing_nul(self):
        self.assertEqual(parse_uri_list(b'file:///tmp/x.png\n\x00'),
                         ['/tmp/x.png'])

    def test_host_form_and_empty(self):
        self.assertEqual(parse_uri_list('file://localhost/tmp/h.txt'),
                         ['/tmp/h.txt'])
        self.assertEqual(parse_uri_list(b''), [])
        self.assertEqual(parse_uri_list(b'# only comment\r\n'), [])

    def test_x11_get_clipboard_uris_delegates_to_parser(self):
        x = X11(display=':0')  # 构造不接触 X server
        x.get_clipboard = lambda target='UTF8_STRING': b'file:///tmp/z.txt\r\n'
        self.assertEqual(x.get_clipboard_uris(), ['/tmp/z.txt'])

    def test_x11_get_clipboard_image_prefers_png(self):
        x = X11(display=':0')
        data_by_target = {'image/png': b'\x89PNG', 'image/jpeg': b'\xff\xd8'}
        x.get_clipboard = lambda target='UTF8_STRING': data_by_target.get(target, b'')
        self.assertEqual(x.get_clipboard_image(), b'\x89PNG')

    def test_x11_get_clipboard_image_none_when_absent(self):
        x = X11(display=':0')
        x.get_clipboard = lambda target='UTF8_STRING': b''
        self.assertIsNone(x.get_clipboard_image())


class TestVolume(unittest.TestCase):
    def test_set_system_volume_validates_range(self):
        for bad in (-1, 101, -0.5):
            with self.assertRaises(ValueError):
                SystemSettings.set_system_volume(bad, _run=FakeRun())
        # 与 Windows 同:非数值直接 TypeError(0 <= '80' 比较失败)
        with self.assertRaises(TypeError):
            SystemSettings.set_system_volume('80', _run=FakeRun())

    def test_set_system_volume_unmutes_then_sets(self):
        run = FakeRun({('pactl', 'get-sink-mute'): (0, 'Mute: yes\n', '')})
        SystemSettings.set_system_volume(42.5, _run=run)
        self.assertIn(['pactl', 'set-sink-mute', '@DEFAULT_SINK@', '0'], run.calls)
        self.assertIn(['pactl', 'set-sink-volume', '@DEFAULT_SINK@', '42.5%'],
                      run.calls)

    def test_set_system_volume_no_unmute_when_active(self):
        run = FakeRun({('pactl', 'get-sink-mute'): (0, 'Mute: no\n', '')})
        SystemSettings.set_system_volume(100.0, _run=run)
        self.assertNotIn(['pactl', 'set-sink-mute', '@DEFAULT_SINK@', '0'], run.calls)
        self.assertIn(['pactl', 'set-sink-volume', '@DEFAULT_SINK@', '100%'], run.calls)

    def test_set_system_volume_pactl_failure_raises(self):
        run = FakeRun({('pactl', 'set-sink-volume'): (1, '', 'no such sink')})
        with self.assertRaises(RuntimeError):
            SystemSettings.set_system_volume(50, _run=run)

    def test_get_default_output_returns_index(self):
        run = FakeRun({
            ('pactl', 'get-default-sink'): (0, 'alsa_output.pci-stereo\n', ''),
            ('pactl', 'list', 'short', 'sinks'): (
                0, '1\talsa_output.usb-headset\tmod\tspec\tRUNNING\n'
                   '3\talsa_output.pci-stereo\tmod\tspec\tIDLE\n', ''),
        })
        self.assertEqual(SystemSettings.get_default_output(_run=run), 3)

    def test_get_default_output_falls_back_to_info(self):
        run = FakeRun({
            ('pactl', 'get-default-sink'): (1, '', 'old pactl'),
            ('pactl', 'info'): (0, 'Server Name: pulse\nDefault Sink: v-cable\n', ''),
            ('pactl', 'list', 'short', 'sinks'): (
                0, '2\tv-cable\tmod\tspec\tRUNNING\n', ''),
        })
        self.assertEqual(SystemSettings.get_default_output(_run=run), 2)

    def test_get_default_output_cable_input_is_default(self):
        # Windows 的 "cable input" 偏好:虚拟线是当前输出时返回它的序号
        run = FakeRun({
            ('pactl', 'get-default-sink'): (0, 'alsa_output.cable-input-1\n', ''),
            ('pactl', 'list', 'short', 'sinks'): (
                0, '5\talsa_output.cable-input-1\tmod\tspec\tRUNNING\n', ''),
        })
        self.assertEqual(SystemSettings.get_default_output(_run=run), 5)

    def test_get_default_output_raises_when_unavailable(self):
        run = FakeRun({('pactl', 'get-default-sink'): (1, '', ''),
                       ('pactl', 'info'): (1, '', 'Connection refused')})
        with self.assertRaises(RuntimeError):
            SystemSettings.get_default_output(_run=run)


class TestListeningMode(unittest.TestCase):
    def setUp(self):
        self._saved = system._POWER_HOLD
        system._POWER_HOLD = _PowerHold()

    def tearDown(self):
        if system._POWER_HOLD.mechanism:
            system._POWER_HOLD.release(run=FakeRun())
        system._POWER_HOLD = self._saved

    def test_open_uses_xset_and_volume(self):
        run = FakeRun({
            ('xset', 'q'): (0, 'DPMS is Enabled\n', ''),
            ('pactl', 'get-sink-mute'): (0, 'Mute: no\n', ''),
        })
        SystemSettings.open_listening_mode(_run=run, popen=FakePopen())
        self.assertIn(['xset', '-dpms'], run.calls)
        self.assertIn(['xset', 's', 'off'], run.calls)
        self.assertIn(['pactl', 'set-sink-volume', '@DEFAULT_SINK@', '100%'],
                      run.calls)

    def test_open_volume_false_skips_audio(self):
        run = FakeRun({('xset', 'q'): (0, '', '')})
        SystemSettings.open_listening_mode(volume=False, _run=run,
                                           popen=FakePopen())
        self.assertTrue(all(c[0] != 'pactl' for c in run.calls))

    def test_close_restores_xset(self):
        run = FakeRun({('xset', 'q'): (0, '', '')})
        SystemSettings.open_listening_mode(volume=False, _run=run,
                                           popen=FakePopen())
        SystemSettings.close_listening_mode(_run=run)
        self.assertIn(['xset', '+dpms'], run.calls)
        self.assertIn(['xset', 's', 'default'], run.calls)
        self.assertIsNone(system._POWER_HOLD.mechanism)

    def test_open_falls_back_to_systemd_inhibit(self):
        run = FakeRun({('xset', 'q'): (127, '', 'xset: not found')})
        popen = FakePopen()
        SystemSettings.open_listening_mode(volume=False, _run=run, popen=popen)
        self.assertEqual(system._POWER_HOLD.mechanism, 'systemd-inhibit')
        self.assertEqual(popen.calls[0][0], 'systemd-inhibit')
        self.assertIn('--what=sleep:idle', popen.calls[0])

    def test_close_kills_inhibit_process(self):
        run = FakeRun({('xset', 'q'): (127, '', '')})
        popen = FakePopen()
        SystemSettings.open_listening_mode(volume=False, _run=run, popen=popen)
        SystemSettings.close_listening_mode(_run=run)
        self.assertTrue(popen.proc.killed)
        self.assertIsNone(system._POWER_HOLD.mechanism)

    def test_open_raises_when_no_mechanism(self):
        run = FakeRun({('xset', 'q'): (127, '', '')})
        with self.assertRaises(RuntimeError):
            SystemSettings.open_listening_mode(volume=False, _run=run,
                                               popen=FakePopen(fail=True))


class TestClipboardWrite(unittest.TestCase):
    def test_copy_text_and_get_text(self):
        x = FakeX11(text='你好')
        SystemSettings.copy_text_to_clipboard('你好', x11=x)
        self.assertEqual(x.set_calls, [('text', '你好')])
        self.assertEqual(SystemSettings.get_copied_text(x11=x), '你好')

    def test_get_copied_text_empty(self):
        self.assertEqual(SystemSettings.get_copied_text(x11=FakeX11(text=None)),
                         '')

    def test_copy_file_to_clipboard(self):
        x = FakeX11()
        SystemSettings.copy_file_to_clipboard('/tmp/a.txt', x11=x)
        self.assertEqual(x.set_calls, [('uris', ['/tmp/a.txt'])])

    def test_copy_files_to_clipboard(self):
        x = FakeX11()
        SystemSettings.copy_files_to_clipboard(['/tmp/a', '/tmp/b'], x11=x)
        self.assertEqual(x.set_calls, [('uris', ['/tmp/a', '/tmp/b'])])

    def test_copy_to_clipboard_swallows_errors_like_windows(self):
        x = FakeX11(fail_set=True)
        SystemSettings.copy_file_to_clipboard('/tmp/a', x11=x)   # 不抛
        SystemSettings.copy_files_to_clipboard(['/tmp/a'], x11=x)  # 不抛

    def test_convert_long_text_to_txt(self):
        x = FakeX11()
        with tempfile.TemporaryDirectory() as td:
            old = os.getcwd()
            os.chdir(td)
            try:
                SystemSettings.convert_long_text_to_txt('长文本' * 100, x11=x)
                p = Path(td) / 'LongText.txt'
                self.assertTrue(p.exists())
                self.assertEqual(p.read_text(encoding='utf-8'), '长文本' * 100)
                expected = os.path.join(td, 'LongText.txt')
            finally:
                os.chdir(old)
        self.assertEqual(x.set_calls, [('uris', [expected])])


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.src = Path(self.td) / 'src'
        self.dst = Path(self.td) / 'dst'
        self.src.mkdir()
        (self.src / 'a.txt').write_text('A')
        (self.src / 'b.jpg').write_text('B')

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_copy_files_counts_and_skips_existing(self):
        copied = SystemSettings.copy_files(
            [str(self.src / 'a.txt'), str(self.src / 'b.jpg')], str(self.dst))
        self.assertEqual(copied, 2)
        copied = SystemSettings.copy_files(
            [str(self.src / 'a.txt'), str(self.src / 'b.jpg')], str(self.dst))
        self.assertEqual(copied, 0)

    def test_copy_files_skips_missing_source(self):
        copied = SystemSettings.copy_files([str(self.src / 'nope.txt')],
                                           str(self.dst))
        self.assertEqual(copied, 0)

    def test_copy_file(self):
        SystemSettings.copy_file(str(self.src / 'a.txt'), str(self.dst))
        self.assertTrue((self.dst / 'a.txt').exists())
        # 已存在时不覆盖语义:第二次不报错
        SystemSettings.copy_file(str(self.src / 'a.txt'), str(self.dst))

    def test_clear_folder_with_powershell(self):
        (self.dst / 'sub').mkdir(parents=True)
        (self.dst / 'sub' / 'x').write_text('x')
        (self.dst / 'f.txt').write_text('f')
        SystemSettings.clear_folder_with_powershell(str(self.dst))
        self.assertTrue(self.dst.is_dir())
        self.assertEqual(list(self.dst.iterdir()), [])


class TestClipboardRead(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_save_pasted_image_from_uri(self):
        src = Path(self.td) / 'wx.png'
        src.write_bytes(b'\x89PNG-data')
        out = Path(self.td) / 'out.png'
        ok = SystemSettings.save_pasted_image(str(out),
                                              x11=FakeX11(uris=[str(src)]))
        self.assertTrue(ok)
        self.assertEqual(out.read_bytes(), b'\x89PNG-data')

    def test_save_pasted_image_png_fallback(self):
        out = Path(self.td) / 'out.png'
        ok = SystemSettings.save_pasted_image(
            str(out), x11=FakeX11(uris=[], image=b'\x89PNG-raw'))
        self.assertTrue(ok)
        self.assertEqual(out.read_bytes(), b'\x89PNG-raw')

    def test_save_pasted_image_empty_clipboard_false(self):
        out = Path(self.td) / 'out.png'
        self.assertFalse(SystemSettings.save_pasted_image(
            str(out), x11=FakeX11()))
        self.assertFalse(out.exists())

    def test_save_pasted_video_only_mp4(self):
        src = Path(self.td) / 'v.mp4'
        src.write_bytes(b'mp4')
        out = Path(self.td) / 'out.mp4'
        self.assertTrue(SystemSettings.save_pasted_video(
            str(out), x11=FakeX11(uris=[str(src)])))
        # 非 mp4 与 Windows 一样拒绝
        other = Path(self.td) / 'v.avi'
        other.write_bytes(b'avi')
        self.assertFalse(SystemSettings.save_pasted_video(
            str(out), x11=FakeX11(uris=[str(other)])))

    def test_save_pasted_file_returns_name(self):
        src = Path(self.td) / 'report.pdf'
        src.write_bytes(b'pdf')
        name = SystemSettings.save_pasted_file(self.td,
                                               x11=FakeX11(uris=[str(src)]))
        self.assertEqual(name, 'report.pdf')
        self.assertTrue((Path(self.td) / 'report.pdf').exists())

    def test_save_pasted_file_empty_returns_empty_string(self):
        self.assertEqual(SystemSettings.save_pasted_file(self.td, x11=FakeX11()),
                         '')


class TestRunCmd(unittest.TestCase):
    def test_missing_binary_returns_rc127_not_exception(self):
        # 真机自检抓到的回归:命令不存在时 _run_cmd 必须返回 rc=127
        # 让调用方走兜底/报错分支,而不是炸 FileNotFoundError
        res = system._run_cmd(['definitely-not-a-real-binary-xyz', 'q'])
        self.assertEqual(res.returncode, 127)
        self.assertIn('definitely-not-a-real-binary-xyz', res.stderr)

    @unittest.skipIf(shutil.which('xset') is not None,
                     '本机有 xset,走 xset 分支,兜底路径由 FakeRun 用例覆盖')
    def test_power_hold_falls_back_when_xset_missing(self):
        hold = _PowerHold()
        popen = FakePopen()
        mech = hold.acquire(run=system._run_cmd, popen=popen)
        self.assertEqual(mech, 'systemd-inhibit')
        hold.release(run=system._run_cmd)


class TestFacadeWiring(unittest.TestCase):
    def test_pyweixin_linux_exports_system_settings(self):
        import pyweixin.linux as lx
        self.assertIs(lx.SystemSettings, SystemSettings)

    def test_top_level_lazy_import(self):
        import pyweixin
        self.assertIs(pyweixin.SystemSettings, SystemSettings)

    def test_api_parity_with_windows_class(self):
        # 与 WinSettings.SystemSettings 的公开方法名完全一致(接口对齐)
        import ast
        win_src = (ROOT / 'src' / 'pyweixin' / 'WinSettings.py').read_text('utf-8')
        tree = ast.parse(win_src)
        win_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == 'SystemSettings':
                win_names = {n.name for n in node.body
                             if isinstance(n, ast.FunctionDef)}
        linux_names = {n for n in dir(SystemSettings) if not n.startswith('_')}
        self.assertTrue(win_names, 'Windows 侧没解析出 SystemSettings 方法?')
        self.assertEqual(win_names, linux_names)


if __name__ == '__main__':
    unittest.main()
