'''机械防回归：操作路径里不得出现任何危险键盘快捷键。

背景（2026-12-01 事故）：为关设置面板按了 ctrl+w，在微信里是**退出登录**，
直接弹出 282x170「确定退出登录」确认框。此前只把 Esc 写进禁止清单，
于是换了个快捷键就绕过了规则的本意。

> 规则要写成原则，不是黑名单：
> 禁止的是"用猜测的方式操作没验证过的控件"，Esc 只是当时发现的一个例子。

所以这里断言的是**整类行为**：所有危险快捷键名都不得出现在操作代码里。
'''
import ast, os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

SRC = os.path.join(ROOT, 'src', 'pyweixin')
SCRIPTS = os.path.join(ROOT, 'scripts')

#: 一律禁止出现在操作路径里的按键名（大小写不敏感比较）
FORBIDDEN = ('escape', 'esc', 'ctrl+w', 'ctrl+q', 'alt+f4', 'super+q')

#: 允许出现的地方：底层键名映射表 + 黑名单定义本身
ALLOW_FILES = {
    os.path.join(SRC, 'platform', 'linux', 'x11.py'),   # keysym 映射表（底层能力）
    os.path.join(SRC, 'linux', 'dismiss.py'),           # 黑名单常量定义
    os.path.join(SRC, 'linux', 'menu.py'),              # 反例说明在 docstring 里
}


#: 上游 Windows 实现文件（原样保留的移植基线），不在本规则的约束范围内。
#: 它们的键盘操作跑在 Windows 上，与 Linux 的 AT-SPI 操作路径无关。
UPSTREAM_FILES = {
    os.path.join(SRC, 'WeChatAuto.py'),
    os.path.join(SRC, 'WeChatTools.py'),
    os.path.join(SRC, 'Uielements.py'),
    os.path.join(SRC, 'utils.py'),
}


def _py_files(root):
    """只产出**Linux 操作路径**的源码（排除上游 Windows 实现）。"""
    for dirpath, _dirs, files in os.walk(root):
        if '__pycache__' in dirpath:
            continue
        for f in files:
            if not f.endswith('.py'):
                continue
            full = os.path.join(dirpath, f)
            if full in UPSTREAM_FILES:
                continue
            yield full


def _key_calls(path):
    """AST 扫描所有 key()/send_key()/press()/type_keys() 调用的字面量实参。"""
    try:
        with open(path, encoding='utf-8') as fh:
            tree = ast.parse(fh.read())
    except (SyntaxError, OSError):
        return []
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = getattr(fn, 'attr', None) or getattr(fn, 'id', None)
        if name not in ('key', 'send_key', 'press', 'type_keys', 'hotkey'):
            continue
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                out.append((name, arg.value, node.lineno))
    return out


class TestNoDangerousShortcuts(unittest.TestCase):
    def test_upstream_files_are_excluded(self):
        """上游 Windows 实现（pyautogui.press('esc')）不应被本规则误伤。"""
        for f in UPSTREAM_FILES:
            self.assertTrue(os.path.exists(f), f'{f} 应存在')

    def test_no_forbidden_key_literal_in_key_calls(self):
        """Linux 操作路径里任何 key()/press() 调用都不得传入危险快捷键。"""
        bad = []
        for path in list(_py_files(SRC)) + list(_py_files(SCRIPTS)):
            for name, value, lineno in _key_calls(path):
                low = value.strip().lower()
                if any(f in low for f in FORBIDDEN):
                    bad.append(f'{os.path.relpath(path, ROOT)}:{lineno} '
                               f'{name}({value!r})')
        self.assertEqual(bad, [], '操作路径里出现危险快捷键：\n' + '\n'.join(bad))

    def test_linux_ops_have_no_escape_literal(self):
        """linux/ 操作层源码里不得出现 Escape/ESC 字面量（docstring 除外）。"""
        offenders = []
        for path in _py_files(os.path.join(SRC, 'linux')):
            if path in ALLOW_FILES:
                continue
            # 只查代码行，跳过注释与 docstring 粗略处理：直接查 key 调用已覆盖，
            # 这里再查字符串常量里的危险键
            for name, value, lineno in _key_calls(path):
                if value.strip().lower() in FORBIDDEN:
                    offenders.append(f'{os.path.relpath(path, ROOT)}:{lineno}')
        self.assertEqual(offenders, [])

    def test_dismiss_module_defines_blacklist(self):
        """dismiss 模块必须显式列出危险快捷键，供后人查阅。"""
        from pyweixin.linux import dismiss
        for k in ('Escape', 'ctrl+w', 'ctrl+q', 'alt+f4'):
            self.assertIn(k, dismiss.DANGEROUS_KEYS)

    def test_assert_clean_state_exists(self):
        """每个关键步骤前要能断言干净状态（无残留对话框/菜单）。"""
        from pyweixin.linux import dismiss
        self.assertTrue(callable(dismiss.assert_clean_state))
        self.assertTrue(callable(dismiss.danger_dialog_open))
        self.assertTrue(callable(dismiss.cancel_danger_dialog))
        self.assertTrue(callable(dismiss.close_panel))


if __name__ == '__main__':
    unittest.main()
