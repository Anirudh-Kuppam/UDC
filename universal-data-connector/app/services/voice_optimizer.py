from typing import List, Dict

def summarize_if_large(data: List[Dict]) -> List[Dict]:
    if not data:
        return data

    if len(data) > 10:
        return data[:10]

    return data
