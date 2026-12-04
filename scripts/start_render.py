import os
import signal
import subprocess
import sys
import time


def main():
    manage = [sys.executable, "manage.py"]
    subprocess.run([*manage, "migrate", "--noinput"], check=True)
    if os.getenv("DEMO_MODE") == "1":
        subprocess.run([*manage, "seed_demo"], check=True)
    processes = []
    validation = None

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        if os.getenv("BATCH_EXPORT_ENABLED") == "1":
            processes.append(subprocess.Popen([*manage, "run_export_worker"]))
        port = os.getenv("PORT", "8000")
        processes.append(subprocess.Popen([
            "gunicorn", "taxapp.wsgi:application", "--bind", f"0.0.0.0:{port}", "--threads", "4", "--timeout", "180",
        ]))
        if os.getenv("DEMO_MODE") == "1" and os.getenv("VALIDATOR_COMMAND"):
            validation = subprocess.Popen([*manage, "validate_demo_invoice"])
        while all(process.poll() is None for process in processes):
            time.sleep(1)
        raise SystemExit(1)
    finally:
        if validation:
            processes.append(validation)
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()
