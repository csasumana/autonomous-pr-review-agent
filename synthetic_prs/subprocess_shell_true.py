import subprocess


def run_command(user_input: str):
    return subprocess.run(f"ls {user_input}", shell=True, capture_output=True, text=True)