"""Sign in to the experimental Codex subscription adapter from a terminal."""

import argparse

from langchain_openai.chatgpt_oauth import DEFAULT_STORE_PATH, login_chatgpt, login_chatgpt_device


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", action="store_true", help="Use the device-code flow")
    args = parser.parse_args()
    if args.device:
        login_chatgpt_device()
    else:
        login_chatgpt(timeout=900)
    print(f"Signed in. Token store: {DEFAULT_STORE_PATH}")


if __name__ == "__main__":
    main()
