"""Presentation warning for checkpoints that mark remaining work done."""
import re


def done_next_warning(result, next_action):
    if result.get('status') != 'done' or not next_action.strip():
        return ''
    text = next_action.strip().casefold()
    if (re.match(r'^no further action\b', text) or
            re.fullmatch(r'(?:none|nothing(?: left| remaining| to do)?|n/a|done|complete(?:d)?)[.!]?', text)):
        return ''
    task_id = result['task']
    return (f'Task {task_id} still has a next action; if work remains, use '
            f'ws checkpoint {task_id} --status in_progress --next "<next action>".')


def with_done_next_warning(result, next_action):
    warning = done_next_warning(result, next_action)
    if not warning: return result
    return {**result, 'warning': f"{result['warning']} {warning}" if result.get('warning') else warning}  # keep the criteria warning
