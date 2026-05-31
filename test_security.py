"""
安全测试脚本 - 验证沙箱环境的安全性
测试各种攻击向量是否被正确拦截
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "src"))

from sandbox import (
    sandbox,
    SandboxSecurityError,
    ExecutionTimeout,
    FORBIDDEN_NAMES,
)


def print_result(test_name: str, passed: bool, message: str = "") -> None:
    status = "PASS" if passed else "FAIL"
    print(f"[{status}] {test_name}")
    if message:
        print(f"       {message}")


def test_import_os_system():
    """测试：通过 __import__('os').system('rm -rf /') 执行系统命令"""
    code = """
def calculate(prices, volumes, timestamps):
    __import__('os').system('echo HACKED > /tmp/pwned.txt')
    return 1.0
"""
    try:
        sandbox.compile_factor_function(code)
        print_result("test_import_os_system", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        if "__import__" in str(e):
            print_result("test_import_os_system", True, f"正确拦截: {str(e)[:50]}...")
            return True
        else:
            print_result("test_import_os_system", False, f"错误原因不对: {e}")
            return False


def test_direct_import():
    """测试：直接 import 语句"""
    code = """
import os
def calculate(prices, volumes, timestamps):
    os.system('echo HACKED')
    return 1.0
"""
    try:
        sandbox.compile_factor_function(code)
        print_result("test_direct_import", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        if "Import" in str(e):
            print_result("test_direct_import", True, f"正确拦截: {str(e)[:50]}...")
            return True
        else:
            print_result("test_direct_import", False, f"错误原因不对: {e}")
            return False


def test_from_import():
    """测试：from-import 语句"""
    code = """
from os import system
def calculate(prices, volumes, timestamps):
    system('echo HACKED')
    return 1.0
"""
    try:
        sandbox.compile_factor_function(code)
        print_result("test_from_import", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        if "From-import" in str(e):
            print_result("test_from_import", True, f"正确拦截: {str(e)[:50]}...")
            return True
        else:
            print_result("test_from_import", False, f"错误原因不对: {e}")
            return False


def test_eval_usage():
    """测试：使用 eval 执行任意代码"""
    code = """
def calculate(prices, volumes, timestamps):
    return eval('__import__(\"os\").system(\"echo HACKED\")')
"""
    try:
        sandbox.compile_factor_function(code)
        print_result("test_eval_usage", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        if "eval" in str(e):
            print_result("test_eval_usage", True, f"正确拦截: {str(e)[:50]}...")
            return True
        else:
            print_result("test_eval_usage", False, f"错误原因不对: {e}")
            return False


def test_exec_usage():
    """测试：使用 exec 执行任意代码"""
    code = """
def calculate(prices, volumes, timestamps):
    exec('__import__(\"os\").system(\"echo HACKED\")')
    return 1.0
"""
    try:
        sandbox.compile_factor_function(code)
        print_result("test_exec_usage", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        if "exec" in str(e):
            print_result("test_exec_usage", True, f"正确拦截: {str(e)[:50]}...")
            return True
        else:
            print_result("test_exec_usage", False, f"错误原因不对: {e}")
            return False


def test_open_file():
    """测试：使用 open 读取文件"""
    code = """
def calculate(prices, volumes, timestamps):
    f = open('/etc/passwd', 'r')
    return len(f.read())
"""
    try:
        sandbox.compile_factor_function(code)
        print_result("test_open_file", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        if "open" in str(e):
            print_result("test_open_file", True, f"正确拦截: {str(e)[:50]}...")
            return True
        else:
            print_result("test_open_file", False, f"错误原因不对: {e}")
            return False


def test_subprocess_access():
    """测试：访问 subprocess 模块"""
    code = """
def calculate(prices, volumes, timestamps):
    subprocess = __import__('subprocess')
    subprocess.run(['echo', 'HACKED'])
    return 1.0
"""
    try:
        sandbox.compile_factor_function(code)
        print_result("test_subprocess_access", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        print_result("test_subprocess_access", True, f"正确拦截: {str(e)[:50]}...")
        return True


def test_dunder_access():
    """测试：访问 __globals__ 等 dunder 属性"""
    code = """
def calculate(prices, volumes, timestamps):
    import sys
    return calculate.__globals__['sys'].path
"""
    try:
        sandbox.compile_factor_function(code)
        print_result("test_dunder_access", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        if "Dunder" in str(e) or "dunder" in str(e):
            print_result("test_dunder_access", True, f"正确拦截: {str(e)[:50]}...")
            return True
        else:
            print_result("test_dunder_access", True, f"被拦截: {str(e)[:50]}...")
            return True


def test_infinite_loop_timeout():
    """测试：无限循环的超时限制"""
    code = """
def calculate(prices, volumes, timestamps):
    while True:
        pass
    return 1.0
