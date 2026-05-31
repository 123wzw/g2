import ast
import sys
import time
import threading
import traceback
from typing import Dict, Any, Callable, Set
from RestrictedPython import compile_restricted, safe_globals
from RestrictedPython import RestrictingNodeTransformer
from RestrictedPython.Eval import default_guarded_getitem, default_guarded_getiter
from config import config


ALLOWED_AST_NODES: Set[type] = {
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.Expr,
    ast.Assign,
    ast.AugAssign,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.Num,
    ast.Str,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Set,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.If,
    ast.IfExp,
    ast.For,
    ast.While,
    ast.Break,
    ast.Continue,
    ast.Pass,
    ast.Call,
    ast.Subscript,
    ast.Slice,
    ast.Index,
    ast.Attribute,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.LShift,
    ast.RShift,
    ast.BitOr,
    ast.BitXor,
    ast.BitAnd,
    ast.MatMult,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.Invert,
    ast.And,
    ast.Or,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Is,
    ast.IsNot,
    ast.In,
    ast.NotIn,
    ast.ListComp,
    ast.GeneratorExp,
    ast.comprehension,
}

FORBIDDEN_NAMES: Set[str] = {
    '__import__',
    '__builtins__',
    '__globals__',
    '__locals__',
    'eval',
    'exec',
    'execfile',
    'compile',
    'open',
    'file',
    'input',
    'raw_input',
    'exit',
    'quit',
    'help',
    'dir',
    'vars',
    'globals',
    'locals',
    'hasattr',
    'getattr',
    'setattr',
    'delattr',
    'property',
    'memoryview',
    'bytearray',
    'bytes',
    'type',
    'isinstance',
    'issubclass',
    'super',
    'object',
    'classmethod',
    'staticmethod',
    'system',
    'popen',
    'call',
    'check_output',
    'check_call',
    'Popen',
    'run',
    'subprocess',
    'os',
    'sys',
    'shutil',
    'pathlib',
    'tempfile',
    'socket',
    'requests',
    'urllib',
    'httplib',
    'ftplib',
    'pickle',
    'cPickle',
    'marshal',
    'shelve',
    'anydbm',
    'whichdb',
    'zlib',
    'bz2',
    'tarfile',
    'zipfile',
    'ctypes',
    'cffi',
    'imp',
    'importlib',
    'pkgutil',
    'modulefinder',
    'runpy',
    'inspect',
    'dis',
    'compileall',
    'py_compile',
    'ast',
    'symtable',
    'keyword',
    'tokenize',
    'tabnanny',
    'pyclbr',
    'fileinput',
    'stat',
    'statvfs',
    'filecmp',
    'fnmatch',
    'glob',
    'linecache',
    'shlex',
    'readline',
    'rlcompleter',
    'warnings',
    'logging',
    'logging.config',
    'logging.handlers',
    'getpass',
    'curses',
    'gettext',
    'locale',
    'getopt',
    'argparse',
    'optparse',
}


class SandboxSecurityError(Exception):
    pass


class SecurityValidator(ast.NodeVisitor):
    def __init__(self):
        self.errors = []

    def _check_node(self, node):
        if type(node) not in ALLOWED_AST_NODES:
            self.errors.append(
                f"Forbidden AST node: {type(node).__name__} at line {node.lineno}"
            )

    def generic_visit(self, node):
        self._check_node(node)
        super().generic_visit(node)

    def visit_Import(self, node):
        self.errors.append(f"Import statements are forbidden at line {node.lineno}")

    def visit_ImportFrom(self, node):
        self.errors.append(f"From-import statements are forbidden at line {node.lineno}")

    def visit_Name(self, node):
        if node.id in FORBIDDEN_NAMES:
            self.errors.append(f"Forbidden name '{node.id}' at line {node.lineno}")
        if node.id.startswith('__') and node.id.endswith('__'):
            self.errors.append(f"Dunder name '{node.id}' is forbidden at line {node.lineno}")
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if isinstance(node.attr, str):
            if node.attr in FORBIDDEN_NAMES:
                self.errors.append(f"Forbidden attribute '{node.attr}' at line {node.lineno}")
            if node.attr.startswith('__') and node.attr.endswith('__'):
                self.errors.append(f"Dunder attribute '{node.attr}' is forbidden at line {node.lineno}")
        self.generic_visit(node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name):
            if node.func.id in FORBIDDEN_NAMES:
                self.errors.append(f"Forbidden function call '{node.func.id}' at line {node.lineno}")
        elif isinstance(node.func, ast.Attribute):
            if node.func.attr in FORBIDDEN_NAMES:
                self.errors.append(f"Forbidden method call '{node.func.attr}' at line {node.lineno}")
        self.generic_visit(node)


def guarded_getattr(obj, name):
    if name in FORBIDDEN_NAMES:
        raise SandboxSecurityError(f"Access to attribute '{name}' is forbidden")
    if name.startswith('__') and name.endswith('__'):
        raise SandboxSecurityError(f"Access to dunder attribute '{name}' is forbidden")
    return getattr(obj, name)


def guarded_setattr(obj, name, value):
    if name in FORBIDDEN_NAMES:
        raise SandboxSecurityError(f"Setting attribute '{name}' is forbidden")
    if name.startswith('__') and name.endswith('__'):
        raise SandboxSecurityError(f"Setting dunder attribute '{name}' is forbidden")
    raise SandboxSecurityError("Setting attributes on objects is forbidden")


def guarded_delattr(obj, name):
    raise SandboxSecurityError("Deleting attributes is forbidden")


