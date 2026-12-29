"""Docker-only application test with a unique, checked, disposable project."""

from scripts.validation.project import disposable


def check():
    with disposable("compose.test.yaml") as trial:
        result = trial.compose("run", "--rm", "-T", "tests", check=False, timeout=180)
        if result.returncode or b"PASS synthetic API" not in result.stdout:
            raise RuntimeError("Test image or its dependencies failed")
        print("PASS test image, two synthetic roles, four full result comparisons")


if __name__ == "__main__":
    check()
