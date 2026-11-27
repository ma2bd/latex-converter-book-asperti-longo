"""Allow `python -m pdf2latex` invocation."""

from pdf2latex.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