def guarded_import(name, *args, **kwargs):
    raise SandboxSecurityError(f"Importing module '{name}' is forbidden")


class ExecutionTimeout(Exception):
    pass


class MemoryLimitExceeded(Exception):
    pass


class CodeSandbox:
    def __init__(self):
        self.max_execution_time = config["sandbox"]["max_execution_time"]
        self.memory_limit_mb = config["sandbox"].get("memory_limit_mb", 128)
        self._allowed_builtins = {
            'abs': abs,
            'bool': bool,
            'float': float,
            'int': int,
            'len': len,
            'list': list,
            'dict': dict,
            'max': max,
            'min': min,
            'round': round,
            'sum': sum,
            'str': str,
            'pow': pow,
            'range': range,
            'enumerate': enumerate,
            'zip': zip,
            'all': all,
            'any': any,
            'sorted': sorted,
            'reversed': reversed,
        }
        self._math_functions = {
            'acos': _safe_math('acos'),
            'acosh': _safe_math('acosh'),
            'asin': _safe_math('asin'),
            'asinh': _safe_math('asinh'),
            'atan': _safe_math('atan'),
            'atan2': _safe_math('atan2'),
            'atanh': _safe_math('atanh'),
            'ceil': _safe_math('ceil'),
            'copysign': _safe_math('copysign'),
            'cos': _safe_math('cos'),
            'cosh': _safe_math('cosh'),
            'degrees': _safe_math('degrees'),
            'erf': _safe_math('erf'),
            'erfc': _safe_math('erfc'),
            'exp': _safe_math('exp'),
            'expm1': _safe_math('expm1'),
            'fabs': _safe_math('fabs'),
            'factorial': _safe_math('factorial'),
            'floor': _safe_math('floor'),
            'fmod': _safe_math('fmod'),
            'frexp': _safe_math('frexp'),
            'fsum': _safe_math('fsum'),
            'gamma': _safe_math('gamma'),
            'hypot': _safe_math('hypot'),
            'isclose': _safe_math('isclose'),
            'isfinite': _safe_math('isfinite'),
            'isinf': _safe_math('isinf'),
            'isnan': _safe_math('isnan'),
            'ldexp': _safe_math('ldexp'),
            'lgamma': _safe_math('lgamma'),
            'log': _safe_math('log'),
            'log10': _safe_math('log10'),
            'log1p': _safe_math('log1p'),
            'log2': _safe_math('log2'),
            'modf': _safe_math('modf'),
            'pi': 3.141592653589793,
            'e': 2.718281828459045,
            'tau': 6.283185307179586,
            'inf': float('inf'),
            'nan': float('nan'),
            'pow': _safe_math('pow'),
            'radians': _safe_math('radians'),
            'remainder': _safe_math('remainder'),
            'sin': _safe_math('sin'),
            'sinh': _safe_math('sinh'),
            'sqrt': _safe_math('sqrt'),
            'tan': _safe_math('tan'),
            'tanh': _safe_math('tanh'),
            'trunc': _safe_math('trunc'),
        }

    def _validate_ast(self, code: str) -> None:
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            raise ValueError(f"Syntax error at line {e.lineno}: {e.text}")

        validator = SecurityValidator()
        validator.visit(tree)

        if validator.errors:
            raise SandboxSecurityError("\n".join(validator.errors))

    def _get_safe_globals(self) -> Dict[str, Any]:
        safe_env = {
            '__builtins__': self._allowed_builtins,
            '_getattr_': guarded_getattr,
            '_setattr_': guarded_setattr,
            '_delattr_': guarded_delattr,
            '_getitem_': default_guarded_getitem,
            '_getiter_': default_guarded_getiter,
            '__import__': guarded_import,
            '__metaclass__': type,
        }
        safe_env.update(self._math_functions)
        return safe_env

    def compile_factor_function(self, code: str, function_name: str = "calculate") -> Callable:
        self._validate_ast(code)

        try:
            compiled = compile_restricted(
                code,
                filename='<user_factor>',
                mode='exec'
            )

            safe_globals = self._get_safe_globals()
            exec(compiled, safe_globals)

            if function_name not in safe_globals:
                raise ValueError(f"Function '{function_name}' not found in code")

            func = safe_globals[function_name]
            if not callable(func):
                raise ValueError(f"'{function_name}' is not callable")

            return func

        except SandboxSecurityError:
            raise
        except Exception as e:
            raise ValueError(f"Failed to compile factor code: {str(e)}")

    def execute_factor(self, func: Callable, *args, **kwargs) -> Any:
        result_container = {'result': None, 'exception': None}

        def _execute():
            try:
                result_container['result'] = func(*args, **kwargs)
            except Exception as e:
                result_container['exception'] = e

        thread = threading.Thread(target=_execute)
        thread.daemon = True

        start_time = time.time()
        thread.start()
        thread.join(timeout=self.max_execution_time)

        if thread.is_alive():
            raise ExecutionTimeout(
                f"Factor execution timed out after {self.max_execution_time} seconds"
            )

        elapsed = time.time() - start_time

        if result_container['exception']:
            raise RuntimeError(
                f"Factor execution failed: {str(result_container['exception'])}"
            )

        return result_container['result']


def _safe_math(func_name):
    import math
    original_func = getattr(math, func_name)

    def _wrapped(*args, **kwargs):
        try:
            return original_func(*args, **kwargs)
        except (ValueError, OverflowError, ZeroDivisionError):
            return float('nan')

    return _wrapped


sandbox = CodeSandbox()
