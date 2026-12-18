"""Bounded expression validation and evaluation. No Python source is evaluated."""
import math
import random

MAX_VALUE = 1000000
MAX_EXPR_DEPTH = 20
MAX_EVALS = 1000


class ExpressionError(ValueError):
    pass

class BreakLoop(Exception):
    pass

class StopProgram(Exception):
    pass

class StopProcess(Exception):
    pass


def finite(value):
    return type(value) in (int, float) and math.isfinite(value) and abs(value) <= MAX_VALUE


def check_value(value):
    if type(value) is list and len(value) <= 100:
        for item in value:
            if type(item) is list:raise ExpressionError('リストの入れ子は使えません')
            check_value(item)
        return value
    if finite(value) or type(value) is bool or type(value) is str and len(value) <= 200:
        return value
    raise ExpressionError('式の値が範囲外または不正な型です')


def validate_expr(expr, variables, depth=0):
    if depth > MAX_EXPR_DEPTH:
        raise ExpressionError('式の深さが上限を超えました')
    if not isinstance(expr, dict):
        check_value(expr)
        return
    kind = expr.get('kind')
    shapes = {'var': {'kind', 'id'}, 'binary': {'kind', 'op', 'left', 'right'},
              'compare': {'kind', 'op', 'left', 'right'},
              'logic': {'kind', 'op', 'left', 'right'},
              'unary': {'kind', 'op', 'value'},
              'sensor': {'kind', 'name'},
              'list_get': {'kind', 'id', 'index'},
              'list_length': {'kind', 'id'},
              'list_contains': {'kind', 'id', 'value'},
              'text_join': {'kind','left','right'},
              'text_length': {'kind','value'},
              'text_contains': {'kind','left','right'},
              'text_char': {'kind','value','index'},
              'to_text': {'kind','value'},
              'to_number': {'kind','value'},
              'random': {'kind','left','right'}}
    if kind not in shapes or set(expr) != shapes[kind]:
        raise ExpressionError('式の形式が不正です')
    if kind in ('var','list_get','list_length','list_contains'):
        if expr['id'] not in variables:
            raise ExpressionError('未定義の変数を参照しています')
        if kind == 'list_get':validate_expr(expr['index'],variables,depth+1)
        if kind == 'list_contains':validate_expr(expr['value'],variables,depth+1)
    elif kind in ('binary', 'compare', 'logic'):
        allowed = {'binary': ('ADD', 'MINUS', 'MULTIPLY', 'DIVIDE', 'MODULO', 'POWER', 'MIN', 'MAX'),
                   'compare': ('EQ', 'NEQ', 'GT', 'LT', 'GTE', 'LTE'),
                   'logic': ('AND', 'OR')}[kind]
        if expr['op'] not in allowed:
            raise ExpressionError('未対応の演算です')
        validate_expr(expr['left'], variables, depth + 1)
        validate_expr(expr['right'], variables, depth + 1)
    elif kind in ('text_join','text_contains','random'):
        validate_expr(expr['left'],variables,depth+1)
        validate_expr(expr['right'],variables,depth+1)
    elif kind == 'text_char':
        validate_expr(expr['value'],variables,depth+1)
        validate_expr(expr['index'],variables,depth+1)
    elif kind in ('text_length','to_text','to_number'):
        validate_expr(expr['value'],variables,depth+1)
    elif kind == 'unary':
        if expr['op'] not in ('NOT', 'ABS', 'ROUND', 'SQRT', 'NEG'):
            raise ExpressionError('未対応の単項演算です')
        validate_expr(expr['value'], variables, depth + 1)
    elif expr['name'] not in ('battery', 'elapsed', 'motion_mode', 'error_code'):
        raise ExpressionError('未対応の状態値です')


