"""Exercise an offline page in a temporary Chrome profile."""

import argparse
import subprocess
import tempfile
from pathlib import Path


def check_page(name, checks, sizes=("1280,920",)):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", help="Chrome executable with --dump-dom support")
    args = parser.parse_args()
    page = Path(f"dist/{name}.html").read_text(encoding="utf-8")
    for size in sizes:
        with tempfile.TemporaryDirectory() as folder:
            test = Path(folder) / "check.html"
            test.write_text(page.replace("</body>", checks + "</body>"), encoding="utf-8")
            check_url(args.browser, test.as_uri(), name, size)
    return args.browser


def check_url(browser, url, name, size):
    with tempfile.TemporaryDirectory() as folder:
        result = subprocess.run(
            [browser, "--headless", "--disable-gpu", "--no-first-run",
             "--disable-background-networking", f"--window-size={size}",
             f"--user-data-dir={folder}/profile", "--virtual-time-budget=3000", "--dump-dom", url],
            stdout=subprocess.PIPE, check=True, timeout=30,
        )
    if not result.stdout:
        raise SystemExit("No output from --dump-dom. Check the Chrome executable.")
    body = result.stdout.decode("utf-8").partition("<body>")[2].partition("</body>")[0]
    if body.strip() != f"{name.title()} passed":
        raise SystemExit(f"{name} browser check failed at {size}. {body[:300]}")
    print(f"{body.strip()} at {size}")
