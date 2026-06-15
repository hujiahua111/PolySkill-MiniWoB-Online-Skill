import argparse
from pathlib import Path

from polyskill.core.polymorphic_action_exporter import export_actions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--storage", required=True)
    args = parser.parse_args()

    output_path = export_actions(Path(args.storage))
    print(output_path)


if __name__ == "__main__":
    main()
