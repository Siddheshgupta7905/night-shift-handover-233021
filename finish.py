"""Put the official single-line portal receipt at the top of the README."""
from pathlib import Path

TITLE = "# Night shift handover"


def set_receipt(path, receipt):
    receipt = receipt.strip()
    if not receipt or len(receipt.splitlines()) != 1 or receipt == TITLE:
        raise ValueError("Paste the complete receipt copied from the assessment.")
    original = path.read_text(encoding="utf-8-sig")
    lines = original.splitlines()
    if TITLE not in lines[:4]:
        raise ValueError("README heading changed. Check line 1 manually.")
    body = original[original.index(TITLE):]
    path.write_text(receipt + "\n\n" + body, encoding="utf-8")
    if path.read_text(encoding="utf-8").splitlines()[0] != receipt:
        raise ValueError("Could not verify README line 1")


if __name__ == "__main__":
    code = input("Paste the official portal receipt, then press Enter: ")
    set_receipt(Path(__file__).resolve().with_name("README.md"), code)
    print("Verified line 1. Commit README.md, push, and paste the same receipt in the form.")
