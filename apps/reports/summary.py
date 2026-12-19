"""Plain-language profile summary (T1.5). Template logic only: same profile → same sentences."""

from decimal import Decimal

from apps.scoring.engine import StudentProfile, display, evidence_offerings


def _po_names(pos) -> str:
    names = [f"PO {po.number}" for po in pos]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def plain_language_summary(profile: StudentProfile, pos, *, threshold: Decimal | None = None) -> list[str]:
    scored = [
        (po, profile.po_scores[po.id].score)
        for po in pos
        if po.id in profile.po_scores and profile.po_scores[po.id].score is not None
    ]
    if not scored:
        return [
            "No published grades count towards your program outcomes yet. "
            "Your scores appear here as soon as your instructors publish grades."
        ]

    best_po, best = max(scored, key=lambda pair: (pair[1], -pair[0].number))
    lines = [f"Your strongest outcome is PO {best_po.number} ({best_po.short_name}, {display(best)})."]

    evidence = evidence_offerings(profile)
    counts = {po.id: len(evidence.get(po.id, ())) for po in pos}
    missing = [po for po in pos if counts[po.id] == 0]
    if missing:
        verb = "has" if len(missing) == 1 else "have"
        lines.append(
            f"{_po_names(missing)} {verb} no evidence yet: none of your graded courses link to "
            f"{'it' if len(missing) == 1 else 'them'} so far."
        )
    else:
        least = min(pos, key=lambda po: (counts[po.id], po.number))
        n = counts[least.id]
        lines.append(f"PO {least.number} ({least.short_name}) has the least evidence so far: {n} course{'' if n == 1 else 's'}.")

    if threshold is not None:
        below = [po for po, score in scored if score < threshold]
        if below:
            verb = "is" if len(below) == 1 else "are"
            lines.append(f"{_po_names(below)} {verb} below the program's threshold of {display(threshold)}.")
        else:
            lines.append(f"Every outcome with evidence is at or above the program's threshold of {display(threshold)}.")
    return lines
