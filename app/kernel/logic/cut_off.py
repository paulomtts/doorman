def issued_after_cut_off(issued_at: int, cut_off: int | None) -> bool:
    """Whether a token issued at `issued_at` still speaks for an app last cut off at `cut_off` (both in epoch seconds).
    One from the cut-off's own second does not: it could have been taken by whoever held the app's credentials before."""
    return cut_off is None or issued_at > cut_off
