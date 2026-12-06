"""Run Soota's yt-dlp fallback without opening another browser's cookie store."""

import os
import sys


if __name__ == "__main__":
    binary, *args = sys.argv[1:]
    option_end = args.index("--") if "--" in args else len(args)
    args.insert(option_end, "--no-cookies-from-browser")
    os.execv(binary, [binary, *args])
