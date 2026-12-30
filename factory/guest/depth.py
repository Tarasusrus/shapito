"""How a program is told which model to use and how deep to think. Without a depth it is told what it was
told before there were levels: Claude nothing, Codex `low`."""


def claude(job):
    return ['--model', job['model'], *(['--effort', job['depth']] if job.get('depth') else [])]


def codex(job):
    return f'''model = "{job['model']}"
model_reasoning_effort = "{job.get('depth') or 'low'}"
'''
