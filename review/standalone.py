"""Build a redistributable import-only page using the baseline already in this repository."""

from pathlib import Path

import prepare

if __name__ == "__main__":
    data = prepare.empty_data()
    output = Path(__file__).with_name("Nechako-review.html")
    output.write_text(prepare.render(data))
    print(output)
