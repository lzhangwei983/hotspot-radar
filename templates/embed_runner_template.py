import argparse
import os
import sys

RADAR_ROOT = os.environ.get(
    "HOTSPOT_RADAR_ROOT",
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
)
if RADAR_ROOT not in sys.path:
    sys.path.insert(0, RADAR_ROOT)

from src.media_tools import compose_topic_dir


def main():
    parser = argparse.ArgumentParser(description="Composite real lossless assets into generated 3:4 base cards.")
    parser.add_argument("--page", default="all", help="01/02/03/04 or all")
    args = parser.parse_args()
    topic_dir = os.path.dirname(os.path.abspath(__file__))
    res = compose_topic_dir(topic_dir, page=args.page)
    print("FINALS:", res["finals"])
    if res["grid"]:
        print("GRID:", res["grid"])
    if res["zip"]:
        print("ZIP:", res["zip"])


if __name__ == "__main__":
    main()
