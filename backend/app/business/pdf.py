"""Bound the time and memory used to decode untrusted PDFs."""

import subprocess
import sys
from io import BytesIO


def extract(data: bytes) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "app.business.pdf"],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=10,
        check=True,
    )
    return result.stdout.decode()


if __name__ == "__main__":
    import resource

    from pypdf import PdfReader

    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    reader = PdfReader(BytesIO(sys.stdin.buffer.read()))
    remaining = 2_000_000
    for page in reader.pages:
        content = (page.extract_text() + "\n").encode()
        remaining -= len(content)
        if remaining < 0:
            sys.exit(1)
        sys.stdout.buffer.write(content)
