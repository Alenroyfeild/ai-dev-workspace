"""Presentation warning for checkpoints that mark remaining work done."""


def done_next_warning(result, next_action):
    if result.get('status') != 'done' or not next_action.strip():
        return ''
    task_id = result['task']
    return (f'Task {task_id} still has a next action; if work remains, use '
            f'ws checkpoint {task_id} --status in_progress --next "<next action>".')


def with_done_next_warning(result, next_action):
    warning = done_next_warning(result, next_action)
    return {**result, 'warning': warning} if warning else result
