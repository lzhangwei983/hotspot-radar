import os
import re


def _extract_tokens(text, stopwords):
    lower = text.lower()
    en_tokens = re.findall(r"[a-z0-9][a-z0-9.\-]{2,}", lower)
    zh_chunks = re.findall(r"[\u4e00-\u9fff]{2,}", lower)
    zh_grams = []
    for chunk in zh_chunks:
        if len(chunk) <= 4:
            zh_grams.append(chunk)
        else:
            for i in range(len(chunk) - 1):
                zh_grams.append(chunk[i : i + 2])
    tokens = set(en_tokens + zh_grams)
    for sw in stopwords:
        tokens.discard(sw.lower())
    return {t for t in tokens if len(t) >= 2}


def load_existing_history(workspace_root, ledger_path, stopwords):
    records = []
    if workspace_root and os.path.isdir(workspace_root):
        for name in os.listdir(workspace_root):
            full = os.path.join(workspace_root, name)
            if not os.path.isdir(full):
                continue
            if not re.search(r"202\d{5}", name):
                continue
            tokens = _extract_tokens(name, stopwords)
            if tokens:
                records.append({"kind": "WORKSPACE", "name": name, "tokens": tokens})

    if ledger_path and os.path.isfile(ledger_path):
        try:
            with open(ledger_path, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if not line.startswith("|") or "---" in line:
                        continue
                    cols = [c.strip() for c in line.strip("|").split("|")]
                    if len(cols) >= 3 and re.search(r"202\d", cols[0]):
                        topic_title = cols[1]
                        tokens = _extract_tokens(topic_title, stopwords)
                        if tokens:
                            records.append(
                                {"kind": "LEDGER", "name": topic_title, "tokens": tokens}
                            )
        except Exception:
            pass

    return records


def check_duplicate(title, history_records, stopwords):
    tokens = _extract_tokens(title, stopwords)
    if not tokens:
        return "FRESH", None, 0.0

    best_kind = "FRESH"
    best_name = None
    best_score = 0.0

    for rec in history_records:
        overlap = tokens.intersection(rec["tokens"])
        if not overlap:
            continue
        strong_hits = [t for t in overlap if len(t) >= 3 or re.search(r"[a-z0-9]", t)]
        ratio = len(overlap) / max(1, min(len(tokens), len(rec["tokens"])))
        weighted = ratio + 0.08 * len(strong_hits)
        if weighted > best_score and (len(overlap) >= 3 or (len(strong_hits) >= 2 and ratio >= 0.35)):
            best_score = weighted
            best_kind = rec["kind"]
            best_name = rec["name"]

    if best_score >= 0.45:
        return best_kind, best_name, round(best_score, 2)
    return "FRESH", None, 0.0
