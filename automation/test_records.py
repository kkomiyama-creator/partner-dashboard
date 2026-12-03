"""テスト送信を集計から除くための判定（2026-12-03 小宮山さん指示：削除せず集計側で外す）。

目印は次の2つ。テストをするときは、必ずどちらかを付ける。
  ・お客様名が「テスト」で始まる（例：テストイチロウ）
  ・予定の件名・スポット名に「【テスト】」か「テスト_後確」を含む
電話番号は目印にしない（本物の案件に仮番号が入っていた場合に落とさないため）。
"""


def is_test_customer(name):
    return str(name or "").strip().startswith("テスト")


def is_test_title(text):
    t = str(text or "")
    return "【テスト】" in t or "テスト_後確" in t


def drop_test_rows(rows):
    """シートの行(1行目が見出し)から、お客様名がテストの行を除く。お客様名の列が無いシートはそのまま返す。"""
    if not rows:
        return rows
    cols = [i for i, h in enumerate(rows[0]) if str(h).startswith("お客様名")]
    if not cols:
        return rows
    return [rows[0]] + [r for r in rows[1:] if not any(len(r) > i and is_test_customer(r[i]) for i in cols)]
