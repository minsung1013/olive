import os
import pandas as pd


def save_to_csv(data: list, filepath: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
    df = pd.DataFrame(data)
    df.to_csv(filepath, encoding="utf-8-sig", index=False)
    return filepath