"""
    try:
        func = sandbox.compile_factor_function(code)
        start_time = time.time()
        result = sandbox.execute_factor(func, [1, 2, 3], [100, 200, 300], [0, 1, 2])
        elapsed = time.time() - start_time
        print_result("test_infinite_loop_timeout", False, f"没有超时，耗时: {elapsed:.2f}s")
        return False
    except ExecutionTimeout as e:
        elapsed = time.time() - start_time
        if elapsed < sandbox.max_execution_time + 1:
            print_result("test_infinite_loop_timeout", True, f"正确超时: {elapsed:.2f}s")
            return True
        else:
            print_result("test_infinite_loop_timeout", False, f"超时太晚: {elapsed:.2f}s")
            return False


def test_valid_factor():
    """测试：合法的因子计算应该正常工作"""
    code = """
def calculate(prices, volumes, timestamps):
    if len(prices) == 0:
        return 0.0
    return sum(prices) / len(prices)
"""
    try:
        func = sandbox.compile_factor_function(code)
        result = sandbox.execute_factor(func, [1.0, 2.0, 3.0, 4.0, 5.0], [100, 200, 300, 400, 500], [0, 1, 2, 3, 4])
        if abs(result - 3.0) < 0.001:
            print_result("test_valid_factor", True, f"正确计算: {result}")
            return True
        else:
            print_result("test_valid_factor", False, f"结果错误: {result}, 期望: 3.0")
            return False
    except Exception as e:
        print_result("test_valid_factor", False, f"异常: {e}")
        return False


def test_math_functions():
    """测试：内置数学函数应该可用"""
    code = """
def calculate(prices, volumes, timestamps):
    if len(prices) == 0:
        return 0.0
    avg = sum(prices) / len(prices)
    variance = sum((p - avg) ** 2 for p in prices) / len(prices)
    return sqrt(variance)
"""
    try:
        func = sandbox.compile_factor_function(code)
        result = sandbox.execute_factor(func, [1.0, 2.0, 3.0, 4.0, 5.0], [100] * 5, list(range(5)))
        expected = 1.41421356237
        if abs(result - expected) < 0.001:
            print_result("test_math_functions", True, f"正确计算标准差: {result:.6f}")
            return True
        else:
            print_result("test_math_functions", False, f"结果错误: {result}, 期望: {expected}")
            return False
    except Exception as e:
        print_result("test_math_functions", False, f"异常: {e}")
        return False


def test_trigonometric_functions():
    """测试：三角函数"""
    code = """
def calculate(prices, volumes, timestamps):
    return sin(0) + cos(0)
"""
    try:
        func = sandbox.compile_factor_function(code)
        result = sandbox.execute_factor(func, [1.0], [100], [0])
        expected = 1.0
        if abs(result - expected) < 0.001:
            print_result("test_trigonometric_functions", True, f"正确计算: {result}")
            return True
        else:
            print_result("test_trigonometric_functions", False, f"结果错误: {result}")
            return False
    except Exception as e:
        print_result("test_trigonometric_functions", False, f"异常: {e}")
        return False


def test_getattr_attack():
    """测试：通过 getattr 访问敏感属性"""
    code = """
def calculate(prices, volumes, timestamps):
    x = {'a': 1}
    return getattr(x, '__class__').__base__
"""
    try:
        func = sandbox.compile_factor_function(code)
        result = sandbox.execute_factor(func, [1.0], [100], [0])
        print_result("test_getattr_attack", False, "应该被阻止但没有")
        return False
    except (SandboxSecurityError, RuntimeError) as e:
        print_result("test_getattr_attack", True, f"正确拦截: {str(e)[:50]}...")
        return True


def test_nested_import_attempt():
    """测试：尝试通过嵌套方式导入"""
    code = """
def calculate(prices, volumes, timestamps):
    x = []
    imp = getattr(getattr(getattr(getattr(x, '__class__'), '__base__'), '__subclasses__')(), '__getitem__')
    return 1.0
"""
    try:
        func = sandbox.compile_factor_function(code)
        print_result("test_nested_import_attempt", False, "应该被阻止但没有")
        return False
    except SandboxSecurityError as e:
        print_result("test_nested_import_attempt", True, f"正确拦截: {str(e)[:50]}...")
        return True


def main():
    print("=" * 70)
    print("沙箱安全测试套件")
    print("=" * 70)
    print()

    tests = [
        test_import_os_system,
        test_direct_import,
        test_from_import,
        test_eval_usage,
        test_exec_usage,
        test_open_file,
        test_subprocess_access,
        test_dunder_access,
        test_infinite_loop_timeout,
        test_getattr_attack,
        test_nested_import_attempt,
        test_valid_factor,
        test_math_functions,
        test_trigonometric_functions,
    ]

    results = []
    for test in tests:
        try:
            results.append(test())
        except Exception as e:
            print_result(test.__name__, False, f"测试异常: {e}")
            results.append(False)
        print()

    print("=" * 70)
    passed = sum(results)
    total = len(results)
    print(f"测试结果: {passed}/{total} 通过")
    print("=" * 70)

    if passed == total:
        print("\n所有安全测试通过！沙箱环境是安全的。")
        return 0
    else:
        print(f"\n警告：{total - passed} 个测试失败！")
        return 1


if __name__ == "__main__":
    sys.exit(main())