class EvalContext:
    def __init__(self, variables=None, sensor=None, clock=None):
        self.variables = dict(variables or {})
        self.sensor = sensor or (lambda name: None)
        self.clock = clock or (lambda: 0.0)
        self.evaluations = 0

    def value(self, expr):
        self.evaluations += 1
        if self.evaluations > MAX_EVALS:
            raise ExpressionError('式の評価回数が上限を超えました')
        if not isinstance(expr, dict):
            return check_value(expr)
        kind = expr['kind']
        if kind == 'var':
            if expr['id'] not in self.variables:
                raise ExpressionError('未定義の変数です')
            return check_value(self.variables[expr['id']])
        if kind in ('list_get','list_length','list_contains'):
            items=self.variables.get(expr['id'])
            if type(items) is not list:raise ExpressionError('リストが必要です')
            if kind=='list_length':return len(items)
            if kind=='list_contains':return self.value(expr['value']) in items
            index=self.number(expr['index'],1,100)
            if int(index)!=index or index>len(items):raise ExpressionError('リスト位置が範囲外です')
            return check_value(items[int(index)-1])
        if kind == 'sensor':
            value = self.clock() if expr['name'] == 'elapsed' else self.sensor(expr['name'])
            return check_value(value)
        if kind in ('text_join','text_contains','random'):
            left,right=self.value(expr['left']),self.value(expr['right'])
            if kind=='random':
                if not finite(left) or not finite(right) or left>right:raise ExpressionError('乱数の範囲が不正です')
                return check_value(random.uniform(left,right))
            if type(left) is not str or type(right) is not str:raise ExpressionError('文字列が必要です')
            return check_value(left+right) if kind=='text_join' else right in left
        if kind in ('text_length','to_text','to_number','text_char'):
            value=self.value(expr['value'])
            if kind=='to_text':return check_value(str(value))
            if kind=='to_number':
                if type(value) is not str:raise ExpressionError('文字列を数値に変換してください')
                try:return check_value(float(value))
                except ValueError:raise ExpressionError('数値に変換できません')
            if type(value) is not str:raise ExpressionError('文字列が必要です')
            if kind=='text_length':return len(value)
            index=self.number(expr['index'],1,200)
            if int(index)!=index or index>len(value):raise ExpressionError('文字位置が範囲外です')
            return value[int(index)-1]
        if kind == 'unary':
            value = self.value(expr['value'])
            op = expr['op']
            if op == 'NOT':
                if type(value) is not bool: raise ExpressionError('真偽値が必要です')
                return not value
            if not finite(value): raise ExpressionError('数値が必要です')
            if op == 'ABS': result = abs(value)
            elif op == 'ROUND': result = round(value)
            elif op == 'SQRT':
                if value < 0: raise ExpressionError('負数の平方根は使えません')
                result = math.sqrt(value)
            else: result = -value
            return check_value(result)
        left = self.value(expr['left'])
        op = expr['op']
        if kind == 'logic':
            right = self.value(expr['right'])
            if type(left) is not bool or type(right) is not bool:
                raise ExpressionError('論理演算には真偽値が必要です')
            return left and right if op == 'AND' else left or right
        right = self.value(expr['right'])
        if kind == 'compare':
            if type(left) is not type(right) and not (finite(left) and finite(right)):
                raise ExpressionError('比較する値の型が異なります')
            if op == 'EQ': return left == right
            if op == 'NEQ': return left != right
            if op == 'GT': return left > right
            if op == 'LT': return left < right
            if op == 'GTE': return left >= right
            return left <= right
        if not finite(left) or not finite(right):
            raise ExpressionError('数値演算には数値が必要です')
        if op == 'ADD': result = left + right
        elif op == 'MINUS': result = left - right
        elif op == 'MULTIPLY': result = left * right
        elif op == 'DIVIDE':
            if right == 0: raise ExpressionError('0で割れません')
            result = left / right
        elif op == 'MODULO':
            if right == 0: raise ExpressionError('0で割れません')
            result = left % right
        elif op == 'POWER':
            if abs(right) > 12: raise ExpressionError('べき乗の指数が大きすぎます')
            try: result = left ** right
            except (ValueError, OverflowError, ZeroDivisionError): raise ExpressionError('べき乗を計算できません')
        elif op == 'MIN': result = min(left, right)
        else: result = max(left, right)
        return check_value(result)

    def number(self, expr, low, high):
        value = self.value(expr)
        if not finite(value) or not low <= value <= high:
            raise ExpressionError('実行時の数値が許可範囲外です')
        return value

    def boolean(self, expr):
        value = self.value(expr)
        if type(value) is not bool:
            raise ExpressionError('条件には真偽値が必要です')
        return value

    def list_action(self, op, args):
        items = self.variables.get(args['VAR'])
        if type(items) is not list:
            raise ExpressionError('リストが必要です')
        if op in ('list_add','list_insert','list_set'):
            value = self.value(args['VALUE'])
            if type(value) is list:raise ExpressionError('リストの入れ子は使えません')
            check_value(value)
        if op in ('list_insert','list_set','list_delete'):
            index = self.number(args['INDEX'], 1, 101 if op == 'list_insert' else 100)
            if int(index) != index:raise ExpressionError('リスト位置は整数です')
            position = int(index)-1
            if position > len(items) or op != 'list_insert' and position >= len(items):
                raise ExpressionError('リスト位置が範囲外です')
        if op == 'list_add':
            if len(items) >= 100:raise ExpressionError('リストは100件までです')
            items.append(value)
        elif op == 'list_insert':
            if len(items) >= 100:raise ExpressionError('リストは100件までです')
            items.insert(position,value)
        elif op == 'list_set':items[position]=value
        elif op == 'list_delete':del items[position]
        elif op == 'list_clear':items.clear()
        return list(items)
