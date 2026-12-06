import argparse
import sys

from stats import average


def main(argv=None):
    parser = argparse.ArgumentParser(description="Summary statistics for numbers.")
    parser.add_argument("numbers", nargs="+", type=float)
    arguments = parser.parse_args(argv)
    print(average(arguments.numbers))
    return 0


if __name__ == "__main__":
    sys.exit(main())
