import base64
import pathlib
import sys
import textwrap


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python encode_request_template.py <path-to-xlsx>")
        return 1
    src = pathlib.Path(sys.argv[1])
    if not src.exists():
        print(f"File not found: {src}")
        return 1
    data = base64.b64encode(src.read_bytes()).decode("ascii")
    print("\n".join(textwrap.wrap(data, 100)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
