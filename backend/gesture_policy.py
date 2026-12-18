"""Fixed high-level gesture allowlist and conservative execution budgets.

These are upper bounds for scheduling, not evidence that a motion finished.
Python 3.8 compatible because the local SDK runner imports this module.
"""

GESTURE_BUDGET_SECONDS = {
    'sdk_sit': 6,
    'rise_sit': 6,
    'hello': 7,
    'heart': 10,
}

GESTURE_SDK_METHOD = {
    'sdk_sit': 'Sit',
    'rise_sit': 'RiseSit',
    'hello': 'Hello',
    'heart': 'Heart',
}


def contains_gesture(nodes):
    """Only inspect validated IR; recursion is already limited by the compiler."""
    return any(node['op'] in GESTURE_BUDGET_SECONDS or
               contains_gesture(node['body']) or
               contains_gesture(node.get('else_body', [])) for node in nodes)
